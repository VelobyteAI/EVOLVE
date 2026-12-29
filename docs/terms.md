# What a project shares, and how to keep it private

A project that starts with `evolve init` takes part in the library that all projects can take from. By committing
the files that `init` writes you accept this:

- **Packages that you contribute are public under the Apache License 2.0**, those that you add later as well. They are
  shared as soon as [Graphide](https://graphide.com) passes a pull request or a push that holds them, also if the pull request is never merged.
  Whoever took a package keeps it under that license, also if it is no longer listed.
- **Graphide checks every pull request and every push to the default branch, and the default branch when somebody starts it by hand, and signs the result.** It gets the
  repository at that commit. What it keeps is said in [its own terms](https://graphide.com/docs/data).
- **Careful examines shared packages for hostile code.** Yours is listed only after it found nothing. VelobyteAI hands it the source of
  the package, in a private repository of its own. Your repository gives Careful no access.
  Careful told us on 28 December 2026 that it holds the source in memory while it checks it, neither stores nor runs it, and **sends it to
  outside providers of AI models, who may keep it for a limited time under terms of their own**. Careful does not train models with it. It
  did not say whether those providers do. It keeps the signed result until its deletion is asked for: the name of
  that private repository, commits, the paths of the files with the name of your package in them, their digests, the verdict and its
  findings, which can quote a little of the code. The name of your repository is not handed over, unless a file of the package has it.
  It has no public page about this yet.
  Packages of VelobyteAI's own projects can be listed before it is done with them, and a finding takes any package back.
- **VelobyteAI, which runs evocompiler.com, gets the results** listed below. It keeps them, those of failed runs included, to run
  the library and to learn from. Only packages that are listed, and whether a commit passed, are shown to others.
- **It keeps them until you ask for their deletion.** Ask with [an issue in EVOLVE](https://github.com/VelobyteAI/EVOLVE/issues) that names
  your repository. A person does it, and also asks Careful to delete its results for your packages. Copies that others took stay under their license.

## Keep it private

Delete either file, best before the first commit. `init` does not write it again.

| Without | What happens |
| --- | --- |
| `SHARE` beside your packages | Runs are checked and signed as before. No run that passes sends source, a log or the verifier's replies. Your project can no longer search the library or take from it. |
| `.github/workflows/graphide.yml` | Nothing is sent to VelobyteAI at all. Pull requests are still proved and merged in your own repository. The library stays closed to it. |

`evolve graphide` writes the workflow again if you change your mind, and `printf 'Apache-2.0\n' > DIR/SHARE` the file.

## What is sent to VelobyteAI

| From | What |
| --- | --- |
| Every run | The name of the repository, the commit, the outcome with a line that says why, which EVOLVE and toolchain judged, how long it took, and Graphide's signed receipt. The name, digest and time of each package that was tried, and whether it was proved. For one that was proved before, only its digest. |
| A run that passes | Also whether each package is a gain, which packages it uses, and how many packages were left for a later run. |
| A run that passes, with a `SHARE` that contains exactly `Apache-2.0` | Also the full source of the packages that it proved, the end of its log and the verifier's replies. The packages can then be listed for everyone, with their source. |
| A run that fails | The step that refused, and no source. With `SHARE` also the verifier's replies for the packages that were proved before that. |
| A run that reaches no verdict, for a reason that is not the project's | One fixed word for the reason, and the version of EVOLVE. Only how often each word came on a day is kept, without the project. The services that carry the request, Cloudflare and Supabase, log its time and the address of Graphide's machine for a while. |
| A run that fails, with a file `TRIES` beside the packages that contains exactly `send` | Also the source of what was tried, the end of the log and the replies, with or without `SHARE`. |
| A run that passes, with a file `MEASURE` beside the packages that names a problem and a log | The program made from them is run on four inputs. Sent are those inputs, what the program counted and how long it took on each, digests of the problem, the log and the outputs, the names and digests of the packages in it, and whether its output was proved. If that fails, the reason in place of the numbers. |

`init` writes neither `TRIES` nor `MEASURE`. Anyone who knows the repository and a commit can ask whether that commit passed.

## What it gives you

Projects that share can search the library and take from it with `evolve find` and `evolve fetch`. A project without `SHARE` cannot. Both
commands send something when you run them: [a key that says which project asks](guide.md#connect-a-machine), and for `find`
[what your problem is about and which conditions it still lacks](guide.md#ask-what-others-found-for-your-problem).

From the release after `library-20261228.20` on, in a project that shares and on a machine that is connected, `evolve admit` of a package that is not committed yet asks for the list of the
statements that are shared, and compares on your machine. It sends that key and which list it has already, and nothing about your
package. It never connects a machine by itself.

We keep no record of these requests. The services that carry them, Cloudflare and Supabase, log their time, the path that was asked for
and the address they came from for a while. For `fetch` of a package the path names which one.
