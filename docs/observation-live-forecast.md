# R6f.1 — Live forecast issuance from sampled committed observation heads

Refs #23. [PR #109](https://github.com/qigao/SocioLab/pull/109), [native CI #48](https://github.com/qigao/SocioLab/actions/runs/46281162441), exact head `6f520d404a980dc967b4222756f9d9f8894e6d31`, passed 538 methods and twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-48-adaptive-metadata-validation.json). The actual external source retrieval/authorization work in #106 is still blocked; no empirical source admitted. R6f continues the existing synthetic-only engineering profile independently of that blocker.

## One forecast pipeline, two explicit observation access profiles

The R6d.3 live consumer already verifies immutable committed receipts behind a sampled authorized head while the R5 writer is running. R6e.2's forecasts previously required stopped-store replay. Reuse the original consumer, frozen registration, exact point arithmetic, semantic panel verification, source-layer cache, NumPy/sklearn models and independent outcome gates. Factor the live consumer's common sampled-head advance from aggregate report assembly: both the original refresh and the private forecast feature path call this one advance implementation. Both stopped and live profiles use the same selected-point feature-series arithmetic. No new raw measurement API, writer, RPC, forecast engine, persisted state or result schema.

```python
from sociolab.observation_alignment import CrossStoreAlignmentConsumer
from sociolab.semantic_forecast import issue_semantic_forecast

consumer = CrossStoreAlignmentConsumer(
    observation_store_path, service_address, panel_plan, registered_r5_binding,
)
forecast = issue_semantic_forecast(
    origin_dataset, origin_store, panel_plan, issued_history_panel,
    history_outcomes, registered_forecast_plan,
    fold_id="w5", r5_consumer=consumer, r5_cursors=selected_history_cursors,
)
```

Live issuance requires the bound consumer's exact panel plan and cross-store binding and one exact selected R5 cursor per issued semantic wave. The existing r5_path argument remains the explicit stopped-store profile, not a fallback or legacy alias. Never supply both. A caller may reuse a consumer already refreshed with matching historical pins. Issuance consumes only the exact issued prefix; an extra preselected future pin cannot be discarded to issue an earlier forecast. A missing old pin after the consumer has advanced requires an explicit new consumer. Reuse the same caller-owned consumer across chronologically increasing forecast origins. No automatic issuance or persistent pin reconstruction.

The consumer verifies the same authorized service head against immutable local receipts, reads only new checkpoint files after startup, validates the selected closed waves and never takes the writer's exclusive lock. The semantic panel and aligned source snapshots/periods use the existing verified cache. The original offline forecast history reconstruction still checks all outcome receipt gates, reconstructs training rows and labels, and fits every declared candidate on the expanding history. The R5 point series and training matrices are still assembled per issuance; repeated issuance does not refit incrementally or automatically deduplicate a forecast. R6f.2 will address this work explicitly.

## Time, withdrawal and ownership

All original registered clock mapping, history length, source prefix, origin deadline, independent outcome receipt and future-target restrictions remain. Capture the actual sampled service head and its declared receipt instant. If that head is later than the forecast origin, reject issuance even if the selected historical pins themselves are earlier. No backdating. A failed issuance may have advanced the consumer's verified receipt state; this is not a successful issued forecast. Source versions remain immutable; no historical pin replacement.

If the sampled head records sticky withdrawal, clear the consumer's derived cache and selected point measurements and raise before model fitting. This is the same governance barrier as the stopped profile. It is **not** an atomic transaction across R5, semantic and outcome sources or a guarantee that no later withdrawal arrives during or after a fit. The forecast records the sampled committed issuance head exactly; prior returned artifacts remain caller-owned. Live issuance runs on the caller's local operator process, outside the service writer mutex, and may also use its existing explicitly configured mTLS head connection plus same-account local receipt access. Actual new acceptance is IPC; no new live mTLS issuance drill.

Keep existing v5 forecast, score and evaluation artifact schemas. An equal stopped-store prefix and live sampled head produce identical forecast artifacts, including model and feature hashes. Historical scoring/evaluation still uses the existing explicit stopped-store path with saved issuance head and pins, no refitting. There is no online scoring owner, forecast scheduler, external timestamp attestation, real-data prediction or causal claim in this slice.

## Native acceptance

Extend the existing actual R5 known-law forecast test with a mirrored committed store served by a real IPC owner while all source operations occur. Compare all committed cursors and three positive-control future-origin forecast artifacts exactly against the original stopped-store reference, including all registered linear and nonlinear models. Assert initial checkpoint read count (sequence+1), then only four new receipts at the next issuance (one intervening late revision and three wave receipts), then three at the final issuance. The first issued history has four semantic frame computations and sixteen aligned source snapshots; the later issuances add one frame and four source snapshots each. Repeated unchanged issue must not increase these counts; this still fits the original models. Reject mismatched binding, simultaneous access profiles, rewritten pins, a newly sampled future head and current withdrawal before fit. Stop the actual service and score all saved live artifacts against its own exact history and the original reference without refitting. Restart the same store, commit the original withdrawal and check the live barrier. Preserve the existing synthetic controls, native CI workflow and twenty workloads. [Native CI #49](https://github.com/qigao/SocioLab/actions/runs/46284506478) passed at exact head `471d7617e9552ed839b2ac405d9ab2d04f8cf72e`: 538 methods and twenty workloads. [Retained actual native evidence](experiments/2026-11-28-llm/native-run-49-live-forecast-validation.json). No empirical qualification claimed.

## Next R6f.2

[R6f.2](observation-incremental-forecast.md) reuses per-wave point and matrix caches and verifies earlier issuance identities for live scoring; preserves exact outcome revisions, no-refit scoring and withdrawal checks. Distinguish feature reconstruction savings from actual fit work. Qualify live scoring and explicit drift/error evaluation separately. Do not let a new observation retroactively rewrite issued predictions. R6e.4 external-source admission remains blocked independently.
