from dataclasses import dataclass

MAX_SOLVER_VARS = 64
MAX_LOOP_LIMIT = 10000
MAX_IDLE_LIMIT = 64


@dataclass(frozen=True, slots=True)
class Aff:
    const: int
    terms: tuple

    @classmethod
    def lit(cls, value):
        return cls(int(value), ())

    @classmethod
    def var(cls, atom):
        return cls(0, ((atom, 1),))

    def is_const(self):
        return not self.terms

    def neg(self):
        return Aff(-self.const, tuple((k, -v) for k, v in self.terms))

    def add(self, other):
        acc = dict(self.terms)
        for k, v in other.terms:
            nv = acc.get(k, 0) + v
            if nv:
                acc[k] = nv
            else:
                acc.pop(k, None)
        return Aff(self.const + other.const, tuple(sorted(acc.items())))

    def sub(self, other):
        return self.add(other.neg())

    def scale(self, factor):
        if factor == 0:
            return Aff.lit(0)
        return Aff(self.const * factor, tuple((k, v * factor) for k, v in self.terms))


def _clamp_bounds(bounds, atom, lo, hi):
    old_lo, old_hi = bounds.get(atom, (None, None))
    new_lo = lo if old_lo is None else (old_lo if lo is None else max(old_lo, lo))
    new_hi = hi if old_hi is None else (old_hi if hi is None else min(old_hi, hi))
    if new_lo is not None and new_hi is not None and new_lo > new_hi:
        return None
    if (new_lo, new_hi) == (old_lo, old_hi):
        return bounds
    updated = dict(bounds)
    updated[atom] = (new_lo, new_hi)
    return updated


def _expr_bounds(aff, bounds):
    lo = hi = aff.const
    for atom, coeff in aff.terms:
        alo, ahi = bounds.get(atom, (None, None))
        if coeff > 0:
            lo = None if lo is None or alo is None else lo + coeff * alo
            hi = None if hi is None or ahi is None else hi + coeff * ahi
        else:
            lo = None if lo is None or ahi is None else lo + coeff * ahi
            hi = None if hi is None or alo is None else hi + coeff * alo
    return lo, hi


def _tighten_ineq(aff, bounds):
    lo, hi = _expr_bounds(aff, bounds)
    if lo is not None and lo > 0:
        return None
    if hi is not None and hi <= 0:
        return bounds
    for atom, coeff in aff.terms:
        rest_lo = aff.const
        ok = True
        for other, oc in aff.terms:
            if other == atom:
                continue
            olo, ohi = bounds.get(other, (None, None))
            bound = olo if oc > 0 else ohi
            if bound is None:
                ok = False
                break
            rest_lo += oc * bound
        if not ok:
            continue
        if coeff > 0:
            bound_hi = (-rest_lo) // coeff
            bounds = _clamp_bounds(bounds, atom, None, bound_hi)
        else:
            bound_lo = (rest_lo + (-coeff) - 1) // (-coeff)
            bounds = _clamp_bounds(bounds, atom, bound_lo, None)
        if bounds is None:
            return None
    return bounds


def _eliminate_pair(a, b, atom):
    ca = dict(a.terms).get(atom, 0)
    cb = dict(b.terms).get(atom, 0)
    if ca == 0 or cb == 0 or (ca > 0) == (cb > 0):
        return None
    fa, fb = abs(cb), abs(ca)
    return a.scale(fa).add(b.scale(fb))


class FactDB:
    def __init__(
        self,
        bounds=None,
        ineqs=(),
        neqs=(),
        map_has=None,
        map_not_has=None,
        is_some=(),
        is_none=(),
        bool_val=None,
    ):
        self.bounds = dict(bounds or {})
        self.ineqs = tuple(ineqs)
        self.neqs = tuple(neqs)
        self.map_has = {k: set(v) for k, v in (map_has or {}).items()}
        self.map_not_has = {k: set(v) for k, v in (map_not_has or {}).items()}
        self.is_some = set(is_some)
        self.is_none = set(is_none)
        self.bool_val = dict(bool_val or {})

    def copy(self):
        return FactDB(
            self.bounds,
            self.ineqs,
            self.neqs,
            self.map_has,
            self.map_not_has,
            self.is_some,
            self.is_none,
            self.bool_val,
        )

    def with_bound(self, atom, lo=None, hi=None):
        res = _clamp_bounds(self.bounds, atom, lo, hi)
        if res is None:
            return None
        out = self.copy()
        out.bounds = res
        return out

    def assume_le_zero(self, aff):
        if aff.is_const():
            return self.copy() if aff.const <= 0 else None
        out = self.copy()
        if aff not in out.ineqs:
            out.ineqs = (*out.ineqs, aff)
        return out if out.propagate() else None

    def assume_eq(self, left, right):
        diff = left.sub(right)
        step = self.assume_le_zero(diff)
        if step is None:
            return None
        return step.assume_le_zero(diff.neg())

    def assume_ne(self, left, right):
        diff = left.sub(right)
        if diff.is_const():
            return self.copy() if diff.const != 0 else None
        out = self.copy()
        if diff not in out.neqs and diff.neg() not in out.neqs:
            out.neqs = (*out.neqs, diff)
        return out if out.propagate() else None

    def propagate(self):
        bounds = dict(self.bounds)
        ineqs = list(self.ineqs)
        for _ in range(12):
            changed = False
            for aff in ineqs:
                nxt = _tighten_ineq(aff, bounds)
                if nxt is None:
                    return False
                if nxt != bounds:
                    bounds = nxt
                    changed = True
            for diff in self.neqs:
                lo, hi = _expr_bounds(diff, bounds)
                if lo == 0 and hi == 0:
                    return False
                if lo == 0:
                    nxt_aff = Aff(1 - diff.const, tuple((k, -v) for k, v in diff.terms))
                    if nxt_aff not in ineqs:
                        ineqs.append(nxt_aff)
                        changed = True
                elif hi == 0:
                    nxt_aff = Aff(diff.const + 1, diff.terms)
                    if nxt_aff not in ineqs:
                        ineqs.append(nxt_aff)
                        changed = True
            if not changed:
                break
        self.bounds = bounds
        self.ineqs = tuple(ineqs)
        return True

    def feasible(self):
        work = self.copy()
        if not work.propagate():
            return False
        ineqs = list(work.ineqs)
        atoms = sorted({atom for aff in ineqs for atom, _ in aff.terms})
        if len(atoms) > MAX_SOLVER_VARS:
            return True
        for atom in atoms:
            lo, hi = work.bounds.get(atom, (None, None))
            if lo is not None:
                ineqs.append(Aff(lo, ((atom, -1),)))
            if hi is not None:
                ineqs.append(Aff(-hi, ((atom, 1),)))
        for atom in atoms[:8]:
            pos = [a for a in ineqs if dict(a.terms).get(atom, 0) > 0]
            neg = [a for a in ineqs if dict(a.terms).get(atom, 0) < 0]
            if len(pos) * len(neg) > 64:
                continue
            for p in pos:
                for n in neg:
                    comb = _eliminate_pair(p, n, atom)
                    if comb is None:
                        continue
                    if comb.is_const():
                        if comb.const > 0:
                            return False
                        continue
                    clo, _ = _expr_bounds(comb, work.bounds)
                    if clo is not None and clo > 0:
                        return False
                    if comb not in ineqs and len(ineqs) < 128:
                        ineqs.append(comb)
        return True

    def entails_le(self, left, right):
        probe = self.assume_le_zero(right.sub(left).add(Aff.lit(1)))
        return probe is None or not probe.feasible()

    def entails_lt(self, left, right):
        return self.entails_le(left.add(Aff.lit(1)), right)

    def entails_eq(self, left, right):
        return self.entails_le(left, right) and self.entails_le(right, left)

    def entails_ne(self, left, right):
        probe = self.assume_eq(left, right)
        return probe is None or not probe.feasible()

    def bounds_of(self, aff):
        return _expr_bounds(aff, self.bounds)
