# R6f.6i — Compact retired-protocol governance verification

Refs #23. Stacked on [R6f.6h #130](https://github.com/qigao/SocioLab/pull/130)
at exact HEAD `df28b012c445cd5f127a0286fab40d4094f4f85d`; [native CI #75](https://github.com/qigao/SocioLab/actions/runs/46353022170)
SUCCESS. [Retained actual evidence](experiments/2026-11-28-llm/native-run-75-network-protocol-chain.json)
binds 36 waves, 26 forecasts, 46 scores, 2,077,351 committed bytes, zero
resident ancestor readers and zero cross-protocol targets.

## Compact verified archive

Each drained predecessor gate holds only its immutable deadline pins,
verified sampled head, digest of the complete inspected service receipt,
retired report hashes and measured checkpoint byte count. It owns no
expanded model, raw receipt payload, selected point, replay index or
timeline cache. The existing supervisor and child checkpoint locks
remain held. No new on-disk archive format, source writer or prediction
engine is introduced.

Every ancestor check still samples the live authoritative service exactly
once, verifies the private source directory identity, and compares the
complete receipt fingerprint against the prior exact verification.
If sequence and receipt are unchanged, reuse the compact verified
metadata without opening any historical receipt or expanding a model.
A backward head or same-sequence contradictory receipt fails immediately
rather than being treated as a cache miss. If the sequence advances,
verify the full bounded journal, original anchor, all deadline pins and
sticky withdrawal via the existing supervisor path. Pass the already
sampled receipt into that same reader, rather than resampling. After
verification release the replay state again. Changed heads can update
the existing supervisor's sampled anchor but never rewrite retired
forecast or score identities.

The cache is process-local and requires initial exact replay on each
new session. It assumes the existing immutable, owner-controlled source
files and live service trust boundary. There is no offline permission,
time-based stale allowance, inferred consent, external attestation or
independent rollback proof. A changed/missing/unreachable source or
withdrawal prevents descendant publication; withdrawal uses the
existing coordinated tombstone path. History services still must be
reachable. This is a reduction in replay work, not a measured wall-clock
latency or maximum-scale claim. Disk archives retain the original
authenticated files and the existing per-generation/chain byte budget.

## Native acceptance

Retain the same three-generation real IPC control. For ten third-generation
refreshes, require one service sample per generation per refresh. Insert
one genuine additional ancestor advance at its still-valid source time.
Expect 19 unchanged ancestor checks with zero receipt replay and one
changed ancestor full replay, verify the actual calls and receipt count,
and assert that only the old supervisor manifest advances; retired
children and other generations remain byte-identical. Restart during
third-generation overlap and verify both ancestors replay before cached
reuse. Inject a contradictory same-sequence receipt (withdrawal flag)
and require rejection before replay or descendant sampling/publication.
Reopen explicitly; actual sticky withdrawal still triggers the existing
interrupted-tombstone and descendant-blocking controls. No redundant
fixture, dependency, workflow, compatibility API or installer/consumer
test. The same 36-wave, 26-forecast, 46-score chain remains the functional
acceptance. Exact new HEAD native CI pending; no full local native run.
