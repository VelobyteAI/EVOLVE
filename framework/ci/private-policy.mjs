import fs from "node:fs";
import { ensureRegularFileNoSymlinks, parseIsoEpochSeconds, readJsonRegularFile, requireCondition } from "./verify-common.mjs";
import { isObj, sha256Hex } from "./verify-evidence.mjs";

export const PRIVATE_POLICY_PATH = "framework/ci/private-policy.json";
export const PUBLIC_POLICY_PATH = "framework/ci/policy.json";

export const PINNED_POLICY = Object.freeze({
  schema: "evolve.ci.private_policy.v1",
  repository: Object.freeze({
    id: 1504251936,
    owner_id: 318863818,
    full_name: "VelobyteAI/EVOLVE",
    visibility: "private",
  }),
  controller: Object.freeze({
    id: 41898282,
    login: "github-actions[bot]",
    type: "Bot",
  }),
  scope: Object.freeze({
    installation: "github-actions:1504251936",
    epoch: "evolve-private-v1",
    epoch_started_at: null,
    profile: "privateRun",
  }),
  controls: Object.freeze({
    protected_branch: "main",
    ruleset_id: 30042586,
    allowed_merge_method: "squash",
    required_status_checks: Object.freeze([
      Object.freeze({ context: "report", integration_id: 15368 }),
      Object.freeze({ context: "framework", integration_id: 15368 }),
    ]),
    trigger_workflow_path: ".github/workflows/verify.yml",
    publisher_workflow_path: ".github/workflows/private-admission.yml",
  }),
  target: Object.freeze({
    declared_target: "x86_64-linux",
    allowed_lane: "implementation",
  }),
  runner: "graphide",
  budget_seconds: 600,
  public_policy_path: PUBLIC_POLICY_PATH,
  publication: Object.freeze({
    enabled: false,
    opt_in_env_var: "EVOLVE_PRIVATE_PUBLISH_OPT_IN",
    no_bypass_attestation_env_var: "EVOLVE_PRIVATE_NO_BYPASS_ATTESTED",
  }),
});

const cmpAscii = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

function assertExactKeys(obj, keys, label) {
  requireCondition(isObj(obj), `${label} must be an object`);
  const actual = Object.keys(obj).sort(cmpAscii);
  const expected = [...keys].sort(cmpAscii);
  requireCondition(
    actual.length === expected.length && actual.every((k, i) => k === expected[i]),
    `${label} schema mismatch`,
  );
}

function assertPinnedValue(actual, expected, label) {
  if (Array.isArray(expected)) {
    requireCondition(Array.isArray(actual) && actual.length === expected.length, `${label} mismatch`);
    for (let i = 0; i < expected.length; i += 1) {
      assertPinnedValue(actual[i], expected[i], `${label}[${i}]`);
    }
    return;
  }
  if (isObj(expected)) {
    assertExactKeys(actual, Object.keys(expected), label);
    for (const key of Object.keys(expected)) {
      assertPinnedValue(actual[key], expected[key], `${label}.${key}`);
    }
    return;
  }
  requireCondition(actual === expected, `${label} must be ${JSON.stringify(expected)}`);
}

export function parseEpochStartedAt(policy) {
  requireCondition(isObj(policy) && isObj(policy.scope) && isObj(policy.publication), "Invalid private policy");
  if (policy.publication.enabled === false) {
    requireCondition(
      policy.scope.epoch_started_at === null,
      "scope.epoch_started_at must be null when publication is disabled",
    );
    return null;
  }
  requireCondition(policy.publication.enabled === true, "publication.enabled must be boolean");
  requireCondition(
    typeof policy.scope.epoch_started_at === "string" &&
      /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(policy.scope.epoch_started_at),
    "scope.epoch_started_at must be an ISO-8601 UTC timestamp when publication is enabled",
  );
  return parseIsoEpochSeconds(policy.scope.epoch_started_at, "scope.epoch_started_at");
}

function validatePinnedPolicyTemplate(pinnedPolicy) {
  assertExactKeys(pinnedPolicy, Object.keys(PINNED_POLICY), "pinned private policy");
  for (const key of Object.keys(PINNED_POLICY)) {
    if (key === "scope") {
      assertExactKeys(pinnedPolicy.scope, Object.keys(PINNED_POLICY.scope), "pinned private policy.scope");
      assertPinnedValue(pinnedPolicy.scope.installation, PINNED_POLICY.scope.installation, "pinned private policy.scope.installation");
      assertPinnedValue(pinnedPolicy.scope.profile, PINNED_POLICY.scope.profile, "pinned private policy.scope.profile");
      requireCondition(
        typeof pinnedPolicy.scope.epoch === "string" && pinnedPolicy.scope.epoch.length > 0,
        "pinned private policy.scope.epoch must be non-empty string",
      );
    } else if (key === "publication") {
      assertExactKeys(pinnedPolicy.publication, Object.keys(PINNED_POLICY.publication), "pinned private policy.publication");
      requireCondition(typeof pinnedPolicy.publication.enabled === "boolean", "pinned publication.enabled must be boolean");
      assertPinnedValue(
        pinnedPolicy.publication.opt_in_env_var,
        PINNED_POLICY.publication.opt_in_env_var,
        "pinned private policy.publication.opt_in_env_var",
      );
      assertPinnedValue(
        pinnedPolicy.publication.no_bypass_attestation_env_var,
        PINNED_POLICY.publication.no_bypass_attestation_env_var,
        "pinned private policy.publication.no_bypass_attestation_env_var",
      );
    } else {
      assertPinnedValue(pinnedPolicy[key], PINNED_POLICY[key], `pinned private policy.${key}`);
    }
  }
  parseEpochStartedAt(pinnedPolicy);
}

export function validatePrivatePolicy(policy, pinnedPolicy = PINNED_POLICY) {
  validatePinnedPolicyTemplate(pinnedPolicy);
  assertExactKeys(policy, Object.keys(PINNED_POLICY), "private policy");
  for (const key of Object.keys(PINNED_POLICY)) {
    assertPinnedValue(policy[key], pinnedPolicy[key], `private policy.${key}`);
  }
  parseEpochStartedAt(policy);
  return policy;
}

export function loadPrivatePolicy(repoDir, { pinnedPolicy = PINNED_POLICY } = {}) {
  const privatePath = ensureRegularFileNoSymlinks(repoDir, PRIVATE_POLICY_PATH);
  const publicPath = ensureRegularFileNoSymlinks(repoDir, PUBLIC_POLICY_PATH);
  const rawPrivate = fs.readFileSync(privatePath);
  const policy = validatePrivatePolicy(readJsonRegularFile(privatePath, PRIVATE_POLICY_PATH), pinnedPolicy);
  const epochStartedAt = parseEpochStartedAt(policy);
  const rawPublic = fs.readFileSync(publicPath);
  const publicPolicy = readJsonRegularFile(publicPath, PUBLIC_POLICY_PATH);
  requireCondition(publicPolicy.schema === "evolve.ci.policy.v1", "Unexpected public policy schema");
  requireCondition(
    typeof publicPolicy.objective_caller === "string" && publicPolicy.objective_caller.length > 0,
    "Missing public policy objective_caller",
  );
  requireCondition(
    publicPolicy.limits?.max_budget_secs === policy.budget_seconds,
    "Public policy max_budget_secs mismatch",
  );
  requireCondition(isObj(publicPolicy.workloads), "Missing public policy workloads");
  requireCondition(
    typeof publicPolicy.default_workload === "string" &&
      Object.hasOwn(publicPolicy.workloads, publicPolicy.default_workload),
    "Missing public policy default_workload",
  );
  for (const [id, wl] of Object.entries(publicPolicy.workloads)) {
    requireCondition(
      wl?.declared_target === policy.target.declared_target,
      `Workload '${id}' declared_target does not match private policy`,
    );
  }
  return {
    policy,
    policySha256: sha256Hex(rawPrivate),
    publicPolicySha256: sha256Hex(rawPublic),
    publicPolicy,
    epochStartedAt,
  };
}
