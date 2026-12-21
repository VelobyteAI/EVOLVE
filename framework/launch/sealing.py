import fcntl, hashlib, hmac, math, os, selectors, signal, stat, subprocess, time
from typing import Callable, NamedTuple
from .packet import DeadlineError, LauncherError, MAX_DEADLINE_S, MAX_IMAGE_BYTES, MAX_OUTPUT_BYTES, MAX_STDIN_BYTES, as_key

ALL_SEALS = fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE | fcntl.F_SEAL_SEAL

def ensure_linux_x86_64() -> None:
    u = os.uname()
    if u.sysname != "Linux" or u.machine != "x86_64":
        raise LauncherError("unsupported host platform")

def validate_timeout(timeout_s: float) -> float:
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not math.isfinite(float(timeout_s)) or timeout_s <= 0.0 or timeout_s > MAX_DEADLINE_S:
        raise LauncherError("unbounded or invalid deadline")
    return float(timeout_s)

class Deadline:
    def __init__(self, clock: Callable[[], float] | None, timeout_s: float, deadline: float | None = None) -> None:
        ensure_linux_x86_64()
        timeout_val = validate_timeout(timeout_s)
        if clock is None:
            res = time.clock_getres(time.CLOCK_MONOTONIC)
            if not math.isfinite(res) or res <= 0.0 or res > 1.0:
                raise DeadlineError("invalid monotonic clock")
            self._clock = time.monotonic
        else:
            if not callable(clock):
                raise LauncherError("clock must be callable")
            self._clock = clock
        t0, t1 = self._read(), self._read()
        if t1 < t0:
            raise DeadlineError("non-monotonic clock")
        if t1 == t0:
            time.sleep(0.0005)
            t1 = self._read()
            if t1 <= t0:
                raise DeadlineError("stopped clock" if t1 == t0 else "non-monotonic clock")
        self._last, end = t1, t1 + timeout_val
        if deadline is not None:
            if isinstance(deadline, bool) or not isinstance(deadline, (int, float)) or not math.isfinite(float(deadline)) or float(deadline) <= t1 or (float(deadline) - t1) > MAX_DEADLINE_S:
                raise DeadlineError("unbounded or invalid deadline")
            end = min(end, float(deadline))
        self._end = end

    def _read(self) -> float:
        raw = self._clock()
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(float(raw)) or float(raw) < 0.0:
            raise DeadlineError("invalid clock reading")
        return float(raw)
    def now(self) -> float:
        cur = self._read()
        if cur < self._last:
            raise DeadlineError("non-monotonic clock")
        self._last = cur
        return cur
    def remaining(self) -> float:
        rem = self._end - self.now()
        if rem <= 0.0:
            raise DeadlineError("deadline exceeded")
        return rem
    def check_progress(self, prev: float) -> float:
        cur = self.now()
        if cur <= prev:
            time.sleep(0.0005)
            cur = self.now()
            if cur <= prev:
                raise DeadlineError("stopped clock")
        if cur >= self._end:
            raise DeadlineError("deadline exceeded")
        return cur

def _check_reg_fd(fd: int, max_bytes: int) -> None:
    if fd < 0:
        raise LauncherError("invalid descriptor")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or st.st_size > max_bytes:
        raise LauncherError("non-regular, empty, or oversized image")

def verify_sealed(fd: int, expected_sha256: bytes, max_bytes: int = MAX_IMAGE_BYTES, dl: Deadline | None = None) -> bytes:
    ensure_linux_x86_64()
    _check_reg_fd(fd, max_bytes)
    try:
        seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
    except OSError as exc:
        raise LauncherError("descriptor not sealable") from exc
    if (seals & ALL_SEALS) != ALL_SEALS:
        raise LauncherError("descriptor missing seals")
    h, off = hashlib.sha256(), 0
    while chunk := os.pread(fd, 65536, off):
        if dl is not None:
            dl.remaining()
        off += len(chunk)
        if off > max_bytes:
            raise LauncherError("sealed image exceeds size limit")
        h.update(chunk)
    digest = h.digest()
    if off == 0 or not hmac.compare_digest(digest, expected_sha256):
        raise LauncherError("digest mismatch or empty image")
    return digest

class SealedBinary(NamedTuple):
    fd: int
    digest: bytes
    def close(self) -> None:
        os.close(self.fd)

def _open_verified(target_fd: int, expected: bytes, max_bytes: int, dl: Deadline | None) -> SealedBinary:
    ro_fd = os.open(f"/proc/self/fd/{target_fd}", os.O_RDONLY | os.O_CLOEXEC)
    try:
        return SealedBinary(ro_fd, verify_sealed(ro_fd, expected, max_bytes, dl))
    except BaseException:
        os.close(ro_fd)
        raise

def seal_binary(source: int | str | os.PathLike, expected_sha256: bytes | str, max_bytes: int = MAX_IMAGE_BYTES, dl: Deadline | None = None) -> SealedBinary:
    ensure_linux_x86_64()
    expected, src_fd, mfd = as_key(expected_sha256), None, None
    try:
        if source is None or isinstance(source, bool):
            raise LauncherError("invalid source descriptor")
        if isinstance(source, int):
            _check_reg_fd(source, max_bytes)
            try:
                if (fcntl.fcntl(source, fcntl.F_GET_SEALS) & ALL_SEALS) == ALL_SEALS:
                    return _open_verified(source, expected, max_bytes, dl)
            except OSError:
                pass
            read_fd = source
        else:
            src_fd = os.open(source, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
            _check_reg_fd(src_fd, max_bytes)
            read_fd = src_fd
        mfd = os.memfd_create("evolve_sealed", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        off = 0
        while chunk := os.pread(read_fd, 65536, off):
            if dl is not None:
                dl.remaining()
            if off + len(chunk) > max_bytes:
                raise LauncherError("image exceeds size limit")
            view, pos = memoryview(chunk), 0
            while pos < len(view):
                n = os.write(mfd, view[pos:])
                if n <= 0:
                    raise LauncherError("short write while sealing binary")
                pos += n
            off += len(chunk)
        if off == 0:
            raise LauncherError("empty image")
        fcntl.fcntl(mfd, fcntl.F_ADD_SEALS, ALL_SEALS)
        return _open_verified(mfd, expected, max_bytes, dl)
    except OSError as exc:
        raise LauncherError(f"failed to seal binary: {exc}") from exc
    finally:
        for fd in (mfd, src_fd):
            if fd is not None:
                os.close(fd)

def run_sealed(sealed: SealedBinary, stdin_bytes: bytes, argv0: str, dl: Deadline, max_output_bytes: int = MAX_OUTPUT_BYTES) -> subprocess.CompletedProcess[bytes]:
    ensure_linux_x86_64()
    if len(stdin_bytes) > MAX_STDIN_BYTES:
        raise LauncherError("stdin exceeds size limit")
    dl.remaining()
    verify_sealed(sealed.fd, sealed.digest, dl=dl)
    proc = subprocess.Popen([argv0], executable=f"/proc/self/fd/{sealed.fd}", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=(sealed.fd,), close_fds=True, start_new_session=True, env={}, cwd="/")
    sel, completed = None, False
    try:
        sel = selectors.DefaultSelector()
        if stdin_bytes:
            os.set_blocking(proc.stdin.fileno(), False)
            sel.register(proc.stdin, selectors.EVENT_WRITE, "stdin")
        else:
            proc.stdin.close()
        for pipe, tag in ((proc.stdout, "stdout"), (proc.stderr, "stderr")):
            os.set_blocking(pipe.fileno(), False)
            sel.register(pipe, selectors.EVENT_READ, tag)
        out_buf, err_buf, total_out, view, off = [], [], 0, memoryview(stdin_bytes), 0
        while sel.get_map():
            rem, prev = dl.remaining(), dl.now()
            events = sel.select(timeout=min(rem, 0.05))
            if not events:
                dl.check_progress(prev)
                continue
            for key, _ in events:
                if key.data == "stdin":
                    done = False
                    try:
                        off += os.write(key.fd, view[off : off + 65536])
                        done = off >= len(view)
                    except BrokenPipeError:
                        done = True
                    except BlockingIOError:
                        pass
                    if done:
                        sel.unregister(key.fileobj)
                        key.fileobj.close()
                else:
                    try:
                        chunk = os.read(key.fd, 65536)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        sel.unregister(key.fileobj)
                        key.fileobj.close()
                    else:
                        total_out += len(chunk)
                        if total_out > max_output_bytes:
                            raise LauncherError("process output limit exceeded")
                        (out_buf if key.data == "stdout" else err_buf).append(chunk)
        while (rc := proc.poll()) is None:
            rem, prev = dl.remaining(), dl.now()
            try:
                rc = proc.wait(timeout=min(rem, 0.05))
                break
            except subprocess.TimeoutExpired:
                dl.check_progress(prev)
        dl.remaining()
        completed = True
        return subprocess.CompletedProcess([argv0], rc, b"".join(out_buf), b"".join(err_buf))
    finally:
        if sel is not None:
            sel.close()
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None and not pipe.closed:
                try:
                    pipe.close()
                except OSError:
                    pass
        if not completed and proc.returncode is None and proc.poll() is None:
            try:
                if proc.pid > 0 and os.getpgid(proc.pid) == proc.pid:
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except OSError:
                pass
            try:
                proc.wait(timeout=0.5)
            except (OSError, subprocess.TimeoutExpired):
                pass
