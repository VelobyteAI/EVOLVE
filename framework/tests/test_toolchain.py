import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]


class CompilerDistribution(unittest.TestCase):
    def test_ci_rejects_absent_or_changed_binary_before_source_setup(self):
        for payload in (None, b"corrupt"):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                target = root / "toolchain"
                env = dict(
                    PATH=os.environ["PATH"],
                    GITHUB_ACTIONS="true",
                    EVOLVE_RATTLE_SOURCE=str(root / "missing"),
                )
                if payload is not None:
                    archive = root / "compiler.zst"
                    archive.write_bytes(payload)
                    env["EVOLVE_RATTLE_ARCHIVE"] = str(archive)
                proc = subprocess.run(
                    ["bash", ROOT / "framework/tools/bootstrap-rattle.sh", target],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(
                    "Missing pinned" if payload is None else "compiler.zst: FAILED",
                    proc.stderr + proc.stdout,
                )
                self.assertFalse((target / "source.tar.gz").exists())
                self.assertFalse((target / "rattle/build/rattle").exists())

    def test_workflow_order_and_read_only_download(self):
        workflows = ROOT / ".github/workflows"
        report = (workflows / "verify.yml").read_text()
        bot = (workflows / "admit.yml").read_text()
        check, framework = report.split("\n  framework:\n")
        verify, publish = bot.split("\n  publish:\n")
        for job, preflight in ((check, "--preflight"), (framework, "make lint"), (verify, "PREFLIGHT:")):
            with self.subTest(preflight=preflight):
                self.assertLess(job.index(preflight), job.index("tools/fetch-compiler.sh"))
                self.assertLess(job.index("tools/fetch-compiler.sh"), job.index("tools/ci-native.sh"))
                self.assertNotIn("contents: write", job)
                self.assertNotIn("GH_TOKEN", job.split("tools/fetch-compiler.sh")[1])
        self.assertNotIn("tools/fetch-compiler.sh", publish)
        self.assertNotIn("tools/ci-native.sh", publish)
