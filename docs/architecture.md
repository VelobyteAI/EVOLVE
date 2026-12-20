# Review a framework change

EVOLVE has two contribution paths. A review of the framework owns the runtime,
trusted primitives, tests, checker, integration code, and merge policy. The
[contribution gate](merging.md) examines additions in `library/` using the
protected base. A library submission cannot extend the checker’s permissions.

### How a PR reaches review

The [declarations role](../framework/tools/architecture/rules/roles.toml) alone sets `review = "machine"`. Adding a file or another role requires no change to review routing. The [classifier](../framework/tools/architecture/routing.py) reads the protected policy. When the candidate changes that policy, the prior policy governs the PR. See [operate admission](merging.md#route-review) for the owner rule and optional reviewer setup.

## Find the decision owner

From the repository root, use Python 3.11 or later.

```sh
export PYTHONPATH="$PWD/framework"
python3 -m tools.architecture owners --glossary
python3 -m tools.architecture owners observer
python3 -m tools.architecture tree
```

The [rules](../framework/tools/architecture/rules/) mirror the source tree.
Each file belongs to one most-specific role. Its declaration describes the
decision it owns, the forms a new member may take, its required companions,
and the operations it may use. Names in braces bind an instance, such as the
current model or toolchain provider. Two providers implementing the same role
have separate private helpers.

When a failure involves a particular model, identify the decision that led to
the failure. Correct it at the smallest owner that covers every affected use.
Keep the model name out of shared scheduling and search code.

## Extend a family

For a new observation provider, add a package under
`framework/evolve/toolchains/providers/<provider>/` and implement
`register(observer)` in `observe/__init__.py`. Call `observer.provider`
with the method, metrics, availability check and runner. Keep implementation
helpers in that same observation package. Run `evolve profilers` after
installing the change and exercise a real capture on supported hardware.

The collector obtains the family through `members`. The checker compares
its bounded discovery pattern and exports with the family declaration.
Compatible new members need no list update. The same principle applies to
models, kernel bindings, predictors and example programs. Operators choose
implementations through configuration data.

## Review a boundary

For each new dependency, identify the caller role, the operation it needs
and the supplying instance. Review the matching access grant, process authority
or [interface](../framework/tools/architecture/rules/framework/evolve/interfaces.toml)
with the change. A read-only caller needs a separate grant from a publisher.
For example, the command dispatcher can read a local store and the authoring
command can publish through its public method. A profile registration receives
just the operation for declaring providers.

Signatures live in the owner’s source. A change to a governed signature requires
a higher interface revision and review of every affected caller. Use a bounded
folder rule for an interchangeable family. Reserve an exact grant for an
operation with a unique owner.

## Check the proposed tree

```sh
make lint
python3 -m tools.architecture review --staged
python3 -m tools.lint --staged --base "$(git rev-parse HEAD)"
python3 -m tools.lint --tree "$(git rev-parse HEAD)"
```

The default check includes unignored working files. The other checks read
the Git index or an exact commit or tree hash, including file modes. Set
`--base` to the prior revision to compare signatures. To run the same staged
check on commit, first inspect `git config --get core.hooksPath`. If this
checkout has no other hook policy, run
`git config --local core.hooksPath .githooks`.

The checker enforces file ownership and source conventions across the tree.
For Python product code it follows explicit dependencies, relative imports,
aliases, declared receiver slots and statically identifiable calls. Dynamic
dispatch, hardware behavior and the meaning of a proof still need their
respective execution and verification checks. Include a normal invocation and
a rejected boundary change when testing a new permission.
