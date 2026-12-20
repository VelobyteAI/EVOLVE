import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests import fixture
from verified_serving.library import (
    PIPELINE,
    Catalog,
    Conflict,
    Domain,
    Invalid,
    Store,
    export,
    identity,
    restore,
)
from verified_serving.library.data import BudgetExceeded, parse
from verified_serving.library.strategies import neighborhood


def fixed(name, tokens, mode="direct", **extra):
    return dict(
        kind="rewrite",
        name=name,
        match=["prefill"],
        plan=[dict(op="ingest", args=dict(tokens=tokens, mode=mode))],
        **extra,
    )


def coverage(a, b, **mapping):
    return dict(kind="specialize", left=identity(a), right=identity(b), map=mapping)


def source():
    return fixture.original()


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.catalog = source()
        self.search = self.catalog.search()
        self.a, self.b, self.c = [
            self.catalog.family("prefill." + suffix) for suffix in ["fixed", "tokens", "blocks"]
        ]

    def test_old_hash_and_new_default(self):
        resolved = self.catalog.resolve(self.a.id)
        self.assertEqual(dict(resolved.values), dict(blocks=8, choice="direct"))
        self.assertEqual(len(resolved.chain), 2)
        self.assertEqual(resolved.family, self.c)
        self.assertEqual(resolved.family.bind(resolved.values), self.a.bind())
        self.assertEqual(self.catalog.resolve(self.b.id).values["blocks"], 4)
        self.assertEqual(self.catalog.resolve(self.b.id, {"tokens": 1024}).values["blocks"], 16)
        self.assertEqual(self.catalog.resolve(self.c.id).values, dict(blocks=32, choice="fused"))
        with self.assertRaises(Invalid):
            self.catalog.resolve(self.b.id, {"tokens": 2048})

    def test_lock_and_refine(self):
        unlocked = self.search.refine(self.a.id)
        self.assertEqual(len(list(unlocked.points())), 8)
        self.assertEqual(unlocked.bind(), dict(blocks=8, choice="direct"))
        locked = self.search.refine(self.a.id, locks=[(0, "tokens")])
        self.assertEqual(
            {(p["blocks"], p["choice"]) for p in locked.points()}, {(8, "direct"), (8, "fused")}
        )
        with self.assertRaises(Invalid):
            locked.bind({"blocks": 16})

    def test_contextual_equality(self):
        x = fixed("alt", 100)
        y = fixed("alternative", 80, mode="fused")
        link = dict(kind="equal", left=identity(x), right=identity(y), when=["batch.one"])
        updated = self.catalog.extend([link, x, y])
        self.assertEqual(updated.equivalents("alt"), [identity(x)])
        self.assertEqual(len(updated.equivalents("alt", ["batch.one"])), 2)
        self.assertEqual(len(self.catalog.equivalents(self.a.id)), 2)
        with self.assertRaises(Invalid):
            updated.extend([dict(link, left=identity(y), right=identity(x))])

    def test_snapshot_rebuild(self):
        old = self.catalog
        rebuilt = Catalog.empty().extend(reversed(list(old.objects.values())))
        self.assertEqual(rebuilt.id, old.id)
        self.assertEqual(old.inspect(self.a.id), rebuilt.inspect(self.a.id))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "pack"
            export(old, path)
            self.assertEqual(restore(path, expected=old.id).id, old.id)
            path.write_bytes(path.read_bytes().replace(b"prefill.fixed", b"prefill.delta"))
            with self.assertRaises(Invalid):
                restore(path, expected=old.id)

    def test_total_map(self):
        a = fixed("a", "$width", parameters={"width": {"min": 1, "max": 10, "default": 1}})
        b = fixed("b", ["mul", "$blocks", 2], parameters={"blocks": {"min": 1, "max": 5, "default": 1}})
        with self.assertRaises(Invalid):
            self.catalog.extend([a, b, coverage(a, b, blocks=["div", "$width", 2])])
        base = fixed("alpha", 333)
        target = fixed("beta", 333, requires=["cpu"])
        with self.assertRaisesRegex(Invalid, "needs more"):
            self.catalog.extend([base, target, coverage(base, target)])
        with self.assertRaisesRegex(Invalid, "Incomplete|Missing"):
            self.catalog.extend([coverage(self.catalog.get(self.a.id), self.catalog.get(self.c.id))])

    def test_no_silent_rebinding(self):
        x = fixed("x", 134)
        y = fixed("y", 135)
        with self.assertRaisesRegex(Invalid, "changes a concrete"):
            self.catalog.extend([x, y, coverage(x, y)])
        with self.assertRaisesRegex(Invalid, "Duplicate realization"):
            self.catalog.extend([x, dict(x, name="renamed")])
        with self.assertRaisesRegex(Invalid, "Conflicting"):
            self.catalog.extend(
                [
                    coverage(
                        self.catalog.get(self.a.id), self.catalog.get(self.c.id), blocks=8, choice="direct"
                    )
                ]
            )

    def test_cycle(self):
        p = dict(min=1, max=128, default=32)
        x = fixed("x", "$n", parameters={"n": p})
        y = fixed("y", "$m", parameters={"m": dict(p, default=16)})
        with self.assertRaisesRegex(Invalid, "Cyclic"):
            self.catalog.extend([x, y, coverage(x, y, m="$n"), coverage(y, x, n="$m")])


class UniversalInterface(unittest.TestCase):
    def test_register_once_through_search(self):
        before = source()
        fresh = fixed(
            "chunked", ["mul", "$tiles", 8], parameters={"tiles": dict(min=1, max=4096, default=64, step=3)}
        )
        after = before.extend([fresh])
        choices = list(after.search().match(PIPELINE, start=1, facts={"assigned"}))
        offer = next(o for o in choices if o.family.name == "chunked")
        self.assertEqual(offer.describe()["parameters"]["tiles"]["step"], 3)
        selection = offer.bind({"tiles": 100})
        plan = after.search().compose(["prefill"], [selection], incoming={"assigned"})
        self.assertEqual(plan.calls[0][1]["tokens"], 800)
        with self.assertRaises(Invalid):
            offer.bind({"tiles": 99})
        with self.assertRaises(Invalid):
            before.search().compose(["prefill"], [selection], incoming={"assigned"})

    def test_symbolic_scale(self):
        d = Domain.read(
            {"n": dict(min=1, max=10**12, default=1), "b": dict(choices=[True, False], default=True)}
        )
        self.assertEqual(d.size_bound, 2 * 10**12)
        self.assertEqual(next(d.points()), {"b": True, "n": 1})
        with self.assertRaises(BudgetExceeded):
            list(d.points(budget=4))
        with self.assertRaises(Invalid):
            d.bind(dict(n=True))
        with self.assertRaises(Invalid):
            d.bind(dict(b=1))

    def test_dependencies_and_pending_offers(self):
        catalog = source()
        search = catalog.search()
        pending = list(search.match(PIPELINE, start=2, facts={"committed"}, pending=True))
        move = next(o for o in pending if o.family.name == "migrate")
        self.assertEqual(move.missing, {"fleet", "portable"})
        with self.assertRaises(Invalid):
            move.bind()
        with self.assertRaises(Invalid):
            search.compose(["handoff"], [search.choice("migrate")], incoming=["committed"])
        paths = list(search.paths(PIPELINE))
        self.assertEqual(len(paths), 3)
        self.assertEqual(len(list(search.paths(PIPELINE, context={"fleet", "portable"}))), 5)
        self.assertEqual(len(list(search.paths(PIPELINE, limit=1))), 1)
        self.assertTrue(all(plan.facts == {"stream"} for plan in paths))
        self.assertTrue(all(len(p.calls) == 4 for p in neighborhood(search, paths[0], budget=1000)))
        with self.assertRaises(Invalid):
            search.choice("coordinated", {"n": 12, "w": 8})

    def test_parse_closed_and_bound(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":1.2}', b'{"x":null}', b"[]", b'{"x":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(Invalid):
                parse(raw)
        for record in [
            fixed("evil", 2, hook="run"),
            fixed("large", 1048577),
            fixed("unbound", "$x"),
            fixed("expression", ["eval", 3]),
            fixed("unused", 1, parameters={"x": dict(min=0, max=1, default=1)}),
            fixed("inert", ["add", 1, ["mul", 0, "$x"]], parameters={"x": dict(min=0, max=1, default=1)}),
        ]:
            with self.subTest(record=record), self.assertRaises(Invalid):
                Catalog.empty().extend([record])

    def test_publication_is_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "store.db")
            snapshot = store.load()
            current = store.publish(source().objects.values(), expected=snapshot.id)
            self.assertEqual(store.load(snapshot.id).id, snapshot.id)
            self.assertEqual(current.id, source().id)
            with self.assertRaises(Invalid):
                store.publish([fixed("ok", 4), fixed("bad", -1)], expected=current.id)
            self.assertEqual(store.load().id, current.id)

            def publish(i):
                try:
                    return store.publish([fixed("p" + str(i), 10 + i)], expected=current.id).id
                except Conflict:
                    return None

            with ThreadPoolExecutor(2) as pool:
                heads = list(pool.map(publish, [1, 2]))
            self.assertEqual(heads.count(None), 1)
            self.assertIn(store.load().id, heads)
