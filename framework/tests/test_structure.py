import unittest
from pathlib import Path

from evolve.library import Invalid
from tools.architecture import architecture


class Roles(unittest.TestCase):
    def check(self, role, source):
        architecture(Path("framework/evolve") / role / "new" / "source.py", source)

    def test_independent_extension(self):
        self.check("providers", "from ...runtime.contract import Contract\nsize = 4096")
        self.check("library", "from ..domain import Domain\nsize = 16")
        self.check("cli", "import os\nvalue=os.environ.get('SETTING')")
        self.check("runtime", "import os\nnonce = os.getpid()")

    def test_direction_and_inputs(self):
        for role, source in [
            ("providers", "from ...cli import run"),
            ("runtime", "from evolve.providers import draft"),
            ("library", "from ... import runtime"),
            ("library", "from ...runtime.contract import State"),
            ("library", "import torch.nn as nn"),
            ("formal", "from ...providers.space import Program"),
            ("runtime", "import tools"),
            ("library", "import os as config\nsize=config.getenv('WIDTH')"),
            ("runtime", "from os import environ as options\nsize=options['WIDTH']"),
            ("providers", "from sys import argv as args\nmode=args[1]"),
            ("runtime", "import os\nmode=getattr(os,'environ')"),
            ("providers", "import argparse as cmd"),
            ("protocol", "exec('x=1')"),
            ("library", "from importlib import import_module as load\nload('plugin')"),
        ]:
            with self.subTest(source=source), self.assertRaises(Invalid):
                self.check(role, source)
