import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from evolve.formal import attest, refinement
from evolve.formal.rattle import build
from evolve.library import Catalog, Invalid
from evolve.library.data import frozen
from evolve.library.expr import literal


class NativeBinding(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog.bundled()
        self.edge = next(
            e
            for e in self.catalog.relations.values()
            if e.kind == "specialize" and self.catalog.family(e.left).name == "prefill.fixed"
        )

    def test_missing_toolchain_fails_closed(self):
        from unittest.mock import patch

        with (
            patch.dict(os.environ, {"EVOLVE_RATTLE_SDK": "", "EVOLVE_RATTLE_SDK_ID": ""}),
            self.assertRaises(Invalid),
        ):
            attest.certify(self.catalog, [self.edge.id], None, {})

    def test_wrong_specialization_is_in_the_domain(self):
        candidate = replace(self.edge, mapping=frozen({"tokens": literal(256)}))
        self.catalog.family(candidate.right).domain.bind({"tokens": 256})
        damaged = replace(self.catalog, relations=frozen({candidate.id: candidate}))
        code, _ = refinement.emit(damaged, [candidate.id])
        self.assertIn("512i64 == 256i64", code)
        if os.environ.get("EVOLVE_RATTLE_SDK"):
            with self.assertRaisesRegex(Invalid, "Rattle theorem rejected"):
                build(code, attest.PRELUDE)

    def test_native_receipt_has_exact_scope(self):
        if not os.environ.get("EVOLVE_RATTLE_SDK"):
            self.skipTest("Install the Rattle proof kit")
        files = {}
        keys = [self.edge.id]
        with tempfile.TemporaryDirectory() as directory:
            rows = attest.certify(self.catalog, keys, Path(directory), files)
            receipt = dict(checked=keys, files=files, antt=rows)
            attest.verify(receipt)
            with self.assertRaisesRegex(Invalid, "scope"):
                attest.verify(dict(receipt, checked=[]))
            files["Binding0.verdict"] = "sha256:" + "0" * 64
            with self.assertRaisesRegex(Invalid, "Damaged native"):
                attest.verify(receipt)

    @unittest.skipUnless(os.environ.get("EVOLVE_RATTLE_SDK"), "Install the Rattle proof kit")
    def test_conditional_control_space_across_two_targets(self):
        from evolve.formal.check import check
        from evolve.providers.space import configured

        program = configured("transformers", devices=("cpu", "cuda"), context=8192)
        space = program.catalog()
        proof = check(space, include_kernel=False, machine=True)
        attest.verify(proof, os.environ["EVOLVE_RATTLE_SDK_ID"])
        self.assertEqual(proof["snapshot"], space.id)
        self.assertGreater(proof["obligations"], len(program.domain.parameters))
