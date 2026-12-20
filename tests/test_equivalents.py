import unittest

from tests import fixture
from tests.test_library import fixed
from verified_serving.library import BudgetExceeded, Invalid, identity


class Classes(unittest.TestCase):
    def setUp(self):
        self.lib = fixture.original()

    def group(self, entry, parameters=None, *, facts=("assigned",), **options):
        return {
            self.lib.family(m.choice.entry).name: m
            for m in self.lib.search().equivalents(entry, parameters, facts=facts, **options)
        }

    def test_historical_and_inverse_projection(self):
        point = {"blocks": 8, "choice": "direct"}
        history = self.group("prefill.blocks", point, historical=True)
        self.assertEqual(
            set(history), {"prefill.fixed", "prefill.tokens", "prefill.blocks", "prefill.bulk"}
        )
        self.assertEqual(history["prefill.tokens"].choice.parameters, {"tokens": 512})
        self.assertEqual(len(history["prefill.bulk"].proofs), 3)
        for old in ("prefill.fixed", "prefill.bulk"):
            active = self.group(old)
            self.assertEqual(set(active), {"prefill.blocks", "prefill.bulk"})
            self.assertEqual(active["prefill.blocks"].choice.parameters, point)
        other = self.group("prefill.blocks", {"blocks": 16, "choice": "direct"})
        self.assertEqual(set(other), {"prefill.blocks"})
        outside = self.group("prefill.blocks", historical=True)
        self.assertEqual(set(outside), {"prefill.blocks"})

    def test_conditional_class_and_bounded_work(self):
        a, b = fixed("a", 33), fixed("b", 34)
        edge = dict(kind="equal", left=identity(a), right=identity(b), when=["batch.one"])
        self.lib = self.lib.extend([a, b, edge])
        self.assertEqual(set(self.group("a")), {"a"})
        self.assertEqual(set(self.group("a", facts=("assigned", "batch.one"))), {"a", "b"})
        with self.assertRaises(Invalid):
            self.group("a", facts=())
        with self.assertRaises(BudgetExceeded):
            self.group("prefill.fixed", budget=2)
        with self.assertRaises(Invalid):
            self.group("a", facts=("assigned", "cpu", "cuda"))
        with self.assertRaises(Invalid):
            self.lib.extend([fixed("empty", 133, requires=["cpu", "cuda"])])

    def test_scope_index_preserves_order_and_all_members(self):
        additions = [fixed(f"case{i}", 521 + i, requires=[("cpu", "cuda")[i % 2]]) for i in range(123)]
        updated = self.lib.extend(additions)
        search = updated.search()
        for facts in (set(), {"assigned"}, {"assigned", "cpu"}, {"assigned", "cuda"}):
            for pending in [True, False]:
                matches = search.match(("prefill",), facts=facts, pending=pending)
                expected = sorted(
                    f.id
                    for f in updated.families.values()
                    if f.pattern == ("prefill",)
                    and f.id not in updated.presets
                    and (pending or f.needs <= facts)
                )
                self.assertEqual([o.family.id for o in matches], expected)
