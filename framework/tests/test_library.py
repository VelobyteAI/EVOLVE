from evolve.admission import assess
from evolve.library import Conflict, Invalid, Store, export, identity, restore

from .support import Deployment


def leaf(name, transition, op, **args):
    return dict(kind="rewrite", name=name, match=[transition], plan=[dict(op=op, args=args)])


def specialize(before, after, **params):
    return dict(kind="specialize", left=identity(before), right=identity(after), map=params)


class Library(Deployment):
    def test_split_substitute_and_reopen(self):
        start = leaf("start", "route", "assign", policy="least_loaded")
        part = leaf("part", "prefill", "ingest", tokens=64, mode="direct")
        other = leaf("other", "prefill", "ingest", tokens=128, mode="fused")
        body = dict(
            kind="rewrite", name="whole", match=["route", "prefill"], plan=start["plan"] + part["plan"]
        )
        store = Store(self.home / "library.sqlite")
        before = store.publish([body, other], expected=store.empty.id)

        split = dict(body, name="split", plan=[dict(use=identity(x), args={}) for x in (start, part)])
        equal = dict(kind="equal", left=identity(part), right=identity(other), when=["batch.one"])
        additions = [equal, split, start, part, specialize(body, split)]
        gains = assess(before, before.extend(additions))
        self.assertEqual(gains[identity(split)]["cuts"], [1])
        self.assertEqual(gains[identity(equal)]["kind"], "equal")
        current = store.publish(additions, expected=before.id)
        search = current.search()
        plan = search.compose(body["match"], [search.choice(identity(body))])
        self.assertEqual(plan.choices[0].entry, identity(split))

        def reachable(source, context):
            return {
                point.plan.calls[-1][1]["tokens"] for point in search.congruent(source, context=context)
            }

        self.assertEqual(reachable(plan, []), {64})
        self.assertEqual(reachable(plan, ["batch.one"]), {64, 128})
        self.assertEqual(reachable(plan.restrict([(1, "tokens")]), ["batch.one"]), {64})
        with self.assertRaises(Invalid):
            search.compose(part["match"], [search.choice("part")])

        wider = leaf("tunable", "prefill", "ingest", tokens="$size", mode="$format")
        wider["parameters"] = dict(
            size=dict(min=64, max=256, step=16, default=96),
            format=dict(choices=["direct", "fused"], default="direct"),
        )
        mapping = specialize(part, wider, size=64, format="direct")
        fresh = current.extend([mapping, wider])
        self.assertEqual(assess(current, fresh)[identity(wider)]["kind"], "generalize")
        old = identity(part)
        query = dict(facts=["assigned"])
        with store.discover(current.id) as previous:
            after = store.publish([wider, mapping], expected=current.id)
            self.assertEqual(previous.inspect(old)["active"], old)
            self.assertEqual(fresh.id, after.id)
        with store.discover(after.id) as active:
            self.assertEqual(active.inspect(old)["active"], identity(wider))
            self.assertEqual(active.inspect(old)["resolved"], {"size": 64, "format": "direct"})
            indexed = list(active.match(["prefill"], **query))
            offers = list(after.search().match(["prefill"], **query))
            self.assertEqual(indexed, [offer.describe() for offer in offers])
            selected = next(offer for offer in offers if offer.family.name == "tunable")
            self.assertEqual(selected.describe()["parameters"]["size"]["step"], 16)
            with self.assertRaises(Invalid):
                selected.bind({"size": 65})
            self.assertEqual(selected.bind({"size": 80}).parameters["size"], 80)
        with self.assertRaises(Conflict):
            store.publish([part], expected=current.id)
        with self.assertRaises(Invalid):
            current.extend([wider, specialize(part, wider, size=80, format="direct")])
        with self.assertRaises(Invalid):
            after.extend([dict(wider, name="alias")])
        path = self.home / "offline"
        export(after, path)
        self.assertEqual(restore(path, expected=after.id).inspect(old), after.inspect(old))
        self.assertEqual(store.load(before.id).resolve("whole").family.id, identity(body))
