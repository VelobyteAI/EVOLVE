import random
import tempfile
import unittest
from pathlib import Path

from tests import fixture
from tests.test_cli import run
from tests.test_library import fixed
from verified_serving.library import PIPELINE, Catalog, Domain, Invalid
from verified_serving.library.expr import expression
from verified_serving.library.tuning import candidates
from verified_serving.providers.reference import Reference
from verified_serving.runtime import installation
from verified_serving.runtime.fleet import default_plan


class Locks(unittest.TestCase):
    def test_late_value_not_enumerated(self):
        f = fixed(
            "bulk",
            ["sub", 1000000, ["mul", 2, "$units"]],
            parameters={"units": dict(min=0, max=499999, default=499999)},
            where=[["le", 0, "$units"]] * 24,
        )
        domain = Catalog.empty().extend([f]).search().refine("bulk", locks=[(0, "tokens")])
        self.assertEqual(list(domain.points(budget=1)), [{"units": 499999}])
        with self.assertRaises(Invalid):
            domain.bind({"units": 0})

    def test_propagation_matches_full_reference(self):
        rng = random.Random(250)
        d = Domain.read({"n": dict(min=-12, max=12, step=2, default=0)})
        for _ in range(250):
            raw = "$n"
            for _ in range(4):
                x, y = raw, rng.randrange(-9, 10)
                if rng.randrange(2):
                    x, y = y, x
                raw = [rng.choice(["add", "sub", "mul"]), x, y]
            term = expression(raw, d.parameters)
            value = term.value({"n": rng.choice(d.parameters["n"].values)}) + rng.randrange(2)
            expected = [p for p in d.points() if term.value(p) == value]
            self.assertEqual(list(d.points(equations=[(term, value)])), expected)

    def test_locks_survive_publication_restore_and_custom_search(self):
        new = fixture.original()
        old = Catalog.empty().extend([new.objects[key] for key in new.families])
        s = old.search()
        choices = [s.choice(name) for name in ("placement", "prefill.fixed", "local", "generation")]
        plan = s.compose(PIPELINE, choices).restrict([(1, "tokens")])
        with tempfile.TemporaryDirectory() as d:
            key = installation.pin(d, old, plan, [Reference()])
            _, restored = installation.load(d, key, [Reference()])
        start = installation.refine(new, restored)
        self.assertEqual(start.locks, ((1, "tokens"),))
        self.assertEqual(start.calls[1][1]["tokens"], 512)
        with self.assertRaisesRegex(Invalid, "locked"):
            default_plan(new).refinement(start)
        options = list(candidates(new.search(), start, context={"cpu"}, limit=40))
        self.assertGreater(len(options), 2)
        for candidate in options:
            self.assertEqual(candidate.locks, start.locks)
            self.assertEqual(candidate.calls[1][1]["tokens"], 512)

    def test_cli_locks_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d, "selected.json"))
            result = run("benchmark", "--trials", "1", "--lock", "1.tokens", "--save-plan", path)
            chosen = run("demo", "--plan", path, "--install", d)
            self.assertEqual(chosen["plan"], result["fastest_sampled"])
            again = run("benchmark", "--install", d, "--restore", chosen["installation"], "--trials", "1")
            for row in again["results"]:
                self.assertEqual(row["locks"], [[1, "tokens"]])
