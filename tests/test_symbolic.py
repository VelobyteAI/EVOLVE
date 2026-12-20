import random
import shutil
import unittest

from tests.test_library import coverage, fixed
from verified_serving.formal.check import check
from verified_serving.library import Basis, Catalog, Domain, Invalid, Primitive
from verified_serving.library.expr import expression
from verified_serving.library.linear import covers, guards, solve


def package(name, parameters, expression):
    return dict(
        kind="rewrite",
        name=name,
        parameters=parameters,
        match=["work"],
        plan=[dict(op="apply", args={"n": expression})],
    )


def units():
    controls = Domain.read({"n": dict(min=64, max=640000000000, step=64, default=64)})
    root = Catalog.empty(Basis({"apply": Primitive("work", controls)}))
    old = package("legacy", {"tokens": dict(min=64, max=64000000000, step=64, default=512)}, "$tokens")
    new = package("general", {"blocks": dict(min=1, max=10000000000, default=1)}, ["mul", "$blocks", 64])
    return root, old, new


class Symbolic(unittest.TestCase):
    def test_one_billion_legal_sizes(self):
        root, a, b = units()
        lib = root.extend([a, b, coverage(a, b, blocks=["div", "$tokens", 64])])
        self.assertEqual(lib.resolve("legacy", {"tokens": 64000000000}).values, {"blocks": 10**9})
        matches = list(lib.search().equivalents("general", {"blocks": 10**9}, historical=True, budget=12))
        self.assertEqual(len(matches), 2)
        self.assertEqual(matches[1].choice.parameters, {"tokens": 64000000000})
        outside = list(
            lib.search().equivalents("general", {"blocks": 10**9 + 1}, historical=True, budget=12)
        )
        self.assertEqual(len(outside), 1)
        with self.assertRaises(Invalid):
            root.extend([a, b, coverage(a, b, blocks=["div", "$tokens", 128])])
        if shutil.which("lean"):
            self.assertGreater(check(lib, include_kernel=False)["obligations"], 0)

    def test_two_variable_constraint_proves_positive_extent(self):
        p = dict(min=0, max=1048575, default=32)
        record = fixed(
            "interval",
            ["sub", "$end", "$start"],
            parameters=dict(start=p, end=dict(p, default=64)),
            where=[["lt", "$start", "$end"]],
        )
        lib = Catalog.empty().extend([record])
        self.assertEqual(lib.family("interval").bind()[0]["args"]["tokens"], 32)
        with self.assertRaises(Invalid):
            Catalog.empty().extend([dict(record, where=[["le", "$start", "$end"]])])
        if shutil.which("lean"):
            check(lib, include_kernel=False)

    def test_grid_reasoning_never_hides_a_counterexample(self):
        rng = random.Random(185)
        targets = [
            Domain.read({"x": dict(min=-12, max=12, step=step, default=-12)}).parameters["x"]
            for step in (1, 2, 3, 4, 6)
        ]
        for _ in range(180):
            stride = rng.randrange(1, 8)
            d = Domain.read(dict(x=dict(min=-16, max=24, step=stride, default=-16)))
            term = expression(
                [
                    rng.choice(["div", "mod"]),
                    ["add", ["mul", rng.randrange(-4, 5), "$x"], rng.randrange(-10, 10)],
                    rng.randrange(1, 8),
                ],
                d.parameters,
            )
            for target in targets:
                if covers(d, guards(d), target, term):
                    self.assertTrue(all(target.allows(term.value(p)) for p in d.points()))
            for p in d.points():
                result = solve(term, term.value(p), d.parameters, {})
                if result is not None:
                    self.assertEqual(result, ("x", p["x"]))
