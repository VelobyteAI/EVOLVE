from contextlib import AbstractContextManager, ExitStack
from dataclasses import dataclass, field
import hmac, os, weakref
from typing import Callable
from .packet import AdmitResult, Approval, DeadlineError, Entry, Evidence, InvokeResult, LauncherError, MAX_OUTPUT_BYTES, MAX_RUN_OUTPUT_BYTES, MAX_STDIN_BYTES, PinnedImage, QueryItem, Snapshot, as_key, decode_admit, decode_bind, decode_query, encode_admit, encode_bind, encode_query, snapshot_identity
from .sealing import Deadline, SealedBinary, ensure_linux_x86_64, run_sealed, seal_binary, validate_timeout, verify_sealed

def _check_ctx_fields(ctx: "LaunchContext") -> None:
    ensure_linux_x86_64()
    if ctx.registry_source is None or isinstance(ctx.registry_source, bool) or not isinstance(ctx.registry_source, (int, str, os.PathLike)): raise LauncherError("invalid registry source")
    if not callable(ctx.acquire): raise LauncherError("snapshot acquisition callback must be callable")
    if ctx.approval is not None and not isinstance(ctx.approval, Approval) and not callable(ctx.approval): raise LauncherError("approval must be Approval, callable, or None")
    if ctx.clock is not None and not callable(ctx.clock): raise LauncherError("clock must be callable or None")
    if isinstance(ctx.max_output_bytes, bool) or not isinstance(ctx.max_output_bytes, int) or not (1 <= ctx.max_output_bytes <= MAX_OUTPUT_BYTES): raise LauncherError("invalid output limit")

@dataclass(frozen=True)
class LaunchContext:
    registry_source: int | str | os.PathLike
    registry_sha256: bytes | str
    acquire: Callable[[], AbstractContextManager[Snapshot]]
    timeout_s: float
    approval: Approval | Callable[[bytes], Approval | None] | None = None
    clock: Callable[[], float] | None = None
    max_output_bytes: int = MAX_OUTPUT_BYTES
    _used_leases: weakref.WeakSet = field(default_factory=weakref.WeakSet, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        _check_ctx_fields(self)
        object.__setattr__(self, "timeout_s", validate_timeout(self.timeout_s))
        object.__setattr__(self, "registry_sha256", as_key(self.registry_sha256))

def _start_deadline(ctx: LaunchContext, deadline: float | None) -> Deadline:
    if not isinstance(ctx, LaunchContext): raise LauncherError("trusted launch context required")
    _check_ctx_fields(ctx)
    return Deadline(ctx.clock, ctx.timeout_s, deadline)

def _acquire_lease(ctx: LaunchContext, stack: ExitStack, dl: Deadline) -> Snapshot:
    dl.remaining()
    lease = ctx.acquire()
    dl.remaining()
    if isinstance(lease, Snapshot) or not hasattr(lease, "__enter__") or not hasattr(lease, "__exit__"): raise LauncherError("acquisition callback must return a lease context manager")
    try:
        if lease in ctx._used_leases: raise LauncherError("acquisition lease reused")
        ctx._used_leases.add(lease)
    except TypeError: pass
    snap = stack.enter_context(lease)
    dl.remaining()
    if not isinstance(snap, Snapshot): raise LauncherError("acquisition lease must yield Snapshot")
    return snap

def _prepare(snap: Snapshot, stack: ExitStack, dl: Deadline) -> tuple[dict[bytes, SealedBinary], tuple[Evidence, ...]]:
    snap_id, verified, seen = snapshot_identity(snap.entries), {}, set()
    for im in snap.images:
        dl.remaining()
        if not isinstance(im, PinnedImage): raise LauncherError("invalid pinned image")
        art = as_key(im.artifact)
        if art in seen: raise LauncherError("duplicate pinned image artifact")
        seen.add(art)
        try: sb = seal_binary(im.source, art, dl=dl)
        except DeadlineError: raise
        except (LauncherError, OSError): continue
        stack.callback(sb.close)
        verified[art] = sb
    grants = tuple(
        g for g in snap.grants
        if g.artifact in verified and g.generation is not None and not isinstance(g.generation, bool)
        and g.generation == snap.generation and g.snapshot is not None and hmac.compare_digest(g.snapshot, snap_id)
    )
    return verified, grants

def _resolve_approval(ctx: LaunchContext, pred: bytes, dl: Deadline) -> Entry | None:
    if ctx.approval is None: return None
    app = ctx.approval(pred) if callable(ctx.approval) else ctx.approval
    dl.remaining()
    if app is None: return None
    if not isinstance(app, Approval) or not hmac.compare_digest(app.prior_snapshot, pred): raise LauncherError("invalid or stale approval")
    return app.entry

def _call_reg(ctx: LaunchContext, packet: bytes, dl: Deadline, sealed: SealedBinary | None = None) -> bytes:
    with ExitStack() as stack:
        reg = sealed
        if reg is None:
            reg = seal_binary(ctx.registry_source, ctx.registry_sha256, dl=dl)
            stack.callback(reg.close)
        proc = run_sealed(reg, packet, "registry", dl, ctx.max_output_bytes)
        dl.remaining()
        if proc.returncode != 0: raise LauncherError(f"registry exited with {proc.returncode}")
        return proc.stdout

def _select_reader(ctx: LaunchContext, reader: tuple[LaunchContext, Entry] | None, snap: Snapshot, stack: ExitStack, dl: Deadline) -> SealedBinary | None:
    if reader is None: return None
    if not isinstance(reader, tuple) or len(reader) != 2 or not isinstance(reader[0], LaunchContext) or not isinstance(reader[1], Entry): raise LauncherError("invalid reader selection")
    r_ctx, r_entry = reader
    _check_ctx_fields(r_ctx)
    if not hmac.compare_digest(r_ctx.registry_sha256, ctx.registry_sha256): raise LauncherError("reader authority mismatch")
    art, selected, _, r_snap = _bind_ctx(r_ctx, r_entry, stack, dl)
    if art is None or selected is None: raise LauncherError("registry refused reader")
    if r_snap.generation != snap.generation or not hmac.compare_digest(snapshot_identity(r_snap.entries), snapshot_identity(snap.entries)): raise LauncherError("reader snapshot mismatch")
    return selected

def _bind_ctx(ctx: LaunchContext, requested: Entry, stack: ExitStack, dl: Deadline, reader: tuple[LaunchContext, Entry] | None = None) -> tuple[bytes | None, SealedBinary | None, bytes | None, Snapshot]:
    if not isinstance(requested, Entry): raise LauncherError("requested must be Entry")
    snap = _acquire_lease(ctx, stack, dl)
    reg_bin = _select_reader(ctx, reader, snap, stack, dl)
    verified, ev = _prepare(snap, stack, dl)
    artifact = decode_bind(_call_reg(ctx, encode_bind(snap.caller_law, requested, snap.entries, ev), dl, reg_bin))
    dl.remaining()
    if artifact is None: return None, None, None, snap
    if not hmac.compare_digest(artifact, requested.artifact) or artifact not in verified: raise LauncherError("selected artifact missing or mismatched")
    selected = verified[artifact]
    measured = verify_sealed(selected.fd, requested.artifact, dl=dl)
    if not hmac.compare_digest(measured, artifact) or not hmac.compare_digest(measured, selected.digest): raise LauncherError("measured digest mismatch")
    return artifact, selected, measured, snap

def admit(ctx: LaunchContext, offered: Entry, deadline: float | None = None) -> AdmitResult:
    if not isinstance(offered, Entry): raise LauncherError("offered must be Entry")
    dl = _start_deadline(ctx, deadline)
    with ExitStack() as stack:
        snap = _acquire_lease(ctx, stack, dl)
        approved = _resolve_approval(ctx, snapshot_identity(snap.entries), dl)
        res = decode_admit(_call_reg(ctx, encode_admit(offered, approved, snap.entries), dl))
        dl.remaining()
        return res

def _query(ctx: LaunchContext, deadline: float | None = None, reader: tuple[LaunchContext, Entry] | None = None) -> tuple[QueryItem, ...]:
    dl = _start_deadline(ctx, deadline)
    with ExitStack() as stack:
        snap = _acquire_lease(ctx, stack, dl)
        reg_bin = _select_reader(ctx, reader, snap, stack, dl)
        _, ev = _prepare(snap, stack, dl)
        res = decode_query(_call_reg(ctx, encode_query(snap.caller_law, snap.entries, ev), dl, reg_bin))
        dl.remaining()
        return res

def _bind(ctx: LaunchContext, requested: Entry, deadline: float | None = None, reader: tuple[LaunchContext, Entry] | None = None) -> bytes | None:
    dl = _start_deadline(ctx, deadline)
    with ExitStack() as stack:
        return _bind_ctx(ctx, requested, stack, dl, reader)[0]

def query(ctx: LaunchContext, deadline: float | None = None) -> tuple[QueryItem, ...]:
    return _query(ctx, deadline)

def bind(ctx: LaunchContext, requested: Entry, deadline: float | None = None) -> bytes | None:
    return _bind(ctx, requested, deadline)

def invoke(ctx: LaunchContext, requested: Entry, candidate_stdin: bytes = b"", deadline: float | None = None, max_output_bytes: int | None = None) -> InvokeResult:
    if not isinstance(candidate_stdin, (bytes, bytearray, memoryview)) or len(candidate_stdin) > MAX_STDIN_BYTES: raise LauncherError("invalid candidate stdin")
    if max_output_bytes is not None and (isinstance(max_output_bytes, bool) or not isinstance(max_output_bytes, int) or not (1 <= max_output_bytes <= MAX_RUN_OUTPUT_BYTES)): raise LauncherError("invalid output limit")
    dl = _start_deadline(ctx, deadline)
    with ExitStack() as stack:
        artifact, selected, measured, _ = _bind_ctx(ctx, requested, stack, dl)
        if artifact is None or selected is None or measured is None: return InvokeResult(False, None, None, None, b"", b"")
        cand = run_sealed(selected, bytes(candidate_stdin), "candidate", dl, ctx.max_output_bytes if max_output_bytes is None else max_output_bytes)
        dl.remaining()
        return InvokeResult(True, artifact, measured, cand.returncode, cand.stdout, cand.stderr)
