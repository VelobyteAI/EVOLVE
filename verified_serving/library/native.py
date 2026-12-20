"""Optional Rust prefix index with the same postings as the reference matcher."""

import ctypes as c
import weakref
from pathlib import Path
from struct import iter_unpack
from threading import Lock

from .data import require


class Hit(c.Structure):
    _fields_ = [("start", c.c_uint32), ("pattern", c.c_uint32)]


def trie(path):
    """The operator explicitly chooses a locally trusted native library."""
    library = c.CDLL(str(Path(path).resolve(strict=True)))
    words = c.POINTER(c.c_uint32)
    size, handle = c.c_size_t, c.c_void_p
    library.vs_trie_new.argtypes = [words, size]
    library.vs_trie_new.restype = handle
    library.vs_trie_scan.argtypes = [handle, words, size, size, c.POINTER(Hit), size]
    library.vs_trie_scan.restype = size
    library.vs_trie_release.argtypes = [handle]
    library.vs_trie_release.restype = None
    return lambda postings: Native(library, postings)


def _array(values):
    return (c.c_uint32 * len(values))(*values)


class Native:
    def __init__(self, library, postings):
        self.library, self.postings = library, postings
        self.patterns = tuple(postings)
        self.codes = {}
        self.depths = max(1, len({len(p) for p in self.patterns}))
        self._lock = Lock()
        words = []
        for pattern in self.patterns:
            words.append(len(pattern))
            for token in pattern:
                words.append(self.codes.setdefault(token, 1 + len(self.codes)))
        self.ptr = library.vs_trie_new(_array(words), len(words))
        require(self.ptr, "Native index rejected input")
        self._release = weakref.finalize(self, library.vs_trie_release, self.ptr)

    def close(self):
        with self._lock:
            self._release()

    def scan(self, program, starts):
        require(0 <= starts <= len(program) <= 16384, "Bad scan range")
        words = _array([self.codes.get(step, 0) for step in program])
        hits = (Hit * (self.depths * starts))()
        with self._lock:
            require(self._release.alive, "Released native matcher")
            used = self.library.vs_trie_scan(self.ptr, words, len(words), starts, hits, len(hits))
        require(used <= len(hits), "Native match result exceeded bounds")
        buf = memoryview(hits).cast("B")[: used * c.sizeof(Hit)]
        for start, idx in iter_unpack("=II", buf):
            yield start, self.patterns[idx]
