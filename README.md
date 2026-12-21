# EVOLVE

EVOLVE is a library for improving Rattle programs without changing their caller's
contract. A contributor can implement the same operation a different way,
supply the proof and identify a workload where it improves on the current
implementation. The registry itself is one of the programs you can improve.

A caller specifies what inputs mean, the allowed observations and the
resources a computation may use. Rattle checks the implementation and its
AnTT proof against that law. The registry exposes matching implementations.
You decide which one to use.

## Get started

Use a trusted checkout on Linux x86-64. The build needs Bash, Git, GNU core
utilities, tar, zstd, jq, Node.js and Python 3.11 or newer. For workflow syntax
checks, install Ruby with YAML support or PyYAML. Build and run outside the
source tree. Local use needs no login and sends no measurements.

If you have the pinned SDK and Rattle source archive, set `EVOLVE_SDK_DIR`
to the directory containing `release.json` and `EVOLVE_RATTLE_SOURCE` to
the archive. To fetch both from the private release and upstream, use GitHub
CLI with read access to the release, plus curl.

```sh
export EVOLVE_SDK_DIR="$HOME/.local/share/evolve/toolchain"
mkdir -p "$(dirname "$EVOLVE_SDK_DIR")"
EVOLVE_TOOLCHAIN_REPO=VelobyteAI/EVOLVE bash framework/ci/sdk.sh "$EVOLVE_SDK_DIR"
```

The download helper verifies the compressed archive, the release manifest,
the compiler and every pinned dependency. It also accepts local
`EVOLVE_SDK_ARCHIVE` and `EVOLVE_RATTLE_SOURCE` paths for offline installation.

```sh
export STORE="$HOME/.local/share/evolve/checked"
./evolve check "$STORE"
```

Choose a fresh directory for each checked build. This produces the registry,
the archive lookup example, the performance rule and the authority checker.
Each program has its own source, proof and executable identities. The
[connector guide](framework/connector/README.md) shows how to supply a
different caller.

The Linux launcher accepts up to 16 MiB of input and 16 MiB of output for
a direct `./evolve run`. A measured workload must fit both limits. Internal
registry operations have a separate 4 MiB response limit. Admission checks
that the updated store and a complete query for the affected law still fit.

When the tree contains implementation packages, use a clean, full Git
checkout and a new destination outside the repository. The installer uses the
current protected framework to qualify the packages in the order they entered
the branch. Each historical addition must contain one unchanged package.
Framework updates between additions are allowed. Each local recheck runs
the proof and the paired benchmark, so a noisy or slower result can stop a
fresh installation. The destination appears only after the entire set passes.
No member receives permission to run.

Local requalification gives each package up to 600 seconds. Set
`EVOLVE_DEADLINE` to an earlier absolute Unix time to bound the entire install.
A PR always has one 600-second budget across its verification steps. Local
rechecks have no publication authority.

Inspect `$STORE/.evolve/lineage.json` after installing committed additions.
It records the original source commits and the temporary replay identities.
Later local additions extend the active state separately. Keep this store
private, including receipts and measurements.


## Reopen a checked installation

Use a private cache when you need to restart, or to run the same installation
on a compatible Linux x86-64 host. Start with a clean, full Git checkout and
choose new directories outside it. Save the digest printed by the trusted
installation separately from the cache.

```sh
./evolve check --checkpoint "$CACHE" "$STORE"
./evolve restore "$CACHE" "$DIGEST" "$NEW_STORE"
```

Set `DIGEST` to the exact value you saved. Restore needs the same source
commit, the complete cache and the normal CLI dependencies. It checks the
stored objects and queries the staged registry before making the new store
visible. No compiler download, measurement or execution grant is required.
The cache includes private local receipts. Keep access restricted and
protect the digest independently. Anyone who controls both could choose the
executable that runs during the check.

Use `check` again for a different commit. A new qualification can produce
different timings and a new digest even at the same commit. Local proposals
added after installation remain outside the checkpoint. A checkpoint carries
runnable files and their manifests. It does not confer publication authority
or archive the complete build workspace.

## Try a contribution

From a clean checkout of the trusted base, use a locally available branch
or commit for the proposed implementation.

```sh
./evolve preflight HEAD "$PROPOSAL"
./evolve admit "$STORE" HEAD "$PROPOSAL" > "$STORE/admission.json"
```

Query lists the alternatives for that law. An installed member appears
as conditional until you authorize it. As the local operator, inspect
the qualification and the proposed use. For the two built-in byte callers,
pass an explicit grant for a member of the current snapshot. You can use
the grant again while the snapshot and generation are unchanged. Keep
access to the local store private.

```sh
LAW=$(jq -r .law "$STORE/admission.json")
MEMBER=$(jq -r .member "$STORE/admission.json")
./evolve query "$STORE" "$LAW"
GRANT=$(jq -r '[.snapshot,.generation,.member] | join(":")' "$STORE/admission.json")
./evolve query --grant "$GRANT" "$STORE" "$LAW"
./evolve bind --grant "$GRANT" "$STORE" "$LAW" "$MEMBER"
./evolve run --grant "$GRANT" "$STORE" "$LAW" "$MEMBER" < input.bin > output.bin
```

Each invocation checks current evidence and the exact executable bytes.
After a store change, query again. Review the new snapshot and generation
before issuing another grant. Store contents include local qualification
records, so keep them outside your checkout.

See [Contributing](CONTRIBUTING.md) for the package layout and the
[registry contract](framework/registry/README.md) for the proof obligations.
A merge or local admission never changes an active deployment.

## Use a verified alternative for registry reads

Once a registry implementation has been admitted, inspect its receipt and
choose the member explicitly. Form `READER` from the current snapshot,
generation and that member's identifier, in the same way as `GRANT`.

```sh
./evolve query --reader "$READER" "$STORE" "$LAW"
./evolve bind --reader "$READER" --grant "$GRANT" "$STORE" "$LAW" "$MEMBER"
```

The installed registry binds the reader and checks its identity before each
read. The separate grant controls the program being selected. A stale
selection stops the operation. Omitting `--reader` uses the installed
registry. Admission always uses the original protected verifier.

## Enable CI

[Set up Graphide](https://graphide.com/signin/?intent=start&next=/dashboard/)
and provide a runner with the label `graphide`. Run `./evolve ci enable`
for the setup instructions. Add `--open` to open the signup page explicitly.
The command leaves GitHub settings unchanged.

The read-only workflow reports `report` and `framework`. A shared deadline
rejects late verification results. Human review protects the framework,
caller contracts and policy. Publication requires independent authorization
in addition to a successful verification run. See [Review](REVIEW.md).

## License

[Apache License 2.0](LICENSE.md) · [Notices](NOTICE.md)
