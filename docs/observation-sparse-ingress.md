# R5n — Sparse observation ingress and bounded 100-actor native trial

## Measured baseline

R5m PR #80, exact head 9a25b47985f4f7b1b8927d383625629088c757a2, passed native CI #12 (run 46237415273): 482 tests and six complete benchmarks. See [selected measured log metrics](experiments/2026-11-28-llm/native-run-12-observation-sparse-block-metrics.json). The 20-actor case held 108 live network records, a 320,272-byte final authenticated cache and 137,909,812 ns live wall time, compared to R5l's 1,624 records, 1,844,301 bytes and 488,650,537 ns. The runs used different runner invocations; wall time is exploratory.

## One source representation

The formal source packet is now sociolab.observation-wave-packet.v2. For each actor position in the frozen roster, relation measurements hold one row object with:

- known: sorted, unique, disjoint, nonadjacent half-open target-index runs;
- positive: sorted unique measured-positive target indices contained in those runs.

Known nonpositive targets are measured absence; outside the runs is unknown. Self dyads are excluded. Nonpresent actor status forbids both known outgoing and known incoming observations. The behavior stream keeps its exact ordinal/null array. Blank templates have empty known and positive lists. The protocol roster remains bounded to 200 actors and twenty planned waves; the bridge trial is bounded to 100 actors and eight waves.

The original dense packet encoder and matrix input are deleted. Producers, templates, fictional sample, tests, store, bridge and timeline are migrated directly. The bridge consumes the admitted source rows without dense reconstruction or a second representation. The general journal's point and interval facts and the public partial-panel pair-list instrument are distinct legitimate observation contracts, not compatibility aliases.

## Shared endpoint arithmetic

The existing partial endpoint reporter and observation timeline share one row-bitset comparison implementation. The nine transition counts are intersections and differences of known and positive masks; explicit zeros are known minus positive. Unknown-both is the declared dyad universe minus the union of the known masks. Only measured positive edges are iterated for NetworkX. No dense adjacency matrix or enumerated zero/unknown pairs are built by the observation path. Complete-data estimator admission retains its own scientific and input constraints; no fitting or causal inference occurs here.

## Breaking format and ownership boundary

Replace request and numbered store checkpoint v1 with v2 and recovery cache v3 with v4. Old files and packets fail closed. Do not silently rewrite, discard or reinterpret authoritative receipts. Keep old stores as historical evidence; create a separate newly initialized store using valid v2 packets. No legacy reader, automatic converter or fallback is retained. Because source packet identity changes, authoritative receipt hashes and both derived journal identities change; within the new representation exact live, retry, replay, authenticated recovery and event cursor parity remain mandatory.

## Native acceptance

Run the same six scenarios and add fully observed sparse 50- and 100-actor four-wave workloads. These new cases have 2,450 and 9,900 known directed dyads per wave respectively, with 50 and 100 measured positive edges. The 100-actor case expects 508 live network records, not 39,600 individual relation receipts. Keep 65 checkpoints, 12,000 derived records, bounded line/JSON/cache sizes, single POSIX writer, existing structural edge budgets and authenticated recovery. Do not claim higher production capacity before measured validation.

Measure actual sparse source bytes, number of known runs and positive indices, live/restart/replay timing, peak RSS and checkpoint/receipt sizes. All eight workloads execute the real store, subscriber, retry, recovery and full replay. Require exact known/zero/positive and nine-cell endpoint counts, historical/live event equality, zero unnecessary live serialized snapshot admissions, four initial full journal validations and existing incremental work gates. Compare unchanged semantic and work fields of the six previously measured cases against R5m; do not compare obsolete hashes or require every small JSON fixture to shrink.

Run existing partial-panel transition regressions because the shared arithmetic changed. Migrate existing strict ingress and replay tests, including explicit rejection of v1 packet/store schemas; remove the duplicate baseline benchmark unittest because the native workflow already executes all eight cases. No new compatibility code or empty-run tests.

The next gate after CI is review of measured 50/100-actor performance, then larger profile and sparse incomplete-coverage stress workloads. Thousand-node support is not claimed. External observations, streaming transport, actual consent and empirical qualification remain separate.
