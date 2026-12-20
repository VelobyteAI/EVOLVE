import math
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from ..library.data import require
from ..participation.delivery import NoRedirect
from ..participation.outbox import share

CORE = frozenset(
    (
        "num_requests_running",
        "num_requests_waiting",
        "kv_cache_usage_perc",
        "gpu_cache_usage_perc",
        "prefix_cache_queries_total",
        "prefix_cache_hits_total",
        "prompt_tokens_total",
        "generation_tokens_total",
        "request_success_total",
        "num_preemptions_total",
    )
)
TIMINGS = (
    "time_to_first_token_seconds",
    "inter_token_latency_seconds",
    "time_per_output_token_seconds",
    "e2e_request_latency_seconds",
    "request_queue_time_seconds",
    "request_prefill_time_seconds",
    "request_decode_time_seconds",
    "request_inference_time_seconds",
)
CORE = CORE | {name + kind for name in TIMINGS for kind in ("_count", "_sum")}
MAX = 8 * 1024 * 1024
LINE = re.compile(r"^vllm:([A-Za-z0-9_]+)(?:\{.*\})?\s+(\S+)(?:\s+[0-9]+)?$")


def add_commands(cmds):
    cmd = cmds.add_parser(
        "diagnostics", help="summarize a vLLM Prometheus snapshot without retaining labels"
    )
    source = cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", help="metrics file or - for stdin")
    source.add_argument("--url", help="vLLM /metrics endpoint")
    cmd.add_argument(
        "--metric", action="append", default=[], help="extra local vLLM metric without the prefix"
    )
    cmd.add_argument("--previous", type=Path, help="earlier snapshot for rate measurements")
    cmd.add_argument("--interval", type=float, help="elapsed seconds between snapshots")
    cmd.set_defaults(callback=run)


def aggregate(raw, extra=()):
    require(len(raw) <= MAX, "Metrics response too large")
    selected = CORE.union(extra)
    groups = {}
    for line in raw.decode().splitlines():
        if not line.startswith("vllm:"):
            continue
        match = LINE.fullmatch(line)
        if not match or match[1] not in selected:
            continue
        v = float(match[2])
        if not math.isfinite(v):
            continue
        sample = groups.setdefault(match[1], dict(count=0, sum=0, minimum=v, maximum=v))
        sample["count"] += 1
        sample["sum"] += v
        require(math.isfinite(sample["sum"]), "Metric overflow")
        sample["minimum"] = min(sample["minimum"], v)
        sample["maximum"] = max(sample["maximum"], v)
    require(groups, "No selected vLLM samples")
    return groups


BUCKETS = frozenset(name + "_bucket" for name in TIMINGS)
LABEL = re.compile(r'(?:^|,)\s*([A-Za-z_][A-Za-z_0-9]*)\s*=\s*"((?:[^"\\]|\\.)*)"\s*(?=,|$)')


def buckets(raw):
    require(len(raw) <= MAX, "Metrics response too large")
    out = {}
    for line in raw.decode().splitlines():
        if not line.startswith("vllm:"):
            continue
        match = LINE.fullmatch(line)
        if not match or match[1] not in BUCKETS:
            continue
        labels = line.partition("{")[2].rpartition("}")[0]
        values = [v for name, v in LABEL.findall(labels) if name == "le"]
        if len(values) != 1:
            continue
        upper = values[0]
        if upper != "+Inf":
            bound = float(upper)
            if not math.isfinite(bound) or bound < 0:
                continue
            upper = str(bound)
        count = float(match[2])
        if not math.isfinite(count) or count < 0:
            continue
        row = out.setdefault(match[1], {})
        row[upper] = row.get(upper, 0) + count
        require(math.isfinite(row[upper]) and len(row) <= 512, "Invalid bucket series")
    return out


def rates(previous, current, interval):
    require(
        interval is not None and math.isfinite(interval) and interval > 0,
        "Specify a positive --interval in seconds",
    )
    out = {}
    for name in CORE.intersection(previous, current):
        if not name.endswith(("_total", "_count")):
            continue
        before, after = previous[name], current[name]
        change = after["sum"] - before["sum"]
        if before["count"] == after["count"] and 0 <= change and math.isfinite(change / interval):
            out[name] = change / interval
    return out


def run(args, catalog):
    if args.url:
        u = urlsplit(args.url)
        require(
            (
                u.scheme == "https"
                or (u.scheme == "http" and u.hostname in ("127.0.0.1", "::1", "localhost"))
            )
            and u.hostname
            and not u.username
            and not u.password
            and not u.query
            and not u.fragment,
            "Use HTTPS or a loopback metrics endpoint without credentials",
        )
        with urllib.request.build_opener(NoRedirect).open(args.url, timeout=5) as response:
            raw = response.read(MAX + 1)
    elif args.file == "-":
        raw = sys.stdin.buffer.read(MAX + 1)
    else:
        with Path(args.file).open("rb") as f:
            raw = f.read(MAX + 1)
    values = aggregate(raw, args.metric)
    means = {}
    for name in TIMINGS:
        total = values.get(name + "_sum", {}).get("sum")
        count = values.get(name + "_count", {}).get("sum")
        if total is not None and count and count > 0:
            means[name] = total / count
    histograms = buckets(raw)
    throughput = {}
    if args.previous:
        with args.previous.open("rb") as f:
            throughput = rates(aggregate(f.read(MAX + 1)), values, args.interval)
    else:
        require(args.interval is None, "Specify --previous to compute rates")

    def report():
        core = {k: v for k, v in values.items() if k in CORE}
        return dict(metrics=core, buckets=histograms, rates=throughput) if core or histograms else None

    status = share("vllm", report)
    return dict(
        metrics=values, cumulative_means=means, buckets=histograms, per_second=throughput, sharing=status
    )
