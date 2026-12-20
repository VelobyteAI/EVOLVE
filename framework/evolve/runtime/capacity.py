from dataclasses import asdict, dataclass

from ..library.data import integer, require
from .request import Busy


@dataclass(frozen=True, slots=True)
class Capacity:
    total: int
    quantum: int
    overlap: int

    def __post_init__(self):
        integer(self.total, minimum=1)
        integer(self.quantum, minimum=1)
        integer(self.overlap, minimum=0)

    def needed(self, length):
        return (length + self.quantum - 1) // self.quantum + self.overlap


def limits(provider):
    values = getattr(provider, "state_capacity", ())
    require(
        type(values) is tuple and all(isinstance(x, Capacity) for x in values), "Expected state capacities"
    )
    return values


def describe(provider):
    return [asdict(value) for value in limits(provider)]


def slot_limit(provider, choices):
    from .group import Group

    if not isinstance(provider, Group):
        return getattr(provider, "request_limit", None)
    require(not provider.live, "Do not change the capacity of a live group")
    limits_by_member = slots(provider.members, choices)
    provider.slots = tuple(n if n is not None else 65536 for n in limits_by_member)
    total = sum(provider.slots)
    if any(choice.codec for choice in choices):
        largest, second = sorted(provider.slots, reverse=True)[:2]
        outside_largest = total - largest
        total = max(second, (outside_largest + 1) // 2)
    return min(65536, total)


def slots(providers, choices):
    return tuple(
        slot_limit(p, tuple(c.regions.get(i, getattr(p, "selection", None)) for c in choices))
        for i, p in enumerate(providers)
    )


def reservations(provider, maximum):
    native = limits(provider)
    if maximum is None:
        return native
    return (*native, Capacity(maximum, provider.contract.context, 0))


class Ledger:
    def __init__(self, providers, choices):
        capacities = slots(providers, choices)
        self.pools = tuple(
            reservations(provider, n) for provider, n in zip(providers, capacities, strict=True)
        )
        self.left = [[entry.total for entry in values] for values in self.pools]
        self.reserved = {}

    def fits(self, index, length):
        return all(
            value.needed(length) <= left
            for value, left in zip(self.pools[index], self.left[index], strict=True)
        )

    def eligible(self, item, index):
        return index in self.reserved[item.stream.id] or self.fits(index, len(item.prompt) + item.limit)

    def _units(self, index, length):
        if not self.fits(index, length):
            raise Busy("Insufficient state capacity for the requested plan")
        return tuple(value.needed(length) for value in self.pools[index])

    def _take(self, index, units):
        for slot, count in enumerate(units):
            self.left[index][slot] -= count

    def _return(self, index, units):
        for slot, count in enumerate(units):
            self.left[index][slot] += count
            require(
                self.left[index][slot] <= self.pools[index][slot].total, "Invalid state capacity release"
            )

    def reserve(self, item, workers):
        request = item.stream.id
        require(request not in self.reserved, "Already admitted")
        length = len(item.prompt) + item.limit
        holds = {item.owner: self._units(item.owner, length)}
        if item.assignment.codec:
            for worker in workers:
                target = worker.index
                if target != item.owner and worker.available and self.fits(target, length):
                    holds[target] = self._units(target, length)
                    break
            else:
                raise Busy("Insufficient capacity for a handoff destination")
        for index, units in holds.items():
            self._take(index, units)
        self.reserved[request] = holds

    def bind(self, item, target, *, moving):
        holds = self.reserved[item.stream.id]
        require(item.owner in holds, "Missing state reservation")
        if moving:
            require(target != item.owner and len(holds) == 2, "Invalid handoff reservation")
        if target in holds:
            return
        previous = next(i for i in holds if i != item.owner) if moving else item.owner
        units = self._units(target, len(item.prompt) + item.limit)
        self._take(target, units)
        holds[target] = units
        self._return(previous, holds.pop(previous))

    def release(self, item):
        for index, units in self.reserved.pop(item.stream.id).items():
            self._return(index, units)

    def check(self):
        require(
            not self.reserved and all(self.fits_exact(i) for i in range(len(self.pools))),
            "Outstanding state capacity",
        )

    def fits_exact(self, i):
        return [value.total for value in self.pools[i]] == self.left[i]
