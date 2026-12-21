import { defaultRunCommand, oid, positiveInt, redactAuth, requireCondition, sanitizedEnv } from "./verify-common.mjs";

const SHALLOW_DEPTH_STEPS = [8, 32, 128, 512, 2048];

export function runGit(repoDir, args, runCmd = defaultRunCommand, opts = {}) {
  return runCmd("git", args, { cwd: repoDir, ...opts });
}

export function fetchGitRefs(
  repoDir,
  remoteArgs,
  { token = "", serverUrl = "https://github.com", depth = 2, deadline = null, timeoutMs = null, nowFn } = {},
  runCmd = defaultRunCommand,
) {
  const cleanDepth = positiveInt(depth, "fetch depth");
  const gitEnv = {
    ...sanitizedEnv(process.env, { allowToken: false }),
    GIT_TERMINAL_PROMPT: "0",
    GIT_ASKPASS: "/bin/false",
    GIT_CONFIG_GLOBAL: "/dev/null",
    GIT_CONFIG_NOSYSTEM: "1",
  };
  if (token) {
    const cleanServer = serverUrl.replace(/\/+$/, "");
    requireCondition(/^https:\/\/[^/]+$/.test(cleanServer), "Invalid GITHUB_SERVER_URL");
    const encoded = Buffer.from(`x-access-token:${token}`, "utf8").toString("base64");
    gitEnv.GIT_CONFIG_COUNT = "1";
    gitEnv.GIT_CONFIG_KEY_0 = `http.${cleanServer}/.extraheader`;
    gitEnv.GIT_CONFIG_VALUE_0 = `AUTHORIZATION: basic ${encoded}`;
  }
  const args = ["fetch", "--no-tags", `--depth=${cleanDepth}`, "--no-recurse-submodules", "origin", ...remoteArgs];
  try {
    return runGit(repoDir, args, runCmd, { env: gitEnv, deadline, timeoutMs, nowFn });
  } catch (err) {
    throw new Error(redactAuth(err?.message || err));
  }
}

export function isGitAncestor(repoDir, ancestor, descendant, opts = {}, runCmd = defaultRunCommand) {
  oid(ancestor, "ancestor");
  oid(descendant, "descendant");
  try {
    runGit(repoDir, ["merge-base", "--is-ancestor", ancestor, descendant], runCmd, opts);
    return true;
  } catch (err) {
    if (!err?.timedOut && err?.status === 1) {
      return false;
    }
    throw err;
  }
}

export function resolveShallowAncestry(
  repoDir,
  base,
  targetCommit,
  remoteRef,
  targetRefName,
  { token = "", serverUrl = "https://github.com", deadline = null, nowFn } = {},
  runCmd = defaultRunCommand,
) {
  const gitOpts = { deadline, nowFn };
  if (isGitAncestor(repoDir, base, targetCommit, gitOpts, runCmd)) {
    return;
  }
  const isShallow = runGit(repoDir, ["rev-parse", "--is-shallow-repository"], runCmd, gitOpts).trim();
  requireCondition(isShallow === "true", "BASE is not an ancestor of HEAD; refresh the PR branch before verification");

  let prevCount = Number(runGit(repoDir, ["rev-list", "--count", targetCommit], runCmd, gitOpts).trim());
  for (const depth of SHALLOW_DEPTH_STEPS) {
    fetchGitRefs(repoDir, [remoteRef], { token, serverUrl, depth, deadline, nowFn }, runCmd);
    const currentTip = oid(runGit(repoDir, ["rev-parse", targetRefName], runCmd, gitOpts).trim(), "verified ref");
    requireCondition(currentTip === targetCommit, "Fetched commit mutated during shallow ancestry resolution");
    if (isGitAncestor(repoDir, base, targetCommit, gitOpts, runCmd)) {
      return;
    }
    const stillShallow = runGit(repoDir, ["rev-parse", "--is-shallow-repository"], runCmd, gitOpts).trim();
    requireCondition(stillShallow === "true", "BASE is not an ancestor of HEAD; refresh the PR branch before verification");
    const count = Number(runGit(repoDir, ["rev-list", "--count", targetCommit], runCmd, gitOpts).trim());
    requireCondition(count > prevCount, "BASE is not an ancestor of HEAD; refresh the PR branch before verification");
    prevCount = count;
  }
  throw new Error("Failed to resolve shallow Git ancestry between BASE and HEAD within depth limit");
}

export function verifyCheckedMerge(repoDir, base, head, mergeRef = "refs/verified/merge", runCmd = defaultRunCommand, opts = {}) {
  const rawCommit = runGit(repoDir, ["cat-file", "commit", mergeRef], runCmd, opts);
  const header = rawCommit.split("\n\n", 1)[0];
  const parents = header
    .split("\n")
    .filter((line) => line.startsWith("parent "))
    .map((line) => oid(line.slice(7).trim(), "parent commit"));
  requireCondition(
    parents.length === 2 && parents[0] === base && parents[1] === head,
    "Synthetic merge commit parents do not match base and head",
  );
  const mergeSha = oid(runGit(repoDir, ["rev-parse", mergeRef], runCmd, opts).trim(), "merge commit");
  const mergeTree = oid(runGit(repoDir, ["rev-parse", `${mergeRef}^{tree}`], runCmd, opts).trim(), "merge tree");
  const headTree = oid(runGit(repoDir, ["rev-parse", `${head}^{tree}`], runCmd, opts).trim(), "head tree");
  requireCondition(mergeTree === headTree, "Refresh the PR branch before verification");
  return { mergeSha, treeSha: mergeTree };
}

export function verifyPrObjects(
  repoDir,
  { eventName, base, candidate, prHead, prNumber, token = "", serverUrl = "https://github.com", deadline = null, nowFn },
  runCmd = defaultRunCommand,
) {
  oid(base, "base");
  oid(candidate, "candidate");
  const gitOpts = { deadline, nowFn };
  if (eventName === "pull_request") {
    oid(prHead, "PR_HEAD");
    const num = positiveInt(prNumber, "PR_NUMBER");
    const headRemoteRef = `refs/pull/${num}/head:refs/verified/head`;
    fetchGitRefs(
      repoDir,
      [`refs/pull/${num}/merge:refs/verified/merge`, headRemoteRef],
      { token, serverUrl, depth: 2, deadline, nowFn },
      runCmd,
    );
    const fetchedMerge = oid(runGit(repoDir, ["rev-parse", "refs/verified/merge"], runCmd, gitOpts).trim(), "fetched merge");
    const fetchedHead = oid(runGit(repoDir, ["rev-parse", "refs/verified/head"], runCmd, gitOpts).trim(), "fetched head");
    requireCondition(fetchedMerge === candidate, "Fetched PR merge commit mismatch");
    requireCondition(fetchedHead === prHead, "Fetched PR head commit mismatch");
    const { mergeSha, treeSha } = verifyCheckedMerge(repoDir, base, prHead, "refs/verified/merge", runCmd, gitOpts);
    resolveShallowAncestry(
      repoDir,
      base,
      prHead,
      headRemoteRef,
      "refs/verified/head",
      { token, serverUrl, deadline, nowFn },
      runCmd,
    );
    return { mergeSha, verifyHead: prHead, treeSha, prNumber: num };
  }

  requireCondition(eventName === "merge_group", `Unsupported verify event: ${eventName}`);
  fetchGitRefs(repoDir, [candidate], { token, serverUrl, depth: 2, deadline, nowFn }, runCmd);
  const fetched = oid(runGit(repoDir, ["rev-parse", "FETCH_HEAD"], runCmd, gitOpts).trim(), "fetched merge_group");
  requireCondition(fetched === candidate, "Fetched merge_group commit mismatch");
  resolveShallowAncestry(
    repoDir,
    base,
    candidate,
    candidate,
    "FETCH_HEAD",
    { token, serverUrl, deadline, nowFn },
    runCmd,
  );
  const treeSha = oid(runGit(repoDir, ["rev-parse", `${candidate}^{tree}`], runCmd, gitOpts).trim(), "merge_group tree");
  return { mergeSha: candidate, verifyHead: candidate, treeSha, prNumber: null };
}
