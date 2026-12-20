import asyncio
import tempfile
import unittest
from dataclasses import replace
from importlib.util import find_spec

from evolve.library import BudgetExceeded, Catalog, Invalid
from evolve.providers.reference import Reference
from evolve.runtime.fleet import Fleet, capabilities, default_plan
from evolve.runtime.group import Group
from evolve.runtime.installation import inspect_pin, pin, reopen
from evolve.runtime.live import Control


class Nested(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.catalog = Catalog.bundled()
        self.search = self.catalog.search()
        self.members = [Reference(), Reference()]
        self.inner = Group(self.catalog, self.members)
        self.outer = Group(self.catalog, [self.inner])
        self.providers = [self.outer]
        self.local = default_plan(self.catalog)
        self.transfer = default_plan(self.catalog, context=capabilities(self.members), migrate=True)
        self.contexts = {(0, 0): capabilities(self.members)}

    def points(self, **kw):
        return self.search.combine(
            {(): [self.local], (0,): [self.local], (0, 0): [self.local, self.transfer]},
            contexts=self.contexts,
            **kw,
        )

    def test_offers_are_lazy_and_bounded(self):
        def options():
            yield self.local
            raise AssertionError("read ahead")

        (only,) = self.search.combine({(): options(), (12,): options()}, limit=1)
        self.assertEqual([k for k, _ in only.walk()], [(), (12,)])
        with self.assertRaises(BudgetExceeded):
            list(self.points(budget=1))
        for axes in (
            {(): [self.local], (0, 1): [self.local]},
            {(): []},
            {(): [self.local, self.local]},
            {(): [self.local, self.transfer]},
        ):
            with self.assertRaises(Invalid):
                list(self.search.combine(axes))

    def test_caller_locks_and_real_capabilities_at_every_site(self):
        base, moved = self.points()
        self.assertNotEqual(base.id, moved.id)
        changed = replace(self.local.choices[0], parameters={"selection": "affinity"})
        swap = self.search.compose(self.local.program, [changed, *self.local.choices[1:]])
        held = self.local.restrict([(0, "policy")])
        with self.assertRaises(Invalid):
            list(self.search.combine({(): [self.local], (0,): [held, swap]}))
        with self.assertRaises(Invalid):
            Fleet(self.catalog, self.providers, self.local.nest([(0, self.transfer)]))
        with self.assertRaises(Invalid):
            Fleet(self.catalog, [Reference()], base)
        with self.assertRaises(Invalid):
            Fleet(
                self.catalog, self.providers, self.local.nest([(0, replace(self.local, facts=frozenset()))])
            )

    async def test_old_and_new_requests_in_one_batch_and_rollback(self):
        old, new = self.points()
        fleet = Fleet(self.catalog, self.providers, old)
        control = Control(fleet, self.catalog, [old, new])
        async with fleet:
            a = fleet.submit([1, 2, 3], limit=8)
            revision = control.activate(new.id, control.revision)["revision"]
            b = fleet.submit([1, 2, 3], limit=8)
            control.activate(old.id, revision)
            c = fleet.submit([1, 2, 3], limit=8)

            async def consume(stream):
                async with stream:
                    return tuple([x async for x in stream])

            rows = await asyncio.gather(*(consume(s) for s in (a, b, c)))
            self.assertEqual(rows, [rows[0]] * 3)
            self.assertEqual(len(rows[0]), 8)
            self.assertEqual(self.inner.stats["transfers"], 1)
            self.assertEqual(control.stats[old.id]["requests"], 2)
            self.assertEqual(control.stats[new.id]["requests"], 1)
        self.assertFalse(self.inner.live or self.outer.live or any(p.live for p in self.members))

    async def test_refine_rechecks_historical_groups_on_new_snapshot(self):
        from evolve.runtime.installation import load, refine

        from tests.test_library import fixed

        _, selected = self.points()
        newer = self.catalog.extend([fixed("unrelated", 763)])
        with tempfile.TemporaryDirectory() as folder:
            key = pin(folder, self.catalog, selected, self.providers)
            _, historical = load(folder, key, self.providers, execution_only=True)
            current = refine(
                newer, historical, context=capabilities(self.providers), providers=self.providers
            )
            self.assertTrue(all(p.snapshot == newer.id for _, p in current.walk()))
            async with Fleet(newer, self.providers, current) as service:
                result = await service.generate([7, 2], limit=6)
            async with reopen(folder, key, self.providers) as service:
                self.assertEqual(await service.generate([7, 2], limit=6), result)
                self.assertEqual(service.plan.id, selected.id)
        self.assertEqual(self.inner.stats["transfers"], 2)

    async def test_projected_pin_includes_every_nested_choice(self):
        _, selected = self.points()
        with tempfile.TemporaryDirectory() as folder:
            key = pin(folder, self.catalog, selected, self.providers)
            entry = self.catalog.family("migrate").id
            self.assertIn(entry, inspect_pin(folder, key)["positions"])
            async with reopen(folder, key, self.providers) as fleet:
                self.assertEqual(fleet.plan.id, selected.id)
                self.assertEqual(len(await fleet.generate([2, 3], limit=4)), 4)
        self.assertEqual(self.inner.stats["transfers"], 1)

    @unittest.skipUnless(find_spec("egglog"), "Install the Egglog extra")
    def test_egglog_ranks_the_same_checked_points(self):
        from evolve.library.egg import joint

        candidates = list(self.points())
        winner = joint(
            self.search,
            {(): [self.local], (0,): [self.local], (0, 0): [self.local, self.transfer]},
            lambda plan: int(plan.id != candidates[-1].id),
            contexts=self.contexts,
        )
        self.assertEqual(winner.plan.id, candidates[-1].id)
        self.assertEqual(winner.cost, 0)
