# Run the archive lookup example

Build from the repository root on x86-64 Linux. Supply the offline Rattle SDK
containing `release.json`, the source archive for Rattle revision
`3237c1496bb7566637d2bacf51c67d8c984d4e56`, and a new output path with an existing parent directory.
The launcher checks both inputs against its pins and uses Bash, jq, tar and
GNU core utilities. It installs the executable after Rattle checks the linked
program, including the standard input and output calls.

```sh
bash framework/entry/build.sh "$EVOLVE_SDK_DIR" "$EVOLVE_RATTLE_SOURCE" "$OUT"
bash framework/entry/build.sh "$EVOLVE_SDK_DIR" "$EVOLVE_RATTLE_SOURCE" "$OUT-candidate" "$KEY"
"$OUT/evolve" < commands.bin > replies.bin
```

Omit `KEY` to link the checked bootstrap `cell::session::process_stream`. Pass an
optional fourth argument `KEY` to link a single immutable candidate crate from
`library/implementations/KEY/` through the [protected connector](../connector/README.md).

The executable reads one finite binary stream to EOF. Each process starts
without a store. To continue in another process, save the archive payload
from a freeze reply and restore it. A successful lookup searches for the
target member's exact bytes starting at the selected zero-based position.

## Call the program

Both streams start with `52 54 4c 45 01`. The tables and byte literals use hexadecimal.
`B(x)` means a canonical unsigned base-128 little-endian length followed by
the bytes of x. A list starts with its item count encoded the same way.
`S(x)` means `01 B(x)` for inline data or `00` for the indicated session value.
Append commands without padding.

| Command bytes | Operation | Reply payload |
| --- | --- | --- |
| `01 S(archive)` | Restore an inline or last archive. Use `41 00` for an empty library. | Restored archive or empty on rejection |
| `02 B(offer)` | Admit against the current snapshot | Resulting archive, unchanged on rejection |
| `03` | Freeze | Current archive |
| `04 B(request)` | Query and obtain the descriptor | Page bytes |
| `05 01` or `05 00` | Select a conditional match, or allow a direct match if necessary | Selection bytes or empty |
| `06 S(selection) B(environment) S(input)` | Bind and execute, using the last selection or current archive for omitted values | Lookup result or empty on refusal |

Each reply is `opcode status B(payload)`. Status `01` means success, or a
complete page for a query. A query with status `00` can be partial or
invalid. Page prefixes `50 01`, `50 02` and `50 00` mean partial, complete and
invalid respectively. A bound lookup returns `02` and the one-based position
of the first match as a variable-length integer, or `01` for no match. Binding refusal yields `06 00 00`.
Check the status of each reply even when the process exits successfully.
A framing error ends the stream with `ff code 00` and a nonzero exit status.

## Supply the premise

The [lookup model](../../library/specs/Provider.antt) defines the canonical
encodings. An archive starts with `41` and a list of length-prefixed members.
An offer starts with `43`, the exact prior list, then the length-prefixed new
member. A direct member is `01 B(target)`. A conditional member starts with
`02`. Its seven length-prefixed fields, in order, are target, producer
member, producer parameter, output port, input port, statement and generation.
Admit the producer first. A successful admission prepends the new member.
Use the returned archive as the basis for the next offer.

A full query is `51 01 B(environment)`. Use the same environment when
binding. It starts with `45`, a maximum start position, a list of facts and
a list of available member and parameter pairs. A pair is `B(member) B(parameter)`.
Encode the start parameter as a canonical unsigned base-128 integer. This lookup
supports starts through 65,535. Each fact contains the
producer member, producer parameter, output port, consumer member, consumer
parameter, input port, statement and generation as length-prefixed fields.
The caller must establish the supplied facts and implementation availability. Binding checks the exact selection,
snapshot, environment, available pair and required premise.

After its two-byte prefix, a valid page carries `B(environment)` followed by a list of `B(member) B(flags)`
rows. In each row, the byte at the start index combines these bit masks.

| Bit | Meaning |
| --- | --- |
| `01` | Included in the page |
| `02` | Selectable |
| `04` | Requires a premise |
| `08` | Premise present |
| `10` | Premise missing |

Use the selection payload unchanged when binding. For example, a parameter
with flag `0f` is selectable. Withholding its premise changes the flag to
`15` and leaves the requirement discoverable.

Admission and restore clear the prior page and selection. A query replaces
the page. Selection reads that page and clears the saved selection if no
match exists. Binding always rechecks the supplied environment, including
when replaying a saved selection.
