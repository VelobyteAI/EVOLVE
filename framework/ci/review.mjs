import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";
import { requireThat, text } from "../host/package.mjs";
import { oid } from "./transition.mjs";

export function needsReview(repo, base, head) {
  requireThat(oid(base) && oid(head), "Invalid comparison");
  const files = execFileSync("git",
    ["--no-replace-objects", "-C", repo, "diff", "--no-renames", "--name-only", "-z", base + "..." + head],
    { encoding: "utf8", maxBuffer: 16 << 20 }).split("\0").slice(0, -1);
  requireThat(files.length, "Empty change");
  return files.every((p) => p.startsWith("library/"));
}

export function approved(policy, head, reviews) {
  requireThat(Number.isSafeInteger(policy.reviewerId) && policy.reviewerId > 0 && oid(head), "No reviewer");
  const latest = reviews.findLast((r) => r.user?.id === policy.reviewerId &&
    ["APPROVED", "CHANGES_REQUESTED", "DISMISSED"].includes(r.state));
  return latest?.state === "APPROVED" && latest.commit_id === head;
}

function main() {
  const policy = JSON.parse(text("framework/ci/policy.json"));
  const { pull_request: pr, repository } = JSON.parse(text(process.env.GITHUB_EVENT_PATH));
  if (!needsReview(".", pr.base.sha, pr.head.sha)) return;
  requireThat(repository.id === policy.repositoryId && repository.full_name === policy.repository &&
    pr.base.repo.id === policy.repositoryId && pr.base.ref === policy.branch &&
    Number.isSafeInteger(pr.number) && pr.number > 0, "Unknown review scope");
  const read = (path, flags = []) => JSON.parse(execFileSync("gh", [
    "api", "repos/" + policy.repository + "/pulls/" + pr.number + path, ...flags,
  ], { encoding: "utf8", maxBuffer: 16 << 20 }));
  const current = read("");
  requireThat(current.state === "open" && current.id === pr.id && current.head.sha === pr.head.sha &&
    current.base.sha === pr.base.sha, "Stale review");
  const reviews = read("/reviews?per_page=100", ["--paginate", "--slurp"]).flat();
  requireThat(approved(policy, current.head.sha, reviews), "The owner must review changes to existing library scope");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main();
