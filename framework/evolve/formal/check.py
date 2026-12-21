import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..library.data import BudgetExceeded, Invalid, canonical, digest, identity, require
from .emit import script
from .rattle import compile_set, programs

ROOT = Path(__file__).parent
LEAN_VERSION = "4.19.0"
OPTIONS = ("-j2", "-t0", "-DmaxHeartbeats=400000", "-DwarningAsError=true")
SHARD = 128
KERNEL = ("Serving.lean", "Trace.lean", "Index.lean", "Context.lean", "Program.lean")


def _blocks(catalog, selected, *, split):
    try:
        yield script(catalog, selected)
    except BudgetExceeded:
        if not split or len(selected) <= 1:
            raise
        middle = len(selected) // 2
        yield from _blocks(catalog, selected[:middle], split=True)
        yield from _blocks(catalog, selected[middle:], split=True)


def _sources(catalog, selected, include_kernel, *, split, admission):
    if include_kernel:
        for name in KERNEL:
            yield name, (ROOT / name).read_text(), 0
    if admission is not None:
        from . import gains

        text, count = gains.script(catalog, selected, *admission)
        yield "Gains.lean", text, count
    serial = 0
    for i in range(0, max(1, len(selected)), SHARD):
        for code, count in _blocks(catalog, selected[i : i + SHARD], split=split):
            yield "Bindings.lean" if not serial else f"Bindings{serial}.lean", code, count
            serial += 1


def _run(lean, args, temp, timeout):
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(temp),
        "TMPDIR": str(temp),
        "ELAN_TOOLCHAIN": f"leanprover/lean4:v{LEAN_VERSION}",
    }
    with tempfile.TemporaryFile() as out:
        try:
            result = subprocess.run(
                [lean, *args],
                cwd=temp,
                stdout=out,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise Invalid("Formal verification timed out") from exc
        out.seek(0)
        output = out.read(4096).decode("utf-8", errors="replace")
    if result.returncode != 0:
        raise Invalid("Lean verification failed\n" + output)
    return output.strip()


def check(
    catalog,
    keys=None,
    *,
    lean="lean",
    timeout=90,
    include_kernel=True,
    output=None,
    admission=None,
    machine=False,
    binding=None,
):
    require(
        binding is None or (machine and include_kernel and keys is None and admission is None),
        "Installations require a complete machine proof",
    )
    lean = shutil.which(lean)
    require(lean, f"Install Lean {LEAN_VERSION} to run formal verification")
    selected = sorted(catalog.objects if keys is None else keys)
    require(
        len(set(selected)) == len(selected) and set(selected) <= catalog.objects.keys(),
        "Invalid proof selection",
    )
    if output is not None:
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
    compiled = programs(catalog, selected)
    native = compile_set(compiled, output / "rattle" if output else None) if compiled else None
    files, count = {}, 0
    with tempfile.TemporaryDirectory() as d:
        version = _run(lean, ["--version"], d, timeout)
        require(version.startswith("Lean (version " + LEAN_VERSION + ","), "Wrong Lean toolchain")
        for name, code, n in _sources(
            catalog, selected, include_kernel, split=keys is None, admission=admission
        ):
            source = Path(d) / name
            source.write_text(code)
            if output is not None:
                (output / name).write_text(code)
            answer = _run(lean, [*OPTIONS, name], d, timeout)
            require(not answer, f"Unexpected Lean diagnostics: {answer[:500]}")
            count += n
            files[name] = digest(code.encode())
            source.unlink()
    receipt = dict(
        snapshot=catalog.id,
        basis=catalog.basis.id,
        toolchain=version,
        options=list(OPTIONS),
        obligations=count,
        checked=selected,
        files=files,
    )
    if native:
        receipt["programs"] = native
        receipt["programs_id"] = identity(native)
    if admission is not None:
        previous, gains = admission
        receipt["admission"] = {"previous": previous, "gains": gains}
    if machine:
        from .attest import certify, installation, verify

        receipt["antt"] = certify(catalog, selected, output, files, admission=receipt.get("admission"))
        if binding is not None:
            installation(catalog, binding, receipt, output)
        verify(receipt)
    if output is not None:
        (output / "receipt.json").write_bytes(canonical(receipt) + b"\n")
    return receipt
