# Build the native controller

See [release verification](../../../docs/verification.md) for the complete kit and server build. The [pinned Rattle source](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) needs its sibling AnTT and x86 model sources, an x86-64 Linux host, the pinned Rust nightly toolchain, Bazel and GCC.

```sh
bash framework/tools/bootstrap-rattle.sh "$TOOLCHAIN"
export RATTLE_HOME="$TOOLCHAIN/rattle"
make controller
export VS_CONTROLLER="$PWD/build/controller"
export VS_MATCHER_RATTLE="$PWD/build/matcher-rattle"
PYTHONPATH=framework python3 -m unittest -v tests.test_composition
```

The build requests the proof and machine-code verdict for the controller, composition library, numeric bounds and matcher. Keep the build log, input revisions and digests. Use `--controller PATH --controller-id SHA256_ID` to select an independently approved controller. Production operators should assess the [upstream trust assumptions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md) and its [preview warning](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md).

## Wire contract

An ordinary decision consists of nine little-endian unsigned 64-bit words including its opcode. Unused words are zero. The response is one word. Opcode 11 carries a requested and returned ticket in the first frame, a second frame of extents and state predicates, then up to 256 token IDs followed by up to 65,536 stop IDs. Words seven and eight in the second frame count these two arrays. For zero or one token there are no earlier positions, so the caller can omit the stop IDs. For a longer response it sends the entire stop set. The checked function rejects any earlier stop even if the preliminary host check reported success. A successful response contains the successor offset and every approved token. The caller consumes the returned payload. A malformed frame, timeout, disagreement or failed worker closes the operation.

The generic induction in `composition` preserves the supplied observation through a finite sequence of steps under local continuation conditions. The payload check instantiates that induction. The supplied step owns numerical behavior, logical state and completion. The transport performs I/O. Subject it to independent fault and protocol tests.

Generate model-specific numeric limits with `evolve contract --model MODEL --rattle-out Model.rt`. To check that module in a disposable trusted build, use it as the source of `//limits`. The generated constants include the selected contract digest. The general controller receives runtime limits directly.
