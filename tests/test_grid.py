import json
import tempfile
import unittest
from pathlib import Path

from tests.test_cli import run
from verified_serving.library import BudgetExceeded, Catalog, Invalid
from verified_serving.library.grid import choices
from verified_serving.providers.space import builtin


class Grids(unittest.TestCase):
    def test_historical_lock_against_renamed_parameter(self):
        s = Catalog.bundled().search()
        initial = s.choice("prefill.fixed")
        grid = {"blocks": [4, 8, 32], "choice": ["direct", "fused"]}
        options = choices(s, initial, grid, locks=[(0, "tokens")])
        self.assertEqual(options[0], initial)
        self.assertEqual(len(options), 2)
        self.assertEqual([p.parameters["blocks"] for p in options], [8, 8])

    def test_validate_before_construction(self):
        search = builtin("reference").catalog().search()
        initial = search.choice("reference")
        for grid in ({"missing": [1]}, {"capacity": [False]}, {"width": [0, 0]}, {}):
            with self.assertRaises(Invalid):
                choices(search, initial, grid)
        with self.assertRaises(BudgetExceeded):
            choices(search, initial, {"capacity": [1, 2]}, limit=2)
        with self.assertRaises(Invalid):
            choices(Catalog.bundled().search(), initial, {"capacity": [1]})

    def test_executable_grid_replay(self):
        grid = dict(capacity=[2, 8], drafter=["none", "repeat", "ngram"], width=[0, 4], order=[0, 3])
        with tempfile.TemporaryDirectory() as root:
            path = str(Path(root, "selected"))
            result = run(
                "benchmark",
                "--vary",
                json.dumps(grid),
                "--max-plans",
                "3",
                "--trials",
                "1",
                "--replicas",
                "2",
                "--save-plan",
                path,
            )
            self.assertEqual((result["programs"], result["plans"]), (7, 21))
            self.assertEqual(len({row["output"] for row in result["results"]}), 1)
            self.assertEqual(len({row["service"] for row in result["results"]}), 1)
            self.assertEqual(len({row["execution"] for row in result["results"]}), 7)
            fastest = result["fastest_sampled"]
            self.assertEqual(json.loads(Path(path).read_text())["program"], fastest["program"])
            demo = run(
                "demo",
                "--plan",
                path,
                "--replicas",
                "2",
                "--parameters",
                json.dumps(fastest["program"]["parameters"]),
            )
            self.assertEqual(demo["plan"], fastest["plan"])
