# Observation shared snapshot prefix and compact recovery (R5l)

## Refactoring rules

For each function retain one formal implementation and API. Delete superseded interfaces, aliases, compatibility layers, empty facades and silent fallbacks; migrate callers directly. Do not guess recovery or repeat internal admission checks; propagate errors. Retain input validation, capacity limits, allocation failure handling and ownership contracts. Keep meaningful acceptance and regression tests; remove tests that only exercise a deleted implementation or meaningless empty execution.

## Evidence and scope

R5k PR #78 exact head ab7286a21d87e28b1fb1255a704dd3387c6de368 passed native CI #10 (run 46231998956), 481 tests and six workloads. Every workload performed four full initial journal validations. The 20-person workload still used a 4,104,989-byte recovery checkpoint. See [measured native log metrics](experiments/2026-11-28-llm/native-run-10-observation-admission-metrics.json).

This change keeps the authoritative receipt journal and the existing canonical snapshot/state identity contract. It replaces the private recovery cache format directly; there is no old-format reader, implicit migration or silent full-replay fallback.

## Single ownership and shared prefix

- Each admitted fixed-roster journal is the sole owner of its records, ID lookup, fact heads and immutable roster. The exact-point index owns only its point buckets, which reference admitted records. It does not duplicate fact heads or repeat receipt sequence, predecessor, operation or roster admission. The point profile still rejects scope changes, unsupported layers and invalid point intervals.
- Every active network view shares the same metadata and record-history objects. These private objects are immutable by ownership: updates construct a new prefix and new view mappings; existing state is not mutated. Dirty points use the existing strict materializer. Unchanged points reuse their admitted payload and fingerprints and recompute only the canonical hash with the new prefix. They do not reconstruct and readmit a snapshot.
- A full-prefix snapshot reuses the admitted dataset digest. Tracking state construction decodes its journal only once.
- The network transition implementation consumes admitted state, whether produced by the fixed or temporal tracker or the observation projection. The previous owned-mode switch and redundant summary validation path are deleted. A qualified complete-to-complete comparison still invokes the existing comparison engine. Public input and recovery validation remain intact.

## Recovery cache

Schema: sociolab.observation-stream-cache.v2. Store the network dataset once, plus per-view selected evidence, graph, coverage and population payloads and canonical hashes. Do not serialize each view's duplicate dataset metadata, cutoff and record history.

On authenticated recovery, construct one prefix from the admitted journal and bind every view to it; validate the canonical restored state and individual snapshots at the external boundary. Keep the existing authentication, manifest, runtime identity, capacity, source-packet and atomic publication contracts. A v1 cache is rejected explicitly. To upgrade, stop the owner, explicitly discard the derived cache file, and rebuild from the authoritative receipt files. Do not remove the receipt files. No automatic fallback or converter is retained.

## Acceptance

Migrate the existing index, snapshot-construction, recovery and benchmark tests. Remove the private dual-transition parity test because the two paths no longer exist; existing public tampering rejection and real comparison tests remain.

Require all six workloads to retain R5i/R5j/R5k configuration, correctness fingerprints, work counts and authoritative receipt bytes. The number of fresh-stream snapshot constructions must equal actual materializations, and the compact checkpoint must be smaller than the measured R5k checkpoint for each workload. Retain the initial/append journal admission gates. Record actual timing and sizes, not a projected speedup.

The complete canonical public state hash still processes expanded view data. Full admission of external inputs and dirty-view creation remain intentional. Larger-scale sparse storage and an incrementally hashed state format are separate future work; no production or empirical claim follows from this bounded synthetic benchmark.
