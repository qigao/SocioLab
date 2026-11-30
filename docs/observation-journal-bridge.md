# R5d: Versioned observation journal and original tracking bridge

Refs #23 and [R5c receipt store](observation-receipt-store.md).
[Receipt Store CI #1](https://github.com/qigao/SocioLab/actions/runs/46224514419) passed all 341 methods at `52f732358e6dcaceeba5435414f32291b268da57`, including the actual eight-packet plus advance example and nine exact retries after restart. Preserve the exact [native store receipt](experiments/2026-11-28-llm/native-run-1-observation-store.json), checkpoint hash `sha256:872e5a2845e0fab526714940190fc3ca73448548f747222b1e2bbc34ce2b97a1`, artifact 15295870331.

## Scope and connection to existing engines

The new read-only bridge replays the original local immutable synthetic observation store under its existing lock. It invokes the original EventDataset importer, fixed-view network tracking engine and explicit source-time temporal tracking engine. It does not create another graph implementation, overwrite the store, accept external observations, run a continuous wall-clock service, or export actual participant records.

The current bridge is bounded to at most 1,000 actors, sixteen planned waves (the minimum of the raw protocol's twenty-wave limit and the fixed tracking registration's sixteen-view limit), 65 store checkpoints (initial plus 64 operations) and 12,000 combined derived journal records. Earlier native evidence used the original eight-wave limit; [R6f.6b](observation-network-long-lifecycle.md) exercises the expanded sixteen-wave scope with a four-actor cohort, not the Cartesian product of maximum actors and waves. Wave gaps must be at least two UTC microseconds for the explicit point-expiry test. The original store and timeline retain their existing supported sizes and are not changed. These bounds are local computational budgets for full replay, not scientifically established sample requirements.

## Derived observations and coverage

Keep separate relation and ordinal-behavior EventDatasets with matching UTC source clock and distinct dataset identities. The registered roster is represented by immutable person entities in both journals. For a **closed** wave, project fixed registered cohort eligibility (not physical presence) at the declared observation time, and derive its relation coverage from the original on-time packet counts and available cross-source actor-status agreement.

| Source evidence | Derived fact |
| --- | --- |
| Fixed registered roster | entity.observed, plus point-scoped membership.observed in relation journal |
| Explicit measured directed 0 or 1 | relation.observed, same dyad and exact value |
| Unknown/omitted dyad | No asserted dyad; coverage incomplete |
| Relation coverage | complete only for every registered actor present, every dyad known, and no available actor-status conflict; otherwise partial if any dyads known, unobserved if none |
| Independently measured ordinal level | actor.attribute.observed in separate behavior journal |
| Unknown/late measurement | No asserted value |

The original membership/coverage schema needs intervals, so use the half-open interval [observation time, observation time + one microsecond), exactly one discrete clock instant. Relation and behavior observations are instantaneous with null valid_interval. No relation.changed or membership.changed is invented; a wave endpoint is not evidence of continuous state during the interval until the next wave. The cohort eligibility record is a derived registration declaration and does not override the packet's participation status. A known zero remains a source assertion and selected evidence, not a graph edge.

Only after the wave closes can its on-time effective packet be projected. Pending waves do not leak their data into earlier derived checkpoints. Use the original source-system identity for measurement facts and a reserved noncolliding bridge system for derived membership/coverage/identity facts. Retain packet hashes as evidence and stable fact IDs by wave and dyad/actor. Derived journal receipt time is the actual declared store operation instant at which the bridge projection becomes available, **not the original packet receipt time or proof of historical availability at the source deadline**.

## Versions and tracking

For every verified store checkpoint, compute the desired point facts. Diff them against the original journal's exact current fact heads, append genuinely changed assertions/revisions/retractions via the original importer, and preserve all previously appended records. Derived revisions reference the exact predecessor record. A late revision invalidates previously projected on-time evidence; a retracted packet cannot become a zero graph. Sticky withdrawal removes all active measurement and wave eligibility/coverage facts from the current projection (retained entity declarations are not measurements). Historical checkpoints and original request files remain, not an erasure or actual consent-withdrawal implementation.

Use the actual `initialize_network_tracking` and `apply_network_tracking_batch` with one registered state view per planned wave. On every store checkpoint independently compare materialized edges, known positive and explicit-zero dyads, behavior values, coverage status and registered cohort with the effective original packet contents. A discrepancy fails replay. Preserve the existing engine's graph, population, coverage and evidence fingerprints and transition flags. A graph fingerprint change caused by withdrawal or lost coverage is not proof of observed tie removal. Retain original engine comparison status/reason and aggregate relation/community metrics only when the original complete-coverage gate actually allows a comparison.

At the final verified receipt prefix, use the actual `initialize_temporal_tracking` and `advance_temporal_tracking` in two independent traversals:
1. Visit every planned exact observation instant and one microsecond later (including future unclosed points, which remain unknown). Verify no relation or membership evidence persists after the point and no source-time operation appends receipts.
2. Visit adjacent closed planned observation points directly in order. Never skip a partial/missing wave. For complete comparisons actually performed by the existing engine, verify observed relation additions/removals, partition stability and split/merge counts against the original R5b endpoint report. Incomplete adjacent comparisons stay withheld. These endpoint comparisons are not inferred continuous transmission or events between observations.

Return only aggregate checkpoint and journal fingerprints, derived record counts, coverage, original tracking transition flags and aggregate community comparison results. Do not output either private raw journal or actor identities. Explicitly identify synthetic read-only scope, no authenticated source times, no model fit/forecast/causal qualification, and no public-release authorization.

## CLI

```bash
PYTHONPATH=src python -m sociolab observation bridge private-store > private-bridge-report.json
```

The bridge validates the entire existing local store, reconstructs its derived journals and tracker states in memory, and returns the aggregate result. It holds the store's lock for replay; it does not persist a second tracker, stream a live wall clock, or admit actual observations. This is the bounded integration gate before a future incremental service, not an always-on deployment.

## Validation

Twelve new bridge tests plus 341 preceding (353 methods), and 54 existing fixed/temporal tracker and store methods (407 planned total). Exercise actual original engine calls, exact prior store archive, separate source and receipt semantics, on-time closed and open waves, explicit zeros, partial coverage, point expiry, adjacent complete community comparisons, late revisions, behavior retraction, sticky withdrawal, actor-status disagreement, size guards and CLI. The workflow also runs the actual previously persisted fictional example through the bridge: ten checkpoints, known dyad counts [12,11,12,12], known behavior counts [4,3,4,4], only the third-to-fourth adjacent structural comparison eligible. Verify all four post-point probes are unknown and the original stored checkpoint fingerprint is unchanged. Native CI pending. No new default dependency, installer/consumer test, participant or corpus download, real data admission or new estimator claims.

Next: inspect the actual integration evidence and measure replay cost. Introduce a bounded incremental derived-state cache or streaming adapter only with exact replay/consistency tests; preserve separate receipt and source-time semantics. Real study authorization, privacy and retention governance, explicit language/activity measurements and independent semantic review remain distinct gates.
