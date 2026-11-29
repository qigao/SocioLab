# R5q.7d — Bounded protected audit retention and export

## Verified predecessor

[PR #93](https://github.com/qigao/SocioLab/pull/93) passed [native CI #32](https://github.com/qigao/SocioLab/actions/runs/46260680506) at exact head `387354361bb0cb86b7cf38b670a5a5f61d2eb8ef`. All 525 logged tests, twelve core and eight matched actual IPC/mTLS workloads passed, including actual owner signals, normal drain, two-sided certificate renewal, CRL rejection and exact retry. [Retained native evidence](experiments/2026-11-28-llm/native-run-32-observation-lifecycle-validation.json) records the actual workload JSON and report hashes. This qualifies native loopback service behavior, not a public deployment.

## Explicit protected archive

Stop the owner, wait for exit, keep the original audit in a private directory and inspect it. Export an independent byte-identical copy to an existing dedicated archive directory, outside the observation store, with an explicit byte budget:

```sh
mkdir -m 700 /private/audit-archive
python -m sociolab observation audit-archive \
  /private/audit/operations.jsonl /private/audit-archive/run-001.jsonl \
  --max-archive-bytes 1073741824
```

Use an explicit unique filename ending in .jsonl for every listener lifetime. The byte budget is a logical total of regular files already present plus this copy; the directory admits at most 1,024 files. The existing individual audit limit is 128 MiB. All files, including any interrupted staging files, count. Reject non-private, nonowned or nonregular entries and an unprotected or symlink final directory. The command locks the archive directory with nonblocking Linux flock to serialize its own publishers; the operator must prevent noncooperating concurrent changes and keep the path hierarchy protected. This is not a filesystem quota or cross-directory retention manager.

Reuse the single canonical reader, including complete JSONL frames, hash links and intent/outcome pairing. Compute file SHA-256 over the actual verified bytes. The archive serializes only records whose original bytes matched that canonical encoding, writes a private independent staging file, fsyncs it, publishes exclusively with a same-directory hard link, removes the staging name and fsyncs the directory. It never hard-links the original or overwrites existing content. A failed durability confirmation after publication may leave the final archive name; inspect it explicitly. A crashed exporter may leave a private staging file; it counts toward the budget until explicitly handled. No repair, guessing, auto-delete, automatic rotation, or source mutation.

The output reports the exact verified aggregate inspection, archive files/bytes and their limits. Retain the returned file_sha256 independently in a protected operator record or externally controlled inventory. Inspect a retained copy with:

```sh
python -m sociolab observation audit-inspect /private/audit-archive/run-001.jsonl \
  --expected-sha256 <independently-retained-64-hex-digest>
```

Inspection output schema v2 replaces v1 by adding the exact byte count and file digest. No legacy schema adapter. A mismatched expected digest fails explicitly even if the replacement file has a valid internal hash chain. A matching digest establishes equality to the supplied reference, not a signed or authenticated external timestamp; externally_authenticated remains false. No raw source content, principal fingerprints or individual operation outcomes are returned by these CLI reports. The archived raw audit remains sensitive because it contains operational metadata, including certificate fingerprints.

CLOSED, FAILED and complete verified NO_STOP prefixes are eligible for retention after the owner has actually stopped. NO_STOP remains incomplete and is not proof of rollback. A partial or corrupt frame fails the verified archive command; the operator must preserve the original unverified evidence separately rather than repair or discard it. Neither the reader nor the archive proves that a source process has stopped.

## Retention and deployment policy

Use a dedicated service account and protected local storage. Before startup choose an unused audit pathname, verify credentials/trust and choose an operator-approved retention duration and byte budget based on available capacity, incident and legal requirements. The repository does not prescribe a universal retention duration. Stop through the authorized shutdown RPC or main-PID SIGTERM, wait for exit, verify receipt/head separately from listener audit completion, retain the original and verified copy, and record the digest outside the archive. Before starting the next listener verify that sufficient audit and archive storage remains. If capacity is exhausted, fail admission to the archive and explicitly arrange protected additional storage or authorized retention handling; do not silently discard old evidence. Filesystem capacity, backups, off-host retention, independent anchoring and access review remain operator responsibilities.

## Acceptance

Extend existing actual TLS lifecycle and credential renewal tests: archived copy matches real stopped old/new audit bytes, uses a separate inode and private permissions, preserves both originals, rejects overwrite and quota exhaustion, and detects a valid different audit with the independently retained digest. Exercise the CLI archive and anchored inspection. Reject a tampered source without publication and reject an unprotected archive directory. Extend pre/post-commit audit append fault tests to preserve and verify actual NO_STOP files without inventing outcomes. All use the existing reader and production TLS service, not another audit implementation. Preserve 525 planned methods and all twenty workloads in the existing CI. No new dependency, workflow or production store/dispatcher change. [Native CI #33](https://github.com/qigao/SocioLab/actions/runs/46261811903) passed at `a6b26ed6315e462a8263c175ded24b2445332366`: 525 test methods and twenty workloads.

## Qualification boundary

After this gate passes the synthetic, single-store Linux service has native acceptance for incremental observation, authenticated recovery, actual IPC/mTLS, bounded analysis and service resource reporting, controlled owner shutdown/credential renewal, and verified bounded local archival. It still lacks validated public/WAN deployment, real human observation admission, independently anchored audit/signatures, real-world governance and scientific measurement/prediction/causal qualification. Actual systemd installation, external retention/backup and multi-tenant deployment are not claimed. [R6a](observation-joint-endpoint-analysis.md) begins the next research slice with paired observed relation-degree and ordinal behavior changes, rather than duplicate the runtime.
