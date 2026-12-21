from dataclasses import dataclass
import hashlib, os
from typing import Iterator, NamedTuple, Sequence

KEY_LEN, ENTRY_LEN, EVIDENCE_LEN = 32, 160, 96
MAX_DEADLINE_S, MAX_IMAGE_BYTES, MAX_STDIN_BYTES, MAX_OUTPUT_BYTES = 600.0, 32 * 1024 * 1024, 16 * 1024 * 1024, 4 * 1024 * 1024
MAX_RUN_OUTPUT_BYTES = MAX_STDIN_BYTES

class LauncherError(Exception):
    pass

class DeadlineError(LauncherError):
    pass

def as_key(v: bytes | bytearray | memoryview | str) -> bytes:
    try:
        raw = bytes.fromhex(v) if isinstance(v, str) and len(v) == KEY_LEN * 2 else bytes(v) if isinstance(v, (bytes, bytearray, memoryview)) else b""
    except ValueError as exc:
        raise LauncherError("invalid hex key") from exc
    if len(raw) != KEY_LEN:
        raise LauncherError("invalid key")
    return raw

def _norm(obj: object, fields: tuple[str, ...]) -> None:
    for f in fields:
        object.__setattr__(obj, f, as_key(getattr(obj, f)))

def _opt_gen(g: int | None) -> int | None:
    if g is not None and (isinstance(g, bool) or not isinstance(g, int) or g < 0):
        raise LauncherError("invalid generation")
    return g

@dataclass(frozen=True)
class Entry:
    member: bytes
    law: bytes
    proof: bytes
    artifact: bytes
    requires_key: bytes
    def __post_init__(self) -> None:
        _norm(self, ("member", "law", "proof", "artifact", "requires_key"))
    def to_bytes(self) -> bytes:
        return self.member + self.law + self.proof + self.artifact + self.requires_key
    @classmethod
    def from_bytes(cls, b: bytes) -> "Entry":
        if len(b) != ENTRY_LEN:
            raise LauncherError("invalid entry length")
        return cls(b[0:32], b[32:64], b[64:96], b[96:128], b[128:160])

@dataclass(frozen=True)
class Evidence:
    member: bytes
    requires_key: bytes
    artifact: bytes
    generation: int | None = None
    snapshot: bytes | None = None
    def __post_init__(self) -> None:
        _norm(self, ("member", "requires_key", "artifact"))
        object.__setattr__(self, "generation", _opt_gen(self.generation))
        object.__setattr__(self, "snapshot", None if self.snapshot is None else as_key(self.snapshot))
    def to_bytes(self) -> bytes:
        return self.member + self.requires_key + self.artifact

@dataclass(frozen=True)
class Approval:
    prior_snapshot: bytes
    entry: Entry
    def __post_init__(self) -> None:
        object.__setattr__(self, "prior_snapshot", as_key(self.prior_snapshot))
        if not isinstance(self.entry, Entry):
            raise LauncherError("approval entry must be Entry")

@dataclass(frozen=True)
class PinnedImage:
    source: int | str | os.PathLike
    artifact: bytes
    def __post_init__(self) -> None:
        if self.source is None or isinstance(self.source, bool) or not isinstance(self.source, (int, str, os.PathLike)):
            raise LauncherError("invalid pinned image source")
        object.__setattr__(self, "artifact", as_key(self.artifact))

@dataclass(frozen=True)
class Snapshot:
    caller_law: bytes
    entries: tuple[Entry, ...] = ()
    grants: tuple[Evidence, ...] = ()
    images: tuple[PinnedImage, ...] = ()
    generation: int = 0
    def __post_init__(self) -> None:
        object.__setattr__(self, "caller_law", as_key(self.caller_law))
        entries, grants, images = tuple(self.entries), tuple(self.grants), tuple(self.images)
        if not all(isinstance(e, Entry) for e in entries) or not all(isinstance(g, Evidence) for g in grants) or not all(isinstance(im, PinnedImage) for im in images) or _opt_gen(self.generation) is None:
            raise LauncherError("invalid snapshot")
        object.__setattr__(self, "entries", entries)
        object.__setattr__(self, "grants", grants)
        object.__setattr__(self, "images", images)

QueryItem = NamedTuple("QueryItem", [("entry", Entry), ("available", bool)])
AdmitResult = NamedTuple("AdmitResult", [("accepted", bool), ("entries", tuple[Entry, ...])])
InvokeResult = NamedTuple("InvokeResult", [("bound", bool), ("artifact", bytes | None), ("measured_digest", bytes | None), ("returncode", int | None), ("stdout", bytes), ("stderr", bytes)])

_SNAPSHOT_GENESIS = hashlib.sha256(b"EVOLVE_SNAPSHOT_GENESIS_V2").digest()

def snapshot_chain(entries: Sequence[Entry]) -> Iterator[bytes]:
    cur = _SNAPSHOT_GENESIS
    yield cur
    for e in reversed(entries):
        if not isinstance(e, Entry):
            raise LauncherError("invalid snapshot entry")
        cur = hashlib.sha256(b"EVOLVE_SNAPSHOT_STEP_V2" + cur + e.to_bytes()).digest()
        yield cur

def snapshot_identity(entries: Sequence[Entry]) -> bytes:
    cur = b""
    for cur in snapshot_chain(entries):
        pass
    return cur

def _recs(entries: Sequence[Entry], ev: Sequence[Evidence]) -> bytes:
    return b"".join(b"\x01" + e.to_bytes() for e in entries) + b"".join(b"\x02" + g.to_bytes() for g in ev)

def encode_admit(offered: Entry, approved: Entry | None, entries: Sequence[Entry], ev: Sequence[Evidence] = ()) -> bytes:
    return b"\x01" + offered.to_bytes() + (b"\x00" if approved is None else b"\x01" + approved.to_bytes()) + _recs(entries, ev)

def encode_query(law: bytes | str, entries: Sequence[Entry], ev: Sequence[Evidence] = ()) -> bytes:
    return b"\x02" + as_key(law) + _recs(entries, ev)

def encode_bind(law: bytes | str, req: Entry, entries: Sequence[Entry], ev: Sequence[Evidence] = ()) -> bytes:
    return b"\x03" + as_key(law) + req.to_bytes() + _recs(entries, ev)

def decode_admit(out: bytes) -> AdmitResult:
    if len(out) < 1 or (len(out) - 1) % ENTRY_LEN != 0 or out[0] not in (0, 1):
        raise LauncherError("malformed admit reply")
    return AdmitResult(out[0] == 1, tuple(Entry.from_bytes(out[i : i + ENTRY_LEN]) for i in range(1, len(out), ENTRY_LEN)))

def decode_query(out: bytes) -> tuple[QueryItem, ...]:
    step = ENTRY_LEN + 1
    if len(out) % step != 0 or any(out[i + ENTRY_LEN] not in (0, 1) for i in range(0, len(out), step)):
        raise LauncherError("malformed query reply")
    return tuple(QueryItem(Entry.from_bytes(out[i : i + ENTRY_LEN]), out[i + ENTRY_LEN] == 1) for i in range(0, len(out), step))

def decode_bind(out: bytes) -> bytes | None:
    if out == b"\x00":
        return None
    if len(out) == 1 + KEY_LEN and out[0] == 1:
        return out[1:]
    raise LauncherError("malformed bind reply")
