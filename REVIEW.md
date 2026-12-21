# Review and authorization

Review the exact revision that will enter the protected branch. Changes
to policy, verification code, build recipes or permissions require a human.
The current GitHub workflow is read-only and assigns a human owner to
every path while external publication is unconfigured.

## Verify a revision

1. `report` checks the Git base, candidate and PR identity. It classifies
   the entire change using the protected base. A first installation from a
   base without EVOLVE's gate requires framework review.
2. For an implementation proposal, the gate checks additions and file roles
   before fetching the pinned SDK. It assembles the candidate from the base
   and the submitted package. It requires full Rattle theorems, a linked
   executable and the protected objective on equivalent results.
3. For a framework revision, `framework` checks source roles and builds the
   protected programs. Inspect changes to the caller's input, observation,
   effects and progress obligations, as well as the authorization chain.

The workflow uses one 600-second acceptance window for a PR revision.
A late result cannot authorize publication. Scheduling and cleanup can still
extend the time shown in GitHub. A repeat attempt has no fresh budget for
the same revision.

The implementation check first compares the proposed package directory
with the protected base. A copied package under a different key fails before
the SDK is fetched. A distinct source tree must still prove correctness,
demonstrate the required improvement and pass registry admission.

After those initial checks, the job reconstructs the base in a private
directory. It reads the current snapshot, calls the same `evolve admit`
used locally and reopens the registry with an ungranted `evolve query`.
The new member must appear exactly once with the qualified identity.
A replay failure or an exhausted shared budget blocks the result. Replaying
many additions may exhaust that budget. A local checkpoint cannot stand
in for a trusted CI baseline.

On success the job reports the source and snapshot identities, generation
numbers and digests of the verification records. It discards the temporary
store. Anyone making a publication decision still needs the original
authenticated evidence and a current check of the proposed Git update.

## Distinguish evidence from permission

A local qualification receipt records the subject and the comparison.
It grants no GitHub write authority. Keep raw timings, customer inputs,
operator grants, credentials and local caches outside the repository.

Autonomous publication requires all of the following obligations.

- A protected issuer binds one fresh challenge to the audience, repository,
  PR, current base, head, candidate tree, package, policy, run, attempt and
  original deadline.
- The verification provider authenticates the completed proof and build,
  including the toolchain, dependencies, contract, assumptions, actual linked
  artifact and any required benchmark on that same subject.
- An independent inspection provider authenticates completed coverage and
  an explicit passing decision for the required inputs and rules. A scan
  covers only its stated scope.
- The publisher independently reconstructs the expected claims, checks issuer
  eligibility at signing and at publication, and consumes the authorization
  once with the exact protected update. Stale inputs or unavailable evidence
  require refusal. Delivery retries must resolve to the recorded decision.

The [publication contract](framework/contracts/cell/specs/Attestation.antt)
describes these conditions. The [checked comparison](framework/authority/specs/Wire.antt)
consumes authenticated inputs. Neither a passing workflow nor a locally
created key supplies the required provider authority.

## Run a checked program

Trust the installed checker, the protected caller and the operator's store.
The computational procedure must be total under the pinned Rattle allocation
model. The linked entry proves allowed I/O traces and the result on return.
The host owns process creation, the actual descriptor identity, the current
permission lease and the I/O deadline. The operator must supply a valid
snapshot and current facts. An untrusted table of entries alone is
insufficient to authorize execution.

## Check a publication against the registry

The [registry publication theorem](framework/registry/specs/Publication.antt)
connects a release decision to the ordinary register and query operations.
The protected installation resolves the signed receipt and raw observations
to one ticket, prior snapshot, entry and gain. It reconstructs the candidate
tree by applying only the submitted package to the approved base. The
current ticket must still match when the update commits. The clock starts
at the first verification of the PR revision and survives retries.

Treat the verifier and scanner as independent issuers. Verify each statement
against the installation's current trust configuration and the configuration
at signing. Confirm that the evidence is complete and recoverable. Run the
prospective query with the proposed snapshot, enforcing the input and output
limits before the update. Retain the original result on duplicate delivery.

These theorems assume trustworthy clocks, signature verification, truthful
observations and a serialized durable update of the protected revision and
its receipt. The comparator alone cannot supply those guarantees. Keep
publication disabled unless the host enforces all of them.
