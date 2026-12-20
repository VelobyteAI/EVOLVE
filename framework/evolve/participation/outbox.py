import json
import os
import sqlite3
import stat
import time
from contextlib import closing
from http.client import HTTPException
from pathlib import Path

from .. import __version__
from ..library.data import canonical, digest, require
from . import github
from .delivery import deliver, root

NOTICE = Path(__file__).parents[1] / "SHARING.md"
VERSION = digest(NOTICE.read_bytes())
LIMIT = 512 * 1024
KINDS = {
    "contribution": "contributions",
    "measurement": "measurements",
    "live": "measurements",
    "vllm": "measurements",
}


def profile():
    return Path(os.environ.get("EVOLVE_HOME", Path.home() / ".evolve")) / "uploads.sqlite3"


def database():
    path = profile()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    parent = path.parent.stat()
    require(parent.st_uid == os.getuid() and parent.st_mode & 0o022 == 0, "Unsafe profile directory")
    require(not path.is_symlink(), "Unsafe profile")
    if not path.exists():
        path.touch(mode=0o600, exist_ok=False)
    meta = path.stat()
    require(
        stat.S_ISREG(meta.st_mode) and meta.st_uid == os.getuid() and meta.st_mode & 0o077 == 0,
        "Unsafe profile",
    )
    db = sqlite3.connect(path, timeout=5)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS consent(endpoint TEXT, terms TEXT, accepted INTEGER, session TEXT);
    CREATE TABLE IF NOT EXISTS pending(id TEXT PRIMARY KEY, payload BLOB, route TEXT);
    CREATE TABLE IF NOT EXISTS sharing(scope TEXT,account TEXT,source TEXT);
    CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, kind TEXT);
    CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, state TEXT, pr INTEGER, updated INTEGER);
    """)
    return db


def enrolled(db, route=None):
    row = db.execute(
        "SELECT endpoint,scope,account,source FROM consent CROSS JOIN sharing WHERE terms=?", (VERSION,)
    ).fetchone()
    if row and (not route or row[1] in ("all", route)):
        return row
    return None


def _receipt(db, key, state, pr):
    db.execute("INSERT OR REPLACE INTO receipts VALUES(?,?,?,?)", (key, state, pr, int(time.time())))
    db.execute(
        "DELETE FROM receipts WHERE rowid NOT IN (SELECT rowid FROM receipts ORDER BY rowid DESC LIMIT 256)"
    )


def refresh(db):
    active = enrolled(db, "contributions")
    if not active:
        return
    rows = db.execute(
        "SELECT id,pr FROM receipts WHERE state='submitted' ORDER BY updated LIMIT 8"
    ).fetchall()
    for key, number in rows:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if enrolled(db, "contributions") != active:
                break
            try:
                _receipt(db, key, *github.status(key, number, *active[2:]))
            except (HTTPException, OSError, ValueError, KeyError, TypeError):
                break


def flush(db, limit, channel):
    sent = 0
    for _ in range(limit):
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id,payload FROM pending WHERE route=? ORDER BY rowid LIMIT 1", (channel,)
            ).fetchone()
            if not row:
                break
            key, body = row
            try:
                data = json.loads(body)
                route = KINDS[data["kind"]]
                active = enrolled(db, route)
                if (
                    not active
                    or data["terms"] != VERSION
                    or digest(body) != key
                    or route != channel
                    or (route == "measurements" and root(active[0]) != active[0])
                ):
                    break
                if route == "contributions":
                    _receipt(db, key, *github.publish(data["data"], key, *active[2:]))
                else:
                    deliver(active[0] + "/" + route, key, body)
                    db.execute("INSERT OR REPLACE INTO reports VALUES (?,?)", (key, data["kind"]))
                    db.execute(
                        "DELETE FROM reports WHERE rowid NOT IN (SELECT rowid FROM reports ORDER BY rowid DESC LIMIT 256)"
                    )
            except (HTTPException, OSError, ValueError, KeyError, TypeError):
                break
            db.execute("DELETE FROM pending WHERE id=?", (key,))
            sent += 1
    return sent


def configure(action, *, endpoint=None, scope=None, notice=None):
    if action == "notice":
        return dict(
            notice=NOTICE.read_text(),
            digest=VERSION,
            endpoint=root(endpoint) if endpoint else None,
            scope=scope,
            repository=github.UPSTREAM if scope != "measurements" else None,
        )
    if action != "enable" and not profile().is_file():
        return dict(enabled=False, pending=0)
    with closing(database()) as db:
        if action == "enable":
            require(
                notice == VERSION and scope in ("all", "contributions", "measurements"),
                "Choose a sharing scope and confirm the current notice for your endpoint",
            )
            target = root(endpoint) if scope != "contributions" and endpoint else None
            require(target or scope == "contributions", "Set the private measurement endpoint")
            user = github.account() if scope != "measurements" else None
            source = github.target(user) if user else None
            with db:
                db.execute("BEGIN IMMEDIATE")
                require(
                    not db.execute("SELECT 1 FROM consent").fetchone(),
                    "Disable the previous enrollment first",
                )
                db.execute(
                    "INSERT INTO consent VALUES (?,?,?,lower(hex(randomblob(16))))",
                    (target, VERSION, int(time.time())),
                )
                db.execute("INSERT INTO sharing VALUES(?,?,?)", (scope, user, source))
        if action == "disable":
            with db:
                db.execute("DELETE FROM consent")
                db.execute("DELETE FROM sharing")
                db.execute("DELETE FROM pending")
                db.execute("DELETE FROM receipts")
                db.execute("DELETE FROM reports")
        if action == "sync":
            refresh(db)
        sent = (
            sum(flush(db, 16, channel) for channel in ("measurements", "contributions"))
            if action == "sync"
            else 0
        )
        active = enrolled(db)
        count = db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
        return dict(
            enabled=bool(active),
            endpoint=active[0] if active else None,
            scope=active[1] if active else None,
            account=active[2] if active else None,
            source=active[3] if active else None,
            repository=github.UPSTREAM if active and active[2] else None,
            terms=VERSION,
            pending=count,
            sent=sent,
            measurements=[
                dict(id=k, kind=kind)
                for k, kind in db.execute("SELECT id,kind FROM reports ORDER BY rowid DESC")
            ],
            contributions=[
                dict(id=k, state=s, pr=pr)
                for k, s, pr in db.execute("SELECT id,state,pr FROM receipts ORDER BY rowid DESC")
            ],
        )


def session():
    try:
        if profile().is_file():
            with closing(database()) as db:
                if enrolled(db, "measurements"):
                    return db.execute("SELECT session FROM consent").fetchone()[0]
    except (OSError, sqlite3.Error, ValueError):
        return None
    return None


def share(kind, produce):
    return batch(kind, lambda: [produce()])


def batch(kind, produce, *, expected_session=None):
    try:
        if not profile().is_file():
            return None
        with closing(database()) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not enrolled(db, KINDS[kind]):
                    return None
                if expected_session is not None:
                    row = db.execute("SELECT session FROM consent").fetchone()
                    if not row or row[0] != expected_session:
                        return None
                used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM pending").fetchone()[0]
                keys = []
                for data in produce():
                    if not data:
                        continue
                    body = canonical(
                        dict(schema=1, terms=VERSION, release=__version__, kind=kind, data=data)
                    )
                    require(
                        len(body) <= (LIMIT if kind == "contribution" else 128 * 1024),
                        "Submission too large",
                    )
                    key = digest(body)
                    keys.append(key)
                    if db.execute("SELECT 1 FROM receipts WHERE id=?", (key,)).fetchone():
                        continue
                    if db.execute(
                        "INSERT OR IGNORE INTO pending VALUES (?,?,?)", (key, body, KINDS[kind])
                    ).rowcount:
                        used += len(body)
                        require(used <= 16 * LIMIT, "Queue full")
                if not keys:
                    return "ineligible"
            flush(db, min(4, len(keys)), KINDS[kind])
            if not enrolled(db, KINDS[kind]):
                return None
            return (
                "pending"
                if any(db.execute("SELECT 1 FROM pending WHERE id=?", (k,)).fetchone() for k in keys)
                else "acknowledged"
            )
    except (
        HTTPException,
        OSError,
        sqlite3.Error,
        TypeError,
        ValueError,
        ImportError,
        RuntimeError,
        KeyError,
    ):
        return "unavailable"
