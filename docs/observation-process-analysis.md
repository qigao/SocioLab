# R5q.3 — Isolated structural computation and measured private RPC

## Verified predecessor

[PR #85](https://github.com/qigao/SocioLab/pull/85), exact head 7f026b2a1f8ed801f8bcf65972d5270d72193fa9, passed [native CI #19](https://github.com/qigao/SocioLab/actions/runs/46246898266) (job 141295978514): 512 test methods, all four real socket tests and twelve core workloads. Core correctness, work and storage exactly matched the retained [R5q.1 evidence](experiments/2026-11-28-llm/native-run-18-observation-analysis-separation-metrics.json). No socket latency measurements were made in that run.

Selected actual #19 core timing (four waves, seconds):

| Case | Live receipt processing | Explicit analysis |
| --- | ---: | ---: |
| actor-250 | 0.725 | 0.296 |
| actor-1000 | 2.806 | 3.680 |
| actor-1000-partial | 2.692 | 0.196 |
| actor-1000-two-edge | 3.075 | 0.554 |

## Replace thread computation

The parent observation owner retains the same writer, subscription and latest-cursor scheduler. Its scheduler thread originally submitted one job at a time to a single persistent ProcessPoolExecutor with the explicit spawn context. [R5q.5](observation-supervised-runtime.md) replaces that executor with one directly supervised spawned process, so the graph computation runs outside the writer's Python interpreter/GIL and does not inherit the owner's open store lock or listener. The child owns its existing timeline cache and runs the original _analyze kernel. The only inputs are the internally admitted immutable endpoint state, frozen protocol and selected synthetic packets, transferred through the private process channel. This is not an externally accessible serialization protocol or an external data admission path. Do not expose a pickle endpoint.

No thread-compute fallback, parallel implementation, auto-respawn policy or new storage/analysis result schema. The standalone explicit query still calls the same analysis kernel after capturing a committed snapshot. The owner has one executing job and one replaceable pending latest job; only the currently offered exact cursor may publish. The child result is copied across the process boundary. Withdrawals and superseding receipts invalidate publication of older results. An already submitted computation can finish; the scheduler discards its obsolete output and then submits the latest job. No forced cancellation of an individual graph algorithm.

Normal drain closes and joins the child before the worker is marked closed. The successor [R5q.5 runtime](observation-supervised-runtime.md) supplies explicit compute failure/deadline errors, detects child exits during idle scheduling, and binds child lifetime to the Linux parent using the kernel death signal. It never respawns or runs graph work in the writer. Previously committed receipts remain authoritative. Existing computational and input bounds remain.

Migrate the three original scheduling tests rather than add duplicated tests. Hold a real submitted child computation at the result-publication boundary, commit newer observations while it is held, verify coalescing and cursor equality, confirm that actual computation PIDs differ from the parent and stay constant, and verify the process is joined. Retain withdrawal coverage. Replace the injected thread error test with an actual SIGKILL of the active compute child; require explicit failure and unchanged authoritative commit. Retain all four existing real socket tests.

## Actual service measurement

Run the existing twelve native workloads and four additional real AF_UNIX service workloads using the same original benchmark generator (baseline, actor-250, actor-1000 and actor-1000-partial). Each starts the real CLI in a separate process with authenticated recovery configured, obtains the starting head and initial analysis, then submits all four waves while two independent clients consume committed events using the actual next RPC. No client-side reconstructed graph or mock server. After the live phase, request analysis bound to the exact live head. Submit the three original tail requests, check exact retry, head, page and final analysis, then shut down. Read the canonical offline page after close. Compare every delivered event to the actual acknowledgements and offline page. Require exact receipt count/bytes, final authoritative and derived hashes and live structure/lineage summaries against the same case in the twelve-case native report. No timing-dependent scheduling-count equality is required.

Measure startup, initial analysis readiness, individual live and tail submit acknowledgement wall times (sample count, total, median, nearest-rank p95, maximum), overall live submission wall time, time from submission start until each subscriber receives the event, time waiting for the live/final cursor analysis after the submission acknowledgement, retry/head/page/close and offline page wall time, timeout counts and authenticated cache size. Delivery latency includes submission and transport, not a measured server-commit timestamp; analysis wait is not pure compute duration. The existing protocol bounds and client connection limits remain. Report actual native measurements; do not impose an invented speedup or latency SLA. Four cases plus twelve core cases and 512 planned test methods; no extra workflow or duplicate empty test.

```sh
PYTHONPATH=src python -m sociolab.observation_service_benchmark
```

CI retains the complete JSON report with its canonical result hash and per-case log records. [CI #20](https://github.com/qigao/SocioLab/actions/runs/46248420724) passed all 512 tests and sixteen workloads; [measured RPC evidence](experiments/2026-11-28-llm/native-run-20-observation-rpc-metrics.json) is retained.

## Next

Review measured acknowledgement and analysis latency, then qualify a remote service profile with explicit authentication, transport confidentiality, authorization and resource ownership. The current service remains private POSIX IPC and synthetic fixed-cohort closed-point observation only. No real participant admission, inferred motives, causal claim or production deployment claim.
