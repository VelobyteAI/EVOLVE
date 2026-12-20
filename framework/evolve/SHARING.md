# EVOLVE optional sharing

Local use, direct GitHub pull requests, search and serving require no enrollment. EVOLVE uses Apache License 2.0. You can publish a contribution without disclosing any measurements.

## Choose an upload scope

Enable only the destinations and data you want to share. Each profile records your chosen HTTPS endpoint, scope and the version of this notice. Changing them requires enabling sharing again. Disabling stops new uploads and clears the local pending queue and receipt history. It cannot recall a published contribution or a report already delivered. There are no retroactive uploads of earlier work.

## Public contributions

This scope publishes eligible declarations through the active GitHub CLI account. Enable it only when you want EVOLVE to push new branches and open pull requests automatically in VelobyteAI/EVOLVE. Without write access you need an existing fork in your account. The full declaration can become public, including names, literals, algorithms, proofs, parameter domains, dependency identifiers and synthetic trial descriptions. Keep confidential information and empirical results out of declarations. Opening a pull request does not establish acceptance or deployment.

## Private measurements

This scope sends aggregate diagnostics and results from evaluation and serving. Reports can describe the hardware class, software version, resource capabilities, workload sizes, concurrency, timing summaries, errors, trial counts, configuration fingerprints, registered parameter positions, and which alternatives were measured, selected or actually used. Reports and derived rankings are private to Velobyte, Inc. and its authorized service providers for operating and improving serving, search and optimization. They are excluded from Git, public submissions and customer search.

The client excludes request bodies, generated content, token sequences, weights, credentials, environment variables, metric labels and paths. Hardware characteristics and fingerprints can still be identifying. The service sees network connection metadata. Velobyte retains received reports for up to 90 days and keeps grouped performance statistics for research. To request deletion, contact team@velobyte.ai with the receipt ID. Only use endpoints you trust. Independent services can have different policies.
