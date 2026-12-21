import { appendFileSync } from "node:fs";
import { route } from "./transition.mjs";
const { BASE, HEAD, LOCAL, GITHUB_OUTPUT } = process.env;
const { lane } = BASE && HEAD && LOCAL === "true" ? route(".", BASE, HEAD) : { lane: "human" };
appendFileSync(GITHUB_OUTPUT, "lane=" + lane + "\n");
console.log(
  lane === "library" ? "Verify the submitted packages against the base." : "Owner review required.",
);
