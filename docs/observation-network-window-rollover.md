# R6f.6e — Registered issuance-window rollover and lifecycle handoff

Refs #23. Stacked on [R6f.6d #126](https://github.com/qigao/SocioLab/pull/126);
[native CI #70](https://github.com/qigao/SocioLab/actions/runs/46338537722)
SUCCESS at exact HEAD `5a5c4b66e494d2696d852beb9192344a0e5d52e3`.

## Registered windows and exact ownership

Use the existing frozen observation protocol and direct-horizon predictor.
An issuance window is a contiguous subrange of the common origins whose
targets all lie in the registered protocol. The sole plan builder accepts
an optional origin count, and exact replay validates the actual fold count.
The default complete plan is unchanged. The window partition builder
requires explicit counts that cover the complete eligible origin schedule
without gaps or overlapping issuance. The plan hashes bind the distinct
folds and original protocol; no checkpoint migration or second prediction
engine is needed.

On rollover the old consumer stops issuing at its own final origin but
keeps genuine forecasts until their horizons mature. The successor starts
at its registered exact origin head with its own explicit monitor and
lifecycle policies. It initializes from admitted history under its own
plan, never copies an active epoch, shadow comparison, monitor baseline or
score from the predecessor. Earlier observations can inform new training
within the identical registered protocol; results of distinct model plans
are not a pooled comparable evaluation. No cross-protocol, changed
instrument, changed cohort, or real-world inference is admitted.

The existing consumer exposes a pin-prefix phase: WARMUP, ISSUING,
DRAINING, COMPLETE, plus terminal CLOSED, WITHDRAWN or FAILED. COMPLETE
means all registered targets have matured, not that all origins were
issued or all targets were scorable. Each window owns all its horizons
even if a target occurs in another window. Use a separate authenticated
checkpoint directory and plan identity for each persistent session.
Close the drained owner after its final report: clear model/monitor state,
pinned points, receipt indexes, replay state and analysis caches while
retaining its authenticated file for authorized replay/withdrawal.
Successor issuance does not require the predecessor to have drained.

This slice uses explicit caller-driven session handoff, with independent
atomic checkpoint publications. It does not introduce a multi-window
transaction, single sampled-head coordinator, automatic background
rollover, unbounded protocol, aggregate metric, or model-state transplant.
During simultaneous refresh callers must check equal sampled source heads
before interpreting the two reports together. A source withdrawal applies
to both active and retired checkpoint files; the owner must revisit each
file to publish its tombstone. This is not proactive offline erasure.
The protocol permits 20 waves, but the actual journal bridge is bounded
by the tracking view limit of 16 waves. Each consumer still replays
admitted source history. Closing a window bounds its live state, not the
total retained checkpoint storage for indefinitely many protocols.

## Native acceptance

Run the existing native network suite against one real private IPC
source with 16 waves, four actors, and horizons 1, 2, 3. Partition the
10 eligible common origins into w3–w7 and w8–w12. Expect 10 actual
forecasts and 30 scores, including exactly six original-window targets
that mature at w8, w9 and w10. Assert disjoint forecast ownership,
unchanged historical forecast/score identity, successor initialization,
two newly scored targets after a restart during the predecessor drain,
no extra fit, exact equal sampled heads during overlap, closed-window
resource release, and no changes to the retired file while the successor
continues. Finally submit actual sticky withdrawal; reopen both files
and require tombstones without derived-state expansion.

The test extends the existing native suite; no new dependency, CI
workflow, installer/consumer project, fallback, or qualification claim.
Native CI #71 on the initial 20-wave fixture failed at real journal
bridge admission (16-wave capacity); all 13 other network tests passed.
The revised fixture uses the supported maximum without changing the
capacity contract or reducing cross-window target coverage.
Exact corrected HEAD native CI pending; no full local native run performed.
