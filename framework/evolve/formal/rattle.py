import hashlib
import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

from ..library.data import Invalid, canonical, digest, identity, reference, require
from .program import emit, examples

REVISION = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
OUT = Path("bazel-out/k8-fastbuild/bin")
STAGES = ("bodies", "theorem", "verdict")


def fingerprint(path):
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    return {
        p.relative_to(root).as_posix(): fingerprint(p)
        for sub in ("external", "bazel-out", "rattle")
        for p in sorted((root / sub).rglob("*") if sub != "rattle" else [root / sub])
        if p.is_file()
    }


@lru_cache(maxsize=2)
def _approved(path, pin):
    sdk = Path(path).resolve(strict=True)
    raw = (sdk / "release.json").read_bytes()
    require(digest(raw) == reference(pin), "Rattle release digest mismatch")
    release = json.loads(raw)
    require(
        release["revision"] == REVISION and release["files"] == inventory(sdk),
        "Incorrect or damaged Rattle release",
    )
    actions = release["actions"]
    require([row[0] for row in actions] == list(STAGES), "Incomplete program proof")
    for action in actions:
        require(action[1:3] == ["--crate-name", "candidate"], "Wrong program crate")
    require({"--whole-program", "--no-fallback", "-O3"} <= set(actions[-1]), "Full machine proof required")
    require(not any("axiom" in arg for row in actions for arg in row), "Unexpected assumptions")
    return sdk, actions


def _invoke(sdk, work, args):
    with TemporaryFile() as output:
        try:
            result = subprocess.run(
                [sdk / "rattle", *args],
                cwd=work,
                env={"HOME": str(work), "TMPDIR": str(work), "PATH": "/usr/bin:/bin"},
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=120,
            )
        except subprocess.TimeoutExpired as e:
            raise Invalid("Rattle verification timed out") from e
        output.seek(0)
        log = output.read(4096)
        if result.returncode or log:
            raise Invalid(
                "Rattle "
                + args[0]
                + " rejected the program\n"
                + log.decode("utf8", errors="replace")[:3000]
            )


def build(source, proof):
    path = os.environ.get("EVOLVE_RATTLE_SDK")
    pin = os.environ.get("EVOLVE_RATTLE_SDK_ID")
    require(path and pin, "Install and pin the Rattle SDK to verify native programs")
    return _build(path, pin, source, proof)


@lru_cache(maxsize=16)
def _build(path, pin, source, proof):
    sdk, actions = _approved(path, pin)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "candidate/src").mkdir(parents=True)
        (work / "candidate/proofs").mkdir()
        (work / "candidate/src/main.rt").write_text(source)
        (work / "candidate/proofs/Lib.antt").write_text(proof)
        dest = work / OUT / "candidate"
        dest.mkdir(parents=True)
        for rel in (Path("external"), OUT / "external"):
            (work / rel).symlink_to(sdk / rel, target_is_directory=True)
        for action in actions:
            _invoke(sdk, work, action)
        require(not list(dest.glob("*.axioms")), "Unapproved axiom")
        exe = (dest / "candidate.verdict").read_bytes()
        require(exe.startswith(b"\x7fELF") and len(exe) <= 4 << 20, "Unexpected verdict artifact")
        return exe, dict(
            revision=REVISION,
            sdk=pin,
            source=digest(source.encode()),
            proof=digest(proof.encode()),
            theorem=fingerprint(dest / "candidate.theorem"),
            binary=digest(exe),
        )


def programs(catalog, keys):
    found = {}
    pending = list(keys)
    seen = set()
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        if key in catalog.relations:
            edge = catalog.relations[key]
            pending.extend([edge.left, edge.right])
            continue
        family = catalog.family(key)
        pending.extend(family.dependencies)
        trial = catalog.get(key).get("trial")
        for call in family.calls:
            program = call.algorithm
            if program:
                _, tests = found.setdefault(program.id, (program, set()))
                if trial and trial["objective"] == "adaptive":
                    tests.update(examples(family, trial))
    return found


def compile_set(items, output=None):
    table = {}
    if output is not None:
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
    for key, (program, cases) in sorted(items.items()):
        tests = sorted(cases, key=lambda x: (x.inputs, x.result))
        source, proof = emit(program, tests)
        exe, receipt = build(source, proof)
        table[key] = dict(
            **receipt, definition=identity(emit(program)), witnesses=[[*x.inputs, x.result] for x in tests]
        )
        if output is not None:
            stem = output / key[7:]
            stem.with_suffix(".rt").write_text(source)
            stem.with_suffix(".antt").write_text(proof)
            stem.write_bytes(exe)
            stem.chmod(0o500)
    if output is not None:
        (output / "programs.json").write_bytes(canonical(table))
    return table


def controller_kit():
    return (
        os.environ.get("EVOLVE_PROOF_CONTROLLER"),
        os.environ.get("EVOLVE_PROOF_CONTROLLER_ID"),
        os.environ.get("EVOLVE_PROOF_KIT_ID"),
    )
