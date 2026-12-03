# R6f.2 — Incremental forecast feature assembly and live scoring

Refs #23. [PR #110](https://github.com/qigao/SocioLab/pull/110), [native CI #49](https://github.com/qigao/SocioLab/actions/runs/46284506478), exact head `471d7617e9552ed839b2ac405d9ab2d04f8cf72e`, passed 538 methods and twenty workloads. [Retained actual native evidence](experiments/2026-11-28-llm/native-run-49-live-forecast-validation.json). Empirical admission #106 remains blocked independently.

## One bounded consumer and forecast pipeline

Reuse the original single-threaded CrossStoreAlignmentConsumer and the v5 forecast plan/artifact/score/evaluation contracts. No new engine, owner, raw RPC, background thread, storage, dependency or model. Both access profiles use the same point and matrix arithmetic. The live consumer retains small verified cursor/as-of pairs for each exactly replayed commit, bounded by the existing store request limit. This permits independent checking of an earlier issuance head while sampling the current service head. Commit identities are not private raw measurement rows, external issuance attestations, or evidence that an artifact was actually generated at its claimed time.

The existing private analysis cache gains one R5 point entry and one forecast-matrix entry per planned semantic wave. The point signature binds its exact selected cursor and measure, within the consumer's frozen identity/clock binding. The matrix signature binds the frozen forecast plan, issued wave hash, selected source/R5 numeric values and the actually resolved own outcome values at the requested history cutoff. Identical candidate feature columns share their wave matrix. The cache retains one value version per key, not a growing collection of historical revisions or arbitrary alternative forecast plans. A changed outcome value invalidates its affected wave's matrix without recomputing the pinned point/semantic/source features. Outcome receipt versions and label/evidence hashes remain reconstructed and verified on each call. An earlier score still uses the original history cutoff; its numeric rows cannot silently use later corrected values. Artifacts do not alias cached receipt identities.

Reassemble full ordered training arrays and labels and hash the original feature matrices every time; model fitting remains the existing complete expanding-history fit, not partial_fit or approximate incremental training. Cache lookup, copies, outcome resolution and prefix verification still require work. No latency or throughput SLA.

## Score while the R5 writer remains active

```python
score = score_semantic_forecast(
    dataset, store, panel_plan, original_issued_panel,
    later_outcomes, registered_forecast_plan, saved_forecast,
    target_cutoff=selected_target_receipt_cutoff, r5_consumer=consumer,
)
evaluation = evaluate_semantic_forecasts(
    dataset, store, panel_plan, later_outcomes, registered_forecast_plan,
    ordered_saved_fold_manifest, r5_consumer=consumer,
)
```

The stopped-store path remains an explicit mutually exclusive profile. A live score verifies the saved panel and exact original R5 pins and historical issuance checkpoint against locally replayed history. A historical score must be a prefix of any newer verified panel/pins already retained by the consumer; it must not regress or replace them. Sample the current authorized head and replay its new tail. The historical issuance deadline applies to the saved issuance head, not the newer governance head observed while scoring. If a later withdrawal is observed, clear derived feature caches and selected point measurements and withhold score/evaluation before any further model work. Prior caller-owned artifacts are not retroactively erased. No refit and no estimator deserialization: validate saved numeric predictions using the same original scoring routine and explicit target receipt cutoff.

Use the already pinned consumer for full multi-fold evaluation. A fresh consumer can replay and score a single historical forecast; for a complete study, pin all required waves through an explicit refresh before advancing past their cursors, or reuse the issuing consumer. Previously passed, unpinned cursors cannot be reconstructed silently by a warm consumer. The caller still supplies the full registered fold manifest, exact historical issued panels, independent outcome journal and selected target cutoffs. A multi-fold evaluation samples the service separately at each fold; no global atomic snapshot or promise that no withdrawal arrives after a sample. Same account/local immutable receipt trust boundary as R6f.1. No change to remote IPC/mTLS grants.

## Native acceptance

Extend the existing real IPC/stopped mirror R5 control. For the three forecast origins, verify cumulative per-origin receipt/frame/source-snapshot/point/matrix work (13,4,16,4,4), (4,1,4,1,1), (3,1,4,1,1). An unchanged second issuance must add zero to those counts, but still fits models. A genuine independent historical outcome correction must recompute exactly one affected wave matrix, no R5 point; compare its full forecast with stopped replay and restore the original version. After a new committed governance head beyond the last origin, score all three historical folds with the still-running owner and the issuing consumer: one new receipt read and zero feature recomputations, all v5 evaluation artifacts equal stopped replay. No fit calls. Reject forged issuance identity; verify fresh-consumer historical score, no pin/semantic rewind, artifact ownership, current withdrawal refusal and cleared derived caches. Retain all prior native test methods and twenty workloads. Log actual work counts and evaluation hash for subsequent evidence extraction. These numbers are acceptance assertions, not elapsed-time measurements. [Native CI #50](https://github.com/qigao/SocioLab/actions/runs/46285611383) passed at exact head `155c6a44416209d0a796f2aeafeddda97b362061`: 538 methods and twenty workloads. [Retained actual native evidence](experiments/2026-11-28-llm/native-run-50-incremental-forecast-validation.json). No empirical qualification claimed.

## Next R6f.3

[R6f.3a](observation-network-horizon-forecast.md) defines a frozen direct multi-horizon network endpoint estimand with separately committed future relation observations, known/unknown coverage, persistence and direct transition-frequency baselines. Use the existing exact receipt and no-refit evaluation contracts. Avoid mixing an iterated model's simulated future state with actually observed predictors. Keep R6f.4 error/drift monitoring and R6f.5 model updates separate.
