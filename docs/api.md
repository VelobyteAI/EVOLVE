# Use the serving and search interfaces

Each admitted catalogue is immutable. Construct a search object once per snapshot. Local queries do not contact a server or inspect executable code. Only explicitly selected trusted adapters can execute a model.

## Supply a callable

A component consumes one value and returns one value asynchronously. A value can carry multiple results, state handles, messages or effects. Its owner chooses the representation. Use stable identities for the two interfaces and change the executable revision when its implementation changes.

```python
import asyncio
from evolve.architecture.composition import Component, link


async def unpack(value):
    return value["state"], value["increment"]


async def apply(pair):
    previous, amount = pair
    return {"state": previous + amount, "emitted": amount}


first = Component.leaf(source="request.v1", target="pair.v1", revision="read.v1", run=unpack)
second = Component.leaf(source="pair.v1", target="reply.v1", revision="add.v1", run=apply)
service = link(first, second)
assert asyncio.run(service({"state": 20, "increment": 3})) == {"state": 23, "emitted": 3}
```

A linked component can be linked again. Each output interface must match the next input. An adapter that changes the representation is itself a component. Opaque state, locations, internal predictions and scheduling stay inside the callable. The producer must establish every assumption consumed by its successor.

For a searchable implementation bind the reviewed operations of a `Basis` with `evolve.library.realization.Implementation(source, target, version, build)`. The builder receives a concrete, validated control map and returns the async function. Call `realize(catalog, plan, implementations, context=facts, incoming=guarantees)` from that module to rebind a checked selection. Supply an implementation for each operation name. The version must match its primitive. The result is callable through the same component interface. Link local plans at explicit boundaries. A protected provider owns the executable and the meaning of each interface. New library declarations can use those operations without loading contributor Python.

For the token server, a provider can expose this component as `component` with source and target given by `evolve.runtime.binding.ports(provider.contract)`. It must also supply ownership and transfer operations. The step receives the complete batch and returns the corresponding outcomes. The caller handles commit and retirement after validating the response.

## Select and run a token service

```python
import asyncio
from evolve.library import Catalog
from evolve.providers.reference import Reference
from evolve.runtime.fleet import Fleet, capabilities


async def main():
    catalog = Catalog.bundled()
    search = catalog.search()
    replicas = [Reference(), Reference(drafter="suffix")]
    choices = [
        search.choice("placement", {"selection": "least_loaded"}),
        search.choice("prefill.fixed"),
        search.choice("migrate", {"encoding": "zlib"}),
        search.choice("generation", {"grant": 4}),
    ]
    plan = search.compose(catalog.basis.entry, choices, context=capabilities(replicas))
    async with Fleet(catalog, replicas, plan) as fleet:
        async with fleet.submit([1, 2, 3], limit=64) as stream:
            print([token async for token in stream])
        print(stream.result.reason)


asyncio.run(main())
```

`submit` runs on the current event loop. It requires a nonempty valid token sequence and a positive output limit within the declared context. Optional `stop` holds token IDs. The first stop token is included. Consume a stream once and use its context manager so early exit cancels an unfinished request. A cancellation fences future commits. Tokens committed before cancellation can still be in the stream. `Busy` signals capacity or availability, and `ServingError` signals execution failure. The library never commits a silent fallback.

In this token service, `Fleet` coordinates callables with compatible interfaces. Each callable can itself orchestrate other callables on one or more devices. This example uses queue assignment, prefill, state handoff and decode. `fleet.request_move(stream.id, target_index)` requests migration after the next completed step on plans that enable transfers. A completed or cancelled request wins over a pending move. `await fleet.drain()` stops new work and waits for active requests. `await fleet.close()` cancels unfinished work and waits for ownership fences. Cancelling a drain waiter leaves the workers running. Await a new drain before touching provider memory. `fleet.ready` accounts for paused workers and a mandatory handoff's destination.

`Group(catalog, members, plan)` from `evolve.runtime.group` exposes a set of compatible workers as another callable. Combine independent plans at each depth. A shared physical provider cannot appear twice in the same tree. Declare `state_capacity` for bounded storage using `Capacity(total, quantum, overlap)` from `evolve.runtime.capacity`. Admission accounts for prompt plus output extent and simultaneous state generations. An ordinary request holds its current placement. A plan requiring migration also holds room for one other live destination. A pending placement is rechecked after each asynchronous decision. If a destination fills, the same program runs on the remaining eligible destinations. Explicit moves reserve their destination before acknowledging the request and raise `Busy` if it cannot fit. See [deployment](deployment.md) for the worker file and mutual TLS.

## Discover and search

The protected basis declares available operations, guarantees and an optional entry sequence. Query a particular region with `evolve search route prefill --limit 3` or supply the full `catalog.basis.entry` to inspect the bundled service. `evolve match prefill --pending` also shows choices with unsatisfied premises.

```python
from evolve.library import Catalog

catalog = Catalog.bundled()
search = catalog.search()
offers = search.match(catalog.basis.entry, start=1, facts={"assigned"}, pending=True)
for offer in offers:
    print(offer.describe())
    if not offer.missing:
        choice = offer.bind()
        print(choice.describe())
```

* `Catalog.extend([package, ...])` validates and returns a new in-memory snapshot. Use `evolve.formal.check.check(catalog, machine=True)` for the Lean statements and native AnTT verdicts. Local checks alone are useful for experimentation.
* `match` yields indexed contiguous matches at a boundary with the complete domain and missing premises. A local guarantee is tied to the preceding call. `context` facts describe the provider or invocation. The real fleet recomputes these when binding.
* `search.equivalents(entry, parameters, facts=..., historical=True)` traverses the class at an exact binding, checking conditional guards and inverse maps. The proof path on each member explains the match. The general family joins the old class only at mapped points. Set a work budget for large inverse domains.
* `paths` enumerates structural covers with default parameter points. Bound its work and output separately. `Domain.points(locks, budget=...)` walks joint constraints lazily. A budget error means incomplete exploration.
* `offer.bind(values)` validates all supplied values and fills registered defaults. `search.compose` rechecks the exact program, snapshot, premises and all primitive arguments. A user optimizer can only propose choices.
* `search.replace(plan, entry, point, context=facts)` replaces one region aligned to complete choices. If the pattern occurs more than once, pass `start` as a zero-based transition offset. Supply `incoming` for facts delivered by a surrounding producer. The resulting plan must preserve locks and satisfy downstream premises.
* `plan.parameters(transition, occurrence=0)` returns the controls bound at a named transition. Occurrences start at zero. For example, `plan.parameters("prefill")["tokens"]` reads the actual chunk size after a historical parameter map.
* `fixed = plan.restrict([(1, "tokens")])` locks the second primitive's token count. A lock is part of the saved plan ID and survives restoration and refinement. For a custom optimizer, finish with `candidate.refinement(fixed)` to verify the candidate and inherit all prior locks. Retain the trusted starting plan outside the optimizer.
* `evolve.library.tuning.candidates` is a bounded neighborhood strategy. `evolve.library.egg.cheapest` uses Egglog to minimize an additive score over compatible paths and supplied samples. The callback receives an offer and a bound choice. It supplies a nonnegative integer score. Performance is not assumed additive.
* `Revision.build(search, program)` stores matches for an ordered program. Use `edit(start, removed_count, new_ops)` after a contiguous edit and `refresh(new_search)` after a catalogue change. `offers(facts_at)` rechecks the predecessor facts. For large scans use `catalog.search(native=trie(path))` from `evolve.library.native` after building the trusted Rust library. The pure Python index remains available for all operations.
* `Store.discover(expected)` opens a pinned SQLite read transaction for cold lookups. Its `match` returns descriptors only. Use `Store.load(expected)` to recheck source objects before binding. Publication updates the index atomically. `Store.rebuild()` regenerates it.

### Combine decisions across nested components

Use `search.combine` with an iterable of checked plans at each component path. The empty tuple selects the root. A path such as `(0, 1)` selects the second group within the first. Provide actual context facts for each scope. An optimizer may use a different scoring method at each location or rank the entire tree. The first plan in each dimension supplies its locks. The iterator verifies each local plan as it is read. It caches the parts it has visited and never constructs the full cross product.

```python
from evolve.library import Catalog
from evolve.runtime.fleet import Fleet, capabilities, default_plan
from evolve.runtime.group import Group
from evolve.providers.reference import Reference

catalog = Catalog.bundled()
search = catalog.search()
members = [Reference(), Reference()]
children = [Group(catalog, members)]
facts = {(): capabilities(children), (0,): capabilities(members)}
local = default_plan(catalog)
moving = default_plan(catalog, migrate=True, context=facts[(0,)])
axes = {(): [local], (0,): [local, moving]}
options = search.combine(axes, contexts=facts, limit=2, budget=64)
plans = list(options)
service = Fleet(catalog, children, plans[1])
```

Use `plan.walk()` to inspect path and plan pairs. `evolve.library.egg.joint(search, axes, score, contexts=facts, limit=2, budget=64)` ranks the same points with a nonnegative integer score for each complete plan. Make a fresh iterator for a second search when an axis is a generator. The service validates the plan again against the actual members. Missing guarantees, a different snapshot, a changed lock or a component aimed at a leaf fail binding.

### Extract from a proven class with Egglog

```python
from evolve.library import Catalog
from evolve.library.egg import saturate

catalog = Catalog.bundled()
search = catalog.search()
names = ("placement", "prefill.fixed", "local", "generation")
initial = search.compose(catalog.basis.entry, [search.choice(name) for name in names])
preferred = catalog.family("prefill.bulk").id
selected = saturate(search, initial, lambda pos, choice: int(choice.entry != preferred))
print(selected.plan.id, selected.proofs)
```

`saturate` visits equality proofs for each bound occurrence. It includes inverse images of historical parameter maps and checks guards at the current boundary. Egglog joins the actual proved links. Extraction preserves distinct alternatives, excludes retired entries, applies caller locks, minimizes your nonnegative additive score and rechecks the final plan. A work limit applies to the whole traversal. Hitting it raises `BudgetExceeded`. For arbitrary whole-plan scoring, use the ordinary search API and evaluate complete candidates.

### Measure locally

```sh
evolve benchmark --replicas 2 --concurrency 16 --trials 5 \
  --lock 1.tokens --max-plans 12 --save-plan best.json
evolve demo --replicas 2 --plan best.json
```

The first round warms each candidate. Later rounds rotate the order. All providers stay resident. Output disagreement aborts the comparison. A result records all timed samples, the baseline, snapshot, contract, target, prompt digest, concurrency and exact parameter points. The fastest sample applies only to this run. Use your own workload before installing a selection. The included comparison uses identical repeated prompts and measures end-to-end generation, including host work.

Use `--vary` to test program parameters and serving plans together. For example, run the following in the checkout.

```sh
evolve benchmark --replicas 2 --max-plans 6 --trials 3 \
  --vary '{"capacity":[2,8],"drafter":["none","repeat","ngram"],"width":[0,4],"order":[0,3]}' \
  --save-plan selected.json
```

The operator names the values that can execute. The original binding enters once. The grid preserves omitted values and filters invalid joint combinations before loading models. A misspelled parameter, out-of-domain value, or oversized grid fails the experiment. The maximum grid contains 65,536 combinations. `--program-budget` (16 by default) bounds the number of qualified bindings including the starting one. `--max-plans` applies to each binding. Every program must preserve the same service identity and output digest. Timings exclude model load and compare plans in rotation within each resident program group. Thermal drift between groups is possible. Recheck the winner against a stable baseline before deploying.

For replay, pass the returned `fastest_sampled.program.parameters` object as `--parameters` with the same source, device and replica options and add `--plan selected.json`. A plan file cannot select an installed extension or load code by itself. Custom optimizers can call `evolve.library.grid.choices(search, choice, grid, limit=..., locks=...)` on any registered choice. The same method handles mounted controls and historical presets.

## Adapt a PyTorch transition with named state

```python
import torch
from evolve.providers.stateful import StatefulStep


class Recurrent(torch.nn.Module):
    def forward(self, tokens, state):
        count = state["count"] + 1
        x = (tokens + count) % 16
        logits = (torch.arange(16, device=tokens.device) == x[:, None]).float()
        return logits, {"count": count}


target = StatefulStep(
    Recurrent(),
    {"count": torch.zeros((), dtype=torch.long)},
    name="counter",
    revision="counter.v1",
    vocabulary=16,
    context=128,
    capacity=4,
    capture=True,
)
print(target.state_layout(), target.capture.describe())
```

Provide one initial dense tensor per named request field without the batch axis. A transition consumes one token per active row. Each input field gains a leading row dimension. Return floating logits of shape `[rows, vocabulary]` and the same names, devices, dtypes and shapes for all successor tensors. The step keeps only accepted successors. Proposals remain private. Give a new source revision when computation changes.

This adapter requires deterministic reconstruction by replaying committed token IDs. Keep model parameters and buffers immutable and guarantee that one row's observations do not depend on other rows. A transfer checks the replayed next-token decision. A single matching decision does not prove future equivalence. The export describes the probed row shape, operations, inputs and outputs. Explicit mutation in the functionalized export is rejected. The tensor digest, per-field layout and source revision identify the service. A provider with a different state protocol can implement the general callable directly.

## Supply a token callable

Implement `evolve.runtime.contract.Callable`. An immutable `Contract` declares a versioned model, vocabulary, context, maximum simultaneous rows, observation profile and state ownership. Include all persistent or intermediate state the host must manage. The provider owns its representation. State can be request-scoped, invocation scratch or model-resident. A migratable request component must be copied or reconstructed. A zero transfer limit disables migration. If private layouts differ, both providers must explicitly promise the same versioned `transfer_format` and maximum encoded-state size before they share a wire protocol. The service ID still binds model, weight generation, vocabulary, context, observations and ABI. Capacity and private scratch can vary. Without a declared format the full contract ID must match.

`export` produces bounded bytes for the committed state only. `restore` creates a fresh handle at the specified committed offset. A prefix-only provider can reconstruct everything from IDs. A different provider may send tensors or any other versioned representation. A mismatch must fail before a new owner commits. Only one step, export or restore operation enters a given provider at once. Release of a distinct completed state can occur while another operation is pending.

A batch of `Invocation` values carries the request ID, owner, epoch, committed offset, borrowed state, prompt or grant and the stop set. The awaited result must include exactly one ordered `Outcome` per input. It must carry the same ticket and a fresh, separately owned state. Prompt invocations consume all their supplied prompt tokens and emit none. Generation advances by one to the grant, respecting the first stop and context. Complete asynchronous reads of borrowed state before returning, including on failure. Dispose partial results on exceptions. Make `release` infallible. If a release raises, the fleet quarantines the uncertain handle, stops accepting requests and reports the fault through both streams and drain. Rebuild that installation. Implement an optional asynchronous `release_barrier()` when release is queued on another endpoint. It must return only after confirming there are no live handles. A provider must isolate requests. An external adapter is trusted code and requires framework review.

An optional `installation()` returns stable JSON describing executable and weight identities and placement. Fail when exact pinning is unavailable. To attach tunables, use `evolve.providers.space.Program(name, revision, domain, construct)`. Its `catalog()` uses the same matching and admission API. Bind one choice for `["bind"]` and call `program.realize(catalog, choice)`. Only the returned callable crosses the host boundary.

An operator-installed package can register a no-argument factory returning this program under the `evolve.programs` entry-point group. The entry name and program name must agree. Use `providers` to list names, `controls NAME` to inspect them, and `demo --provider NAME --parameters '{"window":32}'` to select a binding. The last example assumes the program declares `window`. Code loading requires explicit selection. Use only trusted installations.

Run `contract` with the same model options to see actual state lifetimes and the selected callable. Add `--formal` to check the registered binding rules with Rattle and Lean and `--rattle-out PATH` to generate numeric call limits for a trusted build.

For separate processes, use two `async with evolve.runtime.remote.process(...)` contexts as providers. Keep both contexts open through fleet shutdown. A worker runs `python -m evolve.worker` and accepts the model options of the demo. For remote execution, use the [mutually authenticated worker transport](deployment.md#place-workers). Low-level `Remote.attach` expects a pair of streams already authenticated by the caller. A worker failure terminates the affected request.

For a two-process example, put this array in `workers.json` and run `evolve demo --workers workers.json --migrate`.

```json
[["--capacity","2","--drafter","ngram"],["--capacity","8"]]
```

Each row supplies one model's arguments. The operator selects local worker processes. Encoded transfer bytes pass through the coordinator. The source compresses before sending and the recipient decompresses after receipt. `encoded_bytes` counts one copy per move. `worker_payload_bytes` counts both process connections for a remote-to-remote move, excluding framing. These metrics concern successful handoffs only.

### Reuse a committed prefix

A dedicated fleet can pass `private=True` to `capabilities` and `Fleet` and request `default_plan(..., reuse=True)`. This allows the fleet to store prompt material and derived state for later requests within the same trust group. The provider's `reusable=True` is a separate promise that restoring an identical prefix on a new request is legal. Never set it for request-specific state that cannot be reconstructed or shared. One fleet corresponds to one group. Do not multiplex mutually isolated clients through this option.

The `prefix.placement` family selects the available owner with the longest exact cached prompt prefix. `prefill.reuse` requires that placement guarantee. The byte budget covers the encoded prompt key and immutable provider payload. A separate entry limit bounds metadata. The directory is volatile and cleared on drain, including training handoff. With `--private-prefix` the benchmark primes every plan with one identical prompt before each timed workload. Compare against a cold run too.

## Model intake

For trusted PyTorch, use `TensorStep(module, name=..., revision=..., vocabulary=..., context=..., capacity=..., capture=True)`. The module must compute deterministic causal logits for input IDs of shape [batch, time] and return [batch, time, vocabulary]. For local Transformers models, `models.from_transformers(path, ...)` accepts compatible safetensors directories. A Hub ID additionally needs an exact revision, and remote download needs explicit enablement. Remote custom model code is disabled. Use `--model ORG/MODEL --revision COMMIT --allow-download` only after reviewing the source and weight terms.

Transformers models have the following storage choices.

| Choice | Target execution and state retained between calls |
| --- | --- |
| `--cache prefix` (default) | Complete prefill followed by one target call per generated token. The provider retains token IDs, the original prompt length and the next decision. It reconstructs the past when needed. This reference path is expensive for long replies. |
| `--cache reconstruct` | Keep an append-only, uniform full-attention cache locally. Send the committed IDs, split and decision. The receiver rebuilds the cache in the original order. |
| `--cache copy` | Keep the same local cache. Send its actual tensors and the committed metadata to a matching receiver. |
| `--cache batched` | Group ragged rows with explicit positions and causal padding masks. |
| `--cache packed` | Transfer and gather a stack of layers as a contiguous block per request. |
| `--cache graph` | Capture CUDA replay for eligible one-token calls. Set `graph_tokens` and `graph_entries`. |
| `--cache paged` | Set `page_backend` to `vllm` or `sglang` for an installed compatible kernel. Configure page size, page count and number of cached graphs. See [deployment](deployment.md). |
| `--cache uncached` | Compute logits for the entire prefix from scratch. This supports compatible models without a cache under a distinct numerical observation contract. Its results can differ from a serial cached model. |

The serial adapters issue a whole-prompt target call even if the engine delivers a prompt in pieces. When extending a cached prompt they recompute the enlarged prompt. A complete cache hit can reuse a copied state. An outcome can contain several verified tokens. Each target transition advances in the original serial order, including after a wrong draft. Changing a target call's shape can change rounding and the winning token. An optimized block implementation needs its own equivalence evidence. The replay procedure also assumes stable decisions for the actual devices, model state and numerical environment.

`--capture` on these Transformers adapters describes the underlying uncached logits export and its recorded shape range. It does not describe cache updates or cover all possible inputs. The stateful binding and target's serial behavior remain explicit provider obligations.

An optimizer can run inside the model callable. For example, the token adapters can consult a predictor before checking a proposed continuation. Built-in drafters include `none`, `repeat`, `suffix` and `ngram`. Use `--drafter ngram --width 8 --parameters '{"order":2}'` to select a two-token lookup. A trusted installed distribution may expose a factory under the `evolve.drafters` entry-point group. Given the contract, return a function accepting a committed token tuple and a maximum proposal width. Return at most that many valid IDs. A local neural proposer can also use `--draft-model` and `--draft-device`. Its first disagreement must yield a target token. Proposals never have commit authority.

For request-local intermediate state the factory can return an object with `extend(memory, committed, start, width)`. Return a pair of new immutable memory and proposed IDs. On creation and restoration the prior memory is `None` and the committed prefix starts at zero. Otherwise only `committed[start:]` is new. Do not mutate borrowed memory, retain tentative positions, or share mutable state across requests. Use a full provider for custom external resources or state that cannot be rebuilt. Accelerator-specific drafters share the target's step boundary.

## Training handoff

For compatible exclusively owned CUDA providers, instantiate `Handoff(fleet, CudaAllocator())` from `runtime.training` and `providers.cuda`. Call `await handoff.sleep(minimum_bytes, mode="discard")` to drain before measured release. Require success on each device. Then run training externally, relinquish training memory, reserve the weights via `await handoff.reserve_weights()`, call `await handoff.update_weights(state_dict)`, and finally `await handoff.wake()`. Use a complete, shape- and dtype-compatible checkpoint. Offload mode restores preserved weights instead, so omit the update.

Serving stays unavailable during all intermediate phases. A partial provider failure requires a new installation. Captured graphs are released before offload and recreated on demand. Its byte measurement is conservative under a quiet device and depends on real allocator and device counters. Operate on dedicated devices and verify trainer capacity independently.
