"""Fixed acceptance vectors. Production checks also run on the full evolving snapshot."""

from pathlib import Path

from verified_serving.library import Catalog
from verified_serving.library.manifest import read_package

ORIGINAL = (
    "154f4bf0e2561597433a728d8551d995668c30a0c7b6ad6ae91e5b0e08896f32",
    "4e2ddf4d066afe170c92b5cc89037d1ba8af0e9a7ad76e324c54c27e19df7b22",
    "4faae1b177e48710062a51d23402bca4623fc0c8b3a343c6a91a6c4c521f3f7a",
    "5d22c3076f5eabaa87483259d1419879e367a815d988578d6641bf38c1e965de",
    "6ee635474380fae23eda08b9f32f66e104ede9411eb62192b3fdad85fb5c50e6",
    "93712548a458bdc6f23be43bbd4806ada5c14484104613eceadaeb2a9eea87d0",
    "c1d2add47e76d3a0472eea03f33924ab2680f9c78719c686cdd5f2e464a3ccae",
    "c6897a4de7291f3a713613715ca1fb597936cdd4759499f47b883a5362a2a71b",
    "cc2b0931461d22bc8d8b91e47cb9754101f3cabf39cc720cca8c17d0dc8ac0b1",
    "d103237840442aef16de874ed473e89188892d6b60b8b6833083482bf987bc29",
    "d33a605cfb64bf8e0ea8879c1a6e7b3f086aa79e5e13b1ce8c33f12943a59757",
    "f2b3cad8bb48085361793fa6d174dcf9752e20f2d51062f3fcada2ead674d7ca",
)


def original():
    root = Path(__file__).resolve().parents[1] / "verified_serving" / "contributions"
    return Catalog.empty().extend(read_package(root / (key + ".json")) for key in ORIGINAL)


def controller():
    """Exercise the real Rattle policy in integration runs that request it."""
    import os
    from contextlib import nullcontext

    from verified_serving.runtime.controller import Rattle

    path = os.environ.get("VS_CONTROLLER")
    return Rattle(path) if path else nullcontext(None)
