import os
import resource
import signal
import subprocess
import time
from pathlib import Path

from .....library.data import require


class Counters:
    @staticmethod
    def read():
        record = resource.getrusage(resource.RUSAGE_SELF)
        data = {
            k: getattr(record, k)
            for k in ("ru_utime", "ru_stime", "ru_minflt", "ru_majflt", "ru_nvcsw", "ru_nivcsw")
        }
        for line in Path("/proc/self/io").read_text().splitlines():
            key, value = line.split(":")
            data[key] = int(value)
        return data

    def __init__(self, output_dir):
        self.before = self.read()

    def stop(self):
        return {k: v - self.before[k] for k, v in self.read().items() if k in self.before}


class Rdma(Counters):
    @staticmethod
    def files():
        return sorted(Path("/sys/class/infiniband").glob("*/ports/*/counters/*"))

    @classmethod
    def read(cls):
        values = {}
        for path in cls.files():
            raw = path.read_text().strip()
            if raw.isdecimal():
                values[str(path.relative_to("/sys/class/infiniband"))] = int(raw)
        require(values, "No RDMA counters")
        return values

    def stop(self):
        result = super().stop()
        require(all(v >= 0 for v in result.values()), "Port counter reset")
        return dict(scope="device ports, including unrelated traffic", delta=result)


class Perf:
    @staticmethod
    def available():
        try:
            job = subprocess.run(
                ["perf", "stat", "-e", "cycles", "--", "true"],
                timeout=3,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            return False
        return job.returncode == 0

    def __init__(self, output_dir, *, events="cycles,instructions,cache-misses", name="perf"):
        self.path = output_dir / (name + ".csv")
        command = ["perf", "stat", "-x", ",", "-e", events, "--pid", str(os.getpid()), "-o", str(self.path)]
        self.child = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        time.sleep(0.12)
        require(self.child.poll() is None, "perf counter access unavailable")

    def stop(self):
        self.child.send_signal(signal.SIGINT)
        try:
            status = self.child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()
            raise RuntimeError("perf stop timed out") from None
        require(status in (0, -signal.SIGINT, 130) and self.path.is_file(), "perf did not collect counters")
        data = self.path.read_text()
        require(
            any(row and row[0].isdigit() for row in data.splitlines()),
            "Counter access denied or unsupported",
        )
        return dict(file=self.path.name)
