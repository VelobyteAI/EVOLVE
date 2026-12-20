from collections import Counter
from dataclasses import dataclass

from ..library.data import integer, require


@dataclass(frozen=True, slots=True, eq=False)
class Lease:
    ids: tuple
    length: int


class Pages:
    def __init__(self, count, width):
        self.width = integer(width, minimum=1, maximum=65536)
        self.count = integer(count, minimum=1, maximum=2**20)
        self.available = list(reversed(range(self.count)))
        self.refs = Counter()
        self.live = set()
        self.high_water = 0

    def reserve(self, prior, n):
        integer(n, minimum=1)
        blocks = ()
        valid = 0
        if prior is not None:
            require(prior in self.live, "Invalid source pages")
            blocks = prior.ids
            valid = prior.length
        length = valid + n
        shared = valid // self.width
        need = (length + self.width - 1) // self.width - shared
        require(need <= len(self.available), "KV page capacity exhausted")
        taken = tuple(self.available.pop() for _ in range(need))
        lease = Lease(blocks[:shared] + taken, length)
        self.refs.update(lease.ids)
        self.live.add(lease)
        self.high_water = max(self.high_water, len(self.refs))
        copy_from = blocks[-1] if valid % self.width else None
        return lease, taken, copy_from

    def retain(self, source, length):
        require(source in self.live and 0 < length <= source.length, "Invalid retained extent")
        lease = Lease(source.ids[: (length + self.width - 1) // self.width], length)
        self.refs.update(lease.ids)
        self.live.add(lease)
        return lease

    def release(self, lease):
        require(lease in self.live, "Double release")
        self.live.remove(lease)
        for i in lease.ids:
            self.refs[i] -= 1
            if self.refs[i] == 0:
                del self.refs[i]
                self.available.append(i)

    def slot(self, lease, i):
        require(lease in self.live and 0 <= i < lease.length, "Invalid cache location")
        block, offset = divmod(i, self.width)
        return lease.ids[block] * self.width + offset
