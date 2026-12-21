import { appendFileSync } from "node:fs";
import { route } from "./transition.mjs";
const { BASE, HEAD, GITHUB_OUTPUT } = process.env;
const { lane } = BASE && HEAD ? route(".", BASE, HEAD) : { lane: "human" };
appendFileSync(GITHUB_OUTPUT, "lane=" + lane + "\n");
console.log(
  lane === "library" ? "A separate trusted run verifies this submission." : "Owner review required.",
);
