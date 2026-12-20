import argparse
import base64
import csv
import hashlib
import io
import os
import platform
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from evolve.library.data import canonical, digest, require

from .proof_kit import prepare


def combine(plain, output, folder, expected):
    require(
        platform.system() == "Linux" and platform.machine() == "x86_64",
        "Build on the qualified host architecture",
    )
    approved = prepare(folder, expected)
    binary = (folder / "controller").read_bytes()
    require(digest(binary) == approved["EVOLVE_PROOF_CONTROLLER_ID"], "Controller changed after validation")
    require(plain.name.endswith("-py3-none-any.whl"), "Expected the portable EVOLVE wheel")
    with ZipFile(plain) as source:
        parts = {i: source.read(i) for i in source.namelist()}
    (metadata,) = [i for i in parts if i.endswith(".dist-info/WHEEL")]
    base = metadata.removesuffix("WHEEL")
    del parts[base + "RECORD"]
    require(b"Tag: py3-none-any" in parts[metadata], "Wrong input architecture")
    parts[metadata] = (
        parts[metadata]
        .replace(b"py3-none-any", b"py3-none-linux_x86_64")
        .replace(b"Root-Is-Purelib: true", b"Root-Is-Purelib: false")
    )
    parts["evolve/native/controller"] = binary
    parts["evolve/native/kit.json"] = (folder / "kit.json").read_bytes()
    parts["evolve/native/release.json"] = canonical(dict(kit=expected, controller=digest(binary)))
    rows = io.StringIO()
    record = csv.writer(rows, lineterminator="\n")
    for path, body in sorted(parts.items()):
        value = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode().rstrip("=")
        record.writerow([path, "sha256=" + value, len(body)])
    record.writerow([base + "RECORD", "", ""])
    parts[base + "RECORD"] = rows.getvalue().encode()
    output.mkdir(parents=True, exist_ok=True)
    result = output / plain.name.replace("-any.whl", "-linux_x86_64.whl")
    with ZipFile(result, "x", compression=ZIP_DEFLATED) as target:
        for name, body in sorted(parts.items()):
            info = ZipInfo(name)
            info.external_attr = (0o100755 if name == "evolve/native/controller" else 0o100644) << 16
            target.writestr(info, body, compress_type=ZIP_DEFLATED, compresslevel=9)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("wheel", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--kit", type=Path, default=os.getenv("EVOLVE_KIT_DIR"))
    p.add_argument("--expected", default=os.getenv("EVOLVE_KIT_ID"))
    args = p.parse_args()
    require(args.kit and args.expected, "Supply an approved EVOLVE proof kit and digest")
    result = combine(args.wheel, args.out, args.kit, args.expected)
    print(result, digest(result.read_bytes()))


if __name__ == "__main__":
    main()
