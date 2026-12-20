import unittest
from pathlib import Path
from unittest.mock import patch

from evolve import gate
from evolve.formal.source import check_source
from evolve.library import Invalid, identity
from evolve.library.manifest import package_bytes

from tests import test_gate
from tests.test_library import fixed


class SourcePolicy(unittest.TestCase):
    def test_delimiters_in_values(self):
        for path, data in [
            ("lib.rt", 'const S: &str = "http://host/#value";'),
            ("plan.rs", 'let d = r#"a"//ok"#;'),
            ("test.py", 's = "# value"'),
            ("model.lean", 'def a := "/- hi -/"'),
            ("action.yml", "key: '# value'"),
            ("cmd.sh", '#!/usr/bin/env bash\necho "a#b"'),
            ("d.toml", 'name = "a#b"'),
        ]:
            with self.subTest(path=path):
                check_source(path, data.encode())

    def test_comments_disallowed(self):
        for path, data in [
            ("x.py", "'explanation'"),
            ("x.py", "if True:\n    pass # comment"),
            ("x.py", "class C:\n    'text'"),
            ("x.rt", "pub fn f(){} /* outer /* nested */ */"),
            ("x.rs", "/// documented"),
            ("x.antt", "x = y -- discarded"),
            ("x.lean", "/-- doc -/"),
            ("x.yml", "run: ok # text"),
            ("x.sh", "#!/usr/bin/env bash\n# skip"),
            ("x.toml", "k=1# int"),
            ("x.toml", "k=1\n# skip"),
            ("x.md", "<!--hidden-->"),
            ("x.unknown", "anything"),
        ]:
            with self.subTest(path=path), self.assertRaises(Invalid):
                check_source(path, data.encode())

    def test_automated_workflow_order(self):
        root = Path(__file__).parents[2] / ".github/workflows"
        report = (root / "verify.yml").read_text()
        bot = (root / "admit.yml").read_text()
        self.assertIn("types: [opened, synchronize, reopened, ready_for_review]", report)
        self.assertNotIn("edited", report.split("jobs:")[0])
        self.assertIn("github.event.pull_request.number || github.run_id", report)
        self.assertIn("cancel-in-progress: true", report)
        for workflow in (report, bot):
            runners = [x.strip() for x in workflow.splitlines() if x.strip().startswith("runs-on:")]
            self.assertEqual(runners, ["runs-on: graphide"] * 2)
        self.assertLess(report.index("--preflight"), report.index("tools/lean.sh"))
        self.assertLess(report.index("make lint"), report.rindex("tools/lean.sh"))
        self.assertLess(bot.index("PREFLIGHT:"), bot.index("tools/lean.sh"))
        self.assertLess(bot.index("tools/lean.sh"), bot.index("contents: write"))


class CheapChecks(unittest.TestCase):
    def setUp(self):
        self.t = test_gate.TreeTests()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)

    def test_no_proof_or_probe(self):
        t = self.t
        with (
            patch.object(gate, "check", side_effect=AssertionError("early proof")),
            patch("evolve.probe.exercise", side_effect=AssertionError("early probe")),
        ):
            delta = t.tree([t.first, t.next])
            passed = gate.preflight(t.repo, t.base, delta)
            self.assertEqual(passed["decision"], "proof-required")
            self.assertNotIn("evidence", passed)
            with self.assertRaises(Invalid):
                gate.preflight(t.repo, t.base, t.tree([t.first, fixed("missing", 500)]))

    def test_invalid_data_is_cheaper_than_opening_the_catalogue(self):
        t = self.t
        key = identity(t.next)[7:]
        blob = package_bytes(t.next)
        for bad in (blob + b"\n", blob + b"# text", blob + b"/*skip*/"):
            row = f"100644 blob {t.blob(bad)}\t{key}.json"
            candidate = t.tree([t.first], extras=[row])
            with (
                patch.object(gate.Catalog, "empty", side_effect=AssertionError("opened")),
                self.assertRaises(Invalid),
            ):
                gate.evaluate(t.repo, t.base, candidate)
