# R5q.7c — Operator-owned service lifecycle and controlled credential renewal

## Verified predecessor

[PR #92](https://github.com/qigao/SocioLab/pull/92), exact head `e89213be9b77f3734536bc91f6571607d229dbcc`, passed [native CI #31](https://github.com/qigao/SocioLab/actions/runs/46259543304), job 141335816161. All 525 logged test methods, twelve core workloads and eight actual matched service workloads passed. See [retained native evidence](experiments/2026-11-28-llm/native-run-31-observation-health-validation.json). The four actual IPC health calls took 0.838–0.955 ms; the four authenticated, durably audited TLS health calls took 44.608–46.249 ms, each measured once at the drained head on this runner. No percentile, throughput, WAN or SLA inference follows from these four observations.

## One existing owner, foreground process

Keep the existing CLI observation serve, one writer/store, one supervised compute child, one dispatcher, health method, explicit transport and existing recovery. The CLI installs SIGTERM and SIGINT handlers only for serve and restores prior handlers on exit. The handler only records a boolean stop request: no mutex acquisition, filesystem operation, signal-triggered exception or asynchronous cancellation. The owner polls the predicate at the existing listener request boundary (idle poll interval 0.2 seconds) and exits through the same stop, handler join, audit close, recovery and compute drain path as the authorized shutdown RPC. A connection admitted before the owner observes the request may complete; no new listener iteration after observation. A stop during initialization is observed before the first accept iteration; initialization itself is not asynchronously interrupted. The library serve function accepts an optional stop predicate for its owner; embedded callers do not install process signal handlers implicitly.

Already admitted durable commits are not rolled back or aborted on a stop request. Handler threads are joined before socket removal and audit STOP; existing long polls can return their normal results or timeout within the original wait contract. The writer then finishes authenticated checkpoint handling and drains the latest analysis. A worker, audit or store failure still propagates to the CLI exit status; audit STOP only describes listener completion, not the subsequent checkpoint or compute completion. A normal signal stop returns exit code zero. A crash, SIGKILL or host loss is not converted to a clean stop. No automatic restart, stale socket unlink, credential reload, fallback or alternative owner.

## Controlled certificate and CRL renewal

1. Stage immutable replacement server certificate/key, replacement client certificates, updated CA/CRL trust bundles and explicit leaf fingerprint grants outside the observation store. Keep all private material under the service account's protected directories.
2. Stop new client submissions, record the last known committed cursor, send SIGTERM to the actual foreground owner PID (or use the existing authorized shutdown RPC), and wait for exit. For SIGTERM/SIGINT, no artificial RPC intent is emitted; completed authenticated operations remain auditable.
3. Check exit status and inspect the old TLS audit file with audit-inspect. Preserve all bytes; an incomplete audit or uncertain receipt must not be silently repaired. Resolve uncertain submit results by retrying the exact request ID and body after restart.
4. Start the same store and listener using the new immutable configuration and a new unused audit filename. The replacement server certificate must satisfy the client's explicit SAN and CRL verification; a revoked old publisher must fail its TLS handshake even if its old leaf grant is deliberately retained for the test. Production operators remove unnecessary grants.
5. Verify authenticated health and committed head; the renewed publisher can submit and exactly retry an earlier receipt. A new START binds the current committed head and new startup policy. Old audit bytes remain unchanged.

No zero-downtime/hot reload, automatic CRL fetch, CA service, external issuance or claim of production credential management. Each listener owns exactly one audit file.

## Supervisor integration

The service runs in the foreground under a dedicated Linux service account. An operator may use a systemd unit with Type=simple, explicit ExecStart paths, User/Group and UMask=0077, Restart=no, KillMode=mixed, and a stop timeout selected for the operational workload (for example 90s, not a hard storage deadline). KillMode=mixed initially signals the main owner rather than simultaneously terminating its compute child. The supervisor must wait for the owner and reap children; an emergency group SIGKILL is an abnormal termination with potentially incomplete audit evidence. Do not use a restart policy that blindly reuses the exclusive audit filename. Keep configs and checkpoint key outside the store, grant the account access to only its own protected files, and use the explicitly provisioned bind address and network access controls. Type=simple indicates process creation, not readiness; require the actual authorized health/head query before sending work. This is integration guidance, not a validated systemd installation or deployment SLA.

## Native acceptance

Extend the existing real IPC CLI lifecycle test: authenticated restart, admitted real long poll, SIGINT to owner PID, normal timeout delivery, process exit zero, socket removal and unchanged exact receipt/analysis. Extend existing real TLS rotation regression: reject old server under updated client CRL, SIGTERM first actual CLI owner, verify closed audit and no fabricated shutdown RPC, replace both server and publisher certificates with new trust bundles, reject revoked old publisher independently of the ACL, apply and retry through renewed credentials, retain old bytes and exact new START binding. Keep the original real shutdown RPC tests, parent-death and audit failure gates.

Same existing native workflow; [CI #32](https://github.com/qigao/SocioLab/actions/runs/46260680506) passed at `387354361bb0cb86b7cf38b670a5a5f61d2eb8ef`: 525 logged methods and twelve core + four IPC + four mTLS workloads. [Retained native workload evidence](experiments/2026-11-28-llm/native-run-32-observation-lifecycle-validation.json). No new runtime dependency, compatibility API, extra test method or CI file.

## Next

[R5q.7d](observation-audit-archive.md): protected bounded audit archive/export and explicit retention policy, operational restart/failure evidence and deployment boundary. No public/WAN, multi-tenant, real human observation or scientific qualification.
