import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evolve.cli import community
from evolve.cli.diagnostics import aggregate
from evolve.library import Invalid

from tests.test_cli import run


class Sharing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, EVOLVE_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.file = Path(tmp.name) / "prom"
        self.file.write_text(
            'vllm:time_to_first_token_seconds_sum{model_name="private/name"} 9\n'
            'vllm:time_to_first_token_seconds_count 3\nvllm:num_requests_running{worker="A"} 4\n'
            'vllm:num_requests_running{worker="B"} 2\nvllm:local_metric 42\n'
        )
        self.diagnostics = ["diagnostics", "--file", str(self.file), "--metric", "local_metric"]
        self.enable = [
            "community",
            "enable",
            "--endpoint",
            "https://receiver.invalid/v1",
            "--accept",
            community.VERSION,
        ]

    def test_offline(self):
        with patch.object(community, "deliver", side_effect=AssertionError("network")):
            result = run(*self.diagnostics)
            self.assertIsNone(result["sharing"])
            self.assertFalse(community.profile().exists())
            self.assertEqual(result["metrics"]["num_requests_running"]["sum"], 6)
            self.assertEqual(result["cumulative_means"]["time_to_first_token_seconds"], 3)
            self.assertNotIn("private", json.dumps(result))

    def test_pending_redaction_and_retry(self):
        with patch.object(community, "deliver", side_effect=OSError("offline")):
            run(*self.enable)
            for _ in range(2):
                self.assertEqual(run(*self.diagnostics)["sharing"], "pending")
            self.assertEqual(run("community", "status")["pending"], 1)
        with patch.object(community, "deliver") as send:
            self.assertEqual(run("community", "sync")["sent"], 1)
            body = send.call_args.args[2]
            self.assertNotIn(b"private", body)
            self.assertNotIn(b"local_metric", body)
            self.assertIn(b"num_requests_running", body)
            with patch.object(community, "VERSION", "changed"):
                self.assertIsNone(run(*self.diagnostics)["sharing"])
            run("community", "disable")
            run(*self.diagnostics)
            send.assert_called_once()

    def test_benchmark(self):
        run(*self.enable)
        with patch.object(community, "deliver") as send:
            result = run("benchmark", "--trials", "1", "--max-plans", "1", "--limit", "4")
            payload = json.loads(send.call_args.args[2])
            data = payload["data"]
            self.assertEqual(data["plan"], result["fastest_sampled"])
            self.assertNotIn("prompt", data)
            self.assertNotIn("output", data)
            self.assertTrue(data["bindings"])

    def test_no_unrecognized_export(self):
        with self.assertRaises(Invalid):
            aggregate(b'api_key{anything="A"} 1\n')
        with self.assertRaises(Invalid):
            aggregate(b"vllm:num_requests_running NaN\n")

    def test_data_is_separate_from_transport_and_disabled_by_scope(self):
        with patch.object(community, "deliver", return_value=("queued", None)) as send:
            run(*self.enable, "--share", "contributions")
            self.assertIsNone(run(*self.diagnostics)["sharing"])
            send.assert_not_called()
            sample = {"base": "sha256:" + "1" * 64, "records": []}
            self.assertEqual(community.share("contribution", lambda: sample), "acknowledged")
            self.assertEqual(send.call_args.args[0], "https://receiver.invalid/v1/contributions")
            self.assertEqual(json.loads(send.call_args.args[2])["data"], sample)
            self.assertEqual(community.share("contribution", lambda: sample), "acknowledged")
            send.assert_called_once()
            with patch.object(community, "_request", return_value=("merged", 72)):
                row = run("community", "sync")["contributions"][0]
                self.assertEqual((row["state"], row["pr"]), ("merged", 72))
            run("community", "disable")
            run(*self.enable, "--share", "measurements")
            self.assertIsNone(community.share("contribution", lambda: sample))
            self.assertEqual(run(*self.diagnostics)["sharing"], "acknowledged")
            self.assertEqual(send.call_args.args[0], "https://receiver.invalid/v1/measurements")
            self.assertFalse(run("community", "status")["contributions"])

    def test_no_private_identifiers_or_string_controls(self):
        run(*self.enable, "--share", "measurements")
        with patch.object(community, "deliver") as send:
            run("benchmark", "--trials", "1", "--max-plans", "1", "--drafter", "repeat")
            raw = send.call_args.args[2]
            data = json.loads(raw)["data"]
            self.assertNotIn(b"repeat", raw)
            self.assertNotIn(b"reference", raw)
            self.assertEqual(set(data["program"]), {"entry", "snapshot", "positions"})
            for term in data["bindings"]:
                self.assertEqual(set(term), {"entry", "positions"})
                self.assertTrue(all(type(v) is int for v in term["positions"]))

    def test_histograms_and_rate(self):
        previous = self.file.parent / "before"
        previous.write_text("vllm:prompt_tokens_total 10\nvllm:generation_tokens_total 12\n")
        self.file.write_text(
            self.file.read_text() + "vllm:prompt_tokens_total 24\nvllm:generation_tokens_total 2\n"
            'vllm:time_to_first_token_seconds_bucket{le="0.5",model_name="confidential"} 19\n'
            'vllm:time_to_first_token_seconds_bucket{le="+Inf",model_name="confidential"} 24\n'
        )
        run(*self.enable)
        with patch.object(community, "deliver") as send:
            row = run(*self.diagnostics, "--previous", str(previous), "--interval", "2")
            self.assertEqual(row["per_second"], {"prompt_tokens_total": 7})
            self.assertEqual(row["buckets"]["time_to_first_token_seconds_bucket"], {"0.5": 19, "+Inf": 24})
            self.assertNotIn(b"confidential", send.call_args.args[2])

    def test_fail_before_proof_or_network(self):
        from evolve.cli import author, parser
        from evolve.library import Catalog, Store
        from evolve.library.data import identity
        from evolve.library.manifest import package_bytes

        from tests.test_library import fixed

        run(*self.enable)
        store = Store(self.file.parent / "private.db")
        catalog = store.publish(Catalog.bundled().objects.values(), expected=store.empty.id)
        new = fixed("latency", 83)
        path = self.file.parent / (identity(new)[7:] + ".json")
        path.write_bytes(package_bytes(new))
        with (
            patch.object(author, "check", side_effect=AssertionError("proof")),
            patch.object(community, "deliver", side_effect=AssertionError("network")),
        ):
            for command in (["contribute"], ["--store", str(store.path), "publish", "--base", catalog.id]):
                args = parser().parse_args([*command, str(path)])
                with self.assertRaisesRegex(ValueError, "Requires review"):
                    args.callback(args, catalog)
            path.write_text(json.dumps(new))
            with self.assertRaisesRegex(ValueError, "canonical"):
                args.callback(args, catalog)
        self.assertEqual(store.load().id, catalog.id)
        self.assertEqual(run("community", "status")["pending"], 0)
