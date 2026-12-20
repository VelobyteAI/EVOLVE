import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..library.data import canonical, digest, identity, reference, require
from . import composition
from .binding import materialize
from .rattle import REVISION, build
from .refinement import emit

PRELUDE = "from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n"
BATCH = 32
FILES = {"rt": "source", "antt": "proof", "json": "symbols", "verdict": "binary"}


def _build(code, atoms, name, files, output):
    exe, receipt = build(code, PRELUDE)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "bindings"
        path.write_bytes(exe)
        path.chmod(0o500)
        run = subprocess.run([path], env={}, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        require(run.returncode == 0 and not run.stderr and not run.stdout, "Rattle binding exercise failed")
    parts = {"rt": code.encode(), "antt": PRELUDE.encode(), "json": canonical(atoms), "verdict": exe}
    for ext, blob in parts.items():
        label = f"{name}.{ext}"
        files[label] = digest(blob)
        if output is not None:
            (output / label).write_bytes(blob)
    return dict(**receipt, symbols=identity(atoms), composition=composition.law())


def certify(catalog, selected, output, files, *, admission=None):
    keys = sorted(selected)
    require(keys, "No binding selected for machine verification")
    entries = []
    for index, start in enumerate(range(0, len(keys), BATCH)):
        group = keys[start : start + BATCH]
        code, atoms = emit(catalog, group, admission=admission)
        receipt = _build(code, atoms, f"Binding{index}", files, output)
        if admission is not None:
            receipt["admission"] = identity([catalog.id, admission])
        entries.append(dict(**receipt, keys=group))
    return entries


def installation(catalog, binding, receipt, output):
    description, groups = materialize(catalog, *binding)
    _programs(receipt, description)
    receipt["installation"] = description
    receipt["realizations"] = [
        _build(code, table, f"Selection{i}", receipt["files"], output)
        for i, (code, table) in enumerate(groups)
    ]
    if output is not None:
        for key in description["programs"]:
            record = receipt["programs"][key]
            for suffix, field in (("", "binary"), (".rt", "source"), (".antt", "proof")):
                name = "rattle/" + key[7:] + suffix
                require(digest((output / name).read_bytes()) == record[field], "Unbound program artifact")
                receipt["files"][name] = record[field]


def _programs(receipt, description):
    records = receipt.get("programs", {})
    for key, binary in description["programs"].items():
        require(
            key in records and records[key]["binary"] == binary,
            "Selected program differs from its verified executable",
        )


def verify_plan(receipt, catalog, plan, contexts, execution, binaries=None):
    expected, groups = materialize(catalog, plan, contexts, execution, binaries)
    require(receipt.get("installation") == expected, "Wrong installation proof")
    _programs(receipt, expected)
    require(len(receipt["realizations"]) == len(groups), "Wrong realization count")
    for row, (code, table) in zip(receipt["realizations"], groups, strict=True):
        require(
            row["source"] == digest(code.encode()) and row["symbols"] == identity(table),
            "Wrong concrete proof statement",
        )


def _verify_row(receipt, name, row, sdk):
    require(
        row["revision"] == REVISION
        and row["proof"] == digest(PRELUDE.encode())
        and row.get("composition") == composition.law(),
        "Unrecognized proof basis",
    )
    require(reference(row["sdk"]) == sdk, "Binding verified using a different kit")
    reference(row["theorem"])
    for ext, key in FILES.items():
        require(receipt["files"][f"{name}.{ext}"] == reference(row[key]), "Damaged native receipt")


def verify(receipt, sdk=None):
    batches = receipt["antt"]
    require(
        batches
        and all(row["keys"] for row in batches)
        and [k for row in batches for k in row["keys"]] == receipt["checked"],
        "Wrong native proof scope",
    )
    sdk = sdk or batches[0]["sdk"]
    for index, row in enumerate(batches):
        _verify_row(receipt, f"Binding{index}", row, sdk)
        if "admission" in receipt:
            require(
                row.get("admission") == identity([receipt["snapshot"], receipt["admission"]]),
                "Wrong native gain evidence",
            )
        else:
            require("admission" not in row, "Missing admission statement")
    programs = receipt.get("programs", {})
    if programs:
        require(receipt.get("programs_id") == identity(programs), "Unbound executable manifest")
        for row in programs.values():
            require(row["sdk"] == sdk and row["revision"] == REVISION, "Different executable proof kit")
            for key in ("source", "binary", "proof", "theorem", "definition"):
                reference(row[key])
    selection = receipt.get("installation")
    if selection is None:
        require("realizations" not in receipt, "Missing selection description")
        return
    require(
        "admission" not in receipt
        and selection["snapshot"] == receipt["snapshot"]
        and selection["basis"] == receipt["basis"],
        "Unbound selection",
    )
    require(receipt.get("realizations"), "Missing selection proof")
    _programs(receipt, selection)
    for index, row in enumerate(receipt["realizations"]):
        _verify_row(receipt, f"Selection{index}", row, sdk)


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
