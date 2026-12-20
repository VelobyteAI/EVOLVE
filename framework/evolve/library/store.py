import json
import os
import sqlite3
from contextlib import closing
from os import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import postings
from .catalog import Catalog
from .data import Conflict, Invalid, canonical, digest, reference, require


def write_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    replace(f.name, path)
    if hasattr(os, "O_DIRECTORY"):
        folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def header(snapshot, basis):
    return canonical(dict(format=1, snapshot=reference(snapshot), basis=basis)) + b"\n"


def serialized(catalog, *, track=()):
    tracked = frozenset(track)
    output = bytearray(header(catalog.id, catalog.basis.id))
    positions = {}
    for key in sorted(catalog.objects):
        data = catalog.objects[key]
        if key in tracked:
            positions[key] = [len(output), len(data)]
        output.extend(data)
        output.append(10)
    require(positions.keys() == tracked, "Missing selection dependency")
    return bytes(output), positions


def export(catalog, path):
    write_atomic(path, serialized(catalog)[0])


def read_stream(stream, *, expected, basis=None):
    from .data import MAX_BYTES

    empty = Catalog.empty(basis)
    require(stream.readline(1024) == header(expected, empty.basis.id), "Wrong snapshot header")

    def records():
        while line := stream.readline(MAX_BYTES + 2):
            require(line.endswith(b"\n") and len(line) <= MAX_BYTES + 1, "Invalid snapshot record")
            yield line[:-1]

    out = empty.extend(records())
    require(out.id == expected, "Snapshot content has changed")
    return out


def restore(path, *, expected, basis=None):
    with open(path, "rb") as stream:
        return read_stream(stream, expected=expected, basis=basis)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS objects (key TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots (id TEXT PRIMARY KEY, parent TEXT, delta BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS heads (slot INTEGER PRIMARY KEY CHECK(slot=0), id TEXT NOT NULL);
"""


class Store:
    def __init__(self, path, basis=None):
        self.path = Path(path)
        self.empty = Catalog.empty(basis)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connection()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            postings.initialize(db, self.empty.id)
            db.execute("INSERT OR IGNORE INTO snapshots VALUES(?, NULL, ?)", (self.empty.id, b"[]"))
            db.execute("INSERT OR IGNORE INTO heads VALUES(0, ?)", (self.empty.id,))

    def connection(self):
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def _head(db):
        return db.execute("SELECT id FROM heads WHERE slot=0").fetchone()[0]

    def reader(self, *, snapshot=None, native=None):
        from .incremental import Reader

        return Reader(self, snapshot=snapshot, native=native)

    def load(self, snapshot=None):
        return self._read(self.empty, snapshot)[0]

    def _read(self, origin, snapshot):
        with closing(self.connection()) as db:
            db.execute("BEGIN")
            key = wanted = self._head(db) if snapshot is None else reference(snapshot)
            if wanted == origin.id:
                return origin, ()
            seen, ids = set(), []
            while key != origin.id:
                require(key not in seen, "Cyclic snapshot history")
                seen.add(key)
                row = db.execute("SELECT parent,delta FROM snapshots WHERE id=?", (key,)).fetchone()
                if row is None or row[0] is None:
                    raise Invalid("Unknown snapshot or incompatible basis")
                key, delta = row
                ids.extend(json.loads(delta))
            packages = []
            for offset in range(0, len(ids), 256):
                keys = ids[offset : offset + 256]
                slots = ",".join("?" for _ in keys)
                rows = db.execute(f"SELECT key, body FROM objects WHERE key IN ({slots})", keys)
                for ref, body in rows:
                    require(digest(body) == ref, "Corrupt object")
                    packages.append(body)
            require(len(packages) == len(ids), "Missing object")
        result = origin.extend(packages)
        require(result.id == wanted, "Snapshot mismatch")
        return result, ids

    def discover(self, expected=None):
        return postings.read(self, expected)

    def rebuild(self):
        catalog = self.load()
        with closing(self.connection()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self._head(db) != catalog.id:
                raise Conflict("Catalogue changed during index rebuild")
            postings.rebuild(db, catalog)

    def publish(self, packages, *, expected, previous=None):
        current = previous if previous is not None else self.load()
        if current.id != expected:
            raise Conflict("Stale snapshot")
        candidate = current.extend(packages)
        return self._commit(current, candidate)

    def _commit(self, current, candidate):
        expected = current.id
        delta = sorted(candidate.objects.keys() - current.objects.keys())
        require(delta, "Empty contribution")
        with closing(self.connection()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self._head(db) != expected:
                raise Conflict("Snapshot changed during admission")
            db.executemany("INSERT INTO objects VALUES(?,?)", ((k, candidate.objects[k]) for k in delta))
            db.execute("INSERT INTO snapshots VALUES(?,?,?)", (candidate.id, expected, canonical(delta)))
            postings.advance(db, current, candidate, delta)
            db.execute("UPDATE heads SET id=? WHERE slot=0", (candidate.id,))
        return candidate
