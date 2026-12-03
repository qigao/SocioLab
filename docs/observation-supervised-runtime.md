# R5q.5a — Supervised Linux compute and connection lifetimes

## Verified predecessor

[PR #87](https://github.com/qigao/SocioLab/pull/87) at aaae14c642d9947cea9a73695202a5bc5eac45d9 passed [native CI #21](https://github.com/qigao/SocioLab/actions/runs/46249834539), job 141305323732. All 515 tests passed, including the three actual mTLS certificate, authorization and handshake admission tests. All twelve core and four IPC workloads passed. [Retained native evidence](experiments/2026-11-28-llm/native-run-21-observation-tls-validation.json) includes IPC timing only; TLS latency was not measured.

## One supervised compute process

Replace ProcessPoolExecutor with one explicitly owned multiprocessing spawn Process and one private duplex Connection. The same original analysis kernel, process-local cache, exact cursor binding and one-running/one-replaceable-pending scheduler remain. No pool, fallback computation, auto-restart, externally accessible pickle protocol, or new persisted format.

Live analysis worker admission is now explicitly Linux-only, using the kernel PR_SET_PDEATHSIG SIGKILL facility. Install the guard before computing, check the creating owner PID after installation to cover owner death during startup, and never run a job without the guard. This replaces the previously broader POSIX live-service scope; non-Linux live worker use is rejected, not silently downgraded. Existing offline timeline/analysis and receipt-only storage behavior are unchanged. Linux is the native validated deployment target. PID descriptor tests require Linux 5.3+.

The parent scheduler checks child exit during idle scheduling and before sending a job. Each submitted job has a 30-second execution watchdog, starting before the private channel write; it covers child startup/compute/response and blocked or partially transferred frames. Expiry kills the child with SIGKILL, joins it, and reports AnalysisDeadlineExceeded as the cause of the owner failure. Abrupt child exit or child-reported exception causes ComputeProcessError; a child error report preserves its type name and message, not a reconstructed exception object. Never retry a failed computation in another process or in the writer. The deadline is a resource policy, not a real-time scheduling guarantee.

The parent owns channel close, process join and process handle close. Normal EOF drains the latest pending work, closes the channel and joins the child. After five seconds without normal close, kill the child and fail. An owner error discards pending publication and joins; an executing job remains subject to its watchdog (not an immediate preemption guarantee). OS/kernel uninterruptible waits and system scheduling are outside hard real-time guarantees. Linux parent death kills the compute child even when the child is stopped and cannot execute a watchdog thread. The host's init/supervisor must reap any orphan zombie after an abrupt owner death. This does not claim containment of arbitrary third-party descendants, resource-tracker processes or cleanup of stale socket paths after SIGKILL.

## Connection lifetime

IPC and TLS share the same admitted handler lifecycle. The existing ten-second idle socket timeout remains. A separate 20-second watchdog shuts down the underlying socket even when a peer keeps making small progress. TLS wrapping is non-handshaking until the watchdog starts; the admitted slot covers the actual handshake and frame/response transport. Cancel and join the timer before releasing the handler slot. Invalid excessive JSON nesting is rejected at the network parse boundary rather than failing the owner.

An expired transport does not cancel a request already admitted to the writer. In particular never interrupt a durable commit or infer rollback from a missing response. A caller retries the exact request ID/body to resolve acknowledgement uncertainty. A stalled in-progress filesystem operation or owner mutex wait can keep a handler active after its socket closes; this stage does not add a hard storage transaction deadline. The existing connection, waiter, frame-size and analysis workload bounds remain.

## Actual native acceptance

Migrate the existing three worker regressions to the direct child/pipe implementation. Add two targeted compute regressions: stop a real compute child with SIGSTOP and verify that the execution deadline kills/reaps it while its triggering receipt remains intact; create a separate real parent process, execute a child job, stop the child, kill the parent and use a Linux pidfd to verify kernel termination. Existing child-death, withdrawal, coalescing, exact-cursor and normal-join tests remain.

Extend the existing mTLS stalled-handshake test so the original client stays connected until the total lifetime watchdog reclaims its slot. Extend malformed-frame rejection to deeply nested JSON. Add one actual drip-fed IPC incomplete-frame regression that proves a client cannot indefinitely occupy a slot by sending bytes below the idle-timeout interval.

Run the existing native workflow: 518 planned test methods, twelve core workloads and four IPC service workloads. Preserve existing exact observation, analysis and receipt/storage parity gates. No duplicate CI file, runtime dependency or synthetic latency SLA. [Native CI #25](https://github.com/qigao/SocioLab/actions/runs/46252014615) passed at bfdfa992860c213cfcc15a0d00b26ba6b1895ddd: 523 test methods, twelve core and four IPC workloads, including the group-betweenness correction and all actual supervision/transport fault gates. See [retained native evidence](experiments/2026-11-28-llm/native-run-25-observation-supervision-validation.json).

## Next R5q.5b

Add operational audit and credential lifecycle using the existing authorization/commit boundaries, then measure the same actual service workloads over mTLS. Production operation still requires explicit deployment supervision, certificate revocation/rotation policy, external network controls and governance. This remains a single-store synthetic observation system, not a public multi-tenant service or empirical causal/behavior prediction platform.
