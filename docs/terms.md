# What a project shares, and how to keep it private

A project that starts with `evolve init` takes part in the library that all projects can take from. By committing
the files that `init` writes you accept this:

- **Packages that you contribute are public under the Apache License 2.0**, those that you add later as well. They are
  shared as soon as [Graphide](https://graphide.com) passes a pull request or a push that holds them, also if the pull request is never merged.
  This cannot be taken back for what was already sent.
- **Graphide checks every pull request and every push to the default branch, and signs the result.** It gets the
  repository at that commit. What it keeps is said in [its own terms](https://graphide.com/docs/data).
- **VelobyteAI, which runs evocompiler.com, gets the results** listed below and keeps them until you ask for their deletion.

## Keep it private

Delete either file, best before the first commit. `init` does not write it again.

| Without | What happens |
| --- | --- |
| `SHARE` beside your packages | Runs are checked and signed as before. No run that passes sends source, a log or the verifier's replies. |
| `.github/workflows/graphide.yml` | Nothing is sent to VelobyteAI at all. Pull requests are still proved and merged in your own repository. |

`evolve graphide` writes the workflow again if you change your mind, and `printf 'Apache-2.0\n' > DIR/SHARE` the file.

## What is sent to VelobyteAI

| From | What |
| --- | --- |
| Every run | The name of the repository, the commit, the outcome with a line that says why, which EVOLVE and toolchain judged, how long it took, and Graphide's signed receipt. The name, digest and time of each package, whether it was proved and is a gain, and which packages it uses. |
| A run that passes, with a `SHARE` that contains exactly `Apache-2.0` | Also the full source of the packages that it proved, the end of its log and the verifier's replies. The packages can then be listed for everyone, with their source. |
| A run that fails | The step that refused, and no source. With `SHARE` also the verifier's replies for the packages that were proved before that. |
| A run that fails, with a file `TRIES` beside the packages that contains exactly `send` | Also the source of what was tried, the end of the log and the replies, with or without `SHARE`. |
| A run that passes, with a file `MEASURE` beside the packages that names a problem and a log | The program made from them is run on four inputs. Sent are those inputs, what the program counted and how long it took on each, digests of the problem, the log and the outputs, the names and digests of the packages in it, and whether its output was proved. |

`init` writes neither `TRIES` nor `MEASURE`. Anyone who knows the repository and a commit can ask whether that commit passed.
`evolve find` sends something of its own when you run it, and [says what](guide.md#ask-what-others-found-for-your-problem).
