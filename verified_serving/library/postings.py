"""Transactional search postings and historical lookups derived from immutable records.

Only composition against a verified catalogue authorizes execution. A read
transaction pins the same view across all discovery operations.
"""

import json
from contextlib import contextmanager
from heapq import merge

from .construction import MAX_CALLS
from .data import BudgetExceeded, Conflict, canonical, digest, integer, parse, require
from .manifest import dependencies

_SCHEMA = """
CREATE TABLE IF NOT EXISTS discovery(
    signature BLOB NOT NULL,
    entry TEXT NOT NULL,
    scope BLOB NOT NULL,
    descriptor BLOB NOT NULL,
    PRIMARY KEY (signature,entry)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_scope ON discovery(signature,scope,entry);
CREATE TABLE IF NOT EXISTS requirements(
    signature BLOB NOT NULL, scope BLOB NOT NULL,
    PRIMARY KEY (signature,scope)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS names(
    label TEXT PRIMARY KEY, entry TEXT NOT NULL UNIQUE
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS links(
    endpoint TEXT NOT NULL, relation TEXT NOT NULL,
    PRIMARY KEY (endpoint, relation)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS discovery_head(slot INTEGER PRIMARY KEY CHECK (slot=0), id TEXT NOT NULL);
"""


def initialize(db, genesis):
    db.executescript(_SCHEMA)
    db.execute("INSERT OR IGNORE INTO discovery_head VALUES(0, ?)", (genesis,))


def _head(db):
    return db.execute("SELECT id FROM discovery_head WHERE slot=0").fetchone()[0]


def _scope(family):
    return canonical(family.pattern), canonical(sorted(family.needs))


def _install(db, catalog, keys):
    scopes = set()
    for key in keys:
        if key in catalog.families:
            family = catalog.family(key)
            db.execute("INSERT INTO names VALUES(?,?)", (family.name, key))
            if key not in catalog.presets:
                signature, scope = _scope(family)
                scopes.add((signature, scope))
                db.execute(
                    "INSERT INTO discovery VALUES(?,?,?,?)",
                    (signature, key, scope, canonical(family.describe())),
                )
        else:
            link = catalog.relations[key]
            endpoints = [link.left, link.right] if link.kind == "equal" else [link.left]
            db.executemany("INSERT INTO links VALUES(?,?)", ((end, key) for end in endpoints))
    db.executemany("INSERT OR IGNORE INTO requirements VALUES(?,?)", scopes)
    db.execute("UPDATE discovery_head SET id=? WHERE slot=0", (catalog.id,))


def advance(db, before, after, delta):
    if _head(db) != before.id:
        raise Conflict("Catalogue index out of date. Rebuild it before publication")
    for k in delta:
        relation = after.relations.get(k)
        if relation and relation.kind == "specialize" and relation.left in before.families:
            retired = after.families[relation.left]
            signature, scope = _scope(retired)
            db.execute("DELETE FROM discovery WHERE signature=? AND entry=?", (signature, retired.id))
            db.execute(
                "DELETE FROM requirements WHERE signature=? AND scope=? "
                "AND NOT EXISTS (SELECT 1 FROM discovery INDEXED BY by_scope WHERE signature=? AND scope=?)",
                (signature, scope, signature, scope),
            )
    _install(db, after, delta)


def rebuild(db, catalog):
    for table in ("names", "links", "discovery", "requirements"):
        db.execute(f"DELETE FROM {table}")
    _install(db, catalog, catalog.objects)


class Discovery:
    def __init__(self, connection, snapshot, empty):
        self.id = snapshot
        self._db = connection
        self._empty = empty

    def _rows(self, key, facts, pending):
        if pending:
            return self._db.execute(
                "SELECT entry,descriptor FROM discovery WHERE signature=? ORDER BY entry", (key,)
            )
        # Without an explicit index SQLite may scan every row in a hot signature.
        groups = self._db.execute("SELECT scope FROM requirements WHERE signature=?", (key,))
        return merge(
            *(
                self._db.execute(
                    "SELECT entry,descriptor FROM discovery INDEXED BY by_scope WHERE signature=? AND scope=? ORDER BY entry",
                    (key, scope),
                )
                for (scope,) in groups
                if set(json.loads(scope)) <= facts
            )
        )

    def match(self, program, *, start=0, facts=(), pending=False, limit=100):
        integer(start, minimum=0, maximum=len(program))
        integer(limit, minimum=0, maximum=1_000_000)
        facts = frozenset(facts)
        for end in range(start + 1, min(start + MAX_CALLS, len(program)) + 1):
            if limit == 0:
                return
            key = canonical(program[start:end])
            for _, row in self._rows(key, facts, pending):
                descriptor = json.loads(row)
                missing = set(descriptor["requires"]) - facts
                if pending or not missing:
                    yield dict(descriptor, snapshot=self.id, start=start, missing=sorted(missing))
                    limit -= 1
                    if limit == 0:
                        return

    def inspect(self, entry, parameters=None, *, budget=4096):
        """Load the dependency and proof neighborhood for a single historical ID."""
        integer(budget, minimum=1, maximum=1_000_000)
        row = self._db.execute(
            "SELECT entry FROM names WHERE label=? OR entry=?", (entry, entry)
        ).fetchone()
        require(row, "Unknown construction")
        stack, records = [row[0]], {}
        while stack:
            key = stack.pop()
            if key in records:
                continue
            if len(records) >= budget:
                raise BudgetExceeded("Discovery neighborhood exceeded its budget")
            body = self._db.execute("SELECT body FROM objects WHERE key=?", (key,)).fetchone()
            require(body and digest(body[0]) == key, "Corrupt indexed record")
            records[key] = body[0]
            stack.extend(dependencies(parse(body[0])))
            for (related,) in self._db.execute("SELECT relation FROM links WHERE endpoint=?", (key,)):
                stack.append(related)
        area = self._empty.extend(records.values())
        require(area.family(entry).id == row[0], "Wrong index binding")
        result = area.inspect(entry, parameters)
        result["snapshot"] = self.id
        return result


@contextmanager
def read(store, expected=None):
    db = store.connection()
    try:
        db.execute("BEGIN")
        snapshot = store._head(db)
        require(_head(db) == snapshot, "Rebuild the discovery index before use")
        if expected is not None and snapshot != expected:
            raise Conflict("Stale index selection")
        yield Discovery(db, snapshot, store.empty)
    finally:
        db.close()
