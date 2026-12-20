import asyncio
import io
import json
from unittest.mock import patch

from evolve.cli import parser
from evolve.cli.config import configure, plans
from evolve.cli.observe import observe
from evolve.library import Catalog, export, identity
from evolve.participation import github, outbox
from evolve.providers.reference import Reference
from evolve.runtime.fleet import Fleet, capabilities
from evolve.runtime.live import Control

from .support import Deployment, proposal


class Receiver:
    def __init__(self):
        self.available = True
        self.reports = []

    def open(self, request, timeout):
        if not self.available:
            raise OSError("offline")
        report = json.loads(request.data)
        key = identity(report)
        self.reports.append((request.full_url, request.get_header("Idempotency-key"), report))
        reply = io.BytesIO(json.dumps(dict(state="received", id=key)).encode())
        reply.status = 202
        return reply


class Sharing(Deployment):
    async def run_service(self):
        args = parser().parse_args(["serve", "--config", str(self.config)])
        configure(args)
        catalog = Catalog.bundled()
        workers = [Reference()]
        grid = plans(args, catalog, capabilities(workers))
        service = Fleet(catalog, workers, grid[0])
        control = Control(service, catalog, grid)
        async with observe(args, catalog, service, workers, None), service:
            await service.generate([7, 8], limit=5)
            control.activate(grid[1].id, control.revision)
            await service.generate([7, 8], limit=9)
        return {plan.id: count for plan, count in zip(grid, [5, 9], strict=True)}

    def test_private_reports_are_independent_of_contributions(self):
        endpoint = "https://receiver.invalid/v1"
        metrics = self.home / "metrics"
        metrics.write_text(
            'vllm:num_requests_running{model_name="private-model"} 4\n'
            'vllm:num_requests_running{model_name="private-model"} 2\n'
            "vllm:local_histogram 12\n"
        )
        diagnostics = ("diagnostics", "--file", metrics, "--metric", "local_histogram")
        digest = self.cli("community", "notice")["digest"]
        enable = ("community", "enable", "--accept", digest, "--share")
        receiver = Receiver()
        self.enterContext(patch("urllib.request.build_opener", return_value=receiver))
        publish = self.enterContext(patch.object(github, "publish", return_value=("submitted", 7)))
        self.assertIsNone(self.cli(*diagnostics)["sharing"])
        self.assertFalse(outbox.profile().exists())
        self.assertFalse(receiver.reports)
        self.cli("community", "enable", "--share", "measurements", "--endpoint", endpoint, expected=2)

        receiver.available = False
        self.cli(*enable, "measurements", "--endpoint", endpoint)
        for _ in range(2):
            self.assertEqual(self.cli(*diagnostics)["sharing"], "pending")
        self.assertEqual(self.cli("community", "status")["pending"], 1)
        receiver.available = True
        self.assertEqual(self.cli("community", "sync")["sent"], 1)
        self.assertEqual(receiver.reports[0][2]["data"]["metrics"]["num_requests_running"]["sum"], 6)
        run = self.cli("benchmark", "--config", self.config)
        self.assertEqual(run["sharing"], "acknowledged")
        plans_by_count = asyncio.run(self.run_service())
        samples, live = [], {}
        for route, key, report in receiver.reports:
            self.assertEqual(route, endpoint + "/measurements")
            self.assertEqual(key, identity(report))
            data = report["data"]
            for prohibited in (
                "private-model",
                "local_histogram",
                str(self.home),
                "reference",
                "requests.jsonl",
            ):
                self.assertNotIn(prohibited, json.dumps(report))
            self.assertFalse({"prompt", "output", "tokens", "model", "labels"} & data.keys())
            if report["kind"] == "measurement":
                samples.append(data)
                self.assertTrue(data["hardware"] and data["bindings"])
                self.assertEqual(set(data["program"]), {"entry", "snapshot", "positions"})
            if report["kind"] == "live":
                live[data["plan"]] = data["counters"]["generated_tokens"]
        self.assertEqual(live, plans_by_count)
        self.assertEqual({s["plan"] for s in samples}, {r["plan"] for r in run["results"]})
        self.assertEqual([s["plan"] for s in samples if s["selected"]], [run["fastest_sampled"]])
        self.assertIsNone(outbox.share("contribution", lambda: {}))
        publish.assert_not_called()
        receiver.available = False
        self.assertEqual(self.cli(*diagnostics)["sharing"], "pending")
        self.assertEqual(self.cli("community", "disable")["pending"], 0)
        receiver.available = True
        count = len(receiver.reports)
        self.assertFalse(self.cli("community", "sync")["enabled"])

        original, record = proposal()
        base = Catalog.empty().extend(original)
        snapshot = self.home / "before"
        export(base, snapshot)
        library = ("--snapshot", snapshot, "--expected", base.id)
        draft = self.home / "draft.json"
        draft.write_text(json.dumps(record))
        package = self.cli(*library, "package", draft, "--out", self.home / "library")
        admission = self.cli(*library, "check", "--admission", "--reference-test", package["path"])
        self.assertIn(identity(record), admission["gains"])
        delta = dict(base=base.id, records=[record])
        with (
            patch.object(github, "account", return_value="author"),
            patch.object(github, "target", return_value="author/EVOLVE"),
        ):
            self.cli(*enable, "contributions")
        self.assertIsNone(self.cli(*diagnostics)["sharing"])
        for _ in range(2):
            self.assertEqual(outbox.share("contribution", lambda: delta), "acknowledged")
        publish.assert_called_once()
        self.assertEqual(publish.call_args.args[0], delta)
        with patch.object(github, "status", return_value=("merged", 7)):
            self.assertEqual(self.cli("community", "sync")["contributions"][0]["state"], "merged")
        self.assertEqual(len(receiver.reports), count)
