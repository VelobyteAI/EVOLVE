import importlib.util
import unittest

from evolve.library import PIPELINE, BudgetExceeded, Catalog, identity


def region(name, *items):
    return dict(
        kind="rewrite",
        name=name,
        match=[entry for item in items for entry in item["match"]],
        plan=[dict(use=identity(item), args={}) for item in items],
    )


def leaf(name, transition, op, **args):
    return dict(kind="rewrite", name=name, match=[transition], plan=[dict(op=op, args=args)])


def graph():
    start = leaf("start", "route", "assign", policy="least_loaded")
    one = leaf("old", "prefill", "ingest", mode="direct", tokens=64)
    two = leaf("new", "prefill", "ingest", mode="fused", tokens=128)
    end = leaf("end", "handoff", "keep")
    last = leaf("last", "decode", "advance", quantum=3)
    edge = dict(kind="equal", left=identity(one), right=identity(two), when=["batch.one"])
    body = region("body", start, one)
    other = region("alternative", start, two)
    tail = region("tail", end, last)
    original = region("program", body, tail)
    rebuilt = region("rebuilt", other, tail)
    return [start, one, two, end, last, edge, body, other, tail, original, rebuilt]


class Congruence(unittest.TestCase):
    def setUp(self):
        self.records = graph()
        self.search = Catalog.empty().extend(self.records).search()
        self.seed = self.search.compose(PIPELINE, [self.search.choice("program")])
        self.goal = self.search.choice("rebuilt")

    def test_substitution_uses_the_actual_guard_and_keeps_the_monolith(self):
        def choices(plan, context):
            return {
                x.plan.choices[0].entry: x
                for x in self.search.congruent(plan, context=context)
                if len(x.plan.choices) == 1
            }

        self.assertNotIn(self.goal.entry, choices(self.seed, []))
        found = choices(self.seed, ["batch.one"])
        self.assertIn(self.seed.choices[0].entry, found)
        changed = found[self.goal.entry]
        self.assertEqual(changed.plan.calls[1][1]["tokens"], 128)
        self.assertEqual(
            [key for step in changed.history for key in step.proofs], [identity(self.records[5])]
        )
        self.assertNotIn(self.goal.entry, choices(self.seed.restrict([(1, "tokens")]), ["batch.one"]))

    def test_no_matching_parent_required(self):
        search = Catalog.empty().extend(reversed(self.records[:-1])).search()
        plan = search.compose(PIPELINE, [search.choice("program")])
        options = list(search.congruent(plan, context=["batch.one"]))
        self.assertTrue(
            any(x.plan.calls[1][1]["tokens"] == 128 and len(x.plan.choices) > 1 for x in options)
        )
        with self.assertRaises(BudgetExceeded):
            list(search.congruent(plan, budget=1))

    @unittest.skipUnless(importlib.util.find_spec("egglog"), "Requires egglog")
    def test_egglog_uses_the_same_checked_plans(self):
        from evolve.library.egg import congruent

        def score(plan):
            return int(plan.choices != (self.goal,))

        self.assertEqual(congruent(self.search, self.seed, score).cost, 1)
        best = congruent(self.search, self.seed, score, context=["batch.one"])
        self.assertEqual(best.plan.choices, (self.goal,))
        self.assertEqual(best.cost, 0)
