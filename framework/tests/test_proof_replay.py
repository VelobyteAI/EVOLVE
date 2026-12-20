import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evolve.formal import check as verifier
from evolve.library import Invalid
from evolve.library.data import digest
from evolve.providers.reference import Reference
from evolve.runtime import installation
from evolve.runtime.fleet import default_plan

from tests import fixture
from tests.test_cli import run


@unittest.skipUnless(shutil.which("lean"), "Install Lean to exercise proof preservation")
class Receipts(unittest.TestCase):
    def test_sharded_receipt_covers_each_record(self):
        catalog = fixture.original()
        with tempfile.TemporaryDirectory() as folder, patch.object(verifier, "SHARD", 5):
            output = Path(folder, "evidence")
            receipt = verifier.check(catalog, output=output)
            self.assertEqual(receipt["checked"], sorted(catalog.objects))
            self.assertEqual(sum(k.startswith("Bindings") for k in receipt["files"]), 3)
            self.assertEqual(json.loads((output / "receipt.json").read_text()), receipt)
            for name, key in receipt["files"].items():
                self.assertEqual(digest((output / name).read_bytes()), key)
            with self.assertRaises(FileExistsError):
                verifier.check(catalog, output=output)

    def test_receipt_replay_needs_exact_bytes(self):
        lib = fixture.original()
        plan = default_plan(lib)
        providers = [Reference()]
        with tempfile.TemporaryDirectory() as root:
            plain = installation.pin(root, lib, plan, providers)
            with self.assertRaisesRegex(Invalid, "no verified"):
                installation.load(root, plain, providers, require_proof=True)
            key = installation.pin(root, lib, plan, providers, prove=True)
            self.assertNotEqual(key, plain)
            manifest = installation.inspect_pin(root, key)
            receipt = installation.inspect_pin(root, manifest["library_proof"])
            with patch.object(
                verifier, "check", side_effect=AssertionError("reverification during startup")
            ):
                self.assertEqual(installation.load(root, key, providers, require_proof=True)[1].id, plan.id)
            for name in (
                "Index.lean",
                "Trace.lean",
                "Bindings.lean",
                "Binding0.rt",
                "Binding0.verdict",
                "Binding0.antt",
            ):
                with self.subTest(name=name):
                    source = Path(root, "objects", receipt["files"][name][7:])
                    moved = source.with_suffix(".unavailable")
                    source.rename(moved)
                    with self.assertRaisesRegex(Invalid, "unavailable"):
                        installation.load(root, key, providers)
                    moved.rename(source)

    def test_cli_replay_does_not_open_a_different_library(self):
        with tempfile.TemporaryDirectory() as root:
            selected = run("demo", "--install", root, "--require-library-proof", "--lock", "1.tokens")
            replay = run(
                "--packages",
                str(Path(root, "absent")),
                "demo",
                "--install",
                root,
                "--restore",
                selected["installation"],
                "--require-library-proof",
            )
            self.assertEqual(selected, replay)
            refined = run(
                "benchmark",
                "--install",
                root,
                "--restore",
                selected["installation"],
                "--refine",
                "--trials",
                "1",
            )
            self.assertEqual(refined["starting_installation"], selected["installation"])
            self.assertTrue(all(row["locks"] == [[1, "tokens"]] for row in refined["results"]))
