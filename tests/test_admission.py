import unittest

from tests import fixture
from tests.test_library import coverage, fixed
from verified_serving.admission import Review, assess
from verified_serving.library import Catalog, Invalid, identity


def saving(parent, name, size, *, prompt=2048, objective="prompt_steps", **kwargs):
    trial = dict(
        baseline=identity(parent),
        objective=objective,
        workload=dict(batch=2, prompt=prompt),
        parameters={},
        baseline_parameters={},
    )
    return fixed(name, size, trial=trial, **kwargs)


class Admission(unittest.TestCase):
    def setUp(self):
        self.catalog = fixture.original()
        self.baseline = self.catalog.get(self.catalog.family("prefill.fixed").id)

    def gain(self, *records):
        return assess(self.catalog, self.catalog.extend(records))

    def test_only_new_work_and_resource_improvement(self):
        trial = saving(self.baseline, "step", 768)
        self.assertEqual(self.gain(trial)[identity(trial)]["kind"], "fewer-prompt-steps")
        for size, prompt in [(2, 2048), (1024, 200), (513, 1024)]:
            with (
                self.subTest(size=size, prompt=prompt),
                self.assertRaisesRegex(Invalid, "did not decrease"),
            ):
                self.gain(saving(self.baseline, "short", size, prompt=prompt))
        with self.assertRaisesRegex(Review, "already selectable"):
            self.gain(saving(self.baseline, "old", 1024))
        with self.assertRaisesRegex(Review, "independent evaluation"):
            self.gain(saving(self.baseline, "unproven", 768, objective="memory"))
        with self.assertRaises(Review):
            self.gain(trial, fixed("extra", 944))

    def test_merge_two_existing_nodes_without_new_code(self):
        a, b = fixed("a", 320), fixed("b", 640)
        old = self.catalog.extend([a, b])
        edge = dict(kind="equal", left=identity(a), right=identity(b))
        self.assertEqual(assess(old, old.extend([edge]))[identity(edge)]["kind"], "equal")

    def test_new_unconditional_evidence_preserves_older_guarded_claims(self):
        a, b = fixed("earlier", 37), fixed("later", 38)
        unconditional = dict(kind="equal", left=identity(a), right=identity(b))
        narrow = dict(unconditional, when=["batch.one"])
        before = self.catalog.extend([a, b, narrow])
        broad = before.extend([unconditional])
        self.assertEqual(assess(before, broad)[identity(unconditional)]["kind"], "equal")
        self.assertIn(identity(narrow), broad.objects)
        self.assertEqual(set(broad.equivalents("earlier")), {identity(a), identity(b)})
        rebuilt = type(before).empty().extend(reversed(tuple(broad.objects.values())))
        self.assertEqual(rebuilt.id, broad.id)
        later = dict(unconditional, when=["cpu"])
        with self.assertRaisesRegex(Review, "already established"):
            assess(broad, broad.extend([later]))

    def test_reparametrize_a_family(self):
        old = self.catalog.get(self.catalog.family("prefill.blocks").id)

        def extended(default):
            return fixed(
                "every",
                "$n",
                mode="$m",
                parameters={
                    "n": dict(min=1, max=65536, default=default),
                    "m": dict(choices=["direct", "fused"], default="direct"),
                },
            )

        def publish(default):
            wider = extended(default)
            edge = coverage(old, wider, n=["mul", 64, "$blocks"], m="$choice")
            return self.gain(wider, edge)[identity(wider)]

        self.assertEqual(publish(777)["kind"], "generalize")
        with self.assertRaisesRegex(Review, "already selectable"):
            publish(512)

    def test_genuine_decomposition(self):
        a = dict(
            kind="rewrite",
            name="a",
            match=["route"],
            plan=[dict(op="assign", args=dict(policy="least_loaded"))],
        )
        b = fixed("b", 100)
        original = dict(
            kind="rewrite", name="whole", match=["route", "prefill"], plan=a["plan"] + b["plan"]
        )
        before = Catalog.empty().extend([original])
        split = dict(original, name="assembled", plan=[dict(use=identity(x), args={}) for x in (a, b)])
        after = before.extend([a, b, split, coverage(original, split)])
        gains = assess(before, after)
        self.assertEqual(gains[identity(split)]["cuts"], [1])
        self.assertEqual(gains[identity(a)]["kind"], "component")
        self.assertEqual(gains[identity(b)]["kind"], "component")

    def test_single_use_wrapper_is_never_a_split(self):
        original = self.catalog.get(self.catalog.family("prefill.bulk").id)
        wrapper = dict(
            kind="rewrite", name="alias", match=["prefill"], plan=[dict(use=identity(original), args={})]
        )
        with self.assertRaisesRegex(Review, "already selectable"):
            self.gain(wrapper, coverage(original, wrapper))
