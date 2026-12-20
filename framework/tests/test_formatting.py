import unittest

from evolve.cli.author import source_lines
from evolve.library import Invalid
from evolve.library.algorithm import content


class Formatting(unittest.TestCase):
    def test_package_source_indentation(self):
        fn = dict(body=["  value "], ensures=["  value == result "], proof=["  proof_input  "])
        alg = dict(
            inputs={"size": "$range"},
            body=["if budget < remaining {", "  budget", "} else {", "  remaining", "}"],
            functions=[fn],
        )
        draft = dict(name=" preserve ", plan=[dict(rattle=alg, args={"mode": " keep "})])
        source_lines(draft)
        self.assertEqual(content(alg["body"]), "if budget < remaining { budget } else { remaining }")
        self.assertEqual(fn, dict(body=["value"], ensures=["value == result"], proof=["proof_input"]))
        self.assertEqual(draft["plan"][0]["args"]["mode"], " keep ")
        self.assertEqual(draft["name"], " preserve ")

    def test_strict_submission_and_no_hidden_text(self):
        with self.assertRaises(Invalid):
            content(["  budget "])
        for literal in ["  // hidden", " budget /* hidden */", "  ", "\tbudget"]:
            alg = dict(body=[literal])
            source_lines(dict(plan=[dict(rattle=alg)]))
            with self.assertRaises(Invalid):
                content(alg["body"])
