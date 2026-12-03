# R6d.3 — Bounded live cross-store alignment consumer

## Verified predecessor

[PR #99](https://github.com/qigao/SocioLab/pull/99) passed [native CI #38](https://github.com/qigao/SocioLab/actions/runs/46267640103) at `7bd10f2eb3ade3116b704b7d4dda318bc2420488`: 529 test methods and twenty workloads. [Retained exact native evidence](experiments/2026-11-28-llm/native-run-38-cross-store-alignment-validation.json).

## Local owner and exact sampled head

The R6d.2 stopped-store replay remains the full reference path. The same private point capture, incident arithmetic, paired-direction table and aggregate report construction serve both reference and live computation. There is no second measurement engine, writer, raw RPC, remote data access contract, persistence format, or new dependency.

A single-threaded CrossStoreAlignmentConsumer lives in an authorized local operator process under the same account as the existing private observation store. Use the original authorized head RPC over IPC (or the explicitly configured mTLS connection) to sample a durably committed receipt. The operator also needs direct private local access to the same store; a remote reader with only head permission cannot use this API to fetch raw observations. The consumer checks the owned private nonsymlink directory and its identity, and private owned regular numbered files before reading. The trusted account and immutable protected files are the existing storage boundary, not a hostile same-UID tamper-resistance guarantee.

The consumer never takes the owner's exclusive writer lock. It reads only immutable numbered checkpoints from the last verified sequence plus one through the sampled head. Reuse the original exact receipt replay and compare the reconstructed head receipt with the service response. Unpublished staging names and later checkpoint names cannot advance the reader. A missing file, mismatched receipt, changed store identity or backwards head fails explicitly. No fallback to an inferred cursor, history reconstruction from aggregate events, or automatic reset. On restart of the consumer, the first refresh verifies the full selected committed prefix. Thereafter it retains the replay state and original endpoint cache in process memory. A restarted service can continue serving the same immutable store. The consumer does not detect an old file rewritten behind its retained state by a noncooperating operator.

## Explicit independent issuance and pins

```python
from sociolab.observation_alignment import CrossStoreAlignmentConsumer

consumer = CrossStoreAlignmentConsumer(path, address, plan, binding)
report = consumer.refresh(dataset, semantic_store, saved_panel,
    cursors=selected_r5_cursors)
```

Use the same frozen actor bijection, clock mapping, point/window and availability constraints as R6d.2. Each issued semantic wave requires one explicit, strictly increasing selected R5 cursor; a caller may pin a consecutive prefix of mapped R5 waves ahead of semantic issuance. For example, pin a closed observation wave while the corresponding semantic wave is still pending, then issue the verified semantic wave later and refresh using the same pins. Existing pins and issued semantic waves cannot be changed or removed from this session. An unpinned cursor passed by an earlier refresh cannot be recovered silently; start an explicit new consumer to perform initial replay if that is required. The caller retains its own semantic panel and explicit issuance control. This is a bounded refresh API, not a service-owned subscription thread, timer, automatic semantic issuance or background worker; an existing change-feed client can trigger refresh on new committed events and the caller can trigger refresh on semantic issuance. It does not change IPC or mTLS schemas or grants.

## Incremental derived computations

The first semantic verification computes the issued waves normally. Subsequent refreshes verify registration and actual supplied journal/sidecar prefix digests; unchanged receipt/plan/prefix identities reuse the original verified wave features. Reuse the same four source-layer snapshots per newly issued semantic wave and cache each adjacent source-period and cross-period by exact wave/cursor identities. One new paired wave computes at most its own source-wave features and newly adjacent comparisons; existing periods remain byte-identical. No previous actor-dependent graph feature or cross-period computation runs for an unchanged refresh. Metadata, hash scans of the semantic prefixes, registration verification, report assembly, and current R5 head retrieval still cost work; this is not constant time in all history sizes. The previous report schema and hashes remain unchanged at identical source versions and the same checked head. Retain bounded in-memory state only for the frozen plan and selected cursors; no new persistent cache file.

The latest sampled R5 withdrawal is sticky and withholds the entire combined report, including old selected waves. Clear cached derived analysis and selected point measurements upon observing it. This is not retroactive erasure of already issued reports, operator-owned source files or authoritative replay state. A report binds the particular head sampled by this refresh, not proof that no later commit or withdrawal exists when it is consumed. Both stores remain synthetic-only; no global atomic combined head, independently attested availability, real population, causal or predictive validity.

## Acceptance

Extend the existing three-person cross-store fixture with a real foreground IPC owner and identical requests, independent observation pinning followed by semantic issuance, exact live/stopped report equality, partial coverage, immutable pins/semantic history and returned-result ownership. Count actual receipt reads, semantic frame computations, source-layer snapshot computations and cross-period computations: initial empty refresh (1,0,0,0); first pinned R5 wave without semantic issuance (4,0,0,0); first semantic issuance (4,1,4,0); second paired wave (7,2,8,1); unchanged refresh stays (7,2,8,1); third paired wave (10,3,12,2); later withdrawal (11,3,12,2) with empty derived cache and withheld output. These are exact cumulative call-count expectations, not measured latency or a throughput SLA. Compare the stopped store again after clean shutdown. No extra test method or workflow; retain 529 planned methods and all twenty original core/IPC/mTLS workloads. [Native CI #39](https://github.com/qigao/SocioLab/actions/runs/46268982220) passed at exact head `8008ada64b115e90e673a1916c74b73a4c8e6558`: 529 methods and all twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-39-live-alignment-validation.json). Actual live cross-store acceptance in this slice is IPC; mTLS transport retains its preceding separate workload gate.

## Next

[R6e.1](observation-aligned-forecast.md) begins a predeclared aligned-source prediction comparison using the existing independent outcome forecasting infrastructure. Do not infer real human motives or causal influence from these synthetic descriptive tables. Cross-store runtime qualification beyond this local profile (including autonomous orchestration and a live mTLS alignment drill) is separate.

[R6f.1](observation-live-forecast.md) extends the existing exact forecast issue API with the already bound live consumer, preserving identical forecast artifacts and the original stopped-store scoring path. No new writer, raw RPC or estimator.
