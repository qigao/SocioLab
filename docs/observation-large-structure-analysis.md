# R5p — Bounded large sparse structural analysis

## Verified predecessor

[PR #82](https://github.com/qigao/SocioLab/pull/82), exact head fd2c99546a85906e149bd64be2ae979788d52de4, passed [native CI #16](https://github.com/qigao/SocioLab/actions/runs/46241069864): 488 tests and all eleven workloads. The [retained measured metrics](experiments/2026-11-28-llm/native-run-16-observation-large-sparse-metrics.json) record 1,000-actor complete and partial observation cases, including 5,008 live derived network records in each case. Complete observations took 2.755 seconds live and 30.787 seconds for full replay; partial observations took 2.586 and 30.019 seconds respectively. These runs explicitly withheld large exact graph analyses. They are not evidence of qualified thousand-node community detection.

## One analysis implementation with separate budgets

Use the original canonical NetworkX community report (directed unweighted Louvain, fixed seed 0 and resolution 1) and original exact normalized unweighted betweenness. No alternative implementation, approximation, or silent fallback. Closed, on-time complete relation coverage and absence of cross-source actor-status disagreement remain mandatory. Missing behavior by itself does not invalidate complete relation observations. Partial coverage, external observations and withdrawal retain their established restrictions.

For timeline community/component analysis, admit at most 1,000 nodes and 2,000 positive edges. Exact betweenness additionally requires N × (N + E) <= 2,000,000. This is a conservative traversal-work admission estimate, not an elapsed-time prediction. Beyond the centrality budget, keep the valid partition, modularity, component and lineage result; return centrality_status NOT_RUN, explicit reason and null values. Adjacent maximum-betweenness set comparisons require both exact endpoint computations. A measured zero and an unexecuted measurement are different.

The general fixed/temporal snapshot comparison still has the 200-node/2,000-edge whole-analysis budget, because that API includes full per-node reachability and other operations. The observation timeline does not invoke the comprehensive comparison simply to obtain aggregate component counts.

## Remove unnecessary work

Extract the shared component structure builder from the existing structural change implementation. The original full comparison uses it plus its requested reachability computation; the timeline uses components only. Replace Cartesian pairwise community intersections with a member-to-community index and a sparse overlap graph. Insert nonempty overlaps in the same sorted order and keep the original NetworkX maximum-weight matching, overlap weights, tie semantics and descriptive display IDs. Each common observable actor contributes to exactly one overlap. This eliminates the Cartesian intersection construction cost; matching itself remains potentially expensive. No claim of a new asymptotic bound on matching or dynamic Louvain/Brandes is made.

The process-local timeline cache continues to reuse unchanged wave and adjacent-pair results. This is incremental scheduling of existing exact algorithms, not an incremental community partition or betweenness algorithm for changed topology. Those algorithms remain future work.

## Native acceptance

Use the existing native workflow and the eleven R5o workload definitions. Add one 1,000-node complete two-positive-edges-per-source workload. The resulting twelve real workloads must preserve all original receipt, source-time, recovery, subscription, relation, ordinal and coverage contracts within the new schema.

| Large case | Community/lineage | Exact betweenness | Work estimate |
| --- | --- | --- | ---: |
| 250 nodes, 250 edges | Run | Run | 125,000 |
| 1,000 nodes, 1,000 edges | Run | Run | 2,000,000 |
| 1,000 nodes, 2,000 edges | Run | NOT_RUN | 3,000,000 |
| 1,000 nodes, partial coverage | NOT_RUN | NOT_RUN | Not admitted |

For each complete directed rotation graph, verify component counts and actor membership accounting. For the single-edge rotation case, use the independently known normalized betweenness of a directed cycle of length L: (L-1)(L-2)/(2(N-1)(N-2)). The graph has gcd(N, shift) disjoint equal cycles. Check exact values within numerical tolerance, not approximate estimates. Check actual function-call counts for community, component, lineage and betweenness computations; measure inclusive elapsed times. Ensure the two-edge case has unavailable centrality values, not zeros or substitute estimates. Keep the existing exact replay and resource gates. Compare unchanged R5o semantic fields, work counters and source encoding sizes; new report identities/byte counts are intentional changes.

Extend the existing timeline budget regression and exercise existing direct community and descriptive comparison tests. One additional focused thousand-member lineage test verifies exact split/merge overlap accounting and matching weight. No installer/consumer, empty smoke or alternate-algorithm tests. Expected 505 test methods, plus twelve complete workload runs. Results remain pending native CI; no timing or thousand-node analysis performance claim until measured.

## Format boundary

Timeline and advance report v2 replace v1. Numbered observation checkpoint v3 and receipt v2 replace old report-bearing persistence/output schemas, with authenticated cache v5. Source packet and request remain v2. Prior authoritative stores remain historical evidence; create a separate store and explicitly replay valid source requests if new analysis is needed. Old stores/caches are rejected; no automatic migration or history rewriting. Receipt hashes, derived graph/journal provenance and cursor hashes therefore change across the new schema, with exact parity required between live/retry/replay/recovery in the new implementation.

The scope remains synthetic closed-point observations, local single writer, aggregate reports only, no external observation admission, causal interpretation, participant ranking or empirical model qualification. Next: separate long-running analysis scheduling from ingestion and expose bounded real-time change delivery over a formal service transport after measured acceptance.
