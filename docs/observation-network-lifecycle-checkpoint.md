# R6f.6c — Authenticated live lifecycle checkpoint and consumer restart

Refs #23. Stacked on [R6f.6b PR #124](https://github.com/qigao/SocioLab/pull/124), [native CI #67](https://github.com/qigao/SocioLab/actions/runs/46334325792) SUCCESS at exact HEAD `d00b9d17374bc65cb3f55464835fc770c7ab63e9`. [Retained actual evidence](experiments/2026-11-28-llm/native-run-67-network-long-lifecycle.json) records all prescribed actions, 13 issuances, 13 scores and observation-owner restart.

## Explicit local ownership and persistence

```python
from sociolab.network_lifecycle_checkpoint import (
    open_persistent_network_forecast_consumer,
)

with open_persistent_network_forecast_consumer(
    source_path, address, forecast_plan,
    monitor_plan=monitor_plan,
    lifecycle_plan=lifecycle_plan,
    checkpoint_directory=private_consumer_directory,
    key_path=private_external_key_file,
    mode="initialize",  # use "resume" for an existing checkpoint
) as consumer:
    report = consumer.refresh(cursors=consecutive_registered_deadline_pins)
```

The persistent context owns the existing NetworkForecastConsumer, not a
new observation reader or predictor. Require an explicit initialize or
resume operation; initialize creates a new private directory and writes
a blank authenticated checkpoint. Resume requires the existing checkpoint
and never falls back to cold initialization. Use the existing POSIX
exclusive lock for the session lifetime. A second owner is refused;
refresh on a closed or failed session is refused. Process exit releases
the lock. The caller supplies a private owner-controlled 32-byte random
key file outside both stores. Checkpoint directory and observation store
must be separate and nonnested. Bind both directory identities and paths,
all registered plan hashes and the existing source-closure/runtime
fingerprint to the authenticated payload. A changed implementation,
environment, plan, key or store identity requires explicit handling,
not automatic migration.

Use the existing canonical JSON, HMAC-SHA256, private input reader,
byte budget and atomic replace/fsync implementation shared with the
observation projection checkpoint. The single lifecycle.json envelope
contains the authenticated report, the pinned observation cursor prefix,
the actual sampled-head anchor and withdrawal status. No source packet
or raw network dataset copy is needed. Only a changed payload is written.
Save before exposing a refresh result. If publication fails, propagate
the error and stop the session; inspect by reopening the durable
checkpoint rather than continuing an unpublished in-memory issuance.
A publication that succeeded but whose response was lost remains a
genuine committed issuance. No new source-writer transaction is claimed.

## Restart contract

Verify the envelope MAC, exact binding and source/runtime identity before
using its artifacts. On refresh, the existing reader verifies the current
authorized source head and local receipt replay. Reject a saved anchor
that does not occur in that exact replay and a changed persisted cursor
prefix. Do not admit newly selected historical pins preceding the
previous sampled anchor.

If no withdrawal is present, reconstruct the canonical forecast/score
maps, adaptive arm states, refit history, retained model archive, last
activation indices, shadow scores and completed monitor-window cache
from the authenticated report. Verify artifact hashes, forecast plan and
origin bindings, pinned origin metadata, score target metadata and
canonical forecast/score identities. This recovers previously committed
artifacts, not a newly fitted historical model. Source replay may be
necessary after restart; old prediction, epoch, shadow-score and monitor
window arithmetic must not be repeated. The next genuine sampled origin
uses the original lifecycle logic. Missing issuance remains missing,
including an origin whose publication failed before durable commit and
whose deadline has passed.

The nested report retains its existing schema: this checkpoint is local
session durability, not a general persistent model registry. The
forecast and score artifacts and the report hash are identical to the
nonpersistent path given the same genuine issuance and source pins.
There is no second model API, restored historical issuance algorithm
or compatibility decoder.

## Withdrawal and trust boundary

A valid refresh must observe the current sticky source withdrawal before
hydrating derived artifacts. Clear the in-memory model/score/archive state
and atomically replace the persistent report with an authenticated,
metadata-only withdrawal tombstone. Subsequent resume refuses that
checkpoint. If the consumer was offline at withdrawal, the old envelope
remains on disk until the next valid refresh; this is not a proactive
cross-process erasure service. On tombstone publication failure, refuse
the refresh and require explicit recovery against the withdrawn source.

HMAC authenticates the local owner-held record and detects accidental
or unauthorized file modification without the key. It does not
externally attest original observations, grant a real-data authorization,
prevent the trusted key holder from forging state, or independently
detect rollback to an earlier authentic file. Directory and key
permissions are the local trust boundary. Retain no prior numbered
lifecycle payloads; replacement is not secure physical erasure, does
not revoke caller copies, filesystem backups or prior copies, and does
not change authoritative observation retention. The existing synthetic
source-time retention rules remain unchanged. No wall-clock deletion
scheduler, encryption-at-rest claim, crash-consistent cross-store
transaction or production qualification.

## Native acceptance

Extend, rather than duplicate, the existing sixteen-wave IPC lifecycle
control. Preserve twelve discovered network methods and the exact source
sequence and six activation assertions from #67. The actual main consumer
owns a private checkpoint and verifies the durable report at every
refresh. Refuse concurrent ownership. At w8 restart the observation
owner; close the original consumer, reject a modified MAC-protected
report and wrong key, then restore in a separate Python process with
canonical fit/score, epoch fit, shadow evaluation, monitor arithmetic
and activation patched to reject duplicate execution. Exit that child
without context-manager cleanup and recover again. At w10 execute a
genuine new restoration issuance in another Python process, commit,
exit without cleanup, and resume at the same head without duplicate
work. Continue the original exact w12 and w14 reuses.

On a second persistent consumer, inject a pre-publication error at w4,
verify the prior durable checkpoint is unchanged, and refuse further
refresh in that failed session. Reopen at w5 and prove that w4 is missed
rather than retrospectively issued. Close the consumers before the final
withdrawal; reopen against the withdrawn source with restoration patched
to fail if called, verify no derived state hydration and inspect both
authenticated metadata-only tombstones. Reject subsequent resumes.
Preserve all prior tests and benchmark workloads, existing 16-wave/65
checkpoint/12,000 derived-record budgets, and 64 MiB serialized byte
budget. The fixture is synthetic, four actors, one horizon; no claim of
joint maximum-capacity, latency SLA or real-world accuracy.

[Native CI #68](https://github.com/qigao/SocioLab/actions/runs/46336211032) at exact HEAD `cbb103f782e50e2af41b67ec89057bd6e7c93ede` executed all twelve network tests successfully, including NETWORK_PERSISTENT_LIFECYCLE_JSON (13 forecasts, 13 scores, actual child-process reuse, owner/consumer restart, failed-publication missed issuance, wrong-key/tamper rejection and two withdrawal tombstones). The overall workflow failed later in the existing bounded synthetic benchmark: its checkpoint_write instrumentation referenced the removed _write_cache function. Migrate that instrumentation to the single _write_checkpoint implementation; retain the existing metric name and all benchmark cases. No production change or compatibility alias. Full acceptance requires the corrected exact-head CI, including both benchmark stages. No full local native run was performed.

[Native CI #69](https://github.com/qigao/SocioLab/actions/runs/46336779713) SUCCESS at corrected exact HEAD `7aac4fb12e956c625f0c6fc931f5b91a61e0fb27`. All twelve network methods executed, and both bounded synthetic and private IPC/mTLS benchmark stages passed. [Retained actual evidence](experiments/2026-11-28-llm/native-run-69-network-persistent-lifecycle.json) confirms actual consumer-process restart, archive reuse after process loss, failed publication without backfill, tamper/wrong-key rejection, thirteen forecasts and scores, and two withdrawal tombstones. These are bounded synthetic native results.

## Next R6f.6d

[Compact authenticated checkpoint](observation-network-compact-lifecycle.md) removes repeated immutable epochs from the serialized representation, qualifies three-horizon catch-up, and measures the actual durable state volume. The original v1 envelope is historical; the current implementation uses v2 without a legacy decoder.
