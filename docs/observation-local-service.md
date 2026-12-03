# R5q.2 — Private local observation service

## Verified predecessor

[PR #84](https://github.com/qigao/SocioLab/pull/84) at 7bd889364be9a21967acc93bdb458d118e72dcf1 passed [native CI #18](https://github.com/qigao/SocioLab/actions/runs/46244659298), 508 tests and twelve actual workloads. The [native measured evidence](experiments/2026-11-28-llm/native-run-18-observation-analysis-separation-metrics.json) reports zero structural calls in receipt paths and exact explicit structural parity. Thousand-node/1,000-edge live submission took 2.799 seconds and explicit committed-head analysis took 3.690 seconds in that runner invocation.

## Single owner

Extract the existing writer session from the JSONL transport. Both stream and Unix-socket service use the same commit, projection, authenticated recovery, change feed and analysis-worker lifecycle. The POSIX exclusive store lock remains held by the owner throughout service life. The service serializes mutations and head capture with one mutex; subscriber and analysis waits do not hold it. No second store or graph engine, new persistence schema, compatibility wrapper, or silent fallback. The existing offline page and live page use the same exact cursor/page constructor.

A rejected request before preparation/publication is an explicit input error. After projection or publication starts, unexpected errors terminate the owner instead of guessing safe recovery; previously committed receipts remain authoritative. Output or connection failure never rolls back a durable receipt. Retry the exact original request ID/body to resolve uncertain acknowledgement. There is no promise of exactly-once external delivery.

## Transport and admission

A private Linux AF_UNIX stream socket in an existing nonsymlink directory owned by the effective user with no group/other access. The socket must be outside the store and is chmod 0600. The caller manages a private directory and trusts other processes running with that account's access. The local IPC profile does not use TCP or TLS. The separate, explicitly configured [R5q.4 mutual TLS transport](observation-mtls-service.md) uses the same owner and dispatcher; no plaintext TCP service is supported. No stale socket unlink on startup; an existing pathname fails binding. Normal shutdown closes handlers and removes only the created socket; after abnormal process termination, the operator must verify the old owner is gone before explicitly removing an obsolete socket.

One strict UTF-8 JSON object terminated by LF per connection, one LF-terminated response, then close. Request schema sociolab.observation-service-request.v1 has exactly schema, method and params. Response schema sociolab.observation-service-response.v1 has status OK and result, or status ERROR and error {code,message}. No batching, input coercion or unknown-method fallback. Limits: 1 MiB request frame including LF, 64 MiB response, 16 active handler connections, 8 concurrent long polls, 0–5,000 ms explicit long-poll wait, 10-second socket I/O idle timeout, and a separate [20-second connection lifetime watchdog](observation-supervised-runtime.md). Connection admission exhaustion closes the extra connection; long-poll exhaustion returns BUSY. Transport loss may leave commit status unknown; retry exact ID/body. A page too large for a response is explicitly rejected, and the caller may request a smaller page. These bounds do not establish a service latency SLA. [R5q.3](observation-process-analysis.md) moves structural computation to one separate spawned process, now managed by the [R5q.5 Linux supervisor](observation-supervised-runtime.md); writer and socket handling remain in the owner process.

| Method | Exact params | Result |
| --- | --- | --- |
| submit | request | Original stream acknowledgement and change_event (null on exact retry) |
| head | empty object | Current committed aggregate receipt and projection |
| changes | after, limit | Canonical bounded page; after null starts at initialization |
| next | cursor, wait_ms | Next committed event after exact cursor, or TIMEOUT |
| analysis | cursor, wait_ms | Derived result for the latest committed cursor; TIMEOUT or SUPERSEDED if unavailable |
| health | empty object | [Live aggregate resource/health sample](observation-service-health.md); no store replay |
| shutdown | empty object | STOPPING, followed by graceful owner close |

Cursor validation uses the retained exact committed events. Analysis also checks the current worker version, so a prior valid cursor is SUPERSEDED and a fabricated cursor is INVALID_CURSOR. No raw measurements or actor identifiers appear in successful aggregate output. A caller with socket access may submit synthetic source packets or request shutdown. Input error messages are private to that trusted environment.

## CLI

```sh
# Store already initialized with valid synthetic v2 packets.
mkdir -m 700 private-service
python -m sociolab observation serve private-store private-service/observation.sock --checkpoint-key cache.key
# Another process in the same private environment:
printf '{}\n' > private-service/params.json
python -m sociolab observation rpc private-service/observation.sock head private-service/params.json
```

The Python client uses call_observation_service(socket_path, method, params), returns result on success and raises ObservationServiceError with an explicit code on service rejection; connection errors propagate. The client and CLI use the same wire contract. For submitting a request, the params JSON is {"request": <original observation store request>}. For paged catch-up use changes, then next with the last durably consumed cursor; for current structural analysis use analysis with the head cursor from changes or the applied event. Shutdown uses the same RPC command and empty parameters. The worker drains the latest analysis on normal shutdown after the owner releases its store lock.

## Native acceptance

Four targeted socket regressions: real separate CLI process with concurrent polling, exact retry and invalid request isolation, live/offline page and explicit analysis equality, authenticated restart; saturated long-poll capacity while a real commit continues; projection preparation failure stops owner without publishing and allows clean explicit restart; private directory and occupied path rejection. Run in the existing native workflow. All twelve original workloads must retain exact R5q.1 configuration, correctness, work and storage results, with zero structural graph calls in receipt paths. Expected 512 test methods and twelve original benchmark runs. [Native validation #19](https://github.com/qigao/SocioLab/actions/runs/46246898266) passed all 512 tests and twelve core workloads at 7f026b2a1f8ed801f8bcf65972d5270d72193fa9. The four socket contracts passed; service-specific latency measurements belong to R5q.3.

Next R5q.3: measured service workloads and compute-process isolation if CPU contention warrants it. Keep the current local single-writer, synthetic fixed-roster and closed-point scope; external admission and any authenticated remote transport require separate design and qualification.
