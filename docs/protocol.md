# Talk to the engine

**Read the copy in your project, `evolve/docs/protocol.md`.** It fits the version you have. On GitHub's main this page can be ahead of the newest
release.

The engine is one executable. It reads forms on standard input and answers each
one when its last parenthesis arrives, so the same program serves a file and a
conversation. It keeps the open program in memory and nothing anywhere else.
`./evolve build` prints its path, `./evolve session` starts it with the library
and an optional problem and log, and `./evolve ask` asks one question.
With `--proved` both hold [only what is proved here](guide.md#use-only-what-is-proved-here). A form then has to end with its line.

```
(package NAME (use NAME...) DECLARATION...)   adopt a package
(limits (depth N) (budget N) (forms N) (written N) (boards N) (parts N))
(problem FIELD...)                            open a program, in place of any other
(log STEP...)                                 take steps silently
(do STEP...)                                  take steps and report each
(take STEP...)                                take steps and report once
(undo) (undo N)
(instead K STEP...)                           replace step K by these steps, or by none
(put SITE MEMBER)                             put a member in the place of what was chosen at a site
(mark NAME) (back NAME)
(assume ATOM) (withdraw ATOM)
(revoke NAME) (restore NAME)                  a package, or an entry as PACKAGE.NAME
(ask WORD ARGUMENT...)
```

A `problem` replaces the one before. If it cannot be read, the answer is `(error MESSAGE)` and there is no problem until the next one.

Packages that arrive one after another are adopted together at the next form of
another kind, so their order does not matter among themselves.

`do` answers `(done N (scanned S of T))` for each step, where `N` counts the
steps so far, `T` the sites of the program and `S` the ones that were matched since the last such answer. A step matches none. That happens
when something asks what fits, such as `offers` or `changes`, and only where it can differ from what was known.
A step that cannot be taken gets `(refused N REASON)`, and one that cannot be read `(error MESSAGE)`. Either ends the form and changes nothing, and
the steps before it stand. A claim or a value that puts a term where another sort belongs is refused with `(badly-sorted TERM)`.
`take` accepts and refuses as `do` does, and answers `(done N (scanned S of T) (took K))` once for the `K` steps that
stand, followed by the refusal or the error if there is one.
A session takes the statements of a package as they are written. That they are proved is what `evolve admit` finds out.
If a rewrite would open a binder whose name is in use, as when the same statement is open at two places, the reason is `(name-taken NAME)`
and `(as STEP)` follows it: the same step with free names, which can be taken as it is.
`put` takes a member as `place` prints it, or a term. What the member `opens` becomes parameters, and what it `needs` of them becomes
conditions on them. It changes the step that chose what stands there, so it works inside a choice and not in what the problem fixes.
Parameters that only the old member had go with it. If the step can not be taken, as for a value of another sort, the answer is
`(not-put (lost ...)...)` and nothing has changed. `put` does not say whether the promise stands afterwards. `place` does, under `stands`. `mark` before it and `back` undo it.
`put`, `instead`, `assume`, `withdraw`, `revoke` and `restore` replay the steps after the change and add
`(lost K STEP REASON)` for each that no longer holds. A step inside a `log` that
is refused closes the program, and every later question gets that refusal.

Text is made of names, numbers and parentheses. A name is letters, digits and
underscores. A dot joins a package to one of its names, as in `text.fold`.

## Terms

A term is a name, a number below 2⁶⁴ or an application `(f a b)`, which means
`((f a) b)`. These names are built in:

| Name | Means |
| --- | --- |
| `Type`, `Prop` | The sort of sorts and the sort of statements |
| `Held` | The sort of sorts whose values keep a state of their own that nobody else sees |
| `Ghost` | The sort of sorts whose values exist in statements only and are never passed |
| `Nat`, `Bytes` | Natural numbers and strings of bytes |
| `(fn A B)` | Functions from `A` to `B` |
| `(same a b)` | Equality |
| `(le a b)`, `(lt a b)` | Order on numbers |
| `(not A)` | That `A` is false |
| `add`, `mul`, `sub`, `div`, `mod` | Arithmetic on numbers. `sub` stops at zero |

The engine computes with these on closed numbers only, to decide a premise such
as `(le (mul 16 2) 32)`. Anything else about order or negation comes from
statements. A premise is refuted when `(not PREMISE)` has a derivation.

## Packages

```
(mean NAME (BINDER...) SORT)
(know NAME (BINDER...) (PREMISE...) (CONCLUSION...))
(impl NAME (BINDER...) (PREMISE...) TERM SORT)
(impl NAME (BINDER...) (PREMISE...) TERM SORT total)
(recast NAME ENTRY (CONDITION...) (ENTRY...) (STEP...)...)
(every MEAN ((BINDER SORT)...) ((OWN SORT)...) (FACT...) CLAIM)
(opener IMPL ARGUMENT (NAME...) (FACT...))
```

A `recast` starts from the left side of a `same` conclusion and its steps have to
end at the right side, with one list of steps for each conclusion. For any other
conclusion its steps are `derive`s, after which the conclusion has to be proved. For
an `impl` they start from its term, and what they reach has to run. The binders and
premises are those of the entry, and conditions speak of its binders. Steps write
every name in full. They can use the listed entries and no others, and every listed entry
has to be used.

The last step of a list can be `(cases TERM (STEP...) (STEP...)...)`. `TERM` is a
number, and with *n* lists `(lt TERM n)` has to be proved. List *k* goes on from there
with `(same TERM k)` as one more premise, and each list has to arrive. For an `impl`,
`TERM` has to run too. Cases can be nested.

A recast that is shown is an entry of its own name, with the conditions as further
premises.

`total` says that the function ends without a panic for every argument that meets
the premises, given that its function arguments do.

A binder is `(NAME SORT)`. Inside a declaration a binder's name stands for any
term. A bare name that the package gives a `mean` is that package's own, and a
name of another package is written in full and needs the package under `use`.
`result`, `yield`, `hole`, `known`, a builtin's name and a name that starts with
`e`, digits or none, and `_` cannot be declared or bound.

## Problems

| Field | Holds |
| --- | --- |
| `(inputs BINDER...)` | What the program is given. |
| `(params BINDER...)` | Values to be chosen before the program can run. |
| `(assume ATOM...)` | What the caller promises of the inputs. |
| `(require ATOM...)` | Conditions on the parameters. |
| `(wires (NAME TERM)...)` | Shared values, each of which may use the wires before it. |
| `(yield TERM SORT)` | What the program computes. |
| `(ensure ATOM...)` | What to prove of `result`, in place of `result` being the yield. |
| `(promise total)` | The program ends without a panic for every input. |

## Steps

```
(rewrite SITE RULE INDEX forth|back (BINDER TERM)...)
(bind PARAMETER TERM)
(restrict ATOM)
(pick SITE IMPL)
(share NAME SITE)
(within SITE (NAME...) STEP)
(derive ATOM PATH RULE INDEX forth|back (BINDER TERM)...)
(state ATOM)
(state ATOM (NAME...) STEP...)
(name NAME ((ARGUMENT SORT)...) TERM STEP...)
(slice STEP...)
```

A site is `(WIRE)`, `(WIRE PATH)`, `(yield)` or `(yield PATH)`. A path is a run of
`0` and `1` that walks down from the term: `0` to the function side of an
application and `1` to its argument. In `(text.join (text.stamp w) w)` the site
`(yield 01)` is `(text.stamp w)` and `(yield 1)` is the second `w`.

`rewrite` uses conclusion `INDEX` of `RULE`, counted from 0, which has to be a
`same`. `forth` replaces its left side by its right, and `back` the reverse.
Binders that the site determines cannot be given. For each other binder:

- A value given as a name that the problem does not have makes a parameter of
  that name.
- With no value, the engine takes the first value for which it can prove the
  premises.
- If it finds none, the binder becomes a parameter under its own name.

A path can lead through a shared value. The rewrite then changes that use alone, and
the wire and its other uses stay as they were.

A premise that mentions no parameter has to be proved at once. One that mentions
a parameter is kept, and has to be proved once the parameter is bound.

`share` names the value at a site as a new wire and uses it for every equal term
of that wire, the later wires and the yield. It changes no meaning.

`within` takes a step in the body of the function at `SITE`, whose arguments are
named by `NAME...`. In there `(yield)` is the function applied to those
names. The same names have to be used for a body each time. A parameter opened in a
body belongs to the whole program, and `bind` binds it everywhere. A rewrite at or
above the site replaces the function and drops what was done in its body, which the
reply reports as `(closed SITE)`. A body
does not see what the caller assumes. The steps of a body are taken again after
every change around it, and a change that they cannot follow is refused with
`(in-a-body REASON)`.

`derive` adds a fact that later steps and premises can use. `PATH` is a path in
`ATOM`, or `here` for all of it. The equation at that path turns `ATOM` into another
statement, which has to be proved. If `ATOM` speaks of a parameter, it is proved for
every value, and binding the parameter keeps it.

`state` adds a fact that the library proves as it stands. A premise that leaves a value open is
looked for only among the facts, so this is how a statement with binders of its own can fill it.

`slice` takes each pair of its steps in both orders. If the two programs differ,
or one order is refused, it answers `(not-independent I J)`. It also refuses a
slice whose premises leave no joint choice of the open parameters.

The reply to any question about a log that cannot be replayed is
`(refused N REASON)`, where `N` is the step, counted from 1.

## Questions

| Request | Reply |
| --- | --- |
| `(ask state)` | `(state (inputs ...) (params ...) (wires ...) (yield ...) (moves N))` |
| `(ask sites)` | `(sites (site SITE TERM)...)` |
| `(ask offers)`, `(ask offers SITE)` | `(offers OFFER...)`, for every site or for the sites at and below one |
| `(ask becomes SITE)` | As `(ask offers SITE)`, but only what applies at `SITE` itself. Each rewrite that is `ready` ends with `(becomes TERM (by STEP) (opens NAME...)? (needs ATOM...)?)`, or with `(refused REASON)` if the step cannot be taken. `TERM` is what stands at `SITE` after the step, and other uses of a shared value are left as they were. `STEP` is the step with every value spelled out. `opens` names the parameters that it leaves open, and `needs` the premises that wait for them |
| `(ask becomes SITE RULE INDEX forth\|back (BINDER TERM)...)` | `(becomes ...)` as above for this rewrite, or `(refused 0 REASON)`. The step is taken and checked, and the program stays as it is. A binder whose name is in use gets a free one, which `STEP` shows |
| `(ask reach)` | `(reach N)`: how many applications deep the deepest form is that a statement or an implementation here is matched by. `(f x y)` is 2 deep, and the name of a shared value adds nothing. What lies deeper at a site changes no match, but it can decide a premise. It needs no problem |
| `(ask missing)` | `(missing NAME...)`: the names in the premises that nothing here proves, of what fits the program and of the program itself. A `refused` log names its own |
| `(ask everywhere SITE)` | `(everywhere SITE WAY...)`: the statements that fit any term of the sort at this site |
| `(ask changes)` | `(changes (lost OFFER)... (gained OFFER)...)`, between the last two states |
| `(ask enable SITE WAY (BINDER TERM)...)`, with `WAY` as `offers` and `everywhere` print it, or `RULE INDEX forth\|back\|impl` | `(enable SITE WAY (need NEED (restrict ATOM ELIGIBLE) (by ...)...)... (together ELIGIBLE))`, or `(refused 0 REASON)` for a value of another sort |
| `(ask lacking ATOM)` | `(lacking (gap ATOM (fails TEST...)? (holds ATOM...)?)...)`: what stands between the library and this fact, by the way with the fewest gaps. Under `fails` are the comparisons that a statement asks for and that are false, under `holds` the same atom with the numbers for which it is known, 16 at most and then `(more N)`. `(every ((NAME SORT)...) (given ATOM...) CLAIM)` stands under a fact about a function: the search never proves one by itself, so show the claim with `(state ATOM (NAMES) STEP...)`. `(lacking nothing)`: it is proved. `(lacking depth)`: it follows, but deeper than the request allows, so state its parts first. `(lacking waiting)`: it speaks of a parameter nobody has chosen. `(stopped goals)`: the descent ended before it had tried everything |
| `(ask candidates)` | `(candidates (family RULE INDEX (count N) (open BINDER...)? (log STEP...)...)...)`: for each statement whose conclusion is the problem's first `ensure` about a parameter, every selection whose values the library lists, which meets all of the problem and which can be built. `open` names binders without a listed value. Nothing is ranked, and statements are not chained |
| `(ask candidates DEPTH (PARAMETER TERM)...)` | `(candidates (depth N) (stopped depth\|budget\|goals)... (log STEP...)... (shape (PARAMETER TERM)... (opens NAME...) (needs ATOM...)?)... (gap ATOM (every ...))...)`: selections made by letting up to `DEPTH` statements rest on each other, so that parts are combined into wholes. A `log` is complete. Every complete one comes before the first `shape`, and shapes take only what these leave of the budget. A `shape` leaves the names under `opens` to the caller, and what they still have to satisfy is under `needs`. A `refused` one was found, but is not accepted as a log: ask for its `plan` to see why. A part of it may have no `impl`, for instance. What is open is also tried with the inputs of the problem that have its sort. `(PARAMETER TERM)` holds a part of the choice fixed; a new name in it stands for what is looked for. `stopped` comes first and says that the list is not complete: there may be more beyond the depth, beyond the number of choices given by `--budget`, or beyond the goals that were tried. If nothing is asked of the result, the conditions under `require` that speak of what is open are searched for; if there are none either, nothing was tried and it says `(stopped goals)`. If no `log` was found, `(gap ATOM (every ...))...` comes last: facts about functions that the search needed and could not prove, at most 16, as in `lacking` |
| `(ask sufficient ATOM)` | `(sufficient (by RULE INDEX (sets (PARAMETER TERM)...) (gives (BINDER TERM)...) (opens BINDER...) (needs NEED...))...)` |
| `(ask turned ATOM)` | `(turned (derive ATOM PATH RULE INDEX forth\|back (needs NEED))...)` |
| `(ask within SITE (NAME...) QUESTION...)` | The reply to the question about the body of the function at a site |
| `(ask parts DEPTH (PARAMETER TERM)...)` | `(parts (depth N) (stopped ...)... (place N ATOM... (values TERM...)? (fit (NAME TERM)... (from NAME... N)... (needs ATOM)... (any NAME SORT)...)...)...)`: each open place once, by the statement that has to hold there. `values` are finished choices for its one open name. A `fit` leaves names open: `from` says at which place each is chosen, `needs` what a test still asks of it, and `any` that nothing is asked. `(every ((NAME SORT)...) (given ATOM...) CLAIM)` says what a statement about a function asks for: a problem of its own, whose answer a `name` step takes. Statements that share an open name are solved together, and what is shown fits all of them. Whether a whole can be built is for `candidates` or `plan` to say |
| `(ask resting PACKAGE DEPTH (PARAMETER TERM)...)` | As `(ask candidates DEPTH (PARAMETER TERM)...)`, but only complete logs that a statement or an implementation of this package takes part in. Paths that cannot lead to the package are not followed, so the number of other selections does not matter much |
| `(ask standing (log STEP...)...)` | `(standing (log STEP...)... (falls N REASON)...)`: those of the given logs that hold here, meet all of the problem and can be built, and for the others the first reason, by their number |
| `(ask place SITE)` | `(place SITE TERM (stands yes\|open\|no) (asks ATOM (by RULE)? (member TERM chosen? (by RULE) (fits yes\|open\|no) (lacks ATOM...)? (opens ((BINDER SORT)...))? (needs ATOM...)?)...)...)`: `_` in `ATOM` stands for the place. The promise of the problem is followed down, through the entries that conclude it, to what they need of this place. `stands` says whether the entries give the promise for the program as it is, and `fits` whether they do with that member here. All that one entry needs has to hold together, so what stands at other places counts. `open` means that it depends on what is left open. `lacks` lists what no entry gives, over all the ways to the promise. An ask can hold names that only the conditions of an entry fix, and then nothing under it is more than `open`. Where an entry leaves the place free, `(any SORT (by RULE) (fits yes\|open) (needs TEST...)? (member ...)...)` says so once: anything of that sort may stand there that meets the comparisons, and the members are the inputs of that sort and what runs and gives it. `(given)` stands in place of `(by RULE)` where the caller supplies a member. They are there by their sort alone, and no property is proved of them. The names under `opens` are free in the program. Only entries are read: a promise that needs an equation or a law about any property is not seen |
| `(ask misses SITE)` | `(misses SITE (same-head N (fit M (ask offers SITE))?) (miss RULE INDEX forth\|back (fits N of M) (exchanged fits PREMISES)? PREMISES (parts SITE (stands TERM) (wanted TERM) (since BINDER SITE)? (equal)? (fits-below SITE PREMISES)?)...)...)`, with `PREMISES` as `(fails TEST...)? (asks ATOM...)?`: statements that almost fit. `same-head` counts the sides of statements whose head and number of arguments are those of the term there. `fit` of them have the form already, whatever their premises say, are left out here, and are found under `offers`. Each of the others is a `miss`, first those that fit with two arguments exchanged or one step further down, then those with the fewest partings, and those with a false comparison last. `(fits N of M)` counts the names, numbers and binders of that side that agree, a binder each time it stands there. `parts` says where the two part, what stands there and what is wanted, with `_` for what is still free. With `since`, a binder has its value from another site, and either of the two can be the odd one. `(equal)`, only under the limit `written`, says that the two are the same value, one spelled out and one by its name: `share` the one that is spelled out. `fits-below` is a site one step further down where the wanted form stands. `(exchanged fits)` means that the side fits if its last two arguments change places, which takes a statement that allows it. The library may have none. `fails` names what is false with the values found, two different numbers that part among it, and `asks` the premises that nobody has decided yet, with `_` for a value that is still missing. Under `exchanged` and `fits-below` they are said for the form as mended. Sites lead through shared values here and in `offers`. [What to do with a miss](guide.md#go-from-a-miss-to-a-rewrite) |
| `(ask class SITE)` | `(class (form TERM (impl NAME NEED...)... (runs yes\|no))... (exhausted yes\|no))` |
| `(ask general)` | `(general (step K restructured (by RECAST STEP... ...)...)... (step K of RULE (rewrite ...) (bind ...)... (needs NEED...))...)` |
| `(ask apart STEP...)` | `(apart (compete I J)...)` |
| `(ask uses NAME)` | `(uses NAME (know RULE (needs\|gives INDEX ATOM)...)... (impl ...)...)` |
| `(ask history)`, `(ask log)` | `(history (step K STEP)...)`, `(log STEP...)` |
| `(ask audit)` | `(audit same\|differs N)` |
| `(ask through STEP)` | `(through (by RECAST STEP... (same yes\|no\|contract) \| (refused REASON))...)`. `contract` means that another implementation runs, proved to meet the old one's contract |
| `(ask cites)` | `(cites PACKAGE...)`: what the selection rests on |
| `(ask entries)` | `(entries NAME...)`: every entry that the plan or its proof uses |
| `(ask revoked)` | `(revoked NAME...)` |
| `(ask check)` | `(check (params ...) (needs NEED...) (ensures NEED...)?)` |
| `(ask domain ATOM...)` | `(domain (choice (PARAMETER VALUE)...)... (symbolic ATOM...) (loose PARAMETER...) (fails NEED...)? (shown N of M) (more RULE...)? (ranges ATOM (by ...)...)... (tied ATOM...)? ELIGIBLE)` |
| `(ask buildable)` | `(buildable yes\|no\|unknown)`: whether any choice of the implementations in the library realizes the program as it stands, with what the problem ensures. `plan` tries the defaults alone and leaves aside what is ensured, and `unknown` means that 256 choices did not settle it |
| `(ask plan)` | `(plan (let NAME (IMPL ARGUMENT...))... (let NAME (function ARGUMENT... (let ...)... (result NAME)))... (result NAME) (idle SITE)... (unfolded N))` |
| `(ask realize NAME)` | `(realize NAME (packages ...) (program yes\|no) (output untold)?)`: `untold` says that nothing is proved about what the program writes. `(program no)` with a problem from bytes to bytes means that it has an assumption: a caller in Rattle proves it, and nobody does for what comes in on the command line |
| `(ask emit NAME FILE)` | The text of `source`, `proofs`, `program_source` or `program_proofs` |
| `(ask canon PACKAGE)` | The package's entry in canonical form |
| `(ask statements PACKAGE)` | `(states NAME ((SORT...) (PREMISE...) CONCLUSION))...` and then `(brings statements\|more)`: each conclusion by itself, with its binders numbered as they appear and its premises sorted. `more` means that the package holds other declarations too |
| `(ask admit PACKAGE BESIDE...)` | `(admit PACKAGE (mean\|know\|impl\|recast NAME new\|known\|name\|covered\|vacuous\|circular\|unmeasured\|unshown REASON)... (decided by joins\|splits\|retires...\|nothing) (verdict eligible\|case\|review))` |
| `(ask closure PACKAGE)` | `(closure PACKAGE...)`: what it uses, in the order to build, and itself last |
| `(ask bound PACKAGE FILE)` | The text of `source`, `specs` or `proofs` of the package's binding crate |

An offer names what applies and where.

```
(offer SITE (rewrite RULE INDEX forth|back) | (fact RULE INDEX ARGUMENT) | (impl IMPL)
  (binds (BINDER TERM)...)
  (opens BINDER...)
  (needs (proved|refuted|unproved|unfinished|waiting ATOM)...)
  (finds (BINDER TERM)...)
  (not-known-to-end)
  (status ready|blocked|unproved|waiting))
```

A fact that fits a place in several of its arguments with the same values is one
offer, with the first such ARGUMENT.

`unfinished` means that the search for a premise stopped at its limit of 1,024
goals, so it is not known whether a derivation exists within the depth. The status
is then `unproved`. The limit counts goals and not time, so a reply is the same on
every machine.

`binds` is what the site determines. `opens` lists the binders it leaves free.
`not-known-to-end` appears on an implementation that a total program cannot use.
`finds` appears when the engine found values for them that prove every premise.
It looks for them among facts, and a step without values takes the same ones.
They are the first way that there is. `(ways more (ask ways SITE WAY))` says that other values give another result, and that question lists
each, as `(ways SITE WAY (finds (BINDER TERM)...)... (stopped budget)?)`, the first way first. Values that only the premises see make no
way of their own. `(ways unknown ...)` says that the look for a second way stopped at its limit. Only `offers SITE` looks for one. `offers`
without a site shows the first way and does not say whether there are others, since looking costs more the larger the library is.
`(gives (BINDER TERM)...)` stands in its place when a statement with binders and without conditions gives the values. The offer is ready
with them, and a step takes them only if you put them behind it, as in `(rewrite SITE RULE INDEX forth (BINDER TERM)...)`. A step
without them opens the binders, so that a log means the same whatever the library has gained.
Asked about one site, `offers` also takes values from a statement with conditions if facts settle them, trying at most 16 such statements for
a premise and 64 steps for each, and going from what one of them gives to the next, at most four times. Without a site it leaves the premise open. `enable` shows every statement that gives it, with the same `gives` and what it needs.
`(behind NAME...)` says which shared values stand by their names in the premises that are not proved. What such a premise says may well be
provable from what the value is made of. It appears only under `written`. A step refused for such a premise says it too, as in `(refused 2 (unproved (P a)) (behind a))`:
a larger `written` may help there, and nothing else about the refusal says so.

A `fact` is a statement one of whose conclusions speaks of the term at the site.
It changes nothing and tells a searcher what is known there.

`ELIGIBLE` is `(eligible K of N WORD)`: `K` of the `N` choices that remain are
proved to satisfy the atoms.

| Word | Means |
| --- | --- |
| `guaranteed`, `possible`, `excluded` | All of the choices satisfy them, some do, or none can. |
| `unproved` | None is proved to, and a later contribution may change that. |
| `listed` | The count is over the choices listed, and the statements under `more` may give others. |

When the choices cannot be listed, or an atom speaks of a parameter that nothing
limits, it is `(eligible symbolic WORD)`. `guaranteed` means that the atoms follow
from the conditions that are there, `excluded` that together with them they are
contradictory, `empty` that the conditions already contradict each other, and
`unresolved` that no derivation of any of these was found. `domain` has a `(more RULE...)` when statements
with binders could give further values.

An equation with a bare name on one side fits every site from that side, and a
statement about bare names alone speaks of every term. `offers` lists those once, under `(everywhere WAY...)`. Asked about one site it only counts those whose sort
fits there, as `(everywhere N (ask everywhere SITE))`, since their number grows with the library and not with the program. That question lists them, and `enable` answers for one of
them at a site. `class` follows equations through at most `forms` forms.
Asked about one site, `offers` also counts the facts about each number below it, as `(about SITE N (ask offers SITE))`, since every package that
names a number adds to them. A number that an open binder needs is in `finds` of the offer that opens it.
`candidates DEPTH` and `parts` leave out a statement that a recast without conditions replaces, if one of those that replace it gives the
same from the same premises and no deeper. Otherwise both are searched, so a more general statement never takes a choice away.
`(exhausted yes)` says that there are no others, and `(exhausted no)` that there
may be.

`(ask log)` writes the steps so far as a `log`, with the values that the engine
chose spelled out, so that a later library cannot choose others. An `assume` or a
`withdraw` speaks of the inputs, and belongs to the branch it was made on.

An atom `(same PARAMETER VALUE)` gives the parameter that value. Once every parameter has one, `domain` decides the
point: it is the one choice if all premises hold, and otherwise `fails` names those that do not and nothing is listed. The word is then
`possible`, `excluded` or `unproved`. `ranges` stands beside `more`. For each premise that a statement with binders could give, it lists those
statements and what each needs, as `sufficient` does. `tied` lists the comparisons that have to hold beside them, such as `(le lo hi)` between two
parameters. A value for each `ranges` line by one of its statements, with all of `tied` and `symbolic`, is an allowed point, so a search can draw
values itself.

`domain` solves the premises that wait on parameters, jointly. `symbolic` lists
conditions it could not use to enumerate, and `loose` lists parameters that no
premise generates values for. `shown` is cut off at the request's `budget`.

`plan`, `realize` and `emit` reply `(unmet REASON)` when the selection cannot run
yet. The reason is the first of: an unbound parameter, an unproved or refuted
premise, or a site with no implementation. `(undeclared NAME)` means that no package in
the request declares this name, so it is misspelt or its package is missing.

A request that cannot be read gets `(error WORDS)`.

## How a command ends

`evolve admit`, `beside`, `take`, `build` and `kept` exit with 0 if they did what was asked, and with 1 if a package is refused or the command can't be carried out. They exit with 75 if nothing
could be decided: a file couldn't be written, mostly because the disk is full, or one of Lean's processes was ended from outside, for lack of memory for example. That says nothing about any package: ask again, but only a few times. A proof can end its own process as if it had been killed, and that looks the same from here. What was proved before still counts. Never record a claim as refused for a 75.

## Limits

| Limit | Bounds | Default |
| --- | --- | --- |
| `depth` | How many statements a derivation of one premise may nest | 6 |
| `budget` | How many joint choices `domain` lists | 64 |
| `forms` | How many equal forms of a term `admit` explores | 64 |
| `boards` | For how many states a session remembers everything that fits. It changes no answer but the count after `scanned` | 4 |
| `parts` | For how many single sites a session remembers what fits, likewise | 64 |

`written N` is given before the problem. A shared value with more than N parts then stands by its name wherever a value is written out, so
that a program whose values double from one to the next stays small. 0, the default, writes everything out. A step that would need such a
value in full is refused with `(stands-by-name NAME (limits (written 0)))`, and so are `plan`, `realize` and `emit`. A log belongs to the
N it was made under: keep the two together. Under another N each value still means the same, but a step can be refused, and `share` can find
other equal places, so that a later step changes fewer or more of them. A value that depends on an open parameter is always written out, up to 65,536 parts.
A step that opens a parameter in a larger one is refused the same way: give the parameter's value along with the step.
