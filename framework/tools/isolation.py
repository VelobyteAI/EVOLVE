import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile

from evolve.gate import preflight
from evolve.library.data import Invalid, reference, require

MAX_REPORT = 16 << 20
LIMITS = (
    "--cpu=1200",
    "--as=17179869184",
    "--nproc=256",
    "--stack=33554432",
    "--fsize=67108864",
    "--nofile=1024",
    "--core=0",
)


def bindings(directory):
    lean = shutil.which("lean")
    require(lean, "Missing Lean installation")
    repository = Path(directory).resolve(strict=True)
    return {
        "/usr": Path("/usr"),
        "/proof/lean": Path(lean).resolve(strict=True).parents[1],
        "/proof/sdk": Path(os.environ["EVOLVE_RATTLE_SDK"]),
        "/proof/controller": Path(os.environ["EVOLVE_PROOF_CONTROLLER"]),
        "/work/framework": Path(__file__).resolve().parents[1],
        "/work/.git/HEAD": repository / ".git/HEAD",
        "/work/.git/objects": repository / ".git/objects",
    }


def command(directory, base, candidate):
    environment = {
        "PATH": "/proof/lean/bin:/usr/bin:/bin",
        "HOME": "/tmp/home",
        "TMPDIR": "/tmp",
        "LANG": "C.UTF-8",
        "PYTHONPATH": "/work/framework",
        "EVOLVE_RATTLE_SDK": "/proof/sdk",
        "EVOLVE_PROOF_CONTROLLER": "/proof/controller",
    }
    for key in ("EVOLVE_RATTLE_SDK_ID", "EVOLVE_PROOF_CONTROLLER_ID", "EVOLVE_PROOF_KIT_ID"):
        environment[key] = reference(os.environ[key])
    args = [
        "/usr/bin/bwrap",
        "--clearenv",
        "--die-with-parent",
        "--new-session",
        "--unshare-all",
        "--unshare-user",
        "--disable-userns",
        "--cap-drop",
        "ALL",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/bin",
        "/bin",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--size",
        str(1 << 30),
        "--tmpfs",
        "/tmp",
        "--dir",
        "/tmp/home",
        "--dir",
        "/work/.git/refs",
    ]
    for destination, path in bindings(directory).items():
        args.extend(("--ro-bind", str(path.resolve(strict=True)), destination))
    for key, value in environment.items():
        args.extend(("--setenv", key, value))
    return [
        *args,
        "--chdir",
        "/work",
        "--remount-ro",
        "/",
        "--",
        "/usr/bin/prlimit",
        *LIMITS,
        "--",
        "/usr/bin/python3",
        "-B",
        "-P",
        "-s",
        "-m",
        "evolve.gate",
        "--reference-test",
        "--base",
        base,
        "--candidate",
        candidate,
    ]


def evaluate(directory, base, candidate):
    expected = preflight(directory, base, candidate)
    expected["decision"] = "library-pass"
    with TemporaryFile() as out, TemporaryFile() as err:
        finished = subprocess.run(
            command(directory, base, candidate),
            env={},
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            timeout=3600,
        )
        if finished.returncode:
            err.seek(0)
            reason = err.read(4096).decode(errors="replace")
            raise Invalid(f"Isolated verification failed {finished.returncode} {reason!r}")
        require(0 < out.tell() <= MAX_REPORT, "Invalid gate report size")
        out.seek(0)
        result = json.load(out)
    require(isinstance(result, dict), "Missing gate record")
    require(all(result.get(k) == v for k, v in expected.items()), "Isolated checks disagree with preflight")
    return result


if __name__ == "__main__":
    _, base, candidate = sys.argv
    print(json.dumps(evaluate(".", base, candidate), sort_keys=True))
