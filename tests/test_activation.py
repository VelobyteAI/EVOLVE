import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_library import fixed
from verified_serving.library import PIPELINE, Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime import installation, projection
from verified_serving.runtime.fleet import default_plan


class Activation(unittest.TestCase):
    def test_bound_closure_only(self):
        catalog = Catalog.bundled().extend(fixed(f"extra{i}", 8000 + i) for i in range(100))
        search = catalog.search()
        plan = search.compose(PIPELINE, [search.choice("coordinated")]).restrict([(1, "tokens")])
        with tempfile.TemporaryDirectory() as root:
            key = installation.pin(root, catalog, plan, [Reference()])
            with patch.object(
                installation, "read_stream", side_effect=AssertionError("reparsed the catalogue")
            ):
                pinned, active = installation.load(root, key, [Reference()], execution_only=True)
                self.assertEqual(active.describe(), plan.describe())
                self.assertEqual(pinned.id, catalog.id)
                self.assertLess(len(pinned.selection.objects), 10)
                self.assertEqual(projection.closure(catalog, plan), set(pinned.selection.objects))
                self.assertEqual(installation.reopen(root, key, [Reference()]).plan.id, plan.id)
            self.assertEqual(installation.load(root, key, [Reference()])[0].id, catalog.id)

    def test_inspect_without_a_model_or_current_catalogue(self):
        from tests.test_cli import run

        with tempfile.TemporaryDirectory() as root:
            pin = run("demo", "--install", root, "--drafter", "suffix", "--lock", "1.tokens")
            args = [
                "--packages",
                str(Path(root, "missing")),
                "inspect-installation",
                root,
                pin["installation"],
            ]
            with patch("verified_serving.cli.run.provider", side_effect=AssertionError("model execution")):
                found = run(*args)
                full = run(*args, "--full")
            self.assertEqual(found["plan"], pin["plan"])
            self.assertEqual(found["binding"]["locks"], [[1, "tokens"]])
            self.assertEqual(found["binding"]["snapshot"], pin["snapshot"])
            self.assertEqual(full["providers"][0]["executable"]["drafter"], "suffix")
            self.assertTrue(full["runtime_matches"])

    def test_offsets_are_checked_before_loading(self):
        catalog = Catalog.bundled()
        plan = default_plan(catalog)
        data, positions = projection.freeze(catalog, plan)
        altered = copy.deepcopy(positions)
        key = next(iter(altered))
        altered[key][0] += 1
        with self.assertRaisesRegex(Invalid, "boundary"):
            projection.activate(data, catalog.id, altered)
        x, y, *_ = positions
        altered[x] = positions[y]
        with self.assertRaisesRegex(Invalid, "Wrong package"):
            projection.activate(data, catalog.id, altered)
        with self.assertRaisesRegex(Invalid, "release"):
            projection.activate(data, Catalog.empty().id, positions)

    def test_damage_to_an_unselected_entry_disables_the_pin(self):
        catalog = Catalog.bundled().extend([fixed("spare", 7000)])
        plan = default_plan(catalog)
        with tempfile.TemporaryDirectory() as root:
            key = installation.pin(root, catalog, plan, [Reference()])
            receipt = installation.inspect_pin(root, key)
            self.assertNotIn(catalog.family("spare").id, receipt["positions"])
            archive = Path(root, "objects", receipt["library"][7:])
            data = archive.read_bytes()
            self.assertIn(b"spare", data)
            archive.write_bytes(data.replace(b"spare", b"other"))
            with self.assertRaisesRegex(Invalid, "integrity"):
                installation.reopen(root, key, [Reference()])
