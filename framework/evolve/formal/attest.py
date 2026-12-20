import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..library.data import canonical, digest, identity, require
from .rattle import REVISION, build
from .refinement import emit

PRELUDE = "from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n"
BATCH = 32


def certify(catalog, selected, output, files, *, admission=None):
    keys = sorted(selected)
    require(keys, "No binding selected for machine verification")
    entries = []
    for index, start in enumerate(range(0, len(keys), BATCH)):
        group = keys[start : start + BATCH]
        code, atoms = emit(catalog, group, admission=admission)
        exe, receipt = build(code, PRELUDE)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bindings"
            path.write_bytes(exe)
            path.chmod(0o500)
            run = subprocess.run([path], env={}, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            require(
                run.returncode == 0 and not run.stderr and not run.stdout, "Rattle binding exercise failed"
            )
        parts = {"rt": code.encode(), "antt": PRELUDE.encode(), "json": canonical(atoms), "verdict": exe}
        for ext, blob in parts.items():
            name = f"Binding{index}.{ext}"
            files[name] = digest(blob)
            if output is not None:
                (output / name).write_bytes(blob)
        if admission is not None:
            receipt["admission"] = identity([catalog.id, admission])
        entries.append(dict(**receipt, keys=group, symbols=identity(atoms)))
    return entries


def verify(receipt, sdk=None):
    batches = receipt["antt"]
    require(
        batches and [k for row in batches for k in row["keys"]] == receipt["checked"],
        "Wrong native proof scope",
    )
    for index, row in enumerate(batches):
        require(
            row["revision"] == REVISION and row["proof"] == digest(PRELUDE.encode()),
            "Unrecognized proof basis",
        )
        if "admission" in receipt:
            require(
                row.get("admission") == identity([receipt["snapshot"], receipt["admission"]]),
                "Wrong native gain evidence",
            )
        else:
            require("admission" not in row, "Missing admission statement")
        if sdk:
            require(row["sdk"] == sdk, "Binding verified using a different kit")
        for ext, key in (("rt", "source"), ("antt", "proof"), ("json", "symbols"), ("verdict", "binary")):
            require(receipt["files"][f"Binding{index}.{ext}"] == row[key], "Damaged native receipt")


def execution(proof, reference):
    programs = proof.get("programs", {})
    if not programs:
        require("programs_id" not in proof and "programs" not in reference, "Unexpected program release")
        return
    used = reference.get("programs", {})
    require(
        used.get("release") == proof.get("programs_id") == identity(programs),
        "Exercise and proof require identical programs",
    )
    counts = used.get("by_program", {})
    require(counts.keys() == programs.keys(), "Incomplete program execution evidence")
    for key, record in programs.items():
        row = counts[key]
        require(
            type(row.get("witnesses")) is int
            and row["witnesses"] == len(record["witnesses"])
            and row["witnesses"] > 0,
            "Not all program witnesses were executed",
        )
        require(
            type(row.get("executions")) is int and row["executions"] > 0,
            f"No serving evidence for program {key}",
        )
    for field in ("executions", "witnesses"):
        require(used.get(field) == sum(row[field] for row in counts.values()), "Execution totals disagree")
