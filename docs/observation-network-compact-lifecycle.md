# R6f.6d — Compact authenticated lifecycle and multi-horizon catch-up

Refs #23. Stacked on [R6f.6c PR #125](https://github.com/qigao/SocioLab/pull/125), [native CI #69](https://github.com/qigao/SocioLab/actions/runs/46336779713) SUCCESS at exact HEAD `7aac4fb12e956c625f0c6fc931f5b91a61e0fb27`. [Retained evidence](experiments/2026-11-28-llm/native-run-69-network-persistent-lifecycle.json) binds the actual single-horizon restart and withdrawal result, including both successful benchmark stages.

## One canonical checkpoint representation

The R6f.6c local persistent consumer stored an expanded report containing
identical immutable model epochs at multiple origins, in comparison arms,
in active/shadow archives and in the final horizon summary. Replace the
serialized envelope with sociolab.network-live-lifecycle-checkpoint.v2.
The single authenticated payload now includes an epochs object keyed by
each existing epoch_hash. Store one complete epoch per identity, including
evicted epochs still referenced by genuinely issued historical forecasts.

Convert exactly these epoch-bearing report locations to hash references:

- Every issued lifecycle horizon's arms.
- Each issued horizon's recovery active_epoch and ordered shadow_epochs.
- Each final lifecycle horizon's retained_epochs.

Do not transform unrelated hash strings, score evidence, the forecast
plan, source metadata or canonical forecasts. The compact report retains
the original expanded-report hashes. HMAC covers the compact payload
and epoch table together. On valid restart, authenticate the envelope
and verify the sampled source anchor and withdrawal state before
expanding the referenced epochs. Verify epoch content identity, reject
missing/unreferenced entries, and reconstitute the exact original
expanded artifact hashes before admitting genuine issuances. No historical
model fitting, extra predictor, alternate report API or fallback to a
previous checkpoint schema. Existing v1 evidence remains historical;
the v1 runtime binding already disallows silent upgrades, and no v1
migration or compatibility decoder is supplied in this slice.

The public reports, forecast/score/model identity, existing owner and key
trust boundaries, exclusive lock, atomic publication and 64 MiB serialized
limit are unchanged. If the newly evaluated report hash, anchor and pins
are unchanged, do not repack or publish again. Keep the existing failure
semantics: a failed session requires reopening the durable checkpoint.
On valid sticky withdrawal, clear the entire persisted epoch table along
with the report and pins. This does not revoke previously exported copies
or provide physical erasure, proactive offline clearing or independent
rollback protection.

## Three-horizon catch-up

Register one actual private IPC source with 16 waves and four actors,
four initial and rolling history waves, direct horizons 1, 2 and 3,
support eight and activation gap two. Use the selected Compact policy
(capacity two, two matured shadow origins, .01 Brier gain) and unchanged
monitor thresholds. Supply the same known synthetic endpoint sequence as
the R6f.6b/C control, including incomplete final target.

The common scheduled origins are w3 through w12. Both the persistent
reader and an ordinary in-memory comparator refresh at the same genuine
origins, deliberately omit w7 and w8, and continue at w9. At w6 preserve
an authenticated checkpoint containing mature and pending targets across
all three horizons. Close the persistent reader. At w9 reopen it against
the current live service and supply the consecutive pin prefix through
w9. Exactly one new canonical forecast is due; six genuine previous
targets mature (w4+h3, w5+h2/h3, w6+h1/h2/h3). The omitted origins cannot
be issued or scored retrospectively. At every refresh require exact
report equality against the surviving nonpersistent reader and immutable
historical forecast/score identity. Expect eight actual forecasts and
24 scored targets at completion; all complete-schedule matched summaries
remain unavailable because the two scheduled issuances were missed.

Independently reconstruct the epoch table and reference count from the
expanded actual report, require exact table identity, and measure the
actual file size against the old expanded payload encoded with the same
canonical JSON format and envelope overhead. Report unique epochs,
references, compact/expanded bytes and peak observed compact bytes.
Verify unchanged refresh and same-head restart do not pack or publish
again. These are actual fixture storage counts, not CPU or latency
benchmarks; live report memory and original source replay work are not
reduced by this serialized deduplication.

## Source binding and retention boundary

The fixture submits an operation at the exact registered source
retention deadline and verifies rejection and unchanged authoritative
head. This is a source-time admission test, not a new wall-clock expiry
policy. Persist a genuine later, unpinned receipt at sequence 49. In the
private synthetic test directory only, stop the owner, move aside that
last receipt and restart with the identical prefix. Commit a different
real request at the same sequence/instant, yielding a different exact
anchor but preserving all pinned source receipts and directory identity.
Resume must reject before expanding any derived report and leave the
authentic consumer file unchanged. Restore the original test branch
with the owner stopped and confirm the exact original report can resume
without fit, score, monitor-window or republish work. Finally commit a
real withdrawal on the original branch; reopen without expanding the
checkpoint and verify the metadata-only tombstone has an empty epoch
table. No production journal mutation API is introduced by this isolated
test fault.

## Native acceptance

Extend the existing single-horizon persistent acceptance to the new
compact format without adding a second writer or repeated algorithm.
Add one substantive three-horizon control to the existing network suite
(13 discovered methods). Preserve all previous tests and benchmark
workloads. The new test executes 48 ordinary source commits, eight actual
forecasts, 24 mature targets, a real alternate tail, retention-boundary
rejection, and withdrawal. Reconstruct every retained epoch and require
that actual compact bytes are less than the equivalent expanded bytes.
Do not assert a guessed savings percentage or maximum-scale performance.
No new dependencies, CI workflow, installer/consumer project, legacy
decoder or production model qualification.

Exact new HEAD native CI pending. No full local native run was performed
in this slice.

## Next R6f.6e

Use the measured compact-state evidence to define explicit lifecycle
handoff and bounded schedule rollover. Preserve original issuance
ownership and withdrawal scope; do not treat observations across different
cohorts, model plans or protocol identities as one comparable trajectory.
