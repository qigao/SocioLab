# R5q.7b — Authorized live service health and resource occupancy

## Contract

Use the existing service dispatcher and the existing private IPC or authenticated TLS connection. The new method is health with an empty object as params; the response result has schema sociolab.observation-service-health.v1. IPC relies on the same private socket access. TLS requires an explicit health permission for the authenticated certificate; existing read, publish or shutdown grants confer no health access. Requests and outcomes (including denied attempts) are durably audited using the existing intent/outcome path, and health consumes the same connection and audit budgets. There is no unauthenticated health endpoint, separate listener, background collector or alternative service. A saturated connection budget can prevent a health request from reaching the dispatcher.

```sh
printf '{}\n' > private-service/health.json
python -m sociolab observation rpc private-service/observation.sock health private-service/health.json
python -m sociolab observation rpc 127.0.0.1:9443 health private-service/health.json --tls-config /private/pki/operator.json
```

The TLS server ACL must explicitly map the operator's leaf certificate SHA-256 fingerprint to ["health"] (or another deliberately specified subset). Existing server configuration schema and request/response envelope are unchanged. No default grant or compatibility service.

## Owner-local samples

- status RUNNING means this authorized request reached a running owner; a failed worker raises the existing error and stops the owner. It is not an end-to-end readiness or credential-expiry guarantee.
- transport and elapsed monotonic listener uptime; owner process peak RSS (Linux KiB) and cumulative user/system CPU seconds. No claim of current resident size or compute-child CPU/RSS; these are owner-process counters only.
- connections and long_polls each report limit, in_use and cumulative rejected count for this listener. Replace the original semaphore with a single synchronized nonblocking admission counter, not a second counter mirroring the semaphore. The current health connection itself occupies a slot. Rejected connections close as before; exhausted long polls return BUSY. A connection can hold its slot until its handler/watchdog cleanup finishes.
- feed reports retained event count and limit, latest event sequence, current subscriber count and limit, and closure state. It samples the actual retained feed, not a second journal.
- analysis reports latest offered sequence, running sequence, replaceable pending sequence, result readiness and closing/closed flags. A selected job retains its running sequence until result publication or failure; a superseded result cannot become the latest result. No recomputation, extra queue, or worker restart.
- audit is null for IPC. For TLS, the same audit lock protects the current durable record count, admitted intent count, lifetime limit, remaining intent budget and unresolved intent count. The current health intent is already durable at sampling time and its outcome follows the response construction. Audit failure is propagated.

These are independent short synchronized snapshots, not a cross-component atomic committed checkpoint. Concurrent publication can make the feed and worker sequence differ transiently; query the existing exact-cursor methods for authoritative receipt/analysis identity. No raw observation, actor, principal, filesystem path, certificate/key data, error payload, or graph result is emitted. No storage schema, transport envelope, graph calculation or dependency change.

## Validation

Extend the existing live IPC lifecycle and long-poll saturation tests to verify ready analysis, resource counters, saturation/recovery and strict empty params. Extend the existing scheduler test to verify selected sequence 3 and replaceable pending sequence 6, then latest result readiness; check failure propagation in the actual killed-child regression. Extend the existing real TLS lifecycle with a separately authorized operator CLI call, denial for ordinary reader/publisher/shutdown principals, denial of head to the operator-only principal, exact durable health intent/outcome and budget observation. Preserve all 525 tests and 12 core + 4 IPC + 4 mTLS workloads in the same native workflow. The four IPC and four mTLS cases retain the same observation submissions, exact event/receipt/analysis comparisons and subscriber workload. Each now makes one actual health call after subscriber drain and final analysis, outside the original submission/analysis timing windows. The TLS benchmark provisions a separate operator certificate with only the health grant. Verify the sampled head and idle analysis/feed/long-poll state, exact live audit counts including the health intent, and the final audit outcome. Record health_ns plus per-method TLS phases; require exactly one successful health call in each case. Preserve the all-method coverage gate. No new performance claims before exact-head CI.

R5q.7a is the predecessor: [#91](https://github.com/qigao/SocioLab/pull/91), head 7b808e4cbb50dcb16aab381994b4a204648b4312, [native CI #28](https://github.com/qigao/SocioLab/actions/runs/46258425772) started after correcting the existing workflow branch filter. Native CI #28 passed. The initial R5q.7b [CI #29](https://github.com/qigao/SocioLab/actions/runs/46258735817) failed at the matched RPC workload step: the new health method was missing from the TLS benchmark credential fixture and the benchmark had not invoked it, while the existing CI gate requires all RPC methods. Correct the fixture and exercise health through both actual transports rather than exempting it from the gate. All earlier steps in #29 succeeded. [Native CI #31](https://github.com/qigao/SocioLab/actions/runs/46259543304) succeeded at exact head `e89213be9b77f3734536bc91f6571607d229dbcc`: 525 logged tests and all twenty workloads, including one measured health call per service case and full audit/TLS parity. No merge or full local native execution is claimed.

## Next

[R5q.7c](observation-operator-lifecycle.md) implements operator-owned startup/shutdown, signal handling and controlled credential renewal. R5q.7d should address explicit protected audit retention/export and deployment validation. No public deployment, real participant observation admission, causal or predictive qualification.
