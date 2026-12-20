import asyncio
import os
from contextlib import nullcontext
from dataclasses import dataclass, replace
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from evolve.architecture.composition import Component, link
from evolve.library import Basis, Catalog, Domain, Invalid, Primitive
from evolve.library.realization import Implementation, realize
from evolve.providers.reference import Reference
from evolve.runtime.contract import Invocation, Ticket
from evolve.runtime.controller import Rattle
from evolve.runtime.fleet import Fleet, capabilities, default_plan
from evolve.runtime.group import Group
from evolve.runtime.installation import pin, reopen
from evolve.runtime.remote import process
from evolve.runtime.tier import Tier


@dataclass(frozen=True)
class Ledger:
    balance: int
    entries: tuple


async def settle(value):
    ledger, delta = value
    return Ledger(ledger.balance + delta, (*ledger.entries, delta))


def rate(parameters):
    async def rate_change(value):
        ledger, amount = value
        return ledger, parameters["rate"] * amount

    return rate_change


class Composition(IsolatedAsyncioTestCase):
    async def test_replace_a_callable_with_a_nested_program(self):
        await self.boundary()
        catalog = Catalog.bundled()
        inputs = [(n, 3, 7) * 4 for n in range(4)]
        async with Fleet(catalog, [Reference()]) as original:
            expected = [await original.generate(prompt, limit=11) for prompt in inputs]

        directory = self.enterContext(TemporaryDirectory())
        path = os.environ.get("VS_CONTROLLER")
        check = await self.enterAsyncContext(Rattle(path) if path else nullcontext())
        source = Reference(capacity=1, drafter="repeat")
        memory = Tier(source, directory, resident_states=0, spill_mib=1)
        alternate = await self.enterAsyncContext(
            process("--parameters", '{"capacity":2,"drafter":"suffix","width":4}')
        )
        leaves = [memory, alternate]
        nested = Group(catalog, leaves, controller=check)
        root = Group(catalog, [nested], controller=check)
        facts = capabilities(leaves)
        direct = default_plan(catalog)
        transfer = default_plan(catalog, migrate=True, context=facts)
        domains = {(): [direct], (0,): [direct], (0, 0): [direct, transfer]}
        local, moved = catalog.search().combine(domains, contexts={(0, 0): facts})
        self.assertNotEqual(local.id, moved.id)
        with self.assertRaises(Invalid):
            list(catalog.search().combine(domains))
        key = pin(directory, catalog, moved, [root], controller=check)
        async with reopen(directory, key, [root], controller=check) as restored:
            self.assertEqual(restored.plan.id, moved.id)
            results = await asyncio.gather(*(restored.generate(p, limit=11) for p in inputs))
            self.assertEqual(results, expected)
            self.assertEqual(
                await restored.generate(inputs[0], limit=11, stop=expected[0][:1]), expected[0][:1]
            )
        self.assertEqual(nested.stats["transfers"], len(inputs) + 1)
        self.assertGreater(source.proposed, 0)
        self.assertEqual(await alternate.barrier(), 0)
        self.assertGreater(memory.stats["read_bytes"], 0)
        self.assertFalse(source.live or alternate.live or memory.used or root.live or nested.live)
        if check:
            self.assertGreater(check.checked, 0)
        with self.assertRaises(Invalid):
            reopen(directory, key, [nested], controller=check)
        with self.assertRaises(Invalid):
            Fleet(catalog, [nested, alternate])

        first = Invocation(Ticket(1, 0, 0, 0), None, (1, 2), 0, frozenset())
        (reply,) = await nested.step((first,))
        stale = Invocation(Ticket(2, 0, 0, 2), reply.state, (), 1, frozenset())
        try:
            with self.assertRaises(Invalid):
                await nested.step((stale,))
        finally:
            nested.release(reply.state)
        await nested.release_barrier()

    async def boundary(self):
        posted = frozenset({"rated"})
        controls = {"rate": dict(min=1, max=8, default=1)}
        basis = Basis(
            dict(
                scale=Primitive("rate", Domain.read(controls), emits=posted),
                update=Primitive("settle", Domain.read({}), needs=posted),
            ),
            entry=("rate", "settle"),
        )
        entries = [
            dict(
                kind="rewrite",
                name="scale",
                match=["rate"],
                parameters=controls,
                plan=[dict(op="scale", args={"rate": "$rate"})],
            ),
            dict(kind="rewrite", name="post", match=["settle"], plan=[dict(op="update", args={})]),
        ]
        catalog = Catalog.empty(basis).extend(entries)
        search = catalog.search()
        options = search.match(basis.entry)
        point = next(iter(options)).bind({"rate": 3})
        selected = search.compose(basis.entry, [point, search.choice("post")])
        table = dict(
            scale=Implementation("pending", "rated", "1", rate),
            update=Implementation("rated", "settled", "1", lambda _: settle),
        )
        program = realize(catalog, selected, table)

        async def next_entry(ledger):
            return ledger, -2

        column = Component.leaf(source="settled", target="pending", revision="v1", run=next_entry)
        with self.assertRaises(Invalid):
            link(program, program)
        with self.assertRaises(Invalid):
            realize(catalog, selected, dict(table, update=replace(table["update"], version="other")))
        with self.assertRaises(Invalid):
            search.compose(["settle"], [search.choice("post")])
        start = (Ledger(3, ()), 4)
        self.assertEqual(await program(start), Ledger(15, (12,)))
        expected = Ledger(9, (12, -6))
        self.assertEqual(await link(program, column, program)(start), expected)
        self.assertEqual(await program.then(column.then(program))(start), expected)
