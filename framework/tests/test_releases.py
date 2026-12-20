import tempfile
import unittest
from pathlib import Path

from evolve.library import Catalog, Invalid, Store, export
from evolve.library.releases import changes, update

from tests.test_cli import run
from tests.test_policies import choice


class Snapshots(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.local = Store(self.path / "library.db")
        self.initial = Catalog.bundled()
        self.second = self.initial.extend([choice(self.initial)])
        self.full = self.path / "snapshot"
        self.delta = self.path / "delta"
        export(self.initial, self.full)
        changes(self.initial, self.second, self.delta)

    def test_import_and_reopen_two_generations(self):
        run("--store", str(self.local.path), "sync", str(self.full), "--revision", self.initial.id)
        with self.local.discover() as old:
            answer = update(self.local, str(self.delta), self.second.id)
            self.assertEqual(answer["added"], 1)
            with self.assertRaises(Invalid):
                old.inspect("placement.cooperative")
            with self.local.discover() as current:
                self.assertEqual(current.inspect("placement.cooperative")["snapshot"], self.second.id)
        self.assertEqual(update(self.local, str(self.delta), self.second.id)["added"], 0)
        self.assertEqual(self.local.load(self.initial.id).id, self.initial.id)
        out = self.path / "export"
        run("--store", str(self.local.path), "export", str(out), "--since", self.initial.id)
        self.assertEqual(self.delta.read_bytes(), out.read_bytes())
        cfg = self.path / "deploy.toml"
        offline = Path(__file__).resolve().parents[2] / "examples/offline.toml"
        cfg.write_text(
            'snapshot = "'
            + self.initial.id
            + '"\n'
            + offline.read_text()
            + '\n[library]\nstore = "library.db"\n'
        )
        result = run("serve", "--config", str(cfg), "--check-config")
        self.assertEqual(result["snapshot"], self.initial.id)

    def test_reject_damage_or_history_loss(self):
        update(self.local, str(self.full), self.initial.id)
        self.delta.write_bytes(
            self.delta.read_bytes().replace(b"placement.cooperative", b"placement.damaged")
        )
        with self.assertRaises(Invalid):
            update(self.local, str(self.delta), self.second.id)
        self.assertEqual(self.local.load().id, self.initial.id)
        other = self.path / "other"
        export(self.second, other)
        update(self.local, str(other), self.second.id)
        with self.assertRaises(Invalid):
            update(self.local, str(self.full), self.initial.id)
        self.assertEqual(self.local.load().id, self.second.id)
