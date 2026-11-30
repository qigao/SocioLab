# R7i.3a — Live rolling propagation and incremental validation

Refs #25, #26. Stacked on [R7i.2 #143](https://github.com/qigao/SocioLab/pull/143)
at `e9a8f911c0f617056f014c2ca2cbd0403b9abc30`. R7h #141, R7i.1
#142 and R7i.2 #143 native acceptance remains prerequisite; no
corresponding exact-head workflow runs were observed before this work.

## Live source admission

Use the existing same-account _LiveObservationReader for each distinct
assignment, uptake, initial/target adoption and relation service, with
the original private receipt files and sampled authorized service
heads. The baseline remains an explicitly stopped, verified source.
The independent numerical task-score service is not consulted.
Share source measurement-role validation on every replayed receipt
with the stopped reader. No second journal, writer, polling service,
storage engine or fallback. Caller retains preassignment topology
snapshots and supplies exact closed receipt prefixes on refresh.

Verify the frozen calibration artifact against its earlier pinned
forecasts/measurements once per consumer, and retain the selected
model. Every live refresh verifies the source protocol, append-only
pins, actual assignment draws and topology snapshots. Reader state
replays only newly committed source receipts. Source samples are
independent, not an atomic distributed snapshot. Issue only at the
current sampled origin with all required heads equal to the pinned
inputs, all current target windows unadvanced, and eligible complete
initial state/topology. Check that sampled heads have not advanced
during model execution before retaining the pair. The guarantee is
sampled-head ordering, not external timestamp attestation or a
distributed transaction. Do not reconstruct missed online issuance.
Terminal failure clears retained state and propagates the error;
there is no automatic recovery.

## Incremental validation

Use the same fixed/current/persistence forecast construction and
exact probability scoring as stopped evaluation. Once a trial's
entire target horizon has closed, compute its score exactly once.
At registered looks merge sufficient reliability-bin counts from
previously scored trials; do not re-execute historical NDlib
trajectories or re-score earlier actor cells. Retain exact planned
denominators and missing slots. Cached look reports are identical
to the stopped report for identical pinned inputs and issuance
coverage. Ordinary later source changes cannot mutate past pins;
sticky withdrawal invalidates live state. Public live report contains
hashes, trial status and aggregate registered look results, not private
predictions, raw outcomes or topology. Memory is bounded by the
registered trial schedule. No persistent live restart recovery yet.

## Native acceptance

Extend the existing six-actor eight-trial fixture with seven actual
local observation services, retaining the R7i.2 synthetic truth.
For trials five and six, compare live pair identities with the
stopped reference at the same origin, submit actual target receipts
through the service, require unchanged refreshes not to fit, issue
or score again, and score only after all target horizons close.
Start another consumer after trial five's first target: it must
not reconstruct that missed forecast. Verify full 36-cell registered
look equals stopped evaluation, late-start coverage is 18 cells,
and final 72-cell planned look retains only 36 scored cells. Check
late graph withdrawal through the running services clears cached
forecasts, scores and looks. No new workflow or dependency.

New exact-head native CI required; no full local native execution.
This is caller-driven trial-level live prediction and evaluation,
not continuously evolving within-window diffusion, automated
parameter learning, empirically calibrated probabilities or causal
identification.

Next after native acceptance: R7i.3b — frozen reference-versus-rolling
performance monitor, using whole-trial loss summaries and explicit
coverage gates rather than independent actor-cell assumptions.
