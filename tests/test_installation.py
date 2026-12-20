import tempfile
import unittest
from pathlib import Path

from tests import fixture
from verified_serving.library import PIPELINE, Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import Fleet
from verified_serving.runtime.installation import inspect_pin, load, pin, refine, reopen


class InstallationTests(unittest.IsolatedAsyncioTestCase):
    async def test_launch_settings_are_part_of_a_pin(self):
        from verified_serving.runtime.fleet import default_plan

        catalog = Catalog.bundled()
        plan = default_plan(catalog)
        providers = [Reference()]
        with tempfile.TemporaryDirectory() as d:
            key = pin(d, catalog, plan, providers, private=True, max_requests=8)
            self.assertNotEqual(key, pin(d, catalog, plan, providers, private=False, max_requests=8))
            self.assertNotEqual(key, pin(d, catalog, plan, providers, private=True, max_requests=7))
            with self.assertRaisesRegex(Invalid, "permission"):
                load(d, key, providers, max_requests=8)
            with self.assertRaisesRegex(Invalid, "Request limit"):
                load(d, key, providers, private=True)
            async with reopen(d, key, providers, private=True, max_requests=8) as engine:
                self.assertEqual(engine.max_requests, 8)
            with self.assertRaisesRegex(Invalid, "Incompatible replica"):
                pin(d, catalog, plan, [Reference(), Reference(context=64)])
            with self.assertRaisesRegex(Invalid, "own provider"):
                pin(d, catalog, plan, providers * 2)

    async def test_original_receipt_and_refinement(self):
        current = fixture.original()
        old = Catalog.empty().extend([current.objects[key] for key in current.families])
        search = old.search()
        workers = [Reference()]
        plan = search.compose(
            PIPELINE,
            [search.choice(name) for name in ("placement", "prefill.fixed", "local", "generation")],
            context=["cpu"],
        )
        with tempfile.TemporaryDirectory() as d:
            key = pin(d, old, plan, workers)
            self.assertEqual(key, pin(d, old, plan, workers))
            async with Fleet(old, workers, plan) as fleet:
                expected = await fleet.generate([1, 2], limit=12)
            async with reopen(d, key, [Reference()]) as restored:
                self.assertEqual(plan.id, restored.plan.id)
                self.assertEqual(expected, await restored.generate([1, 2], limit=12))
                newer = refine(current, restored.plan, context=["cpu"])
                self.assertNotEqual(newer.id, plan.id)
                self.assertEqual(newer.calls, plan.calls)
                self.assertEqual(newer.choices[1].parameters, {"blocks": 8, "choice": "direct"})
                self.assertEqual(newer.choices[1].entry, current.family("prefill.blocks").id)
            with self.assertRaisesRegex(Invalid, "Provider"):
                load(d, key, [Reference(drafter="repeat")])
            artifact = Path(d, "objects", inspect_pin(d, key)["artifact"][7:])
            artifact.rename(artifact.with_suffix(".missing"))
            with self.assertRaisesRegex(Invalid, "unavailable"):
                load(d, key, workers)
            artifact.write_bytes(b"x")
            with self.assertRaisesRegex(Invalid, "integrity"):
                load(d, key, workers)
