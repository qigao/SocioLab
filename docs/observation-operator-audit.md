# R5q.7a — Operator-owned audit inspection and deployment boundary

## Verified predecessor

[PR #90](https://github.com/qigao/SocioLab/pull/90), head `f40e72b85cfcce0e7927e3e5e10abe8850a028c0`, passed [native CI #27](https://github.com/qigao/SocioLab/actions/runs/46257101326), job 141328100062, including the twelve core and eight matched RPC workloads. Retain the actual per-case JSON records, runtime, and report hashes in [native evidence](experiments/2026-11-28-llm/native-run-27-observation-mtls-validation.json). The archived artifact is 15308811128; the native workflow reports success for the real matched service workloads.

Measured submit acknowledgement and delivery P95 (ms, nearest rank), live analysis wait (ms):

| Case | IPC ack | mTLS ack | IPC delivery | mTLS delivery | IPC analysis | mTLS analysis |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 14.425 | 58.159 | 13.657 | 54.692 | 2.337 | 44.972 |
| actor-250 | 146.017 | 182.195 | 144.602 | 182.405 | 58.915 | 51.674 |
| actor-1000 | 563.290 | 633.620 | 562.624 | 631.500 | 1417.856 | 992.642 |
| actor-1000-partial | 539.532 | 585.662 | 538.385 | 585.837 | 13.761 | 48.219 |

All four TLS cases retained 54 paired intents/outcomes, 110 records, 54,762 audit bytes; submit TLS handshake P95 varied from 3.838 to 7.695 ms. These are sequential synthetic loopback runs, not a randomized comparison or an SLA. Analysis timing varies with scheduling and workload completeness. No public/WAN deployment inference.

## Operator procedure and single audit verifier

Keep the foreground observation serve/rpc contract, explicit operator-owned immutable certificate/CRL bundles, method grants, exclusive new audit file, single store owner and compute supervision. Stop with the authorized shutdown RPC and wait for process exit; inspect exit status independently of audit STOP (which describes the listener only). If the owner fails, keep the original audit and authoritative receipt store. Do not resume writing the audit, synthesize outcomes or delete receipts. Retry the exact original request against an explicitly restarted owner when commit status is uncertain.

After stopping the service, run:

```sh
python -m sociolab observation audit-inspect /private/audit/operations.jsonl
```

The operator command uses the same bounded file verification as native benchmark and TLS lifecycle acceptance. The old completed-only verifier is removed, not wrapped. Read a private owned nonsymlink regular file, limit total bytes to 128 MiB, a record to 256 KiB, and records/intents to the producer's lifetime budget. Require complete canonical JSONL frames, exact record field sets, schema, sequence, hash links, one START, unique prior intent for each OUTCOME, and terminal STOP consistency when present. Reject invalid, oversized, partial or changing input rather than silently skipping or repairing it. These checks establish structural consistency of the recorded data, not authentication or correctness of an underlying source.

Aggregate output includes CLOSED, FAILED, or NO_STOP; verified record/intent/outcome counts, unresolved intent count, remaining lifetime intent budget and last record hash. NO_STOP means no final marker in the inspected file, not proof of process exit or rollback. The command is intended for stopped files; a consistent prefix of a live file cannot establish lifetime completion. No certificate fingerprints, raw RPC payloads, actor identifiers or individual outcomes are exported. A fully rewritten chain is not detectable without an independently trusted anchor; externally_authenticated is explicitly false.

Credential and CRL renewal remains a controlled stop, operator-provisioned new immutable inputs and new audit pathname, then restart. Retain stopped raw files and aggregate reports in protected operator-controlled storage according to an explicit retention policy. Do not auto-delete or auto-rotate audits. Aggregate inspection is a first retention/export tool, not remote log shipping or signed archival.

## Native acceptance

Extend the existing actual TLS CLI lifecycle to run audit-inspect on a real closed audit, compare counts, reject rehashed tampering, partial frames and nonprivate files. Extend the actual pre/post-commit write-failure test to inspect the verified NO_STOP prefix and distinguish unresolved intent from no admitted submit. Benchmark reuses the same reader and still requires a closed normal lifetime and exact client outcomes/receipts. Keep the existing workflow, test method count, twelve core and eight matched RPC workloads; no new dependency or alternate API. Exact-head CI pending; no local full execution claimed.

## Next R5q.7b

Add explicitly authorized live resource/health reporting to the existing dispatcher, including capacity, analysis scheduling and durable-audit budget; validate saturation and shutdown, without public health bypass or another service. Follow with operator supervision and credential/CRL renewal drills and explicit protected archive retention. No actual human observation admission, multi-tenant or public deployment qualification.
