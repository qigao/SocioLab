# R5o — Bounded large sparse observation trial

Refs #23. [R5n PR #81](https://github.com/qigao/SocioLab/pull/81) at 53d2c05a419085eef5e990769d5a7b36f86b9a8c passed [native CI #15](https://github.com/qigao/SocioLab/actions/runs/46240039299): 488 tests and eight actual workloads. See the [retained measured native metrics](experiments/2026-11-28-llm/native-run-15-observation-sparse-ingress-metrics.json). The 100-actor workload had 9,900 known dyads per wave, 508 live network records, 379,510,371 ns live time and a 1,126,002-byte final authenticated checkpoint. Those are measured runner results, not a production SLA.

## Separate storage and exact-analysis capacity

Expand the canonical relation block/source actor limit and synthetic bridge actor limit to 1,000. Keep the eight-wave, 65-checkpoint, 12,000-derived-record, line and 64 MiB JSON/cache limits. These constraints are cumulative, not a guarantee that all combinations of maxima are accepted. Four fully measured 1,000-actor waves plus the three-receipt benchmark tail require 11,010 network and behavior records together; a larger history or withdrawal can exceed the retained budget and must fail before publication. No automatic truncation, alternate implementation, or imputation.

The existing exact structural graph analysis remains limited to 200 nodes and 2,000 edges. One shared size-budget rule serves the observation timeline and both fixed/temporal trackers. If over budget, complete graph coverage is still complete, but the timeline returns NOT_RUN/structure_node_budget_exceeded (or structure_edge_budget_exceeded), and the tracker returns NOT_RUN/analysis_budget_exceeded. Partial coverage retains its existing incomplete-coverage reasons. Do not produce a community result, centrality ranking or inferred causal finding outside the admitted analysis budget. Endpoint relationship and coverage counts still run on all admitted sparse inputs.

Below the limits, preserve existing canonical reports, hashes, and actual algorithms. The source/store schemas remain v2 and the derived recovery schema remains v4; the authenticated cache binds the implementation/runtime. On update explicitly discard only an obsolete derived cache and replay the authoritative store; no silent fallback, rewrite, or converter.

## Eliminate avoidable scans

The general journal admission now admits a new unique entity declaration without rescanning previously admitted references. The existing declaration uniqueness rule is shared with full entity-state reconstruction. Revisions, retractions and identity changes still require affected reference revalidation. The common snapshot materializer uses one effective entity/identity selection, one resolved actor set per coverage fact, and one selected-evidence ID set for edge validation. No special large-graph materializer or compatibility alias is introduced. Reject oversized comparisons before constructing their graph objects.

## Real workload matrix

Retain the eight R5n workloads and add:

| Case | Actors | Waves | Known dyads/wave | Positive/wave | Unknown/wave | Live network records |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| actor-250 | 250 | 4 | 62,250 | 250 | 0 | 1,258 |
| actor-1000 | 1,000 | 4 | 999,000 | 1,000 | 0 | 5,008 |
| actor-1000-partial | 1,000 | 4 | 3,000 | 1,000 | 996,000 | 5,008 |

The last workload rotates three measured target positions per source actor, with the middle target positive. At each adjacent pair expect 1,000 observed additions, 1,000 observed removals, 1,000 known-zero-to-unknown changes, 1,000 unknown-to-known-zero changes, and 995,000 unknown at both endpoints. The latter are coverage changes, never fabricated edge changes. All behavior values remain explicitly observed until the standard late relation replacement and behavior retraction tail. Complete 1,000-actor waves cover 3,996,000 dyads across four waves without creating individual negative-edge facts.

All eleven workloads must execute the original store, real subscriber, exact retry, clean authenticated restart, three-receipt tail recovery, full bridge replay and offline event catch-up. Check all nine endpoint transition counts, positive/zero/unknown semantics, both graph analysis budget outcomes and source-time expiry. Preserve exact previous eight-case output hashes, work counters and authoritative file sizes. Record measured timings, bytes and peak RSS; no timing thresholds or invented speedup. The fixture test no longer repeats the native replay; its generator determinism and actual resource/coverage bounds are checked directly. Existing regression tests cover the shared admission and analysis budget changes; no new empty-run tests.

R5o CI remains pending. The 1,000-actor workload is a trial target, not qualified throughput or evidence that large-graph centrality/community computation scales. R5p must design qualified large sparse structural algorithms using this measured evidence. Still synthetic, local single writer, fixed roster, closed points, no empirical model or real participant admission.
