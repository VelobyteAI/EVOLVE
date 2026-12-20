"""Bounded subprocess interface for trusted Rust and Rattle benchmark builds."""

import os
import select
import struct
import subprocess
import threading
import time
import weakref
from pathlib import Path

from verified_serving.library.construction import MAX_CALLS
from verified_serving.library.data import integer, require


def _finish(child):
    try:
        child.stdin.close()
        child.wait(timeout=2)
    except (TimeoutError, subprocess.TimeoutExpired, OSError):
        child.kill()
        child.wait()
    finally:
        child.stdout.close()


def _ready(fd, read, deadline):
    left = max(0.0, deadline - time.monotonic())
    readers, writers, _ = select.select([fd] if read else [], [] if read else [fd], [], left)
    if not readers and not writers:
        raise TimeoutError("Matcher timeout")


def _read(fd, n, deadline):
    data = bytearray()
    while len(data) < n:
        _ready(fd, True, deadline)
        chunk = os.read(fd, n - len(data))
        require(chunk, "Matcher closed without returning a complete result")
        data.extend(chunk)
    return data


def process(path):
    executable = Path(path).resolve(strict=True)
    return lambda postings: Scanner(executable, postings)


class Scanner:
    def __init__(self, executable, postings):
        self.patterns = tuple(postings)
        self.codes = {}
        words = []
        for path in self.patterns:
            words.append(len(path))
            for op in path:
                words.append(self.codes.setdefault(op, len(self.codes) + 1))
        require(len(words) <= 4_000_000, "Index exceeds framing budget")
        self._lock = threading.Lock()
        self._child = subprocess.Popen(
            [str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0
        )
        self._stop = weakref.finalize(self, _finish, self._child)
        os.set_blocking(self._child.stdin.fileno(), False)
        self.exchange(words, 0)

    def close(self):
        with self._lock:
            if self._stop.alive:
                try:
                    os.write(self._child.stdin.fileno(), bytes(4))
                finally:
                    self._stop()

    def exchange(self, words, maximum):
        data = memoryview(struct.pack(f"<I{len(words)}I", len(words), *words))
        with self._lock:
            deadline = time.monotonic() + 30
            require(self._stop.alive, "Matcher closed")
            output = self._child.stdin.fileno()
            source = self._child.stdout.fileno()
            try:
                while data:
                    _ready(output, False, deadline)
                    data = data[os.write(output, data) :]
                n = struct.unpack("<I", _read(source, 4, deadline))[0]
                require(n % 2 == 0 and n <= maximum, "Invalid match count")
                return _read(source, 4 * n, deadline)
            except BaseException:
                self._stop()
                raise

    def scan(self, program, starts):
        integer(starts, minimum=0, maximum=len(program))
        require(len(program) <= 16384, "Scan too large")
        data = self.exchange([starts, *(self.codes.get(op, 0) for op in program)], 2 * MAX_CALLS * starts)
        for offset, label in struct.iter_unpack("<II", data):
            require(offset < starts and label < len(self.patterns), "Bad match position")
            yield offset, self.patterns[label]
