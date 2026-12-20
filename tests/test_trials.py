import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from tests.test_admission import saving
from tests.test_cli import run
from verified_serving.cli import main
from verified_serving.library import Catalog, Invalid, identity
from verified_serving.library.manifest import package_bytes
from verified_serving.providers.reference import Reference
from verified_serving.runtime import trials


class DeclaredTrial(unittest.TestCase):
    def setUp(self):
        library = Catalog.bundled()
        baseline = library.get(library.family("prefill.fixed").id)
        self.record = saving(baseline, "proposal", 768)
        self.catalog = library.extend([self.record])
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.package = self.root / (identity(self.record)[7:] + ".json")
        self.package.write_bytes(package_bytes(self.record))
        self.options = [
            "benchmark",
            "--candidate",
            str(self.package),
            "--trial",
            "proposal",
            "--trials",
            "2",
        ]

    def rejected(self, *args):
        output = io.StringIO()
        with redirect_stderr(output):
            self.assertEqual(main(args), 2)
        return output.getvalue()

    def test_exact_point_against_historical_baseline(self):
        report = run(*self.options)
        self.assertEqual(len(report["results"]), 2)
        self.assertEqual(report["snapshot"], self.catalog.id)
        self.assertEqual(report["trial"]["observed_prompt_steps"], [8, 6])
        self.assertEqual(report["trial"]["entry"], identity(self.record))
        self.assertEqual(report["results"][0]["choices"][1]["parameters"], dict(choice="direct", blocks=8))
        self.assertEqual(report["results"][1]["choices"][1]["entry"], identity(self.record))
        for row, expected in zip(report["results"], [8, 6], strict=True):
            self.assertEqual([s["prompt_rows"] for s in row["counters"]], [expected] * 2)
        # A corrupted row counter cannot support a realization claim.
        report["results"][1]["counters"][0]["prompt_rows"] += 1
        subject = trials.bind(self.catalog, [Reference()], "proposal")
        with self.assertRaisesRegex(Invalid, "Observed prefill"):
            subject.validate(report)

    def test_contributor_does_not_set_an_unbounded_workload(self):
        self.assertIn("budget", self.rejected(*self.options, "--token-budget", "4096"))
        self.assertIn("Prompt length", self.rejected(*self.options, "--prompt", "[1]"))
        self.assertIn("Concurrency", self.rejected(*self.options, "--concurrency", "1"))
        self.assertIn("exact baseline", self.rejected(*self.options, "--lock", "1.tokens"))
        with self.assertRaisesRegex(Invalid, "context"):
            trials.bind(self.catalog, [Reference(context=512)], "proposal")

    def test_measured_plan_cannot_silently_change_target_or_choice(self):
        path = self.root / "selection"
        options = ["benchmark", "--save-plan", str(path), "--trials", "1"]
        report = run(*options)
        saved = json.loads(path.read_text())
        self.assertEqual(saved["execution"], report["execution"])
        restore = ["demo", "--plan", str(path)]
        self.assertEqual(run(*restore)["plan"], saved["plan"])
        for extra in (["--replicas", "2"], ["--drafter", "suffix"], ["--private-prefix"]):
            self.assertIn("execution binding", self.rejected(*restore, *extra))
        saved["plan"] = "sha256:" + "0" * 64
        path.write_text(json.dumps(saved))
        self.assertIn("Measured plan changed", self.rejected(*restore))
