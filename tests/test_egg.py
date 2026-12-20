import unittest
from importlib.util import find_spec

from tests import fixture
from verified_serving.library import PIPELINE, BudgetExceeded, Invalid


@unittest.skipUnless(find_spec("egglog"), "Install the search extra")
class EggTests(unittest.TestCase):
    def test_select_and_bind(self):
        from verified_serving.library.egg import cheapest

        search = fixture.original().search()
        cost, result = cheapest(search, PIPELINE, lambda offer, choice: 1)
        self.assertEqual(cost, 1)
        self.assertEqual(result.choices[0].entry, search.catalog.family("coordinated").id)

        def score(offer, choice):
            if offer.family.name == "prefill.blocks":
                return abs(choice.parameters["blocks"] - 8)
            if offer.family.name == "migrate":
                return 0
            return 12 if offer.family.name == "coordinated" else 1

        def sampler(offer):
            if offer.family.name == "prefill.blocks":
                return offer.family.domain.points()
            return [None]

        cost, result = cheapest(search, PIPELINE, score, context={"portable", "fleet"}, points=sampler)
        self.assertEqual(cost, 2)
        self.assertEqual(result.calls[2][0], "transfer")
        self.assertEqual(result.calls[1][1]["tokens"], 512)
        self.assertEqual(cheapest(search, PIPELINE, score, points=sampler)[0], 3)

    def test_bounded(self):
        from verified_serving.library.egg import cheapest

        search = fixture.original().search()
        with self.assertRaises(BudgetExceeded):
            cheapest(search, PIPELINE, lambda *_: 1, budget=1)
        with self.assertRaises(Invalid):
            cheapest(search, ["handoff"], lambda *_: 1)

    def test_exact_saturation(self):
        from verified_serving.library.egg import saturate

        catalog = fixture.original()
        search = catalog.search()
        chosen = [search.choice(x) for x in ("placement", "prefill.fixed", "local", "generation")]
        plan = search.compose(PIPELINE, chosen)
        bulk = catalog.family("prefill.bulk").id

        def score(index, choice):
            return 0 if choice.entry == bulk else 1

        result = saturate(search, plan, score)
        self.assertEqual(result.plan.choices[1].entry, bulk)
        self.assertEqual(len(result.proofs[1]), 3)
        self.assertEqual(result.cost, 3)
        self.assertEqual(result.points, 7)
        locked = plan.restrict([(1, "tokens"), (1, "mode")])
        self.assertEqual(saturate(search, locked, score).plan.id, locked.id)
        chosen[1] = search.choice("prefill.blocks", dict(blocks=16, choice="direct"))
        other = search.compose(PIPELINE, chosen)
        self.assertEqual(saturate(search, other, score).plan.id, other.id)
        with self.assertRaises(BudgetExceeded):
            saturate(search, plan, score, budget=6)

    def test_context_qualifies_an_equality(self):
        from tests.test_library import fixed
        from verified_serving.library import identity
        from verified_serving.library.egg import saturate

        a, b = fixed("a", 56), fixed("b", 57)
        rule = dict(kind="equal", left=identity(a), right=identity(b), when=["batch.one"])
        search = fixture.original().extend([a, b, rule]).search()
        plan = search.compose(["prefill"], [search.choice("a")], incoming={"assigned"})

        def score(index, choice):
            return int(choice.entry != identity(b))

        self.assertEqual(saturate(search, plan, score, incoming={"assigned"}).cost, 1)
        matched = saturate(search, plan, score, incoming={"assigned"}, context={"batch.one"})
        self.assertEqual(matched.cost, 0)
        self.assertEqual(matched.proofs, ((identity(rule),),))
