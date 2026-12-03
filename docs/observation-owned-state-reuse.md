# R5j — Reuse admitted journal and snapshot state

Refs #23 and [R5i scaling benchmark](observation-scaling-benchmark.md). Exact-head [native validation #6](https://github.com/qigao/SocioLab/actions/runs/46230039435) for [PR #76](https://github.com/qigao/SocioLab/pull/76) passed 473 methods and all six synthetic workloads. The [retained native baseline](experiments/2026-11-28-llm/native-run-6-observation-benchmark.json) is reconstructed from the actual job log, including its original result hash.

## Measured motivation

Linux x64, Python 3.12.16, NetworkX 3.7. Wall time for the six live cases was 313, 1345, 3279, 1393, 4082 and 1119 ms respectively (rounded). The 20-actor case spent about 1132 ms in packet projection verification and 920 ms in tracking transition, compared with 57 ms in snapshot materialization and 11 ms in structural community computation. These are nested inclusive measurements, not additive exclusive costs. The full bridge also performs additional source-time probes; its wall time is not an equivalent-work speedup denominator.

The private stream was rebuilding the same admitted EventDataset at each receipt and repeatedly reconstructing serialized NetworkSnapshot objects during verification and no-op or incomplete transitions. Optimize those costs before replacing graph algorithms.

## Change

- Keep the original immutable admitted network EventDataset in the private projection. Replace it only after a successful original importer append. New batches still pass the complete original journal validator. The public bridge still reconstructs from its serialized journal.
- Reuse snapshot values created by the original strict materializer/rebinder inside the private stream. Independent packet value, coverage, zero, eligibility and ordinal comparisons still run for every registered wave at every receipt. The shared summary no longer reconstructs an already validated snapshot a second time.
- Preserve the general/public transition path with serialized snapshot admission. In the owned path compare the existing canonical fingerprints, completeness and hashes without reconstructing snapshots for unchanged or incomplete comparisons. For a qualified complete-to-complete comparison use the original validated snapshot objects and original analysis engine.
- Authenticated restart is still a serialized boundary: authenticate the manifest/cache, admit restored journals, validate each restored snapshot and recompute its fingerprints once before owned use, rebuild indexes, and check against original packets. No caller-supplied arbitrary snapshot or journal can opt into owned mode through a public API.
- No change to event semantics, canonical state hashes, receipt/cursor formats, store publication, recovery limits, graph model, or dependencies. Full replay remains the correctness oracle.

## Verification

Four added tests: actual zero redundant serialized snapshot admissions during a fresh four-wave stream, exact unchanged admitted dataset identity, complete-to-complete comparison parity plus public forged-state rejection, and authenticated restore admission once per view. Extend the existing six-case benchmark with direct serialized snapshot-admission call counts. Compare all six configurations, correctness fingerprints and work counters against the exact archived baseline. The fresh live path should perform zero serialized readmissions for these workloads, and 4 + 2 × waves original full journal validations (two empty envelopes, two initial entity journals, one network and one behavior journal per closed wave). The clean authenticated restart should admit each current snapshot once. Expected total: 477 tests and six actual benchmark cases. New CI pending; no new runtime numbers are claimed.

## Limits

The fresh live stream avoids redundant admission, not validation of new records or snapshot creation. Full-prefix validation on actual journal append and full canonical serialization/hash of changed states and snapshots remain. Retain the existing synthetic-only, fixed-cohort, 20-actor, eight-wave, 65-checkpoint and 12,000-derived-record bounds. Wall time across runner invocations is exploratory, not a controlled hardware SLA; deterministic work-count and correctness gates are mandatory. Next: measure remaining serialization/import costs and introduce an incremental admission or more compact representation only with an independently verified exact replay contract.
