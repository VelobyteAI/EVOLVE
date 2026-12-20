import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tests.test_library import fixed
from verified_serving.gate import Review, classify, evaluate
from verified_serving.library import Catalog, Invalid, identity
from verified_serving.library.manifest import package_bytes


class TreeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = self.temp.name
        self.git("init", "--quiet")
        self.first = fixed("baseline", 64)
        self.next = fixed(
            "next",
            128,
            trial=dict(
                baseline=identity(self.first),
                workload=dict(batch=1, prompt=512),
                objective="prompt_steps",
                baseline_parameters={},
                parameters={},
            ),
        )
        self.base = self.tree([self.first])

    def git(self, *args, data=b""):
        return (
            subprocess.run(["git", *args], cwd=self.repo, input=data, check=True, capture_output=True)
            .stdout.decode("ascii")
            .strip()
        )

    def blob(self, data):
        return self.git("hash-object", "-w", "--stdin", data=data)

    def group(self, records):
        return self.git("mktree", data="".join(r + "\n" for r in records).encode())

    def tree(self, records, framework=b"trusted", extras=()):
        rows = [f"100644 blob {self.blob(package_bytes(r))}\t{identity(r)[7:]}.json" for r in records]
        lib = self.group(rows + list(extras))
        package = self.group([f"040000 tree {lib}\tcontributions"])
        return self.group(
            [f"040000 tree {package}\tverified_serving", f"100644 blob {self.blob(framework)}\tpolicy.py"]
        )

    def test_addition(self):
        candidate = self.tree([self.next, self.first])
        catalog, result = classify(self.repo, self.base, candidate)
        self.assertEqual(result["tree"], candidate)
        self.assertEqual(catalog.id, Catalog.empty().extend([self.first, self.next]).id)
        self.assertEqual(result["additions"], [identity(self.next)])

    @unittest.skipUnless(shutil.which("lean"), "Lean not installed")
    def test_receipt(self):
        candidate = self.tree([self.first, self.next])
        report = evaluate(self.repo, self.base, candidate)
        self.assertEqual(report["decision"], "library-pass")
        self.assertEqual(report["snapshot"], report["evidence"]["snapshot"])
        self.assertGreater(report["evidence"]["obligations"], 0)
        self.assertEqual(report["evidence"]["admission"]["gains"], report["gains"])
        self.assertIn("Gains.lean", report["evidence"]["files"])
        self.assertEqual(report["gains"][identity(self.next)]["kind"], "fewer-prompt-steps")

    def test_total_footprint_and_prospective_review(self):
        candidate = self.tree([self.first, self.next])
        _, report = classify(self.repo, self.base, candidate)
        exact = len(package_bytes(self.first)) + len(package_bytes(self.next))
        self.assertEqual(report["contribution_tree"]["bytes"], exact)
        self.assertEqual(report["contribution_tree"]["records"], 2)
        for option, limit in [("MAX_AUTO_RECORDS", 1), ("MAX_AUTO_BYTES", exact - 1)]:
            with patch("verified_serving.admission." + option, limit):
                self.assertEqual(evaluate(self.repo, self.base, candidate)["decision"], "framework-review")
        with patch("verified_serving.admission.MAX_AUTO_BYTES", exact):
            self.assertEqual(classify(self.repo, self.base, candidate)[1]["tree"], candidate)

    def test_ungrounded_addition_stays_in_review(self):
        extra = fixed("extra", 500)
        result = evaluate(self.repo, self.base, self.tree([self.first, self.next, extra]))
        self.assertEqual(result["decision"], "framework-review")

    def test_mixed_requires_review(self):
        for candidate in (self.tree([self.first, self.next], b"changed"), self.tree([self.next])):
            with self.assertRaises(Review):
                classify(self.repo, self.base, candidate)
            self.assertEqual(evaluate(self.repo, self.base, candidate)["decision"], "framework-review")

    def test_mixed_protected_subtrees_remain_in_review(self):
        def wrap(tree, protected, body):
            branch = self.group([f"100644 blob {self.blob(body)}\tlogic.py"])
            listing = self.git("ls-tree", tree).splitlines()
            return self.group([*listing, f"040000 tree {branch}\t{protected}"])

        addition = self.tree([self.first, self.next])
        for directory in ("tests", ".github", "tools", "native"):
            with self.subTest(directory=directory):
                base = wrap(self.base, directory, b"original")
                changed = wrap(addition, directory, b"changed")
                self.assertEqual(evaluate(self.repo, base, changed)["decision"], "framework-review")
                classify(self.repo, base, wrap(addition, directory, b"original"))

        # A sibling *inside* verified_serving, even a single verifier edit.
        def modify(tree, text):
            original = self.git("rev-parse", f"{tree}:verified_serving")
            files = self.git("ls-tree", original).splitlines()
            package = self.group([*files, f"100644 blob {self.blob(text)}\tgate.py"])
            return self.group([f"040000 tree {package}\tverified_serving"])

        base = modify(self.base, b"trusted")
        changed = modify(addition, b"changed")
        self.assertEqual(evaluate(self.repo, base, changed)["decision"], "framework-review")

    def test_unknown_or_malformed_blob(self):
        for extra in (
            f"120000 blob {self.blob(b'no')}\tlink",
            f"100755 blob {self.blob(package_bytes(self.next))}\t{identity(self.next)[7:]}.json",
            f"100644 blob {self.blob(b'{}')}\t{'0' * 64}.json",
            f"100644 blob {self.blob(b'x' * 70000)}\t{'1' * 64}.json",
        ):
            with self.assertRaises(Invalid):
                classify(self.repo, self.base, self.tree([self.first], extras=[extra]))

    def test_rejects_bad_plan_and_moving_ref(self):
        bad = fixed("overflow", 999999999)
        candidate = self.tree([self.first, bad])
        with self.assertRaises(Invalid):
            classify(self.repo, self.base, candidate)
        with self.assertRaises(Invalid):
            classify(self.repo, "HEAD", candidate)
