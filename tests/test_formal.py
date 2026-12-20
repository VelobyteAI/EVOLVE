import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import fixture
from tests.test_library import coverage, fixed
from verified_serving.formal.check import check
from verified_serving.formal.emit import script
from verified_serving.library import Catalog, identity


@unittest.skipUnless(shutil.which("lean"), "Install Lean to check proof terms")
class Generated(unittest.TestCase):
    def test_detects_map_drift_even_if_target_binding_is_legal(self):
        original = fixture.original()
        edge = original.presets[original.family("prefill.fixed").id]
        # Leave every auxiliary theorem unchanged. Corrupt only the actual
        # Preset binding. 256 belongs to the new domain but broke the old pin.
        source, _ = script(original, [edge.id])
        line = "bind := fun _p _i => if _i = 0 then (512 : Int)"
        self.assertEqual(source.count(line), 1)
        modified = source.replace(line, line.replace("512", "256"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Modified.lean"
            path.write_text(modified)
            result = subprocess.run(["lean", "-j2", str(path)], capture_output=True, text=True, timeout=45)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("type mismatch", (result.stdout + result.stderr).lower())

    def test_symbolic_edge_and_guarded_projection(self):
        a = fixed("one", "$w", parameters={"w": dict(min=1, max=1024, default=32)}, requires=["cpu"])
        b = fixed("two", ["add", "$x", 1], parameters={"x": dict(min=0, max=1024, default=12)})
        c = fixed("three", 100)
        d = fixed("four", 120, requires=["batch.one"])
        guarded = dict(kind="equal", left=identity(c), right=identity(d), when=["batch.one"])
        lib = Catalog.empty().extend([a, b, c, d, guarded, coverage(a, b, x=["sub", "$w", 1])])
        receipt = check(lib, include_kernel=False)
        self.assertEqual(receipt["checked"], sorted(lib.objects))
        self.assertGreaterEqual(receipt["obligations"], 10)
