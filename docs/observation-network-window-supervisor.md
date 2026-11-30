# R6f.6f — Single-sample finite window supervisor

Refs #23. Stacked on [R6f.6e #127](https://github.com/qigao/SocioLab/pull/127)
at exact HEAD `ef69416eaf71ca14a17448638899ab888e243302`, [native CI #72](https://github.com/qigao/SocioLab/actions/runs/46342278464)
SUCCESS. [Actual evidence](experiments/2026-11-28-llm/native-run-72-network-window-rollover.json)
binds 10 forecasts, 30 scores, six cross-window targets and both withdrawal tombstones.

## Ownership and scheduling

Register the complete, ordered, disjoint issuance partition, one explicit
monitor and lifecycle plan per window, and an overall committed-checkpoint
byte budget. Use one owner-controlled private supervisor directory with
an authenticated manifest and one existing v2 lifecycle checkpoint per
window. All directory locks are held throughout the context, including
retired and future windows. Initialization is explicit and non-overwriting;
resume requires the same source, directory, plan identities, runtime and
budget. An interrupted initialization is not silently recreated.

Each caller refresh samples the authoritative source once and replays the
exact receipt prefix through the existing live observation reader. Reuse
the admitted immutable points across eligible window consumers. No second
predictor or historical issuance path. Activate each window at or after
its first pinned origin, advance only genuine exact-head issuances and
matured targets, retire once all registered targets have matured. Earlier
windows may drain while the successor issues. Release retired owner model
and reader state; retain authenticated report identity and checkpoint file.
Return expanded reports for windows advanced in this refresh, and only
identity for previously retired windows. Future windows remain WARMUP.
COMPLETE is schedule maturity, not accuracy or complete issuance.

Persist the global sampled anchor and pin prefix after child publications.
On resume authenticate each child without model expansion, verify every
child anchor and pin prefix against the common source, including children
ahead of the manifest after an interrupted publication. No retrospective
issuance, guessed fallback or cross-window atomic transaction. Errors
propagate; reopen the supervisor explicitly with the admitted pin prefix.
The old checkpoint format, direct-horizon and monitoring calculations are
unchanged. No pooling of separate model plans or cross-protocol transfer.

## Budget and withdrawal

Reserve 64 KiB for the manifest; divide the remainder evenly among the
registered children with a 4 KiB minimum and the existing 64 MiB per-file
ceiling. Enforce serialized bytes before atomic publication using the
existing checkpoint writer, and enforce the same read limit on restart.
Report actual committed JSON file bytes; this is not a RAM, temporary
atomic-write space, external export, or filesystem allocation quota.
There is no eviction of genuine unscored forecasts to fit the budget.
A too-large checkpoint fails before replacement.

A sampled sticky withdrawal precedes any model expansion or issuance.
Verify every child anchor, atomically tombstone all registered child files,
including future or retired ones, then tombstone the manifest. If a
write fails, propagate it immediately. Explicit resume can finish the
remaining children; already authenticated tombstones are not rewritten.
No historical payload is restored after withdrawal. No offline proactive
erasure, external rollback proof or distributed transaction.

## Native acceptance

Extend the same real 16-wave IPC control, not another redundant source
fixture. Compare every eligible expanded supervised report with the
independent explicitly handed-off control. Assert one service sample per
refresh, exact head, actual byte accounting, active owner counts, restart
during overlapping windows, immutable retired bytes and resume after
retirement without expansion. Enforce a small budget against a real
issuance and preserve the prior file. Interrupt the second withdrawal
publication, resume, preserve the first tombstone and complete the
remaining one without expanding models. Existing tests and benchmarks
remain in the sole native workflow.

Exact new HEAD CI pending. No full local native execution. No extra
dependency, installer/consumer workflow, model migration, empirical
qualification or infinite protocol; the live bridge remains 16 waves.
