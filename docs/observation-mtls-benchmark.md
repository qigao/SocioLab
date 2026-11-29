# R5q.6 — Matched IPC and audited mTLS performance validation

## Verified predecessor

PR [#89](https://github.com/qigao/SocioLab/pull/89), exact head `33d3fd96247ad8bc7814a91e69685d2a900c268c`, passed [native CI #26](https://github.com/qigao/SocioLab/actions/runs/46253884297), job `141318023354`: 525 test methods, twelve core workloads and four actual IPC service workloads. All five real TLS contract tests passed, including certificate revocation and rotation, audit failures before and after commit, ACL admission and handshake capacity. [Retained native evidence](experiments/2026-11-28-llm/native-run-26-observation-credential-audit-validation.json) contains the measured IPC results. The 1,000-actor complete case took 2.435 seconds for its twelve live submissions, 590.131 ms p95 submit acknowledgement, 589.055 ms p95 submission-start-to-event-received and 1.375 seconds waiting for analysis. That run did not measure TLS latency.

## One benchmark driver and one credential fixture

Extend the existing real RPC benchmark, rather than create a second service implementation. Run its same four bounded workload definitions once over AF_UNIX and once over authenticated TLS on loopback, on the same native runner. Each case launches the actual CLI owner and supervised compute child, with authenticated recovery configured and two independent subscribers. Use the existing public client API, complete input sequence, three tail requests, exact retry, explicit current analysis, paged catch-up and graceful shutdown.

Extract temporary certificate and CRL issuance from the existing TLS regressions into a shared test fixture. The TLS benchmark generates a temporary CA, server certificate and separate reader, publisher and shutdown client credentials, with issuer-signed CRLs and explicit per-method ACL. It uses TLS configuration v2, mandatory chain CRL verification, actual mutual certificate authentication and a fresh durable audit per listener. No production credentials, mocked handshake, disabled verification or audit bypass. The benchmark generator is test support; it is not a production CA or provisioning service.

| Workload | Actors | Relation coverage | Waves | Subscribers |
| --- | ---: | --- | ---: | ---: |
| baseline | 4 | Complete | 4 | 2 |
| actor-250 | 250 | Complete | 4 | 2 |
| actor-1000 | 1000 | Complete | 4 | 2 |
| actor-1000-partial | 1000 | Partial | 4 | 2 |

Each case submits twelve live requests and the same three tail requests. No new runtime dependency or production persistence/RPC schema.

## What is measured

The service benchmark report directly replaces v1 with v2, adding explicit transport and audit evidence, the OpenSSL runtime version, per-method RPC outcome counts and the actual event/result fingerprints. The existing IPC runner still invokes the same implementation with its local transport. Native CI invokes the identical driver with ephemeral TLS credentials for the additional four encrypted workloads.

All durations are client-observed monotonic wall time in nanoseconds. Retain startup, submission acknowledgement (count/total/median/p95/maximum), submission-start-to-event-received, live/final analysis wait, exact retry, head query, page query, graceful shutdown and offline page timings. Each completed TLS RPC also records three separate phases, instrumenting the real client in the benchmark process only:

- Client TLS context construction: load certificate/private key and trust/CRL material, set the verification policy.
- TCP connection establishment.
- TLS socket wrapping and handshake, including server identity verification and negotiation of TLS 1.3.

The production server subprocess is not patched. Each TLS method reports distributions from its actual completed calls, including explicit long-poll TIMEOUT responses. Failed startup connection attempts are excluded from completed-call distributions; readiness time includes them. TLS context initialization is deliberately included, reflecting the current production client rather than an invented cached-context optimization. P95 uses the existing nearest-rank statistic. Submission and delivery timings include execution and durable storage work and are not pure network latency. The two transports have identical workloads but are sequential runs, not a randomized experiment; timings may vary with runner conditions. No speedup, latency SLA, or WAN inference is assumed.

## Acceptance

Retain all 525 existing test methods and twelve core workloads. Retain the four IPC workloads and add four matched mTLS workloads in the existing native workflow. Reuse a shared completed-audit verifier in the actual TLS regression and benchmark; extend the existing real lifecycle test to reject a modified hash-chain entry. Do not add duplicate test servers or empty tests.

Each case must match the corresponding core benchmark's authoritative receipt hash, network/behavior journal identities, observation counts, structural summaries and receipt storage size. For matched IPC/mTLS cases, require equality of the complete correctness objects, including every committed event hash and the live/final analysis-result hashes, and actual subscriber-to-acknowledgement-to-offline event equality. Every completed TLS call must provide all three real transport samples. Count successful submissions, duplicate retry, all successful subscriber events, three successful analysis queries and graceful shutdown; permit explicit query timeouts but no hidden lost events.

Verify the completed private audit chain, exact start cursor, each authenticated method principal, paired intent/outcome, equality with actual client RPC outcomes, and precise submit receipt status and cursor (including duplicate). Require a normal STOP with no incomplete intents. Record audit byte count, record count and final record hash, not private keys or measurement payloads. This is internal hash-chain verification, not external signature verification. Audit and receipt sizes are reported separately; cache envelope size includes local path metadata and is not a transport identity gate.

Retain both actual JSON reports and separate per-case native log records. 525 planned tests, twelve core + four IPC + four mTLS workloads. [Native CI #27](https://github.com/qigao/SocioLab/actions/runs/46257101326) passed at exact head `f40e72b85cfcce0e7927e3e5e10abe8850a028c0`; see the [retained actual matched reports](experiments/2026-11-28-llm/native-run-27-observation-mtls-validation.json) and [operator deployment stage](observation-operator-audit.md).

## Next

R5q.7 should evaluate deployment and observability using the measured R5q.6 evidence: operator-owned service startup/shutdown, credential/CRL renewal, bounded audit retention/export and resource/health reporting. This remains an explicitly synthetic single-store service. Loopback mTLS does not qualify public/WAN deployment, multi-tenant access, human observation admission or causal/empirical claims.
