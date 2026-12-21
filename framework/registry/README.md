# Select a verified implementation

The caller specifies an observation law and its domain independently of each
implementation. Each contribution proves that all executions under its joint
premise satisfy the law. Deployment permission plays no part in that proof.

A protected installer supplies the verified package identities, proof, gain and
authority for the current snapshot. The operator supplies current grants and
access to exact executable images. A contribution has neither power.

1. `admit` compares the complete offered and approved entries, including the
   law, proof, executable and premise identities. Success adds one fresh member
   ahead of the entire prior sequence. A refusal leaves the sequence unchanged.
2. `query` returns every implementation for a law, in snapshot order. The
   current caller supplies authenticated evidence for an occurrence. A missing
   premise, grant or exact image leaves the entry conditional.
3. `bind` checks the complete selected entry against that same snapshot,
   law and current evidence. Keep the executable pinned across this operation
   and launch. Reacquire the evidence and rebind when restoring a selection.

A naked key, decoded table or packet is data. Only the protected caller can
establish the history and the current facts. Never treat a field supplied in
a request as an approval or authorize a later invocation from an earlier pin.

[Realization](specs/Realization.antt) gives the obligations for any host.
`History` starts empty and records accepted transitions against their exact
predecessors. `Exact` connects evidence to the current context, rights and
immutable image. `Universal` requires one choice function to handle every
caller and checked history. A denied choice yields no launch request.
A legal choice identifies the precise image, including when two implementations
have the same observable behavior. Activation is a separate operator action.

## Useful contributions

`Gain` requires a protected goal with checked support in the new snapshot
and no support in the old one. Support depends on the law, requirements,
artifact and goal. Changing an identifier or proof label alone cannot add
support. Keep goal identities stable across equivalent claims. Bind a speed
claim to its exact workload, target, measurements and comparison rule.

A conditional result can establish a joint implication for future use before
its premise holds at any particular site. Using its conclusions requires
the exact premise. A typed request also requires the caller's execution
capability. A proof by itself never supplies that capability.

## Replace a registry read

A replacement must accept every supported input up to the caller's byte
limit, including malformed packets. Its observable result is the output
bytes and whether the exit status indicates success. Malformed input must
produce empty output and a nonzero status. The exact error number can vary.
The program must have no additional externally visible effects.

[Continuity](specs/Continuity.antt) ties the ordered snapshot to the bytes
returned by admission, query and bind. It rules out reusing a successful
reply after losing the required evidence. [Substitution](specs/Substitution.antt)
shows how the selected implementation answers that same registry contract.
A host must obtain a fresh binding for each invocation and keep its image
and permissions pinned through execution. A computed admission response
carries no authority to update the protected library.

A prospective admission must also fit the configured response budget.
The installer runs the ordinary query before publishing the new snapshot.
[Capacity](proofs/Capacity.antt) proves this one query suffices to preserve
the size bound for every law. Changing evidence changes the status of each
result without changing the number of response bytes. Keep the independent
whole-snapshot bound on admission.
