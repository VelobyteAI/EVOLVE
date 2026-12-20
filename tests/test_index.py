import os
import random
import unittest

from tests import fixture
from verified_serving.library import Basis, Catalog, Domain, Primitive
from verified_serving.library.native import trie
from verified_serving.library.revision import Revision


def pattern(name, path):
    return dict(kind="rewrite", name=name, match=list(path), plan=[dict(op=op, args={}) for op in path])


def make_catalog():
    return Catalog.empty(Basis({op: Primitive(op, Domain.read({})) for op in "abc"})).extend(
        [
            pattern(f"p{i}", path)
            for i, path in enumerate(["a", "ab", "ba", "aa", "c", "aba", "bc", "a" * 32])
        ]
    )


def reference(catalog, program):
    matches = []
    for start in range(len(program)):
        for key, f in catalog.families.items():
            if key not in catalog.presets and tuple(program[start : start + len(f.pattern)]) == f.pattern:
                matches.append((start, len(f.pattern), key))
    return sorted(matches)


class MatchTests(unittest.TestCase):
    def check(self, native):
        rnd = random.Random(9125)
        catalog = make_catalog()
        search = catalog.search(native=native)
        program = "a" * 32 + "bcabc"
        view = Revision.build(search, program)
        for step in range(180):
            answer = reference(catalog, program)
            actual = [(o.start, len(o.family.pattern), o.family.id) for o in view.offers(lambda _: ())]
            self.assertEqual(answer, actual)
            self.assertEqual(view.rows, Revision.build(search, program).rows)
            self.assertEqual(
                actual,
                [
                    (i, len(o.family.pattern), o.family.id)
                    for i in range(len(program))
                    for o in search.match(program, start=i)
                ],
            )
            start = rnd.randrange(len(program) + 1)
            count = rnd.randint(0, min(5, len(program) - start))
            insert = "".join(rnd.choices("abcx", k=rnd.randrange(7)))
            program = program[:start] + insert + program[start + count :]
            view = view.edit(start, count, insert)
            if step == 50:
                catalog = catalog.extend([pattern("addition", "cc"), pattern("pair", "bb")])
                search = catalog.search(native=native)
                view = view.refresh(search)

    def test_index(self):
        self.check(None)

    @unittest.skipUnless(os.environ.get("VS_INDEX"), "Pass a built native trie")
    def test_native(self):
        self.check(trie(os.environ["VS_INDEX"]))

    @unittest.skipUnless(os.environ.get("VS_MATCHER_RUST"), "Build the Rust comparison program")
    def test_rust_process(self):
        from benchmarks.matcher import process

        self.check(process(os.environ["VS_MATCHER_RUST"]))

    @unittest.skipUnless(os.environ.get("VS_MATCHER_RATTLE"), "Build the Rattle comparison program")
    def test_rattle_process(self):
        from benchmarks.matcher import process

        self.check(process(os.environ["VS_MATCHER_RATTLE"]))

    def test_refresh_presets(self):
        full = fixture.original()
        base = Catalog.empty().extend(full.objects[k] for k in full.families)
        view = Revision.build(base.search(), ["prefill"])
        active = view.refresh(full.search())
        self.assertIs(active.rows, view.rows)
        offers = list(active.offers(lambda _: {"assigned"}))
        self.assertEqual({o.family.name for o in offers}, {"prefill.blocks", "prefill.bulk"})
        self.assertEqual(list(active.offers(lambda _: set())), [])
