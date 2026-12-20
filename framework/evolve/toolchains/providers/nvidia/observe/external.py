import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from time import monotonic, sleep

from .....library.data import require
from .timing import Ranges

METRIC_IDS = {
    "duration_ns": "gpu__time_duration.sum",
    "tensor_pct": "sm__pipe_tensor_cycles_active.avg.pct_of_peak_sustained_active",
    "dram_bw": "dram__throughput.avg.pct_of_peak_sustained_elapsed",
    "l2_hit": "lts__t_sector_hit_rate.pct",
    "stall_long_scoreboard": "smsp__warp_issue_stalled_long_scoreboard_per_warp_active.pct",
    "stall_wait": "smsp__warp_issue_stalled_wait_per_warp_active.pct",
    "occupancy": "sm__warps_active.avg.pct_of_peak_sustained_active",
    "registers_per_thread": "launch__registers_per_thread",
}


def systems(output_dir, command):
    return [
        "nsys",
        "profile",
        "--trace=cuda,nvtx,osrt",
        "--sample=none",
        "--resolve-symbols=false",
        "--cpuctxsw=none",
        "--capture-range=cudaProfilerApi",
        "--capture-range-end=repeat:async",
        "--export=sqlite",
        "--output=" + str(output_dir / "capture"),
        *command,
    ]


def compute_tool():
    return shutil.which("ncu") or (
        "/usr/local/cuda/bin/ncu" if Path("/usr/local/cuda/bin/ncu").is_file() else None
    )


def compute(output_dir, command):
    return [
        compute_tool(),
        "--profile-from-start",
        "off",
        "--metrics",
        ",".join(METRIC_IDS.values()),
        "--launch-count",
        "48",
        "--csv",
        "--page",
        "raw",
        "--log-file",
        str(output_dir / "counters.csv"),
        *command,
    ]


class Window(Ranges):
    def __init__(self, output_dir):
        import torch

        super().__init__(output_dir)
        self.cuda = torch.cuda
        self.cuda.init()
        self.cuda.synchronize()
        self.cuda.check_error(self.cuda.cudart().cudaProfilerStart())

    def stop(self):
        self.cuda.synchronize()
        self.cuda.check_error(self.cuda.cudart().cudaProfilerStop())
        return dict(status="capture ended", ranges=self.calls)


class Systems(Window):
    def __init__(self, output_dir):
        self.directory = output_dir
        self.root = output_dir.parent.parent
        self.seen = set(self.root.glob("capture*.sqlite"))
        super().__init__(output_dir)

    def stop(self):
        result = super().stop()
        end = monotonic() + 90
        while monotonic() < end:
            for path in set(self.root.glob("capture*.sqlite")) - self.seen:
                if self.exported(path):
                    result["file"] = path.name
                    path.rename(self.directory / path.name)
                    report = path.with_suffix(".nsys-rep")
                    if report.is_file():
                        report.rename(self.directory / report.name)
                    return result
            sleep(0.15)
        raise RuntimeError("Profiler did not export the database before timeout")

    @staticmethod
    def exported(path):
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                row = db.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('NVTX_EVENTS','CUPTI_ACTIVITY_KIND_KERNEL','CUPTI_ACTIVITY_KIND_MEMCPY')"
                ).fetchone()
                return (
                    row[0]
                    and db.execute("PRAGMA quick_check").fetchone() == ("ok",)
                    and not any(path.parent.glob(path.name + "-*"))
                )
        except sqlite3.DatabaseError:
            return False


def validate_counters(root):
    import csv

    with (root / "counters.csv").open() as stream:
        rows = csv.reader(stream)
        for row in rows:
            if "gpu__time_duration.sum" in row:
                require(
                    any(len(item) == len(row) and item[0].isdecimal() for item in rows),
                    "Missing hardware counters",
                )
                return
        raise ValueError("No measured kernels")
