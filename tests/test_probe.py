import unittest
from unittest.mock import patch

from tests.test_admission import saving
from verified_serving.library import Catalog, Invalid, identity
from verified_serving.probe import LIMIT, exercise


class Probe(unittest.TestCase):
    def test_exercises_both_sides_of_relations_without_rebuilding_the_index(self):
        catalog = Catalog.bundled()
        with patch.object(Catalog, "search", side_effect=AssertionError("unneeded index build")):
            report = exercise(catalog, catalog.objects)
        self.assertEqual(len(report["samples"]), len(catalog.families) + 2 * len(catalog.relations))
        self.assertEqual(len({row["cpu"]["output"] for row in report["samples"]}), 1)

    def test_untrusted_sizes_never_control_the_probe(self):
        catalog = Catalog.bundled()
        old = catalog.get(catalog.family("prefill.fixed").id)
        addition = saving(old, "wide", 768, prompt=2**23)
        addition["trial"]["workload"]["batch"] = 65536
        lib = catalog.extend([addition])
        result = exercise(lib, [identity(addition)])
        self.assertEqual(result["tokens"], LIMIT)
        self.assertLess(result["samples"][0]["cpu"]["calls"], 50)
        with patch("verified_serving.probe._target", return_value=(1, 1)):
            with self.assertRaisesRegex(Invalid, "serial target"):
                exercise(lib, [identity(addition)])

    def test_guard_not_satisfied_by_cpu_has_no_sample(self):
        catalog = Catalog.bundled()
        old = catalog.get(catalog.family("prefill.fixed").id)
        addition = saving(old, "hardware", 768, requires=["cuda"])
        result = exercise(catalog.extend([addition]), [identity(addition)])
        self.assertIsNone(result["samples"][0]["cpu"])
