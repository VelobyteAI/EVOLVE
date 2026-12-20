import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from tests.test_library import fixed
from verified_serving.cli import main
from verified_serving.library import Catalog


def run(*args):
    f = StringIO()
    with redirect_stdout(f):
        status = main(args)
    assert status == 0
    return json.loads(f.getvalue())


class Commands(unittest.TestCase):
    def test_demo(self):
        with tempfile.TemporaryDirectory() as directory:
            mode = ["demo", "--replicas", "2", "--install", directory]
            one = run(*mode, "--migrate")
            two = run(*mode, "--restore", one["installation"])
            self.assertEqual(two, one)
            self.assertEqual(one["metrics"]["transfers"], 1)

    def test_author(self):
        with tempfile.TemporaryDirectory() as directory:
            r = Path(directory)
            f = r / "draft.json"
            f.write_text(json.dumps(fixed("my.custom", 70)))
            result = run("package", str(f), "--out", str(r / "packages"))
            receipt = run("check", result["path"])
            self.assertEqual(receipt["snapshot"], result["snapshot"])
            self.assertEqual(receipt["families"], len(Catalog.bundled().families) + 1)

    def test_read(self):
        with tempfile.TemporaryDirectory() as directory:
            p = str(Path(directory, "snapshot"))
            snap = run("export", p)["snapshot"]
            listed = run("--snapshot", p, "--expected", snap, "list")
            self.assertEqual(snap, listed["snapshot"])
            self.assertEqual(run("inspect", "prefill.fixed")["resolved"]["blocks"], 8)
            self.assertEqual(len(run("refine", "prefill.fixed", "--lock", "0.tokens")["samples"]), 2)
            matches = run("match", "--limit", "1")
            self.assertEqual(len(matches), 1)
            self.assertFalse(matches[0]["missing"])
            pending = run("match", "--pending", "--limit", "100")
            self.assertIn("placement", [o["name"] for o in pending])
            self.assertIn(
                "reusable", next(o["missing"] for o in pending if o["name"] == "prefix.placement")
            )
            self.assertTrue(run("search"))

    def test_benchmark(self):
        result = run("benchmark", "--trials", "2")
        self.assertEqual(result["results"][0]["plan"], result["baseline"])
        for row in result["results"]:
            self.assertEqual(len(row["samples_ns"]), 2)


class Http(unittest.IsolatedAsyncioTestCase):
    async def test_service(self):
        import asyncio

        from verified_serving.providers.reference import Reference
        from verified_serving.runtime.fleet import Fleet
        from verified_serving.runtime.http import Application

        async with Fleet(Catalog.bundled(), [Reference()]) as fleet:
            app = Application(fleet)

            async def request(path="/v1/generate", method="POST", **body):
                inbox = asyncio.Queue()
                await inbox.put(dict(type="http.request", body=json.dumps(body).encode()))
                messages = []

                async def send(item):
                    messages.append(item)

                await app(dict(type="http", path=path, method=method), inbox.get, send)
                return messages[0]["status"], b"".join(m["body"] for m in messages[1:])

            self.assertEqual((await request("/ready", "GET"))[0], 200)
            self.assertEqual((await request(tokens=[9], max_tokens=2))[0], 200)
            status, output = await request(tokens=[42], max_tokens=3, stream=True)
            self.assertEqual(status, 200)
            self.assertEqual(output.count(b'"token"'), 3)
            self.assertIn(b"[DONE]", output)
            self.assertEqual((await request(tokens=[], max_tokens=2))[0], 400)
            await fleet.drain()
            self.assertEqual((await request(tokens=[42], max_tokens=1))[0], 503)
