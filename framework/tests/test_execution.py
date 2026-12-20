import copy
import os
import unittest
from unittest.mock import patch

from evolve.admission import assess
from evolve.formal import attest, check
from evolve.library import Catalog, Invalid, identity
from evolve.probe import verified

from tests.test_policies import choice


class Execution(unittest.TestCase):
    def setUp(self):
        programs = {key: dict(witnesses=[[0, 1], [1, 2]]) for key in ("a", "b")}
        self.proof = dict(programs=programs, programs_id=identity(programs))
        self.result = dict(
            programs=dict(
                release=identity(programs),
                witnesses=4,
                executions=6,
                by_program={key: dict(witnesses=2, executions=3) for key in programs},
            )
        )

    def test_one_implementation_cannot_cover_another(self):
        attest.execution(self.proof, self.result)
        for field in ("witnesses", "executions"):
            result = copy.deepcopy(self.result)
            counts = result["programs"]["by_program"]
            counts["a"][field] += counts["b"][field]
            counts["b"][field] = 0
            with self.assertRaises(Invalid):
                attest.execution(self.proof, result)

    def test_require_same_releases_and_totals(self):
        for fields in (
            dict(release=identity({})),
            dict(by_program={}),
            dict(witnesses=3),
            dict(executions=5),
        ):
            result = copy.deepcopy(self.result)
            result["programs"].update(fields)
            with self.assertRaises(Invalid):
                attest.execution(self.proof, result)
        with self.assertRaises(Invalid):
            attest.execution(dict(programs=self.proof["programs"]), self.result)

    @unittest.skipUnless(os.environ.get("EVOLVE_RATTLE_SDK"), "Install the Rattle proof kit")
    def test_executes_the_proved_bytes_without_a_second_build(self):
        base = Catalog.bundled()
        catalog = base.extend([choice(base)])
        gains = assess(base, catalog)
        with (
            patch.object(check, "compile_set", wraps=check.compile_set) as compile_set,
            patch("evolve.formal.rattle.compile_set", side_effect=AssertionError("Second compilation")),
        ):
            proof, report = verified(catalog, keys=gains, admission=(base.id, gains))
        compile_set.assert_called_once()
        attest.execution(proof, report)
        self.assertGreater(report["programs"]["executions"], 0)
