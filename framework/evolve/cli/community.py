import json
import os
import sqlite3
import stat
import time
import urllib.request
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from .. import __version__
from ..library.data import canonical, digest, integer, reference, require
from .telemetry import measurement as measurement

TERMS = Path(__file__).parents[1] / "TERMS.md"
VERSION = digest(TERMS.read_bytes())
LIMIT = 512 * 1024
KINDS = {"contribution": "contributions", "measurement": "measurements", "vllm": "measurements"}
STATES = {"queued", "review", "merged", "refused", "duplicate", "submitted", "received"}


def add_commands(cmds):
    cmd = cmds.add_parser("community", help="manage optional community participation")
    cmd.add_argument("action", choices=("terms", "enable", "status", "sync", "disable"))
    cmd.add_argument("--endpoint", help="HTTPS service root")
    cmd.add_argument("--accept", help="exact digest printed by community terms")
    cmd.add_argument("--share", choices=("all", "contributions", "measurements"), default="all")
    cmd.set_defaults(callback=run)


def profile():
    return Path(os.environ.get("EVOLVE_HOME", Path.home() / ".evolve")) / "community.sqlite3"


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
    CREATE TABLE IF NOT EXISTS consent(endpoint TEXT, terms TEXT, accepted INTEGER);
    CREATE TABLE IF NOT EXISTS pending(id TEXT PRIMARY KEY, payload BLOB);
    CREATE TABLE IF NOT EXISTS sharing(scope TEXT);
    CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, state TEXT, pr INTEGER, updated INTEGER);
    """)
    return db


def enrolled(db, route=None):
    row = db.execute(
        "SELECT endpoint,scope FROM consent CROSS JOIN sharing WHERE terms=?", (VERSION,)
    ).fetchone()
    if row and (not route or row[1] in ("all", route)):
        return row
    return None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _request(req, key):
    with urllib.request.build_opener(NoRedirect).open(req, timeout=4) as reply:
        raw = reply.read(1025)
        require(reply.status in (200, 201, 202) and len(raw) <= 1024, "Missing receipt")
        receipt = json.loads(raw)
        require(
            type(receipt) is dict and receipt.get("id") == key and receipt.get("state") in STATES,
            "Wrong receipt",
        )
        if "pr" in receipt:
            integer(receipt["pr"], minimum=1)
        return receipt["state"], receipt.get("pr")


def deliver(endpoint, key, body):
    req = urllib.request.Request(
        endpoint, body, headers={"Content-Type": "application/json", "Idempotency-Key": key}
    )
    return _request(req, key)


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
        "SELECT id FROM receipts WHERE state IN ('queued','submitted','review') ORDER BY updated LIMIT 8"
    ).fetchall()
    for (key,) in rows:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if enrolled(db, "contributions") != active:
                break
            try:
                url = active[0] + "/contributions/" + reference(key)[7:]
                _receipt(db, key, *_request(urllib.request.Request(url), key))
            except (HTTPException, OSError, ValueError, KeyError, TypeError):
                break


def flush(db, limit):
    sent = 0
    for _ in range(limit):
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id,payload FROM pending ORDER BY rowid LIMIT 1").fetchone()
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
                    or root(active[0]) != active[0]
                ):
                    break
                ack = deliver(active[0] + "/" + route, key, body)
                if route == "contributions":
                    _receipt(db, key, *ack)
            except (HTTPException, OSError, ValueError, KeyError, TypeError):
                break
            db.execute("DELETE FROM pending WHERE id=?", (key,))
            sent += 1
    return sent


def root(endpoint):
    target = urlsplit(endpoint)
    require(
        target.scheme == "https"
        and target.hostname
        and target.username is None
        and target.password is None
        and not target.query
        and not target.fragment
        and target.port != 0
        and all(32 < ord(c) < 127 and c != "\\" for c in endpoint),
        "Specify an HTTPS endpoint without credentials or query",
    )
    return endpoint.rstrip("/")


def run(args, catalog=None):
    if args.action == "terms":
        return dict(
            terms=TERMS.read_text(),
            digest=VERSION,
            endpoint=root(args.endpoint) if args.endpoint else None,
            scope=args.share,
        )
    if args.action != "enable" and not profile().is_file():
        return dict(enabled=False, pending=0)
    with closing(database()) as db:
        if args.action == "enable":
            require(
                args.accept == VERSION and args.endpoint,
                "Read community terms and accept the current digest for your chosen endpoint",
            )
            target = root(args.endpoint)
            with db:
                db.execute("BEGIN IMMEDIATE")
                require(
                    not db.execute("SELECT 1 FROM consent").fetchone(),
                    "Disable the previous enrollment first",
                )
                db.execute("INSERT INTO consent VALUES (?,?,?)", (target, VERSION, int(time.time())))
                db.execute("INSERT INTO sharing VALUES(?)", (args.share,))
        if args.action == "disable":
            with db:
                db.execute("DELETE FROM consent")
                db.execute("DELETE FROM sharing")
                db.execute("DELETE FROM pending")
                db.execute("DELETE FROM receipts")
        if args.action == "sync":
            refresh(db)
        sent = flush(db, 16) if args.action == "sync" else 0
        active = enrolled(db)
        count = db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
        return dict(
            enabled=bool(active),
            endpoint=active[0] if active else None,
            scope=active[1] if active else None,
            terms=VERSION,
            pending=count,
            sent=sent,
            contributions=[
                dict(id=k, state=s, pr=pr)
                for k, s, pr in db.execute("SELECT id,state,pr FROM receipts ORDER BY rowid DESC")
            ],
        )


def share(kind, produce):
    try:
        if not profile().is_file():
            return None
        with closing(database()) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not enrolled(db, KINDS[kind]):
                    return None
                data = produce()
                if not data:
                    return "ineligible"
                body = canonical(dict(schema=1, terms=VERSION, release=__version__, kind=kind, data=data))
                require(len(body) <= LIMIT, "Submission too large")
                used = db.execute("SELECT COALESCE(SUM(length(payload)),0) FROM pending").fetchone()[0]
                require(used + len(body) <= 16 * LIMIT, "Queue full")
                key = digest(body)
                if db.execute("SELECT 1 FROM receipts WHERE id=?", (key,)).fetchone():
                    return "acknowledged"
                db.execute("INSERT OR IGNORE INTO pending VALUES (?,?)", (key, body))
            flush(db, 1)
            if not enrolled(db, KINDS[kind]):
                return None
            return (
                "pending"
                if db.execute("SELECT 1 FROM pending WHERE id=?", (key,)).fetchone()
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
