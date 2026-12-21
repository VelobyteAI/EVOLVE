import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

export const BUDGET_SECONDS = 600;
export const VERIFY_WORKFLOW_PATH = ".github/workflows/verify.yml";
const TOKEN_ENV_KEYS = [
  "GH_TOKEN",
  "GITHUB_TOKEN",
  "GH_ENTERPRISE_TOKEN",
  "SDK_GH_TOKEN",
  "GIT_ASKPASS",
  "SSH_ASKPASS",
  "AWS_ACCESS_KEY_ID",
  "AWS_SECRET_ACCESS_KEY",
  "AWS_SESSION_TOKEN",
];

export function redactAuth(text) {
  return String(text ?? "").replace(/AUTHORIZATION:\s*basic\s+[A-Za-z0-9+/=]+/gi, "AUTHORIZATION: [REDACTED]");
}

export function requireCondition(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

export function oid(value, label = "object ID") {
  requireCondition(
    typeof value === "string" && /^[0-9a-f]{40}$/.test(value),
    `Invalid GitHub ${label}`,
  );
  return value;
}

export function positiveInt(value, label = "integer") {
  const num = typeof value === "number" ? value : Number(value);
  requireCondition(
    Number.isSafeInteger(num) && num > 0 && String(num) === String(value).trim(),
    `Invalid ${label}`,
  );
  return num;
}

export function parseIsoEpochSeconds(value, label = "timestamp") {
  requireCondition(typeof value === "string" && value.length > 0, `Missing ${label}`);
  const ms = Date.parse(value);
  requireCondition(Number.isFinite(ms), `Invalid ${label}`);
  return Math.floor(ms / 1000);
}

export function ensureRegularFileNoSymlinks(rootDir, relPath) {
  const resolvedRoot = fs.realpathSync(rootDir);
  const parts = relPath.split("/").filter(Boolean);
  requireCondition(parts.length > 0, `Invalid relative path: ${relPath}`);
  let current = resolvedRoot;
  for (let i = 0; i < parts.length; i += 1) {
    current = path.join(current, parts[i]);
    let stat;
    try {
      stat = fs.lstatSync(current);
    } catch {
      throw new Error(`Missing required file: ${relPath}`);
    }
    requireCondition(!stat.isSymbolicLink(), `Symlink disallowed in path: ${relPath}`);
    if (i < parts.length - 1) {
      requireCondition(stat.isDirectory(), `Expected directory along path: ${relPath}`);
    } else {
      requireCondition(stat.isFile(), `Expected regular file at: ${relPath}`);
    }
  }
  return current;
}

export function ensureDirNoSymlinks(dirPath, label = "directory") {
  let stat;
  try {
    stat = fs.lstatSync(dirPath);
  } catch {
    throw new Error(`Missing ${label}`);
  }
  requireCondition(!stat.isSymbolicLink() && stat.isDirectory(), `Invalid ${label}`);
  return dirPath;
}

export function readJsonRegularFile(filePath, label = "JSON file") {
  let stat;
  try {
    stat = fs.lstatSync(filePath);
  } catch {
    throw new Error(`Missing ${label}`);
  }
  requireCondition(!stat.isSymbolicLink() && stat.isFile(), `Invalid ${label}`);
  const raw = fs.readFileSync(filePath);
  requireCondition(raw.length > 0, `Empty ${label}`);
  const parsed = JSON.parse(raw.toString("utf8"));
  requireCondition(parsed !== null && typeof parsed === "object" && !Array.isArray(parsed), `Invalid ${label} object`);
  return parsed;
}

export function sanitizedEnv(env = process.env, { allowToken = false } = {}) {
  const copy = { ...env };
  if (!allowToken) {
    for (const key of TOKEN_ENV_KEYS) {
      delete copy[key];
    }
  } else {
    delete copy.SDK_GH_TOKEN;
  }
  return copy;
}

export function defaultRunCommand(
  cmd,
  args,
  { cwd, env, deadline = null, timeoutMs = null, nowFn = () => Math.floor(Date.now() / 1000), stdio = "pipe" } = {},
) {
  let validDeadline = null;
  let remSec = null;
  if (deadline !== null && deadline !== undefined) {
    validDeadline = positiveInt(deadline, "deadline");
    remSec = validDeadline - nowFn();
    requireCondition(
      remSec >= 1,
      `Verification budget (${BUDGET_SECONDS}s) expired before running ${cmd} (${remSec}s remaining)`,
    );
  }

  let effectiveTimeoutSec = null;
  if (remSec !== null && timeoutMs !== null && timeoutMs !== undefined) {
    effectiveTimeoutSec = Math.min(remSec, Math.max(1, Math.ceil(timeoutMs / 1000)));
  } else if (remSec !== null) {
    effectiveTimeoutSec = remSec;
  } else if (timeoutMs !== null && timeoutMs !== undefined) {
    effectiveTimeoutSec = Math.max(1, Math.ceil(timeoutMs / 1000));
  }

  let execCmd = cmd;
  let execArgs = args;
  let spawnTimeoutMs;
  if (effectiveTimeoutSec !== null) {
    if (effectiveTimeoutSec <= 1) {
      execCmd = "timeout";
      execArgs = ["--signal=KILL", "1", cmd, ...args];
      spawnTimeoutMs = 3000;
    } else {
      const termSec = remSec !== null && effectiveTimeoutSec === remSec ? effectiveTimeoutSec - 1 : effectiveTimeoutSec;
      execCmd = "timeout";
      execArgs = ["--signal=TERM", "--kill-after=1", String(termSec), cmd, ...args];
      spawnTimeoutMs = (termSec + 3) * 1000;
    }
  }

  const result = spawnSync(execCmd, execArgs, {
    cwd,
    env: env ?? process.env,
    encoding: "utf8",
    stdio,
    maxBuffer: 16 * 1024 * 1024,
    ...(spawnTimeoutMs !== undefined ? { timeout: spawnTimeoutMs, killSignal: "SIGKILL" } : {}),
  });

  if (result.error) {
    const err = new Error(redactAuth(result.error.message || String(result.error)));
    err.code = result.error.code;
    throw err;
  }
  if (result.status === 124 || result.status === 137 || result.signal === "SIGKILL") {
    const err = new Error(redactAuth(`Command timed out after ${effectiveTimeoutSec}s (${cmd} ${args.join(" ")})`));
    err.status = result.status;
    err.signal = result.signal;
    err.timedOut = true;
    throw err;
  }
  if (result.status !== 0) {
    const detail = redactAuth((result.stderr || result.stdout || "").trim().slice(0, 1000));
    const err = new Error(redactAuth(`Command failed (${cmd} ${args.join(" ")}): exit ${result.status} ${detail}`));
    err.status = result.status;
    err.signal = result.signal;
    throw err;
  }
  if (validDeadline !== null) {
    const remAfter = validDeadline - nowFn();
    requireCondition(
      remAfter >= 1,
      `Verification budget (${BUDGET_SECONDS}s) expired after running ${cmd} (${remAfter}s remaining)`,
    );
  }
  return result.stdout ?? "";
}

export function appendOutput(outputPath, key, value) {
  requireCondition(typeof outputPath === "string" && outputPath.length > 0, "Missing GITHUB_OUTPUT");
  fs.appendFileSync(outputPath, `${key}=${value}\n`, "utf8");
}
