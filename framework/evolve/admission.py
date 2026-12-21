from collections import defaultdict

from .library import Invalid
from .library.data import BudgetExceeded, require
from .library.manifest import package_bytes
from .library.relations import Classes

MAX_ADDITIONS = 32
MAX_TOTAL = 262144
MAX_AUTO_RECORDS = 262144
MAX_AUTO_BYTES = 256 * 1024 * 1024


class Review(Exception):
    pass


def sizes(catalog, keys):
    return [len(package_bytes(catalog.get(key))) for key in keys]


def growth(records, size):
    if records > MAX_AUTO_RECORDS or size > MAX_AUTO_BYTES:
        raise Review("Automatic contribution storage budget reached")
    return dict(records=records, bytes=size, limit_records=MAX_AUTO_RECORDS, limit_bytes=MAX_AUTO_BYTES)


def shape(family):
    return family.pattern, tuple((c.op, c.algorithm.id if c.algorithm else None) for c in family.calls)


def _point(family, values):
    return tuple(sorted((coord, term.value(values)) for coord, term in family.coordinates().items()))


class Coverage:
    def __init__(self, before):
        self.fixed = defaultdict(set)
        self.parameterized = defaultdict(list)
        self.remaining = 100_000
        for key, family in before.families.items():
            if key not in before.presets:
                self.include(family)

    def include(self, family):
        if family.domain.parameters:
            self.parameterized[shape(family)].append(family)
        else:
            self.fixed[shape(family), _point(family, {})].add(family.needs)

    def new_point(self, family, bindings):
        point = _point(family, bindings)
        signature = shape(family)
        if any(needs <= family.needs for needs in self.fixed.get((signature, point), ())):
            return False
        for old in self.parameterized.get(signature, ()):
            self.remaining -= 1
            if self.remaining < 0:
                raise Review("Coverage budget exhausted")
            if not old.needs <= family.needs:
                continue
            args = old.coordinates()
            equations = [(args[coord], value) for coord, value in point]
            try:
                if next(old.domain.points(equations=equations, budget=4096), None) is not None:
                    return False
            except BudgetExceeded as error:
                raise Review("Unable to decide previous coverage within budget") from error
        return True


def cuts(catalog, family):
    offsets = set()
    offset = 0
    for step in catalog.get(family.id)["plan"]:
        if "use" in step:
            child = catalog.family(step["use"])
            offsets.update([offset, offset + len(child.calls)])
            offset += len(child.calls)
        else:
            offset += 1
    return offsets - {0, len(family.calls)}


def _split(before, after, parents):
    gains = {}
    for key, originals in parents.items():
        family = after.family(key)
        fresh = cuts(after, family)
        for original in originals:
            fresh -= cuts(before, before.family(original))
        if fresh:
            gains[key] = dict(kind="decomposition", originals=sorted(originals), cuts=sorted(fresh))
    pending = list(gains)
    while pending:
        parent = pending.pop()
        family = after.family(parent)
        for child in family.dependencies:
            if child in before.families or child in gains:
                continue
            if not 0 < len(after.family(child).calls) < len(family.calls):
                continue
            gains[child] = dict(kind="component", used_by=parent)
            pending.append(child)
    return gains


def _trial(before, family, trial):
    baseline = trial["baseline"]
    if baseline not in before.families:
        raise Review("Compare the optimization with an existing baseline")
    old = before.family(baseline)
    if not old.needs <= family.needs:
        raise Review("Provide a baseline available throughout this scope")
    if trial["objective"] == "adaptive":
        from .formal.program import examples

        witnesses = examples(family, trial)
        return dict(
            kind="adaptive",
            baseline=baseline,
            parameters=family.domain.bind(trial["parameters"]),
            witnesses=[dict(inputs=list(w.inputs), result=w.result) for w in witnesses],
            measured=False,
        )
    if trial["objective"] != "prompt_steps":
        raise Review("Speed and memory claims require independent evaluation")
    return dict(
        kind="fewer-prompt-steps",
        baseline=baseline,
        workload=trial["workload"],
        parameters=family.domain.bind(trial["parameters"]),
        measured=False,
    )


def _merges(before, after, delta):
    extra = [
        after.relations[k] for k in delta & after.relations.keys() if after.relations[k].kind == "equal"
    ]
    known = list(before.relations.values())
    for edge in sorted(extra, key=lambda e: (len(e.when), e.id)):
        facts = edge.when | after.basis.environment(after.family(edge.left).needs)
        classes = Classes(known, facts)
        if not classes.union(edge.left, edge.right):
            raise Review("Equality already established in this scope")
        known.append(edge)


def assess(before, after):
    require(before.basis.id == after.basis.id, "Changed interpretation")
    require(all(after.objects.get(k) == v for k, v in before.objects.items()), "Destructive change")
    delta = after.objects.keys() - before.objects.keys()
    require(0 < len(delta) <= MAX_ADDITIONS, "Empty or oversized contribution")
    batch = sum(sizes(after, delta))
    require(
        batch <= MAX_TOTAL,
        "Submission batch exceeds the byte limit",
    )
    growth(len(after.objects), sum(sizes(before, before.objects)) + batch)
    _merges(before, after, delta)
    parents = defaultdict(set)
    gains = {}
    for key in sorted(delta & after.relations.keys()):
        edge = after.relations[key]
        gains[key] = dict(kind=edge.kind, left=edge.left, right=edge.right, when=sorted(edge.when))
        if edge.kind == "specialize":
            if edge.left not in before.families:
                raise Review("A new construction would be hidden immediately")
            parents[edge.right].add(edge.left)

    split = _split(before, after, parents)
    coverage = Coverage(before)
    known = {
        (call.op, call.algorithm.normalized)
        for family in before.families.values()
        for call in family.calls
        if call.algorithm
    }
    for key in sorted(delta & after.families.keys()):
        family, record = after.family(key), after.get(key)
        if family.program:
            raise Review("Program constructions require complete universal simulation proof")
        trial = record.get("trial")
        if any("rattle" in step for step in record["plan"]):
            for call in family.calls:
                if call.algorithm:
                    signature = (call.op, call.algorithm.normalized)
                    if signature in known and not parents[key]:
                        raise Review("Reuse the existing algorithm through a checked component")
                    known.add(signature)
        if any("rattle" in step for step in record["plan"]) and (
            not trial or trial["objective"] != "adaptive"
        ):
            raise Review("Supply a witnessed capability for every new program")
        evidence = _trial(before, family, trial) if trial else None
        values = family.domain.bind(trial["parameters"] if trial else None)
        if key in split and split[key]["kind"] == "decomposition":
            gain = split[key]
        elif len(parents[key]) >= 2:
            gain = dict(kind="combine", originals=sorted(parents[key]))
        elif not coverage.new_point(family, values):
            raise Review("The supplied point is already selectable in this scope")
        elif key in split:
            gain = split[key]
        elif parents[key]:
            gain = dict(kind="generalize", originals=sorted(parents[key]), parameters=values)
        elif evidence:
            gain = evidence
        else:
            raise Review("Supply a checkable optimization or a structural relationship")
        gains[key] = gain
        coverage.include(family)
    if gains.keys() != delta:
        raise Invalid("Incomplete contribution classification")
    return gains
