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


class Ledger:
    def __init__(self, providers):
        self.pools = tuple(limits(provider) for provider in providers)
        self.left = [[entry.total for entry in values] for values in self.pools]
        self.reserved = {}

    def fits(self, index, length):
        return all(
            value.needed(length) <= left
            for value, left in zip(self.pools[index], self.left[index], strict=True)
        )

    def reserve(self, item):
        length = len(item.prompt) + item.limit
        policy = item.assignment
        indices = (
            range(len(self.pools))
            if policy.codec or "@program" in policy.plan.calls[0][1]
            else (item.owner,)
        )
        request = item.stream.id
        require(request not in self.reserved, "Already admitted")
        reservations = []
        for i in indices:
            for slot, value in enumerate(self.pools[i]):
                units = value.needed(length)
                if units > self.left[i][slot]:
                    raise Busy("Insufficient state capacity for the requested plan")
                reservations.append((i, slot, units))
        for i, j, n in reservations:
            self.left[i][j] -= n
        self.reserved[request] = reservations

    def release(self, item):
        for i, j, n in self.reserved.pop(item.stream.id):
            self.left[i][j] += n
            require(self.left[i][j] <= self.pools[i][j].total, "Invalid state capacity release")

    def check(self):
        require(
            not self.reserved and all(self.fits_exact(i) for i in range(len(self.pools))),
            "Outstanding state capacity",
        )

    def fits_exact(self, i):
        return [value.total for value in self.pools[i]] == self.left[i]
