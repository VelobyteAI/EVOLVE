import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_cli import run
from verified_serving.cli import parser
from verified_serving.cli.program import selection
from verified_serving.library import Domain, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.providers.space import Program, configured


class Programs(unittest.TestCase):
    def test_same_interface_for_new_axes(self):
        def build(window, enabled):
            return Reference(drafter="repeat" if enabled else "none", width=window)

        domain = Domain.read(
            {
                "window": dict(min=1, max=12, default=3),
                "enabled": dict(choices=[True, False], default=True),
            }
        )
        program = Program("fast", "test-1", domain, build)
        entry = Mock()
        entry.name = "fast"
        entry.load.return_value = lambda: program

        def installed(group):
            return [entry] if group == "verified_serving.programs" else []

        with patch("importlib.metadata.entry_points", side_effect=installed):
            self.assertIn("fast", run("providers")["installed"])
            entry.load.assert_not_called()
            controls = run("controls", "fast")
            self.assertEqual(controls["current"]["parameters"], domain.describe()["parameters"])
            result = run("contract", "--provider", "fast", "--parameters", '{"window":10}')
            self.assertEqual(result["choice"]["parameters"], dict(window=10, enabled=True))
            self.assertEqual(run("demo", "--provider", "fast")["output"], run("demo")["output"])

    def test_shape_contract(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "model.rt")
            result = run("contract", "--drafter", "repeat", "--capacity", "5", "--rattle-out", str(path))
            self.assertEqual(result["contract"]["capacity"], 5)
            self.assertEqual(result["choice"]["parameters"]["width"], 4)
            self.assertEqual(result["contract"]["transfer_format"], "committed-bytes.v1")
            self.assertIn("proposals", [s["name"] for s in result["contract"]["states"]])
            self.assertIn(result["id"], path.read_text())
            self.assertIn("rows <= 5", path.read_text())
            self.assertIn("value < 256", path.read_text())

    def test_closed_controls_and_explicit_target(self):
        for args in (
            ["--width", "7"],
            ["--parameters", '{"made_up":2}'],
            ["--parameters", '{"capacity":4}', "--capacity", "3"],
            ["--device", "cuda"],
        ):
            with self.subTest(args=args), self.assertRaises(Invalid):
                selection(parser().parse_args(["demo", *args]))
        target = configured("tiny-llama", devices=("cuda:0", "cuda:1"))
        self.assertEqual(target.domain.parameters["device"].values, ("cuda.0", "cuda.1"))
