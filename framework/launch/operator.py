from contextlib import contextmanager
import fcntl, hashlib, hmac, json, os, re, select, shutil, signal, stat, subprocess, sys, tempfile, time
from . import Approval, DeadlineError, Entry, Evidence, LaunchContext, LauncherError, MAX_DEADLINE_S, PinnedImage, Snapshot, admit, invoke, query, snapshot_identity
from .launcher import _bind, _query
from .packet import MAX_IMAGE_BYTES, MAX_RUN_OUTPUT_BYTES, MAX_STDIN_BYTES, as_key, snapshot_chain

_FAMILIES = ("lookup", "registry", "authority", "objective")
_STRIP_ENV = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "SDK_GH_TOKEN", "GIT_ASKPASS", "SSH_ASKPASS", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "PYTHONINSPECT", "PYTHONOPTIMIZE", "EVOLVE_ADMIT_GATE_OUT")
_HEX64, _OID = re.compile(r"^[0-9a-f]{64}$"), re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
_KEYS, _BIN_PREFIX = ("member", "law", "proof", "artifact", "requires_key"), "bazel-out/k8-fastbuild/bin/"
_REC_KEYS = ("prior_snapshot", "receipt_sha256", "proof_manifest_sha256")
_ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))

def _budget() -> tuple[int, float]:
    now, raw = int(time.time()), os.environ.get("EVOLVE_DEADLINE")
    dl_epoch = now + int(MAX_DEADLINE_S)
    if raw is not None:
        if not raw.isascii() or not raw.isdigit() or int(raw) <= 0: raise LauncherError("invalid EVOLVE_DEADLINE")
        dl_epoch = min(dl_epoch, int(raw))
    rem = dl_epoch - time.time()
    if rem <= 0: raise DeadlineError("deadline exceeded")
    return dl_epoch, time.monotonic() + min(rem, MAX_DEADLINE_S)
def _rem(dl_mono: float) -> float:
    if (rem := dl_mono - time.monotonic()) <= 0: raise DeadlineError("deadline exceeded")
    return rem
def _lstat_check(path: str, is_dir: bool, mask: int = 0o077, exe: bool = False) -> None:
    try: st = os.lstat(path)
    except OSError as exc: raise LauncherError(f"missing path: {path}") from exc
    if stat.S_ISLNK(st.st_mode) or (not stat.S_ISDIR(st.st_mode) if is_dir else not stat.S_ISREG(st.st_mode)): raise LauncherError(f"invalid path type: {path}")
    if st.st_uid != os.geteuid() or (st.st_mode & mask) != 0 or (exe and (st.st_mode & 0o100) == 0): raise LauncherError(f"unsafe permissions: {path}")
def _read_nofollow(path: str, max_bytes: int | None = MAX_IMAGE_BYTES, dl_mono: float | None = None) -> tuple[bytes, bytes]:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC), "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or (max_bytes is not None and st.st_size > max_bytes): raise LauncherError(f"invalid file: {path}")
        h, chunks, total = hashlib.sha256(), [], 0
        while chunk := f.read(65536):
            if dl_mono is not None: _rem(dl_mono)
            total += len(chunk); h.update(chunk); chunks.append(chunk)
            if max_bytes is not None and total > max_bytes: raise LauncherError(f"invalid file size: {path}")
        if total == 0: raise LauncherError(f"invalid file size: {path}")
        return b"".join(chunks), h.digest()
def _read_stdin(dl_mono: float) -> bytes:
    fd, chunks, total = sys.stdin.fileno(), [], 0
    while True:
        if not select.select([fd], [], [], min(_rem(dl_mono), 0.1))[0]: continue
        if not (chunk := os.read(fd, min(65536, MAX_STDIN_BYTES - total + 1))): return b"".join(chunks)
        total += len(chunk); chunks.append(chunk)
        if total > MAX_STDIN_BYTES: raise LauncherError("stdin exceeds size limit")
def _is_hex64(val: object) -> bool:
    return isinstance(val, str) and bool(_HEX64.fullmatch(val))
def _read_manifest(path: str, strip_bin: bool, dl_mono: float | None = None) -> tuple[bytes, bytes, bytes, dict[str, str]]:
    raw_bytes, raw_sha = _read_nofollow(path, 1048576, dl_mono)
    raw = raw_bytes.decode("utf-8")
    if not raw or not raw.endswith("\n"): raise LauncherError(f"malformed manifest: {path}")
    by_norm: dict[str, str] = {}
    for line in raw.splitlines():
        parts = line.split("  ", 1)
        if len(parts) != 2 or not _HEX64.fullmatch(parts[0]) or not parts[1] or parts[1].startswith("/") or any(p in ("", ".", "..") for p in parts[1].split("/")): raise LauncherError(f"malformed manifest: {path}")
        norm = parts[1][len(_BIN_PREFIX):] if strip_bin and parts[1].startswith(_BIN_PREFIX) else parts[1]
        if norm in by_norm: raise LauncherError(f"duplicate manifest entry: {path}")
        by_norm[norm] = parts[0]
    if not by_norm: raise LauncherError(f"empty manifest: {path}")
    return raw_bytes, raw_sha, hashlib.sha256("".join(f"{v}  {k}\n" for k, v in sorted(by_norm.items())).encode("utf-8")).digest(), by_norm
def _read_proof_hashes(path: str, dl_mono: float | None = None) -> tuple[bytes, bytes, bytes, bytes, dict[str, str]]:
    raw_bytes, raw_sha, canon_sha, by_norm = _read_manifest(path, True, dl_mono)
    if (verdict := by_norm.get("entry/entry.verdict")) is None: raise LauncherError(f"missing verdict in {path}")
    return raw_bytes, raw_sha, as_key(verdict), canon_sha, by_norm
def _verify_pkg(root: str, name: str, dl_mono: float | None = None) -> tuple[str, bytes]:
    fdir = os.path.join(root, name)
    ph, exe = os.path.join(fdir, "proof-hashes.txt"), os.path.join(fdir, "evolve")
    _lstat_check(fdir, True, 0o077); _lstat_check(ph, False, 0o022); _lstat_check(exe, False, 0o022, exe=True)
    expected = _read_proof_hashes(ph, dl_mono)[2]
    if not hmac.compare_digest(_read_nofollow(exe, MAX_IMAGE_BYTES, dl_mono)[1], expected): raise LauncherError(f"digest mismatch: {name}/evolve")
    return exe, expected
def _verify_family(root: str, dl_mono: float | None = None) -> tuple[str, bytes, bool]:
    reg_exe, reg_sha, ok = *_verify_pkg(root, "registry", dl_mono), True
    for fam in _FAMILIES:
        if fam != "registry":
            try: _verify_pkg(root, fam, dl_mono)
            except DeadlineError: raise
            except (LauncherError, OSError, UnicodeDecodeError): ok = False
    return reg_exe, reg_sha, ok
def _atomic_write(dest: str, data: bytes, mode: int) -> None:
    parent = os.path.dirname(dest); fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=parent)
    try:
        with os.fdopen(fd, "wb") as f: f.write(data); f.flush(); os.fchmod(f.fileno(), mode); os.fsync(f.fileno())
        os.replace(tmp, dest)
        dfd = os.open(parent, os.O_RDONLY | os.O_CLOEXEC)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    except BaseException:
        if os.path.exists(tmp): os.unlink(tmp)
        raise
def _ensure_store(store_arg: str, dl_mono: float) -> tuple[str, str, bytes, bool]:
    if not store_arg: raise LauncherError("missing STORE")
    clean = store_arg.rstrip("/") or "/"
    if os.path.islink(clean): raise LauncherError("STORE must not be symlink")
    real_store = os.path.realpath(clean)
    if real_store == _ROOT or real_store.startswith(_ROOT + os.sep): raise LauncherError("STORE must be outside repository")
    check_src = os.environ.get("EVOLVE_CHECK_DIR") or os.environ.get("EVOLVE_CHECK_OUT") or ""
    if not os.path.exists(os.path.join(clean, "registry")) and check_src:
        _lstat_check(check_src, True, 0o077)
        if os.path.lexists(os.path.join(check_src, ".evolve")): raise LauncherError("EVOLVE_CHECK_DIR contains .evolve; use that store directly instead")
        if not _verify_family(check_src, dl_mono)[2]: raise LauncherError("incomplete checked package family")
        if not os.path.exists(clean): os.mkdir(clean, 0o700)
        _lstat_check(clean, True, 0o022)
        for fam in _FAMILIES:
            fdir = os.path.join(clean, fam)
            if not os.path.exists(fdir): os.mkdir(fdir, 0o700)
            _lstat_check(fdir, True, 0o077)
            for fn, mode in (("proof-hashes.txt", 0o600), ("evolve", 0o500)): _atomic_write(os.path.join(fdir, fn), _read_nofollow(os.path.join(check_src, fam, fn), MAX_IMAGE_BYTES, dl_mono)[0], mode)
            for fn in (("source-hashes.txt", "identity.json") if fam == "registry" else ("source-hashes.txt",)):
                if os.path.lexists(sh := os.path.join(check_src, fam, fn)): _lstat_check(sh, False, 0o022); _atomic_write(os.path.join(fdir, fn), _read_nofollow(sh, 1048576, dl_mono)[0], 0o600)
    _lstat_check(clean, True, 0o022)
    return clean, *_verify_family(clean, dl_mono)
def _close(fd: int | None) -> None:
    if fd is not None: os.close(fd)
def _lock_fd(lock_path: str, dl_mono: float, write: bool) -> int:
    if write:
        if os.path.islink(lock_path): raise LauncherError("lock must not be symlink")
        lfd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    else:
        _lstat_check(lock_path, False, 0o077)
        lfd = os.open(lock_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        st = os.fstat(lfd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or (st.st_mode & 0o077) != 0: raise LauncherError("unsafe store lock")
        mode = fcntl.LOCK_EX if write else fcntl.LOCK_SH
        while True:
            try: fcntl.flock(lfd, mode | fcntl.LOCK_NB); break
            except BlockingIOError: time.sleep(min(0.05, _rem(dl_mono)))
        return lfd
    except BaseException: os.close(lfd); raise
def _verify_records(entries: tuple[Entry, ...], recs: dict, rcp_dir: str, prf_dir: str, dl_mono: float) -> dict[bytes, tuple[dict, dict, dict[str, str]]]:
    _rem(dl_mono)
    if len({e.member for e in entries}) != len(entries) or set(recs.keys()) != {e.member.hex() for e in entries}: raise LauncherError("corrupt store state")
    if not entries: return {}
    _lstat_check(rcp_dir, True, 0o077); _lstat_check(prf_dir, True, 0o077); meta: dict[bytes, tuple[dict, dict, dict[str, str]]] = {}
    for e, prior in zip(reversed(entries), snapshot_chain(entries)):
        _rem(dl_mono)
        rec = recs[e.member.hex()]
        if not isinstance(rec, dict) or set(rec.keys()) != set(_REC_KEYS) or any(not _is_hex64(rec[k]) for k in _REC_KEYS): raise LauncherError("corrupt store record")
        if not hmac.compare_digest(as_key(rec["prior_snapshot"]), prior): raise LauncherError("corrupt store predecessor")
        rp, pp = os.path.join(rcp_dir, rec["receipt_sha256"]), os.path.join(prf_dir, rec["proof_manifest_sha256"])
        _lstat_check(rp, False, 0o077); _lstat_check(pp, False, 0o077)
        rcp_bytes, rcp_sha = _read_nofollow(rp, 4 * 1024 * 1024, dl_mono)
        if not hmac.compare_digest(rcp_sha, as_key(rec["receipt_sha256"])): raise LauncherError("corrupt stored receipt")
        rcp = json.loads(rcp_bytes.decode("utf-8"))
        _, pred = _check_receipt(rcp, expected=e)
        _, p_raw_sha, v_sha, p_canon_sha, pm = _read_proof_hashes(pp, dl_mono)
        if not (hmac.compare_digest(p_raw_sha, as_key(rec["proof_manifest_sha256"])) and hmac.compare_digest(v_sha, e.artifact) and hmac.compare_digest(p_canon_sha, e.proof)): raise LauncherError("corrupt stored proof manifest")
        meta[e.member] = (rcp, pred, pm)
    return meta
def _open_state(store_dir: str, dl_mono: float, write: bool = False) -> tuple[int | None, int, tuple[Entry, ...], dict, str, str, str, dict[bytes, tuple[dict, dict, dict[str, str]]]]:
    _rem(dl_mono)
    meta = os.path.join(store_dir, ".evolve")
    img_dir, rcp_dir, prf_dir = os.path.join(meta, "images"), os.path.join(meta, "receipts"), os.path.join(meta, "proofs")
    lock_path, sp = os.path.join(meta, "lock"), os.path.join(meta, "state.json")
    if write:
        for d in (meta, img_dir, rcp_dir, prf_dir):
            if not os.path.lexists(d): os.mkdir(d, 0o700)
            _lstat_check(d, True, 0o077)
    else:
        if not os.path.lexists(meta): return None, 0, (), {}, img_dir, rcp_dir, prf_dir, {}
        _lstat_check(meta, True, 0o077)
        for d in (img_dir, rcp_dir, prf_dir):
            if os.path.lexists(d): _lstat_check(d, True, 0o077)
        if not os.path.lexists(lock_path):
            if os.path.lexists(sp): raise LauncherError("missing store lock")
            return None, 0, (), {}, img_dir, rcp_dir, prf_dir, {}
    lfd = _lock_fd(lock_path, dl_mono, write)
    try:
        if not os.path.lexists(sp): return lfd, 0, (), {}, img_dir, rcp_dir, prf_dir, {}
        _lstat_check(sp, False, 0o077)
        obj = json.loads(_read_nofollow(sp, None, dl_mono)[0].decode("utf-8"))
        gen, raw, recs = (obj.get("generation"), obj.get("entries"), obj.get("records")) if isinstance(obj, dict) else (None, None, None)
        if isinstance(gen, bool) or not isinstance(gen, int) or gen < 0 or not isinstance(raw, list) or gen != len(raw) or any(not isinstance(r, list) or len(r) != 5 for r in raw) or not isinstance(recs, dict): raise LauncherError("corrupt store state")
        entries = tuple(Entry(*r) for r in raw)
        return lfd, gen, entries, recs, img_dir, rcp_dir, prf_dir, _verify_records(entries, recs, rcp_dir, prf_dir, dl_mono)
    except BaseException: os.close(lfd); raise
def _make_ctx(reg_exe: str, reg_sha: bytes, law: bytes, entries: tuple[Entry, ...], gen: int, img_dir: str, fam_ok: bool, timeout_s: float, approval: Approval | None = None, grant: tuple[bytes, int, bytes] | None = None, ro_lock: str | None = None, dl_mono: float | None = None) -> LaunchContext:
    @contextmanager
    def acquire():
        lfd = _lock_fd(ro_lock, dl_mono if dl_mono is not None else time.monotonic() + timeout_s, False) if ro_lock else None
        try:
            images, grants = (), ()
            if fam_ok and grant is not None:
                g_snap, g_gen, g_member = grant
                hit = [e for e in entries if hmac.compare_digest(e.member, g_member)]
                if len(hit) == 1:
                    e, img_p = hit[0], os.path.join(img_dir, hit[0].artifact.hex())
                    try: _lstat_check(img_p, False, 0o077, exe=True)
                    except (LauncherError, OSError): pass
                    else:
                        images = (PinnedImage(source=img_p, artifact=e.artifact),)
                        grants = (Evidence(member=e.member, requires_key=e.requires_key, artifact=e.artifact, generation=g_gen, snapshot=g_snap),)
            yield Snapshot(caller_law=law, entries=entries, grants=grants, images=images, generation=gen)
        finally: _close(lfd)
    return LaunchContext(registry_source=reg_exe, registry_sha256=reg_sha, acquire=acquire, timeout_s=timeout_s, approval=approval)
def _run_proc(cmd: list[str], dl_mono: float, env: dict[str, str], capture_stdout: bool = False) -> tuple[int, bytes]:
    proc = subprocess.Popen(cmd, cwd=_ROOT, env=env, stdin=subprocess.DEVNULL, stdout=(subprocess.PIPE if capture_stdout else sys.stderr), stderr=(subprocess.PIPE if capture_stdout else None), start_new_session=True)
    try:
        if capture_stdout: out, _ = proc.communicate(timeout=_rem(dl_mono)); return proc.returncode, out
        return proc.wait(timeout=_rem(dl_mono)), b""
    except subprocess.TimeoutExpired as exc: raise DeadlineError("deadline exceeded") from exc
    finally:
        for fn in (() if proc.poll() is not None else (lambda: os.killpg(proc.pid, signal.SIGKILL), proc.kill, lambda: proc.wait(timeout=1.0))) + tuple(p.close for p in (proc.stdout, proc.stderr) if p is not None and not p.closed):
            try: fn()
            except (OSError, subprocess.TimeoutExpired): pass
def _resolve_trusted_pair(base_ref: str, head_ref: str, dl_mono: float, base_env: dict[str, str]) -> tuple[str, str, str, str]:
    for r in (base_ref, head_ref):
        if not r or r.startswith("-") or ".." in r or any(c.isspace() or ord(c) < 32 for c in r): raise LauncherError("invalid git ref")
    if os.path.islink(_ROOT) or not os.path.isdir(_ROOT): raise LauncherError("invalid repository root")
    genv = {**base_env, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/false", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    def git(*args: str) -> str:
        rc, out = _run_proc(["git", "-C", _ROOT, "-c", f"safe.directory={_ROOT}", "-c", "core.fsmonitor=false", *args], dl_mono, genv, True)
        if rc != 0: raise LauncherError(f"git command failed: {args[0]}")
        return out.decode("utf-8").strip()
    if git("rev-parse", "--show-toplevel") != _ROOT: raise LauncherError("repository root mismatch")
    co_oid, base_oid, head_oid = (git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{x}^{{commit}}") for x in ("HEAD", base_ref, head_ref))
    if not all(_OID.fullmatch(x) for x in (co_oid, base_oid, head_oid)): raise LauncherError("invalid resolved git oid")
    if not hmac.compare_digest(base_oid, co_oid): raise LauncherError("BASE must match current trusted checkout HEAD")
    if hmac.compare_digest(base_oid, head_oid): raise LauncherError("BASE and HEAD must differ")
    base_tree, head_tree = (git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{x}^{{tree}}") for x in (base_oid, head_oid))
    if not (_OID.fullmatch(base_tree) and _OID.fullmatch(head_tree)): raise LauncherError("invalid resolved tree oid")
    return base_oid, head_oid, base_tree, head_tree
def _check_receipt(rcp: object, expected: Entry | None = None) -> tuple[Entry, dict]:
    if not isinstance(rcp, dict) or rcp.get("schema") != "evolve.ci.receipt.v1": raise LauncherError("invalid receipt schema")
    if any(not isinstance(rcp.get(k), str) or not _OID.fullmatch(rcp[k]) for k in ("base", "head", "base_tree", "tree")) or rcp["base"] == rcp["head"]: raise LauncherError("invalid receipt git identity")
    reg = rcp.get("registry")
    if not isinstance(reg, dict) or set(reg.keys()) != set(_KEYS) or any(not _is_hex64(reg[k]) for k in _KEYS): raise LauncherError("invalid receipt .registry")
    offered = Entry(*(reg[k] for k in _KEYS))
    if expected is not None and offered != expected: raise LauncherError("receipt entry mismatch")
    law_o, prf_o, bld_o, src_o, pred_o, prv_o, tgt, deps = (rcp.get(k) for k in ("law", "proof", "build", "source", "predecessor", "provider", "target", "dependencies"))
    if not all(isinstance(x, dict) for x in (law_o, prf_o, bld_o, src_o, pred_o, prv_o, tgt, deps)): raise LauncherError("invalid receipt structure")
    if law_o.get("sha256") != reg["law"] or prf_o.get("after_sha256") != reg["proof"] or prf_o.get("after_verdict_sha256") != reg["artifact"] or bld_o.get("after_artifact_sha256") != reg["artifact"]: raise LauncherError("receipt internal identity mismatch")
    if not isinstance(rcp.get("key"), str) or not rcp["key"] or prv_o.get("key") != rcp["key"] or not _is_hex64(prv_o.get("package_sha256")): raise LauncherError("invalid receipt provider")
    if not (_is_hex64(tgt.get("policy_sha256")) and _is_hex64(tgt.get("sha256")) and _is_hex64(deps.get("sha256"))): raise LauncherError("invalid receipt target or dependencies")
    if any(not _is_hex64(src_o.get(k)) for k in ("before_sha256", "after_sha256", "submitted_sha256")): raise LauncherError("invalid receipt source digests")
    pairs = (("source_sha256", src_o, "before_sha256"), ("proof_sha256", prf_o, "before_sha256"), ("verdict_sha256", prf_o, "before_verdict_sha256"), ("commands_sha256", bld_o, "before_commands_sha256"), ("artifact_sha256", bld_o, "before_artifact_sha256"))
    if any(not _is_hex64(pred_o.get(pk)) or pred_o.get(pk) != sec.get(sk) for pk, sec, sk in pairs): raise LauncherError("receipt predecessor mismatch")
    thms = pred_o.get("theorems")
    if not isinstance(thms, dict) or not thms or thms != prf_o.get("before_theorems") or any(not isinstance(k, str) or not _is_hex64(v) for k, v in thms.items()): raise LauncherError("invalid receipt predecessor theorems")
    if pred_o["artifact_sha256"] == reg["artifact"]: raise LauncherError("receipt predecessor matches candidate")
    return offered, pred_o
def _validate_receipt(fresh_dir: str, base_oid: str, head_oid: str, base_tree: str, head_tree: str, dl_mono: float) -> tuple[Entry, bytes, bytes, bytes, bytes, bytes]:
    before_dir, after_dir, receipt_p = os.path.join(fresh_dir, "before"), os.path.join(fresh_dir, "after"), os.path.join(fresh_dir, "receipt.json")
    ph_before, before_exe = os.path.join(before_dir, "proof-hashes.txt"), os.path.join(before_dir, "evolve")
    ph_after, cand_p = os.path.join(after_dir, "proof-hashes.txt"), os.path.join(after_dir, "evolve")
    for d in (fresh_dir, before_dir, after_dir): _lstat_check(d, True, 0o077)
    for p in (receipt_p, ph_before, ph_after): _lstat_check(p, False, 0o022)
    for p in (before_exe, cand_p): _lstat_check(p, False, 0o022, exe=True)
    rcp_bytes, rcp_sha = _read_nofollow(receipt_p, 4 * 1024 * 1024, dl_mono)
    rcp = json.loads(rcp_bytes.decode("utf-8"))
    if not isinstance(rcp, dict) or (rcp.get("base"), rcp.get("head"), rcp.get("base_tree"), rcp.get("tree")) != (base_oid, head_oid, base_tree, head_tree): raise LauncherError("receipt git identity mismatch")
    offered, pred_o = _check_receipt(rcp)
    ph_after_bytes, ph_after_sha, v_sha, p_sha, _ = _read_proof_hashes(ph_after, dl_mono)
    cand_bytes, c_sha = _read_nofollow(cand_p, MAX_IMAGE_BYTES, dl_mono)
    _, _, bv_sha, bp_sha, _ = _read_proof_hashes(ph_before, dl_mono)
    _, bc_sha = _read_nofollow(before_exe, MAX_IMAGE_BYTES, dl_mono)
    if not (hmac.compare_digest(v_sha, offered.artifact) and hmac.compare_digest(p_sha, offered.proof) and hmac.compare_digest(c_sha, offered.artifact)): raise LauncherError("protected checked output mismatch")
    if not (hmac.compare_digest(bv_sha, as_key(pred_o["verdict_sha256"])) and hmac.compare_digest(bp_sha, as_key(pred_o["proof_sha256"])) and hmac.compare_digest(bc_sha, as_key(pred_o["artifact_sha256"]))): raise LauncherError("protected predecessor output mismatch")
    return offered, cand_bytes, rcp_bytes, rcp_sha, ph_after_bytes, ph_after_sha
def _entry_dict(e: Entry, available: bool | None = None) -> dict: return {**{k: getattr(e, k).hex() for k in _KEYS}, **({} if available is None else {"available": available})}

def _resolve_gate_out(raw: str, store_dir: str) -> tuple[str, str]:
    clean = raw.rstrip("/") or "/"
    if not raw or clean == "/" or not os.path.isabs(clean) or os.path.lexists(clean): raise LauncherError("invalid EVOLVE_ADMIT_GATE_OUT")
    parent, name = os.path.dirname(clean), os.path.basename(clean)
    if not name or name in (".", ".."): raise LauncherError("invalid EVOLVE_ADMIT_GATE_OUT")
    _lstat_check(parent, True, 0o077)
    real_parent = os.path.realpath(parent)
    real_out, real_store = os.path.join(real_parent, name), os.path.realpath(store_dir)
    if os.path.lexists(real_out): raise LauncherError("invalid EVOLVE_ADMIT_GATE_OUT")
    if real_out == _ROOT or real_out.startswith(_ROOT + os.sep): raise LauncherError("EVOLVE_ADMIT_GATE_OUT must be outside repository")
    if real_out == real_store or real_out.startswith(real_store + os.sep) or real_store.startswith(real_out + os.sep): raise LauncherError("EVOLVE_ADMIT_GATE_OUT must not overlap STORE")
    return real_parent, real_out

def cmd_admit(store_arg: str, base_ref: str, head_ref: str) -> int:
    dl_epoch, dl_mono = _budget()
    sdk = os.environ.get("EVOLVE_SDK_DIR", "")
    if not sdk or os.path.islink(sdk) or not os.path.isdir(sdk): raise LauncherError("EVOLVE_SDK_DIR required")
    tar = os.path.join(sdk, "source.tar.gz") if os.path.exists(os.path.join(sdk, "sdk")) else (os.environ.get("EVOLVE_RATTLE_SOURCE") or os.path.join(sdk, "source.tar.gz"))
    if not tar or os.path.islink(tar) or not os.path.isfile(tar): raise LauncherError("EVOLVE_RATTLE_SOURCE or SDK source.tar.gz missing")
    env = {k: v for k, v in os.environ.items() if k not in _STRIP_ENV}
    base_oid, head_oid, base_tree, head_tree = _resolve_trusted_pair(base_ref, head_ref, dl_mono, env)
    store_dir, reg_exe, reg_sha, fam_ok = _ensure_store(store_arg, dl_mono)
    if not fam_ok: raise LauncherError("incomplete checked package family in STORE")
    gate_dest = _resolve_gate_out(os.environ["EVOLVE_ADMIT_GATE_OUT"], store_dir) if "EVOLVE_ADMIT_GATE_OUT" in os.environ else None
    lfd, pred_gen, pred_entries, _, _, _, _, _ = _open_state(store_dir, dl_mono, False); _close(lfd)
    pred_snap, gate = snapshot_identity(pred_entries), os.path.join(_ROOT, "framework", "ci", "gate.sh"); _lstat_check(gate, False, 0o022)
    fresh_root = tempfile.mkdtemp(prefix=".evolve-admit-" if gate_dest else "evolve-admit-", dir=gate_dest[0] if gate_dest else None)
    try:
        fresh_dir = os.path.join(fresh_root, "out")
        rc, _ = _run_proc(["bash", gate, "verify", base_oid, head_oid, fresh_dir, str(dl_epoch)], dl_mono, env)
        if rc != 0: return rc
        offered, cand_bytes, rcp_bytes, rcp_sha, ph_bytes, ph_sha = _validate_receipt(fresh_dir, base_oid, head_oid, base_tree, head_tree, dl_mono)
        lfd, gen, entries, recs, img_dir, rcp_dir, prf_dir, _ = _open_state(store_dir, dl_mono, True)
        try:
            reg_exe2, reg_sha2, fam_ok2 = _verify_family(store_dir, dl_mono)
            if not fam_ok2 or not hmac.compare_digest(reg_sha2, reg_sha): raise LauncherError("store family changed during verification")
            if gen != pred_gen or entries != pred_entries or not hmac.compare_digest(snapshot_identity(entries), pred_snap): raise LauncherError("store snapshot changed during verification")
            res = admit(_make_ctx(reg_exe2, reg_sha2, offered.law, entries, gen, img_dir, fam_ok2, min(MAX_DEADLINE_S, _rem(dl_mono)), Approval(pred_snap, offered)), offered, deadline=dl_mono)
            if not res.accepted or res.entries != (offered, *entries): raise LauncherError("registry refused admission")
            items = query(_make_ctx(reg_exe2, reg_sha2, offered.law, res.entries, gen + 1, img_dir, fam_ok2, min(MAX_DEADLINE_S, _rem(dl_mono))), deadline=dl_mono)
            if sum(it.entry == offered and not it.available for it in items) != 1 or items[0].entry != offered: raise LauncherError("registry query did not return offered entry once")
            if gate_dest is not None:
                if os.path.lexists(gate_dest[1]): raise LauncherError("EVOLVE_ADMIT_GATE_OUT already exists")
                try: os.rename(fresh_dir, gate_dest[1])
                except OSError as exc: raise LauncherError(f"EVOLVE_ADMIT_GATE_OUT export failed: {exc}") from exc
            _atomic_write(os.path.join(rcp_dir, rcp_sha.hex()), rcp_bytes, 0o600)
            _atomic_write(os.path.join(prf_dir, ph_sha.hex()), ph_bytes, 0o600)
            _atomic_write(os.path.join(img_dir, offered.artifact.hex()), cand_bytes, 0o500)
            next_recs = {**recs, offered.member.hex(): {"prior_snapshot": pred_snap.hex(), "receipt_sha256": rcp_sha.hex(), "proof_manifest_sha256": ph_sha.hex()}}
            _atomic_write(os.path.join(store_dir, ".evolve", "state.json"), json.dumps({"generation": gen + 1, "entries": [[getattr(e, k).hex() for k in _KEYS] for e in res.entries], "records": next_recs}, separators=(",", ":")).encode("utf-8") + b"\n", 0o600)
            print(json.dumps({**_entry_dict(offered), "accepted": True, "prior_generation": gen, "generation": gen + 1, "prior_snapshot": pred_snap.hex(), "snapshot": snapshot_identity(res.entries).hex(), "base": base_oid, "head": head_oid, "receipt_sha256": rcp_sha.hex()}, indent=2), flush=True); return 0
        finally: _close(lfd)
    finally: shutil.rmtree(fresh_root, ignore_errors=True)

def _theorems(pm: dict[str, str]) -> dict[str, str]:
    thms = {k.split("/", 1)[0]: v for k, v in pm.items() if k.endswith(".theorem")}
    if any(f"{c}/{c}.theorem" not in pm for c in thms) or sum(k.endswith(".theorem") for k in pm) != len(thms): raise LauncherError("malformed theorem manifest")
    return thms
def _proof_keys(crates: set[str]) -> set[str]:
    return {f"{c}/{c}.{x}" for c in crates - {"entry"} for x in ("rti", "rtb", "rtc", "contracts", "theorem")} | {"entry/entry.rtb", "entry/entry.theorem", "entry/entry.verdict"}
def _same_map(a: object, b: dict[str, str]) -> bool:
    return isinstance(a, dict) and set(a.keys()) == set(b.keys()) and all(_is_hex64(a[k]) and _is_hex64(b[k]) and hmac.compare_digest(as_key(a[k]), as_key(b[k])) for k in b)
def _verify_reader(store_dir: str, reg_sha: bytes, cand: Entry, meta: dict[bytes, tuple[dict, dict, dict[str, str]]], dl_mono: float) -> None:
    reg_dir = os.path.join(store_dir, "registry"); reg_sh = os.path.join(reg_dir, "source-hashes.txt"); _lstat_check(reg_sh, False, 0o022)
    _, _, reg_src_sha, _ = _read_manifest(reg_sh, False, dl_mono)
    _, _, reg_verdict, reg_prf_sha, reg_pm = _read_proof_hashes(os.path.join(reg_dir, "proof-hashes.txt"), dl_mono)
    reg_thms = _theorems(reg_pm); bases = set(reg_thms) - {"cli", "connector", "entry"}
    if not hmac.compare_digest(reg_verdict, reg_sha) or not ({"cli", "connector", "entry"} <= set(reg_thms)) or len(bases) != 1 or set(reg_pm) != _proof_keys(set(reg_thms)): raise LauncherError("invalid installed registry proof")
    base = next(iter(bases)); rcp, pred, cand_pm = meta[cand.member]; cand_thms = _theorems(cand_pm); is_crate = "candidate" in cand_thms; exp_crates = set(reg_thms) | ({"candidate"} if is_crate else set())
    if not (_same_map(rcp["proof"].get("after_theorems"), cand_thms) and _same_map(pred["theorems"], reg_thms) and set(cand_thms) == exp_crates and set(cand_pm) == _proof_keys(exp_crates)): raise LauncherError("reader proof mismatch")
    if not (hmac.compare_digest(as_key(pred["artifact_sha256"]), reg_sha) and hmac.compare_digest(as_key(pred["verdict_sha256"]), reg_sha) and hmac.compare_digest(as_key(pred["proof_sha256"]), reg_prf_sha) and hmac.compare_digest(as_key(pred["source_sha256"]), reg_src_sha)): raise LauncherError("reader baseline mismatch")
    req_same = ("entry/entry.rtb", "cli/cli.contracts", "cli/cli.rtb", "cli/cli.rtc", "cli/cli.rti", "cli/cli.theorem", "connector/connector.rti", "connector/connector.rtc", f"{base}/{base}.rti", f"{base}/{base}.rtc") + ((f"{base}/{base}.contracts", f"{base}/{base}.theorem", f"{base}/{base}.rtb") if is_crate else ("connector/connector.contracts", "connector/connector.theorem", "entry/entry.theorem"))
    if any(not hmac.compare_digest(as_key(cand_pm[k]), as_key(reg_pm[k])) for k in req_same): raise LauncherError("reader contract mismatch")
    reg_id_p = os.path.join(reg_dir, "identity.json"); _lstat_check(reg_id_p, False, 0o022)
    try: reg_id = json.loads(_read_nofollow(reg_id_p, 65536, dl_mono)[0].decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc: raise LauncherError("invalid registry identity") from exc
    if not isinstance(reg_id, dict) or reg_id.get("schema") != "evolve.caller.identity.v1" or reg_id.get("base_crate") != base: raise LauncherError("invalid registry identity")
    if not (hmac.compare_digest(cand.law, as_key(reg_id.get("law"))) and hmac.compare_digest(cand.requires_key, as_key(reg_id.get("requires_key")))): raise LauncherError("reader law or requirements mismatch")

def _parse_grant(spec: str) -> tuple[bytes, int, bytes]:
    parts = spec.split(":")
    if len(parts) != 3 or not parts[1].isascii() or not parts[1].isdigit() or str(int(parts[1])) != parts[1]: raise LauncherError("invalid grant (expected SNAPSHOT:GENERATION:MEMBER)")
    return as_key(parts[0]), int(parts[1]), as_key(parts[2])

def _parse_store_args(args: list[str], need: int, allow_reader: bool = False) -> tuple[list[str], tuple[bytes, int, bytes] | None, tuple[bytes, int, bytes] | None]:
    pos, vals, i, opts = [], {"--grant": None, "--reader": None}, 0, True
    allowed = ("--grant", "--reader") if allow_reader else ("--grant",)
    while i < len(args):
        a = args[i]
        if opts and a == "--": opts = False; i += 1
        elif opts and (hit := next((k for k in allowed if a == k or a.startswith(f"{k}=")), None)):
            if vals[hit] is not None: raise LauncherError(f"duplicate {hit}")
            if a == hit and i + 1 >= len(args): raise LauncherError(f"missing {hit} value")
            vals[hit], i = _parse_grant(args[i + 1] if a == hit else a[len(hit) + 1:]), i + (2 if a == hit else 1)
        elif opts and a.startswith("-"): raise LauncherError(f"unknown option: {a}")
        else: pos.append(a); i += 1
    if len(pos) != need: raise LauncherError("invalid arguments")
    return pos, vals["--grant"], vals["--reader"]

def cmd_store_op(op: str, store_arg: str, law_hex: str, member_hex: str | None = None, grant: tuple[bytes, int, bytes] | None = None, reader: tuple[bytes, int, bytes] | None = None) -> int:
    _, dl_mono = _budget()
    law, member = as_key(law_hex), (None if member_hex is None else as_key(member_hex))
    stdin_bytes = _read_stdin(dl_mono) if op == "run" else b""
    store_dir, reg_exe, reg_sha, fam_ok = _ensure_store(store_arg, dl_mono)
    lfd, gen, entries, _, img_dir, _, _, meta = _open_state(store_dir, dl_mono, False)
    ro_lock = os.path.join(store_dir, ".evolve", "lock") if lfd is not None else None
    try:
        reader_sel = None
        if reader is not None:
            if not fam_ok: raise LauncherError("incomplete checked package family in STORE")
            if (cand := next((e for e in entries if hmac.compare_digest(e.member, reader[2])), None)) is None: raise LauncherError("reader member not found")
            _verify_reader(store_dir, reg_sha, cand, meta, dl_mono)
            reader_sel = (_make_ctx(reg_exe, reg_sha, cand.law, entries, gen, img_dir, fam_ok, min(MAX_DEADLINE_S, _rem(dl_mono)), grant=reader, ro_lock=ro_lock, dl_mono=dl_mono), cand)
        ctx = _make_ctx(reg_exe, reg_sha, law, entries, gen, img_dir, fam_ok, min(MAX_DEADLINE_S, _rem(dl_mono)), grant=grant, ro_lock=ro_lock, dl_mono=dl_mono)
        if op == "query": print(json.dumps({"law": law.hex(), "generation": gen, "snapshot": snapshot_identity(entries).hex(), "items": [_entry_dict(it.entry, it.available) for it in _query(ctx, deadline=dl_mono, reader=reader_sel)]}, indent=2), flush=True); return 0
        if (req := next((it.entry for it in _query(ctx, deadline=dl_mono, reader=reader_sel) if hmac.compare_digest(it.entry.member, member)), None)) is None: raise LauncherError("member not found for law")
        if op == "bind":
            if (art := _bind(ctx, req, deadline=dl_mono, reader=reader_sel)) is None: raise LauncherError("registry refused bind")
            print(json.dumps({"bound": True, "law": law.hex(), "member": member.hex(), "artifact": art.hex()}, indent=2), flush=True); return 0
        if not (res := invoke(ctx, req, stdin_bytes, deadline=dl_mono, max_output_bytes=MAX_RUN_OUTPUT_BYTES)).bound: raise LauncherError("registry refused run")
        sys.stdout.buffer.write(res.stdout); sys.stdout.buffer.flush(); sys.stderr.buffer.write(res.stderr); sys.stderr.buffer.flush()
        return 0 if res.returncode is None else res.returncode
    finally: _close(lfd)

def main(argv: list[str]) -> int:
    if not argv: return 2
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "admit" and len(rest) == 3: return cmd_admit(rest[0], rest[1], rest[2])
        if cmd in ("query", "bind", "run"):
            pos, grant, reader = _parse_store_args(rest, 2 if cmd == "query" else 3, cmd in ("query", "bind"))
            return cmd_store_op(cmd, pos[0], pos[1], pos[2] if len(pos) == 3 else None, grant, reader)
        raise LauncherError("invalid arguments")
    except (LauncherError, OSError, ValueError) as exc: print(f"error: {exc}", file=sys.stderr); return 1

if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
