# R5g — Authenticated persistent stream checkpoints and tail replay

Refs #23, [R5f indexed stream](observation-point-index.md), [PR #73](https://github.com/qigao/SocioLab/pull/73). Its exact-head [native validation #3](https://github.com/qigao/SocioLab/actions/runs/46227353039) passed 453 tests. [Actual retained report](experiments/2026-11-28-llm/native-run-3-observation-point-index.json): 71 accepted network records, 19 behavior records, 67 selected dirty-point records, 80 point verification lookups, eight snapshot materializations and 12 provenance rebindings.

## Opt-in use

Create a 32-byte random secret in an owner-controlled directory outside the receipt store. For example:

```sh
python -c 'import os; f=os.open("cache.key",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.write(f,os.urandom(32)); os.close(f)'
python -m sociolab observation stream private-store --checkpoint-key cache.key --checkpoint-every 8 < requests.jsonl
```

Use the same private key and store path on restart. Keep the key separately protected; it is never exported, logged or written to the receipt store. The existing command without the key still uses complete replay. The optional private cache file is not a new authoritative journal, and can be removed deliberately under the single-writer lock to force a complete rebuild. Do not delete the numbered receipt files.

## Checkpoint ownership and consistency

- Under the original POSIX single-writer lock, retain the canonical receipt state, accepted network and behavior journals, latest network snapshots, original historical aggregate receipt rows, and an ordered SHA-256 manifest of the exact authoritative numbered file bytes. Encode as bounded strict JSON, authenticate with HMAC-SHA256 using the separate key, and bind to the resolved store path and current runtime/source fingerprint.
- Atomic cache replacement uses a same-directory temporary file, private permissions, file fsync, replace and directory fsync. The numbered receipt files retain the existing exclusive publication protocol. The cache is saved at startup after verified recovery, every configured number of newly committed requests, and clean EOF. Default cadence is eight; no cache save can precede the authoritative commit it references.
- Authenticate the cache and verify every covered file's exact bytes, contiguous numbering and checkpoint anchor. Restore the latest projection, revalidate its accepted journals, rebuild current indexes once, check current packet coverage, and warm the latest endpoint analysis cache. Then replay only the uncheckpointed tail through the original exact receipt transition and indexed projection.
- Old requests can still be retried: retain their original aggregate checkpoint rows and request bindings. Normal EOF, late revisions, retractions, sticky withdrawal and failures preserve original semantics. A cache write failure after a durable receipt stops the session and indicates that the receipt may already be committed; retry the same request after recovery.
- The optional receipt recovery section reports the authenticated prefix size, start checkpoint, number of receipt checkpoints actually replayed, and recovery mode. Existing stream and full-replay APIs remain compatible. No private raw records or key are included in output.

## Security and performance boundaries

HMAC authenticates the cache relative to the separately trusted key, not the source observations. This does not protect against an attacker with both the key and writable journal/cache, malicious same-user processes ignoring the lock, or rollback of both journal and valid older authenticated cache. Detect covered-file modification, missing covered files, wrong key, malformed cache and runtime mismatch; fail closed, with no silent fallback. A deliberate cache reset and full replay is the recovery path for corruption or runtime upgrades. The cache is private plaintext, not encrypted and not an erasure/consent mechanism.

The implementation still reads and hashes every covered file on startup and performs one current journal/index rebuild, current endpoint cache warmup and full-prefix serialization. It avoids historical graph/projection recomputation for authenticated covered checkpoints, not all O(history) I/O or validation. The existing 64-operation/20-actor/eight-wave and 12,000-record limits remain; the cache retains historical aggregate rows and journals, so is not a constant-size compact snapshot. No distributed service, remote subscriber, real participant admission, inference qualification or performance benchmark is claimed.

## Validation

Nine new tests: clean restart with zero historical visits, crash/output loss and exact tail, late revision and sticky withdrawal, wrong key/tampering, rehashed and missing prefix, rehashed uncheckpointed tail, key permissions/runtime mismatch, failed atomic replacement, and actual CLI/legacy replay. Existing 453 methods remain, yielding 462 planned tests. Extend the existing workflow to run a real three-process scenario with four cached requests, five authoritative tail requests, and nine exact historical retries compared to full independent replay. New CI pending.

Next: workload-based scaling and bounded live delivery/subscription with committed sequence cursors and explicit backpressure; do not replace the original source of truth or relax the bounded synthetic scope without separate admission.
