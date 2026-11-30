# R7i.1 — Receipt-bound rolling topology inputs

Refs #25, #26. Stacked on [R7h #141](https://github.com/qigao/SocioLab/pull/141)
at exact HEAD `4cc7ea3055395a115fc700634d8dc4783cfa37a0`.
R7h native acceptance must succeed before accepting this stack.
This substage admits changing graph inputs only; it does not yet run
NDlib forecasts on the changing graphs.

## Independent relation source

Keep the original complete baseline, assignment/uptake/outcome and
binary adoption sources. Register a distinct relation-only synthetic
journal with the same ordered fixed roster, one preassignment wave
per trial, and its own study and source identities. Each topology
wave must close strictly after the previous trial's last adoption
and task-score deadlines and strictly before the current assignment
observation. The first follows the baseline. Freeze while all
participating journals are empty under their existing locks.

Capture a private topology prefix against exact closed relation
receipts and the actual preceding assignment prefix, checking the
original randomized assignment draws. The relation and assignment
heads must both be current for live capture. An already started
assignment is grounds to reject capture. Source ordering is local
journal evidence, not independently authenticated wall-clock issuance.
Historical replay verifies pinned commits and current withdrawal,
not external timestamp authority. The caller retains the original
private artifacts; no new writer or storage engine.

Use the original shared receipt reader for either behavior or
relation records. Only complete known directed dyads can become
a NetworkDataset: no zero fill, stale graph fallback, or silent
omission of actors. Reverse observed outgoing-neighbor direction
through the same helper used by the original NDlib fixed-network
profile. Bind the private graph content hash, preceding assignment
cursor and exact relation cursor. Count added/removed edges only
between adjacent complete snapshots; unknown topology breaks the
comparison. These are measured endpoint differences, not inferred
edge transmission or causal events.

## Native acceptance (expected until CI)

Extend the existing six-actor eight-trial fixture, preserving R7h's
original adoption data and forecast assertions. Add one actual
relation-only journal. Trial 1 matches the original 13 directed
edges, trial 2 adds the reverse bridge, trial 3 removes both bridges,
trial 4 has one unknown dyad (29/30 known), and trial 5 onward is
complete again. Assert exact reversed edge identities, counts,
no dataset for incomplete topology, no comparison across the
incomplete window, exact private snapshot replay, wrong cursor,
disjoint roots, late registration/capture, actual ordinary
correction and sticky withdrawal. Retain only aggregate topology
summary in native logs (private raw graph omitted).
No new workflow, dependency, alternative engine or fallback.

## Next: R7i.2

After R7h and R7i.1 exact-head acceptance, integrate these topology
inputs into the existing propagation issuance and evaluation path.
Freeze a selected model/weight vector from calibration. For later
trials issue both initial-baseline and current-topology forecasts
from the same eligible initial adoption state before target collection,
binding the exact topology and forecast hashes. Score matched known
cells and full planned completion ranges, preserve missing slots and
compare current topology against fixed baseline and persistence.
No post-target graph updates, no within-window topology evolution,
no online parameter refit until an independent later study.
Do not interpret a graph difference or forecast gain as evidence of
causal social influence.

No full local native run; exact new HEAD CI pending.
