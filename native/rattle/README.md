# Check the control policy

Use this path on trusted local input for research. The [pinned upstream README](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md) warns against deploying this preview or using it to verify untrusted code. Review its [threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md). Library submissions cannot add Rattle, AnTT, Python or other executable sources.

## Build from the repository root

Use x86-64 Linux with AVX2, gcc, Rust nightly 2026-08-15, Bazelisk, Python, and enough time, RAM and temporary storage for the [upstream bootstrap](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md). Keep the sibling `antt` and `x86-model` sources in place. Skip the first command if you already have this pinned toolchain.

```sh
bash tools/bootstrap-rattle.sh /path/to/new-toolchain
export RATTLE_HOME=/path/to/new-toolchain/rattle
make controller
export VS_CONTROLLER="$PWD/build/controller"
export VS_MATCHER_RATTLE="$PWD/build/matcher-rattle"
python3 -m unittest -v tests.test_controller
make verify
python3 -m verified_serving demo --replicas 2 --migrate --controller "$VS_CONTROLLER"
```

`make controller` asks Bazel for the normal proof and build of the executable and a generated library of numeric guards. Retain the build log, toolchain and executable hash. The output alone does not constitute a transferable verification receipt. Use `--controller PATH` with `demo`, `serve` or `benchmark` to enable the check. The bound controller ID is part of an installation. The proof checker is never invoked on the serving path.

## What crosses the process boundary

The pilot exchanges lines containing one unsigned operation number followed by eight unsigned decimal fields. Unused fields are zero. Each response is one decimal value and a newline. A disagreement, malformed response, process failure or timeout fails the affected operation. The checks cover prompt and output budgets, batch capacity, grants, progress, ticket equality, fresh result state, the first stop boundary, generation increments and payload bounds for transfers, quiescence, measured memory return and restored version agreement. Each check is local to the given arguments. The provider still owes a faithful logical state, fresh storage and complete input data.

The proved policy is a set of pure functions on supplied values. The I/O wrapper, authority of input measurements, Python event loop, provider implementations, accelerator and compiler assumptions remain separate. In particular the controller observes a reported memory delta. Only a physical handoff test checks the allocator.

`python3 -m verified_serving contract --model tiny-scan --capture --rattle-out model.rt` emits a new numeric boundary from the selected provider. The generated code validates row counts, token IDs, prompt and output budgets and transfer size. It includes the contract hash. To check a different local model, use the generated file as `limits/src/lib.rt` in a disposable trusted build directory and build `//limits` with the same module override. The default checked example comes from `contract --model reference`. Each such source is specific to its model binding. The general controller reads runtime limits separately. Neither path proves a model implements its declared semantics.
