import asyncio
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from evolve.cli import main, parser
from evolve.cli.config import configure, plans
from evolve.cli.server import protect
from evolve.library import Catalog, Invalid
from evolve.providers.reference import Reference
from evolve.runtime.fleet import Fleet, capabilities
from evolve.runtime.live import Control

from tests.test_cli import run

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/offline.toml"


class Deployment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "deployment.toml"
        self.original = (
            EXAMPLE.read_text().replace("trials = 5", "trials = 1").replace("limit = 128", "limit = 7")
        )
        self.file.write_text(self.original)

    def reject(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["serve", "--config", str(self.file), "--check-config", *args]), 2)

    def test_pinned_grid(self):
        file = str(self.file)
        target = str(self.file.with_suffix(".json"))
        result = run("benchmark", "--config", file, "--save-plan", target)
        launch = run("serve", "--config", file, "--check-config", "--plan", target)
        self.assertEqual(launch["selected"], result["fastest_sampled"])
        self.assertEqual(len(launch["candidates"]), 9)
        for plan in launch["candidates"]:
            self.assertEqual(plan["calls"][0]["args"]["policy"], "least_loaded")
            self.assertEqual(plan["calls"][1]["args"]["mode"], "fused")
        self.file.write_text(self.original.replace('choice = "fused"', 'choice = "direct"'))
        self.reject("--plan", target)

    def test_program_and_plan_replay(self):
        grid = self.original.replace(
            'model = "reference"', 'model = "reference"\ntune = { capacity = [8,16] }'
        ).replace("max_plans = 9", "max_plans = 9\nprogram_budget = 2")
        self.file.write_text(grid)
        file = str(self.file)
        saved = self.file.with_suffix(".json")
        report = run("benchmark", "--config", file, "--save-plan", str(saved))
        self.assertEqual(report["programs"], 2)
        self.assertEqual(report["plans"], 18)
        restored = run("serve", "--config", file, "--check-config", "--plan", str(saved))
        self.assertEqual(restored["program"], report["fastest_sampled"]["program"])
        self.assertEqual(restored["selected"], report["fastest_sampled"]["plan"])
        self.assertEqual(len(restored["programs"]), 2)
        record = json.loads(saved.read_bytes())
        for change in (
            self.original,
            grid.replace("program_budget = 2", "program_budget = 1"),
            grid.replace("capacity =", "typo ="),
        ):
            self.file.write_text(change)
            self.reject("--plan", str(saved))
        self.file.write_text(grid)
        record["program"]["parameters"]["capacity"] = 7
        saved.write_text(json.dumps(record))
        self.reject("--plan", str(saved))

    def test_strict(self):
        self.reject("--replicas", "1")
        for a, b in [
            ("max_plans = 9", "max_plans = 8"),
            ("replicas = 2", "replicas = true"),
            ("tune =", "typo ="),
            ("[2, 4, 8]", "[2, 0, 8]"),
            ("version = 1", "version = 2"),
            ('"local"', '"not.available"'),
            ("grant = [", "grants = ["),
        ]:
            with self.subTest(b=b):
                self.file.write_text(self.original.replace(a, b))
                self.reject()

    def test_listener(self):
        self.assertIs(protect(self, "::1", None), self)
        with self.assertRaises(Invalid):
            protect(self, "0.0.0.0", None)
        with patch.dict(os.environ, {"EVOLVE_TEST": "x" * 32}):
            sent = []

            async def send(msg):
                sent.append(msg)

            async def app(*args):
                sent.append("ok")

            with self.assertRaises(Invalid):
                protect(app, "worker.internal", None)
            self.assertTrue(callable(protect(app, "0.0.0.0", "EVOLVE_TEST")))
            listener = protect(app, "worker.internal", "EVOLVE_TEST")
            header = (b"authorization", b"Bearer " + b"x" * 32)
            for headers in ([], [header, header], [header]):
                asyncio.run(listener(dict(type="http", headers=headers), None, send))
            self.assertEqual([sent[0]["status"], sent[2]["status"], sent[-1]], [401, 401, "ok"])


class Traffic(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        catalog = Catalog.bundled()
        args = parser().parse_args(["serve", "--config", str(EXAMPLE)])
        configure(args)
        providers = [Reference(), Reference()]
        self.options = plans(args, catalog, capabilities(providers))
        self.fleet = Fleet(catalog, providers, self.options[0])
        self.control = Control(self.fleet, catalog, self.options)

    async def test_interleaved_requests(self):
        async with self.fleet:
            expected = await self.fleet.generate((1, 2), limit=14)
            values = await asyncio.gather(*(self.fleet.generate((1, 2), limit=14) for _ in range(40)))
            self.assertEqual(values, [expected] * 40)
            self.assertEqual(len(self.fleet._requests), 0)
            self.assertEqual(self.control.epoch, 0)
            self.assertEqual(self.fleet.plan.id, self.options[0].id)

    async def test_request_keeps_original_plan(self):
        async with self.fleet:
            initial = self.fleet.current
            stream = self.fleet.submit((1, 2, 3), limit=11)
            old = self.fleet._requests[stream.id]
            revision = self.control.revision
            target = self.options[-1].id
            result = self.control.activate(target, revision)
            self.assertEqual(old.assignment, initial)
            self.assertEqual(old.assignment.quantum, 4)
            self.assertEqual(self.fleet.current.quantum, 8)
            with self.assertRaises(Invalid):
                self.control.activate(initial.id, revision)
            with self.assertRaises(Invalid):
                self.control.activate("sha256:" + "0" * 64, result["revision"])
            concurrent = self.fleet.submit((1, 2, 3), limit=11)
            self.assertEqual(self.fleet._requests[concurrent.id].assignment.id, target)
            self.assertEqual([t async for t in stream], [t async for t in concurrent])
            stats = self.control.handle({"action": "stats"})
            self.assertEqual(stats["counters"][initial.id]["generated_tokens"], 11)
            self.assertEqual(stats["counters"][target]["in_flight"], 0)
            self.assertGreater(stats["counters"][target]["first_token_ns"], 0)
            self.assertEqual(self.control.activate(initial.id, result["revision"])["plan"], initial.id)
            with self.assertRaises(Invalid):
                self.control.activate(target, revision)

    async def test_socket(self):
        from evolve.cli.control import exchange, listen

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "operator.sock"
            async with self.fleet, listen(self.control, path):
                state = await exchange(path, {"action": "status"})
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                candidates = await exchange(path, {"action": "plans", "offset": 2, "limit": 1})
                self.assertEqual(candidates["candidates"][0]["id"], self.options[2].id)
                change = dict(action="activate", expected=state["revision"], plan=self.options[2].id)
                self.assertEqual((await exchange(path, change))["plan"], self.options[2].id)
                with self.assertRaises(Invalid):
                    await exchange(path, change)
                with self.assertRaises(Invalid):
                    await exchange(path, dict(action="stats", extra="anything"))
                self.assertNotIn("prompt", (await exchange(path, dict(action="stats"))))
            self.assertFalse(path.exists())

    async def test_busy_or_world_readable_directory(self):
        from evolve.cli.control import listen

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "operator.sock"
            path.write_text("occupied")
            with self.assertRaises(OSError):
                async with listen(self.control, path):
                    self.fail()
            self.assertEqual(path.read_text(), "occupied")
            Path(tmp).chmod(0o755)
            with self.assertRaises(Invalid):
                async with listen(self.control, path):
                    self.fail()
