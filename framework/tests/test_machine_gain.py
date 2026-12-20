import copy
import os
import unittest

from evolve.admission import assess
from evolve.formal import attest, refinement
from evolve.formal.rattle import build
from evolve.library import Catalog, Invalid, identity

from tests.test_admission import saving
from tests.test_gain_proof import relation
from tests.test_library import coverage, fixed


@unittest.skipUnless(os.environ.get("EVOLVE_RATTLE_SDK"), "Install the Rattle proof kit")
class MachineGains(unittest.TestCase):
    def reject(self, base, addition, kind):
        result = base.extend([addition])
        gains = {identity(addition): dict(kind=kind)}
        code, _ = refinement.emit(result, gains, admission=dict(previous=base.id, gains=gains))
        self.assertIn("fn gain_", code)
        with self.assertRaisesRegex(Invalid, "Rattle theorem rejected"):
            build(code, attest.PRELUDE)

    def accept(self, base, additions):
        result = base.extend(additions)
        gains = assess(base, result)
        receipt = dict(
            checked=sorted(gains),
            snapshot=result.id,
            files={},
            admission=dict(previous=base.id, gains=gains),
        )
        receipt["antt"] = attest.certify(
            result, gains, None, receipt["files"], admission=receipt["admission"]
        )
        attest.verify(receipt)
        damaged = copy.deepcopy(receipt)
        damaged["admission"]["previous"] = identity([])
        with self.assertRaisesRegex(Invalid, "native gain"):
            attest.verify(damaged)

    def test_prior_fixed_and_symbolic_domains(self):
        old = Catalog.empty().extend(fixed(f"original{i}", i) for i in range(101, 201))
        reused = fixed("newfamily", "$n", parameters={"n": dict(min=11, max=300, default=150)})
        self.reject(old, reused, "generalize")
        original = old.get(old.family("original101").id)
        self.accept(old, [saving(original, "distinct", 201)])
        base = Catalog.bundled()
        before = base.get(base.family("prefill.fixed").id)
        self.reject(base, saving(before, "used", 1024), "fewer-prompt-steps")

    def test_partition_is_closed_under_all_prior_guards(self):
        a, b, c = [fixed(n, v) for n, v in [("a", 10), ("b", 20), ("c", 30)]]
        base = Catalog.empty().extend([a, b, c, relation(a, b), relation(b, c, when=["batch.one"])])
        self.reject(base, relation(a, c, when=["batch.one"]), "equal")
        self.accept(base, [relation(a, c)])

    def test_structural_gains(self):
        head = dict(
            kind="rewrite",
            name="route",
            match=["route"],
            plan=[dict(op="assign", args=dict(policy="round_robin"))],
        )
        tail = fixed("part", 100)
        original = dict(
            kind="rewrite", name="whole", match=["route", "prefill"], plan=head["plan"] + tail["plan"]
        )
        base = Catalog.empty().extend([original])
        pieces = dict(original, name="parts", plan=[dict(use=identity(f), args={}) for f in (head, tail)])
        self.accept(base, [head, tail, pieces, coverage(original, pieces)])
        a, b = fixed("a", 1), fixed("b", 2)
        both = fixed("both", "$n", parameters=dict(n=dict(min=1, max=2, default=1)))
        self.accept(Catalog.empty().extend([a, b]), [both, coverage(a, both, n=1), coverage(b, both, n=2)])
