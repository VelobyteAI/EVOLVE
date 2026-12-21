# Review record

Review date 2026-12-21. The tested code commit is
`6ad9bec8a67edcb253dc198ce52ac96973ea9bb5`. Its accompanying documentation
commit leaves the following Git subjects unchanged.

| Subject | Git object |
| --- | --- |
| `framework` | `6652951e5201326d54422e340b1dbb341f34af0d` |
| `library` | `52723d4494b79586475136d7407b4244d7753df7` |
| `examples` | `d01c54476ef188770a199ba6cae583646350e10d` |
| `tests` | `a9c7fe709ae915fa5fdd1c74488a8f78cdb78e5b` |
| `.github` | `19c047c8be5fe3c87ab9a77b8b62a180abe4b902` |
| `evolve` | `fb91456917eb774a0f8b0f17f0453a0a70e39b7e` |

## Executed checks

The run used a fresh Git archive, a private empty store, Linux x86-64,
Node 22.22.3, Git 2.43.0, bubblewrap 0.9.0 and the
[pinned toolchain](setup.md). Generated specifications are additional to
the standalone kernel.

| Check | Evidence and limits |
| --- | --- |
| Uncached AnTT check | 21 modules including the two root modules, 301 admitted declarations, no rejections or holes. Native natural-number extension enabled. |
| [Control](../tests/control.test.mjs) | 5 tests covering replay, stale or changed evidence, installation identity, unexpected post-merge trees and actual Git object classification. Remote API responses are simulated. |
| [Families](../tests/families.test.mjs) | 3 tests covering overlapping abstractions, partial coverage, a 64-bit exact setting, checked input status and a separate caller that must prove its input. |
| [Library](../tests/library.test.mjs) | 9 tests covering late facts, class rules on fresh operations, six joint settings, exported AnTT constraints, context and aliasing, default backtracking, resource policy, self-use, and negative proof and cache cases. |
| [Measurement](../tests/measured.test.mjs) | 2 tests for the protected decision on supplied timing arrays and rejection of a forwarding implementation. No positive speed claim. |
| [Runtime](../tests/runtime.test.mjs) | 4 tests covering activation, in-flight work, rollback, two separately checked clients, repeated visible values and archive restore across library growth and changed grants. |
| [Theory](../tests/theory.test.mjs) | 2 tests covering hypothetical derivation, rejection of assumptions on execution, a new predicate over existing laws and ordinary discovery after admission. |
| [Local publication](../tests/rehearse.mjs) | A real disposable Git repository, isolated verification, local squash, fresh reopening and selection of the new index. No GitHub request or change to a live branch. |
| [Use guide](use.md) | Seven Bash blocks and the JavaScript example extracted from the guide and executed with the preserved kit. The host client produced bytes `01 00 01`. |

The final `tests/qualify.sh` run passed all 25 Node tests with no skips or
failures. It then completed the local Git rehearsal, which took 50.756 s.
The entire local suite took 10 min 4.847 s. This includes unrelated regression
cases outside a single proposed admission. The hosted ten-minute total for
a real decision has not been verified. The retained log hashes are below.

| Log | SHA-256 |
| --- | --- |
| Uncached kernel | `8dbd9bca11aabb7f9e39cd6b528588bf074c6571df883de9aff0c37ec0c26af8` |
| Full suite including local Git | `22a0f5b9ad5b1c7e1fb3df3e4fabedd1f43bec9ffb3cce9ca63ec7132091c185` |
| Guide commands | `ce3b2c6e2c989eae11774ccbffe6f8e4828e4d8ce439ecd0e79a0e3e082c0614` |

## Self-use and restoration

An independent recovery check unpacked the archived SDK, loaded the
preserved AnTT binary and source mounts, packed a graph using `Factor`
and restored it with an empty private store. The restored program accepted
bytes `02 02 03 00` and wrote `01 00 01`. The result and index worker both
used `Substitute` followed by `Compare`.

| SHA-256 subject | Digest |
| --- | --- |
| Baseline index worker with the addition installed | `119e5b18742a0ed45ff735e592f2377d87d18dde881f1e70f101e2826cbc2efd` |
| Worker selected via `Factor` and restored example image | `9c6338e350277764ff3e9a39ea3742966bcf4dbcdab5437145731d3c0958303f` |
| Both index tables | `951d8a446e268b1b3d6908a6d0bc0f4466d1aea28407f34b7ef32cc452cbdeea` |

These identify this installation and workload. The tests compare answers
for concrete sessions. The generic argument for prefilter independence is
`Match.exact` under the `Filter.includes` hypothesis, discharged by a checked
table. The implementation does not claim faster execution.

## Reproduce the review

From the repository root, after [setup](setup.md), use a fresh private
directory and inspect the code subjects.

```sh
git diff --exit-code 6ad9bec -- .github evolve framework library examples tests LICENSE.md NOTICE.md
git ls-tree HEAD -- .github evolve framework library examples tests
export EVOLVE_HOME="$(mktemp -d)/store"
bash tests/qualify.sh
```

The separate kernel check uses a temporary project named `Rattle`.
Copy `framework/kernel` to `src/evolve/specs`. Put `pub mod evolve` in
`src/Lib.antt` and `pub mod specs` in `src/evolve/Lib.antt`. The project
file uses the same `std` and `native` mounts as
[workspace](../framework/host/package.mjs), with native extension `nat`.
Run `"$ANTT" check -j 4 --no-cache src` at the project root.

## Outstanding review

The [technical handoff](../HANDOFF.md) distinguishes proof coverage from
host tests and identifies missing general theorems. The
[publication controls](admission.md) still require a private authorized
trial, confirmation of runner isolation and repository enforcement,
and a check of real concurrent submissions and elapsed time. Local
qualification cannot authorize a production swarm. No deployment or
global telemetry is part of this checkpoint.
