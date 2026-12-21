# Talk to the engine

The engine is one executable. It reads a request on standard input, writes one
reply on standard output and keeps nothing. `./evolve build` prints its path, and
`./evolve ask` writes the request for you from `library/`, a problem file and a
log file.

A request is a sequence of forms. Order does not matter.

```
(package NAME (use NAME...) DECLARATION...)   any number: the library
(problem FIELD...)                            at most one
(log STEP...)                                 at most one, and it needs a problem
(limits (depth N) (budget N) (forms N))       optional
(ask WORD ARGUMENT...)                        exactly one
```

Text is made of names, numbers and parentheses. A name is letters, digits and
underscores. A dot joins a package to one of its names, as in `text.fold`.

## Terms

A term is a name, a number below 2⁶⁴ or an application `(f a b)`, which means
`((f a) b)`. These names are built in:

| Name | Means |
| --- | --- |
| `Type`, `Prop` | The sort of sorts and the sort of statements |
| `Nat`, `Bytes` | Natural numbers and strings of bytes |
| `(fn A B)` | Functions from `A` to `B` |
| `(same a b)` | Equality |
| `(le a b)`, `(lt a b)` | Order on numbers |
| `add`, `mul`, `sub`, `div`, `mod` | Arithmetic on numbers. `sub` stops at zero |

The engine computes with these on closed numbers only, to decide a premise such
as `(le (mul 16 2) 32)`.

## Packages

```
(mean NAME (BINDER...) SORT)
(know NAME (BINDER...) (PREMISE...) (CONCLUSION...))
(impl NAME (BINDER...) (PREMISE...) TERM SORT)
```

A binder is `(NAME SORT)`. Inside a declaration a binder's name stands for any
term. A bare name that the package gives a `mean` is that package's own, and a
name of another package is written in full and needs the package under `use`.
`result`, `yield`, `hole`, `known`, a builtin's name and a name that starts with
`e_` cannot be declared or bound.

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

## Steps

```
(rewrite SITE RULE INDEX forth|back (BINDER TERM)...)
(bind PARAMETER TERM)
(restrict ATOM)
(pick SITE IMPL)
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

A premise that mentions no parameter has to be proved at once. One that mentions
a parameter is kept, and has to be proved once the parameter is bound.

The reply to any question about a log that cannot be replayed is
`(refused N REASON)`, where `N` is the step, counted from 1.

## Questions

| Request | Reply |
| --- | --- |
| `(ask state)` | `(state (inputs ...) (params ...) (wires ...) (yield ...) (moves N))` |
| `(ask sites)` | `(sites (site SITE TERM)...)` |
| `(ask offers)`, `(ask offers SITE)` | `(offers OFFER...)`, for every site or for the sites at and below one |
| `(ask sufficient ATOM)` | `(sufficient (by RULE INDEX (needs NEED...))...)` |
| `(ask check)` | `(check (params ...) (needs NEED...))` |
| `(ask domain)` | `(domain (choice (PARAMETER VALUE)...)... (symbolic ATOM...) (loose PARAMETER...) (shown N of M))` |
| `(ask plan)` | `(plan (let NAME (IMPL ARGUMENT...))... (result NAME) (unfolded N))` |
| `(ask realize NAME)` | `(realize NAME (packages ...) (program yes\|no))` |
| `(ask emit NAME FILE)` | The text of `source`, `proofs`, `program_source` or `program_proofs` |
| `(ask canon PACKAGE)` | The package's entry in canonical form |
| `(ask admit PACKAGE)` | `(admit PACKAGE (mean\|know\|impl NAME new\|known\|covered)... (verdict eligible\|review))` |
| `(ask closure PACKAGE)` | `(closure PACKAGE...)`: what it uses, in the order to build, and itself last |
| `(ask bound PACKAGE FILE)` | The text of `source`, `specs` or `proofs` of the package's binding crate |

An offer names what applies and where.

```
(offer SITE (rewrite RULE INDEX forth|back) | (fact RULE INDEX ARGUMENT) | (impl IMPL)
  (binds (BINDER TERM)...)
  (opens BINDER...)
  (needs (proved|refuted|unproved|waiting ATOM)...)
  (finds (BINDER TERM)...)
  (status ready|blocked|unproved|waiting))
```

`binds` is what the site determines. `opens` lists the binders it leaves free.
`finds` appears when the engine found values for them that prove every premise.
A `fact` is a statement one of whose conclusions speaks of the term at the site.
It changes nothing and tells a searcher what is known there.

`domain` solves the premises that wait on parameters, jointly. `symbolic` lists
conditions it could not use to enumerate, and `loose` lists parameters that no
premise generates values for. `shown` is cut off at the request's `budget`.

`plan`, `realize` and `emit` reply `(unmet REASON)` when the selection cannot run
yet. The reason is the first of: an unbound parameter, an unproved or refuted
premise, or a site with no implementation.

A request that cannot be read gets `(error WORDS)`.

## Limits

| Limit | Bounds | Default |
| --- | --- | --- |
| `depth` | How many statements a derivation of one premise may nest | 6 |
| `budget` | How many joint choices `domain` lists | 64 |
| `forms` | How many equal forms of a term `admit` explores | 64 |
