import tempfile
import unittest
from pathlib import Path

from tests import fixture
from tests.test_library import fixed
from verified_serving.library import PIPELINE, Conflict, Invalid, Store
from verified_serving.providers.space import builtin


class Discovery(unittest.TestCase):
    def test_atomic_index_and_pinned_reader(self):
        with tempfile.TemporaryDirectory() as d:
            catalog = fixture.original()
            store = Store(Path(d) / "store.sqlite")
            initial = store.publish(
                [catalog.objects[key] for key in catalog.families], expected=store.empty.id
            )
            with store.discover(initial.id) as reader:
                query = dict(start=1, facts=["assigned"])
                self.assertEqual(len(list(reader.match(PIPELINE, **query))), 4)
                self.assertEqual(reader.inspect("prefill.fixed"), initial.inspect("prefill.fixed"))
                after = store.publish(
                    [catalog.objects[key] for key in catalog.relations], expected=initial.id
                )
                self.assertEqual(len(list(reader.match(PIPELINE, **query))), 4)
                self.assertEqual(reader.inspect("prefill.fixed"), initial.inspect("prefill.fixed"))
                with store.discover(after.id) as fresh:
                    for entry in after.families:
                        self.assertEqual(fresh.inspect(entry), after.inspect(entry))
                    self.assertEqual(len(list(fresh.match(PIPELINE, **query))), 2)
            with self.assertRaises(Conflict), store.discover(initial.id):
                self.fail("Stale snapshot opened")
            store.rebuild()
            with store.discover() as fresh:
                self.assertEqual(
                    list(fresh.match(PIPELINE, **query)),
                    [o.describe() for o in catalog.search().match(PIPELINE, **query)],
                )

    def test_skew_and_stale_links(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "discovery.sqlite")
            entries = [fixed(f"n{i}", i + 200, requires=["cuda"] if i else ["cpu"]) for i in range(80)]
            lib = store.publish(entries, expected=store.empty.id)
            with store.discover() as pinned:
                for facts in [(), ("assigned",), ("assigned", "cpu"), ("assigned", "cuda")]:
                    for pending in [True, False]:
                        options = dict(facts=facts, pending=pending, limit=10)
                        want = [o.describe() for o in lib.search().match(["prefill"], **options)]
                        self.assertEqual(list(pinned.match(["prefill"], **options)), want)
            db = store.connection()
            with db:
                db.execute("UPDATE objects SET body=? WHERE key=?", (b"{}", lib.family("n0").id))
            db.close()
            with store.discover() as pinned:
                with self.assertRaisesRegex(Invalid, "Corrupt"):
                    pinned.inspect("n0")
                self.assertEqual(pinned.inspect("n1"), lib.inspect("n1"))

    def test_new_parameter_immediately_visible(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "test.sqlite")
            store.publish(
                [fixed("new", "$k", parameters={"k": dict(min=1, max=16, default=5)})],
                expected=store.empty.id,
            )
            with store.discover() as view:
                result = list(view.match(["prefill"], facts=["assigned"]))
            self.assertEqual(result[0]["parameters"]["k"]["default"], 5)

    def test_provider_binds_through_same_interface(self):
        program = builtin("reference")
        catalog = program.catalog()
        offer = next(catalog.search().match(["bind"]))
        self.assertIn("width", offer.describe()["parameters"])
        with self.assertRaises(Invalid):
            offer.bind({"drafter": "suffix", "width": 0})
        binding = offer.bind({"drafter": "suffix", "width": 8})
        model = program.realize(catalog, binding)
        self.assertEqual(model.width, 8)
        for name in ("tiny-scan", "tiny-llama"):
            domain = builtin(name, devices=("cpu", "cuda")).catalog().family(name).domain
            self.assertIn("cuda", domain.parameters["device"].values)
