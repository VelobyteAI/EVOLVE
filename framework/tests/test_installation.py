import json
from pathlib import Path

from evolve.formal.source import check_source
from evolve.library import Invalid
from evolve.runtime.installation import inspect_pin
from tools.architecture import architecture

from .support import Deployment


class Installation(Deployment):
    def test_deploy_pin_and_restore(self):
        path = self.home / "winner.json"
        sample = self.cli("benchmark", "--config", self.config, "--save-plan", path)
        launch = ("serve", "--check-config", "--config", self.config, "--plan", path)
        checked = self.cli(*launch)
        self.assertEqual(len(checked["candidates"]), 2)
        self.assertEqual(checked["selected"], sample["fastest_sampled"])
        self.assertEqual(checked["snapshot"], sample["snapshot"])
        winner = json.loads(path.read_bytes())
        path.write_text(json.dumps(dict(winner, execution="sha256:" + "0" * 64)))
        self.cli(*launch, expected=2)
        self.cli(*launch, "--replicas", "2", expected=2)

        root = self.home / "install"
        args = ("demo", "--install", root, "--replicas", 2)
        run = self.cli(*args, "--migrate")
        pin = run["installation"]
        self.assertEqual(run["metrics"]["transfers"], 1)
        self.assertEqual(self.cli(*args, "--restore", pin), run)
        self.assertEqual(self.cli("inspect-installation", root, pin)["plan"], run["plan"])
        artifact = root / "objects" / inspect_pin(root, pin)["artifact"][7:]
        artifact.write_bytes(b"changed")
        self.cli(*args, "--restore", pin, expected=2)
        self.assertFalse(self.cli("community", "status")["enabled"])

        member = Path("framework/evolve/toolchains/providers/example/observe/__init__.py")
        registration = """class Clock:
    def __init__(self,output_dir):
        self.output_dir=output_dir

    def stop(self):
        return {"ticks":1}


def available():
    return True


def register(observer):
    observer.provider("example.clock",method="direct",metrics=("ticks",),run=Clock,supports=available)
"""
        architecture(member, registration)
        for location, source in (
            (member, registration.replace("observer.provider", "observer.remove")),
            (Path("framework/evolve/runtime/feature.py"), "from ..providers import draft"),
            (Path("framework/evolve/library/feature.py"), 'import os\nvalue = os.environ["EXTRA"]'),
        ):
            with self.subTest(location=location), self.assertRaises(Invalid):
                architecture(location, source)
        check_source("sample.py", b'value = "# syntax"')
        with self.assertRaises(Invalid):
            check_source("sample.py", b"value = 1 # comment")
