import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from evolve.cli import main
from evolve.library import Catalog


class Deployment(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, EVOLVE_HOME=str(self.home)))
        self.config = self.home / "service.toml"
        self.config.write_text("""version = 1

[program]
model = "reference"

[server]
tokenizer = "bytes"
served_name = "service"

[[rewrite]]
entry = "placement"

[[rewrite]]
entry = "prefill.blocks"

[[rewrite]]
entry = "local"

[[rewrite]]
entry = "generation"
parameters = { grant = 4 }
tune = { grant = [2,4] }

[search]
max_plans = 2
trials = 1
concurrency = 2
prompt = [4,5,6]
limit = 13
""")

    def cli(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([str(value) for value in args])
        self.assertEqual(status, expected, err.getvalue())
        if expected:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
            return err.getvalue()
        return json.loads(out.getvalue())


def proposal():
    catalog = Catalog.bundled()
    original = [
        catalog.get(catalog.family(name).id)
        for name in ("placement", "prefill.blocks", "local", "generation")
    ]
    record = dict(
        kind="rewrite",
        name="long",
        match=["prefill"],
        plan=[dict(op="ingest", args=dict(mode="fused", tokens=3072))],
        trial=dict(
            baseline=catalog.family("prefill.blocks").id,
            baseline_parameters={},
            parameters={},
            objective="prompt_steps",
            workload=dict(batch=1, prompt=3072),
        ),
    )
    return original, record
