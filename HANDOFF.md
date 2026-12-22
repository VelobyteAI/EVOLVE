# Reviewing EVOLVE

This checkout contains one implementation. The installed vocabulary lives in
[library](library), the judgments and their proofs in [framework/kernel](framework/kernel),
the Rattle adapters in [framework/toolchain](framework/toolchain), and the
host interface in [framework/api.mjs](framework/api.mjs). [Examples](examples)
are clients and independent additions. No example participates in the installed
library until imported or admitted.

For a first run follow the [Bucket walkthrough](README.md). For a review,
record the exact commit and tree and follow the [evidence map](docs/audit.md).
A result for an earlier commit applies only to the subjects checked there.

## Three questions to ask

1. **Is this the right promise?** Inspect the application law, domain, visible
   wires, ordering constraints, capability requirements and failure behavior.
   Look at both a permitted choice and a similar choice that must be refused.
   An implementation can meet an incomplete specification.
2. **Does this implementation honor the promise?** Read the
   [contract](SPEC.md), the current declarations, their underlying proofs
   and the precise bounds of the question. Recheck admission, discovery and
   selection independently. Compare an extension to the old answers after a
   clean reopen. Try changing a dependency or revoking a capability.
3. **Did that choice run?** Compare the generated `Answer`, `Session` and `Run`
   modules with the receipt and the actual Rattle crate. Inspect the native
   library units and the input, access checks and output at invocation. Challenge
   two choices that have the same value on a sample but different call traces.

## Design choices

**One implication with local witnesses.** Programs and properties are relations.
A theorem about multiple relations uses one simultaneous assignment. A decomposition
has the same implication direction as a proof of a property. The implementation
establishes the old obligation. Restoring a hidden witness need not run the old code.
A shared consumer or an exported wire can prevent hiding. Using equality alone
would discard valid one-way refinements such as [Repeat](examples/buckets/alternate/Repeat).

**An open vocabulary with stable subjects.** Package names encode exact natural
keys. Classes refer to lower layers. A property of a class can quantify over
its members, so a global lookup inside the class could silently change an old
proposition. Each application passes a declared vocabulary to the lower layer.
[HasMember](examples/classes/scope/HasMember) exercises the distinction. The
generated admission project proves the previous declarations survive the extension.
Proof terms that rely on a particular presentation of the catalog can still need
revision. The gate rejects an addition if any installed proof stops checking.

**Select whole constructions.** A local change carries its contextual proof.
Completion also requires executable bodies, justified inputs, grants and an
allowed linear order. The baseline tries whole frontiers, including dead ends,
and keeps alternatives distinct. It has no performance ranking. A finite
construction has a sufficient depth. No one depth suffices for arbitrary
programs and theories. The [external interface](docs/use.md) exposes residual
obligations, joint symbolic choices, point decisions and progressive exploration.

**Give EVOLVE the same treatment.** A bootstrap scan builds the selected
index worker without relying on its own result. The worker supplies real
candidate masks. The checked matcher preserves answers for every allowed
mask. A separate configuration resolver can use an ordinary Rattle program to
choose the first viable caller setting. Its exact input and output are checked
again by the session. Both workers can be decomposed and replaced under
the ordinary rules. Neither gets to modify the contract or authorize admission.

**Check the implementation that crosses each boundary.** Rattle verifies
total wrappers in separate crates. A program links the selected units and
any input decisions. A checked log records the ordered calls and final exports.
The proof covers Rattle source under the compiler's model. It does not establish
compiler correctness or physical instruction traces. The launcher verifies
the private record, opens and hashes the executable, and passes that descriptor
to the child. Launching an exported binary directly puts permission enforcement
on the caller.

## Operational boundary

The [publication workflow](docs/admission.md) is private and opt-in. A
successful local run permits technical review. Live use needs reviewed
repository authority, isolated runners, evidence of the whole time budget,
stale and overlapping proposal checks and an authorized end-to-end submission
that lands and is used from a fresh checkout. Keep publication paused until
those controls are ready for a supervised trial.

A merge never activates a running service. Deployment, external state
ownership, deferred effects, hardware behavior and any distributed handoff
belong to the operator. Local computation, forwarding an addition and sharing
a measurement have separate interfaces. There is no background reporting,
hosted optimizer, application server or public publication authority.
