# Profile a deployment

Use the default recorder to compare candidates under load. Reproduce an interesting window with a provider selected by `evolve profilers`. Each result lists the method, the measured quantities and local availability. The recorder works without GPU tools.

```sh
evolve benchmark --config evolve.toml --trace-dir ./measurements --save-plan chosen.json
evolve profilers
evolve benchmark --config evolve.toml --trace-dir ./measurements --extract linux.process
```

A session writes into a new private directory under `--trace-dir` or `$EVOLVE_HOME/traces`. The default home is `~/.evolve`. The CLI prints the path on standard error. A native producer appends fixed-size numeric events to a bounded ring. A separate thread writes the raw streams. Each file retains its current segment and one previous segment. Set `--trace-mib` to the maximum size per segment, 64 MiB by default. Archive needed runs before rotating them out. Keep space for extraction artifacts and prior sessions separately.

| File | Join and interpretation |
| --- | --- |
| `steps.jsonl` | The step ID, first request, worker, rows, monotonic start and end, planning, dispatch wait, callable and completion durations |
| `requests.jsonl` | One terminal row per admitted request, including first output time, counts and finish reason |
| `router.jsonl` | Initial admission, reassignment and state transfers with the selected plan, worker and epoch |
| `probes.jsonl` | Tagged spans and counters from the runtime and enabled providers |
| `summary.json` | Plan IDs, probe labels, numeric reason codes and recorder counters |

Inspect `dropped`, `errors` and `rotations` before treating a capture as complete. A full ring drops records and counts the loss. The recorder does not stall producers for file I/O. Overall service latency also includes request, transport and provider costs. The default path avoids synchronization for device timings. An unsupported or unmeasured phase has no observation. Treat missing measurements as unknown.

## Open an extraction window

Select one or more comma-separated providers at startup. Without a profile token the extraction covers the command. A benchmark with extraction produces `events.sqlite` automatically. For a running server use a separate administrator bearer from a secret manager and start with the window closed.

```sh
evolve serve --config evolve.toml --extract linux.process,accelerator.timestamps --profile-token-env EVOLVE_PROFILE_KEY
```

On a host without an event-capable accelerator, choose `linux.process` alone. For a fixed deployment supply `trace_dir`, `trace_mib`, `extract` and `profile_token_env` under `[profiling]`. Keep administrator routes on a private TLS-protected ingress. In a second shell point `EVOLVE_ORIGIN` at that ingress, excluding `/v1`.

```sh
curl --fail -X POST -H "Authorization: Bearer $EVOLVE_PROFILE_KEY" "$EVOLVE_ORIGIN/admin/profile/start"
```

Run the workload, then stop and materialize the retained streams.

```sh
curl --fail -X POST -H "Authorization: Bearer $EVOLVE_PROFILE_KEY" "$EVOLVE_ORIGIN/admin/profile/stop"
curl --fail -X POST -H "Authorization: Bearer $EVOLVE_PROFILE_KEY" "$EVOLVE_ORIGIN/admin/profile/dump"
```

The response identifies files on the server. A window stores timestamps and provider results under `window-NNNN/result.json`. The dump spans the retained session. Use the window timestamps to filter host steps. Detailed windows also emit batch membership. The administrator API accepts fixed commands only. Run arbitrary SQL locally.

```sql
SELECT step, first_request, rows, plan_ns, dispatch_ns, call_ns, complete_ns,
       h2d_ns, launch_ns, device_ns, d2h_ns, idle_ns, offload_ns, sse_ns
FROM step_phases ORDER BY call_ns DESC LIMIT 20;

SELECT request, plan, admit_ns, ttft_ns, end_ns - begin_ns AS elapsed_ns
FROM request_trace ORDER BY elapsed_ns DESC LIMIT 20;
```

Use the `trials` view to relate every measured period to a plan and an executable. Cycle zero is a warm-up. Join the numeric references to `plans` and `executions` in `summary.json`. Join retained request and step times to trial intervals on the host monotonic clock.

The host phase boundaries are nonoverlapping. Subspans can overlap them and each other. Copy and launch spans describe provider calls on the host. Device events time work between markers on a stream. A stream gap does not establish that the entire device was idle. For multiple clocks inspect `spans` by `clock`, `source` and `lane`. The step view prefers event intervals over an additional device clock. Query raw JSON via the `event` column of `steps`, `requests`, `router` and `probes`. Compare uninstrumented trials when ranking candidates.

## Choose an observer

| Provider | Requirements and output |
| --- | --- |
| `accelerator.timestamps` | A PyTorch accelerator with event timing. Stream intervals and gaps, with explicit synchronization during the window |
| `linux.process` | Process CPU use, page faults, context switches and I/O deltas |
| `linux.perf`, `linux.io_uring` | Installed perf and permitted counters or tracepoints, written as CSV |
| `linux.rdma` | Readable InfiniBand counters. Includes other activity on the measured ports |
| `nvidia.nvtx`, `nvidia.globaltimer` | NVTX ranges or Triton-instrumented device timestamps |
| `nvidia.nsys` | Nsight Systems and NVTX. A separate SQLite database and report per captured range |
| `nvidia.ncu` | Nsight Compute and NVTX. Bounded kernel replay, counters in `counters.csv` in the launch directory |

Install the `profiling` extra for the NVTX bindings. Use only one launch profiler at a time. Prefer isolated benchmark runs for replay. Explicit captures can synchronize, add overhead and contain sensitive infrastructure details. Limit access and retention on the host. Local traces, SQLite files and profiler outputs are separate from the [opt-in aggregate reports](community.md).

## Add a probe

Register a stable name once. Use numeric values and local request or step IDs. Do not encode user input or identifiers in labels.

```python
from evolve.observation.probes import probes

counter = probes.declare("adapter.rows", unit="rows")
span = probes.declare("adapter.prepare")
with probes.span(span):
    probes.counter(counter, 32)
```

For native producers load the `_evolve_probe.ProbeApi` capsule using [probe.h](../framework/native/observation/probe.h). The wheel installs the header under `include/evolve`. Check the version and size before use. Use the shared monotonic clock or describe a separate device clock. A false return means the event was not recorded. For an additional toolchain implement a reviewed `toolchains/providers/<provider>/observe` member. Its `register(observer)` declares the method, metrics, availability test and window factory. The harness discovers conforming members automatically.
