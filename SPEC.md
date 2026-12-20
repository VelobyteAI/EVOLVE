# What EVOLVE checks

EVOLVE accepts a request and drives a caller-supplied state transition. The caller defines the meaning of state, each visible result, effects and the stopping condition. A plan can split the work and change where it runs. It must preserve the observations promised at that boundary.

## What a completed run means

For a valid initial state and positive work budget, each committed step returns successor state, visible output, effects and a smaller remaining budget. If work remains, the successor must be a legal input. The implementation must realize its model, the model must simulate the specification under a state projection, and the specification must give a unique result on every accepted input.

Under those assumptions, [Context.end_to_end](framework/evolve/formal/Context.lean) establishes a nonempty terminating run of at most the initial budget in commits. Implementation and specification have the same sequence of visible results and effects and the same final state under the projection. Sequential composition, replacement and selection among equivalent components preserve refinement. The number of components and their placement are independent of this argument.

**Queue fairness is outside the theorem.** Decreasing work bounds the steps for a request that makes progress. A scheduler can leave a queued request waiting. There is no proof of a wall-clock deadline, freedom from starvation or recovery after a machine failure.

## Applying the contract to generation

[Trace.request_correct](framework/evolve/formal/Trace.lean) assumes restored state represents the cached input, ingestion represents the remaining chunks in order and every generated block agrees with the supplied next-token transition for every permitted continuation. Under these conditions, the visible tokens and projected final state match sequential generation with the same stopping rule and limit. A proposed intermediate result can be wrong. Only a continuation that satisfies the contract may commit.

[Serving.lean](framework/evolve/formal/Serving.lean) proves properties of the ticket and ownership model. A stale ticket cannot commit, a successful positive commit advances the ticket, and settling a modeled slot accounts for retained and returned handles, including cancellation. These are logical handles. The operator's callable must implement the associated memory, completion and numerical semantics.

## When a contribution can land

1. The trusted checker compares Git trees. Only new canonical, content-addressed JSON declarations in `library/` are eligible. Existing paths, modes and contents must be preserved.
2. The declaration must expose its controls and demonstrate a supported gain. Validity depends on its domain, prerequisites and checked mappings. A one-way inclusion preserves the old parameterization. It does not establish equality in the reverse direction. [Library.lean](framework/evolve/formal/Library.lean) describes preservation and replay under admitted changes.
3. The framework generates proof obligations for the selected declarations. Lean checks the mathematical statements. Rattle and AnTT check the generated native bindings, including bounds and witness decisions of supplied scalar functions. The framework runs the checked verdicts and exercises each addition against a CPU reference callable.
4. The publisher checks the target, tree, proof receipt, workflow attempt, protected base and GitHub merge rules. A successful addition expands search when that snapshot is loaded. It cannot change a running installation.

A structural gain or a successful trial provides no general speed, cost or memory guarantee. Automatic trials consider only bindings whose required programs are present. Explicit requests for a missing program fail. Deployment requires an operator selection.

## What the operator must trust

The callable, its implementation of the contract, weights, tokenizer, provider, hardware, host orchestration, network service and translation into checker inputs remain trusted. The proofs do not certify arbitrary model code, drivers, protocol compatibility, latency or a complete running cluster. The [Rattle threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md) also applies.

See [how to reproduce the checks](docs/verification.md) and [how the protected workflow handles submissions](docs/merging.md).
