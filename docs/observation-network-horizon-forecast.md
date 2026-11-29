# R6f.3a — Direct multi-horizon network endpoint forecasts

Refs #23. [PR #111](https://github.com/qigao/SocioLab/pull/111), [native CI #50](https://github.com/qigao/SocioLab/actions/runs/46285611383), exact head `155c6a44416209d0a796f2aeafeddda97b362061`, passed 538 methods and twenty workloads. [Retained actual native evidence](experiments/2026-11-28-llm/native-run-50-incremental-forecast-validation.json). Actual work counts at the three live origins (receipt reads, semantic frames, source snapshots, R5 point computations, wave matrices): (13,4,16,4,4), (4,1,4,1,1), (3,1,4,1,1). Unchanged repeat added zero feature work; warm three-fold score read one additional receipt, recomputed zero feature rows and exactly matched offline evaluation. These are work counts, not latency measurements. External source admission #106 remains blocked.

## Explicit target and direct-horizon baseline

This initial network forecast profile targets whether a fixed directed off-diagonal relation is present at a later planned endpoint. It does not predict continuous tie events, community identities, causes, individual decisions or a simulated realized graph. A dyad known absent at the origin is in the formation risk set; one known present is in the dissolution risk set. Unknown origin dyads are explicitly excluded from these declared risk sets and counted separately; unknown future endpoints are not interpreted as absent.

Freeze the actual synthetic observation protocol, the sorted distinct direct horizons (one to three wave gaps), minimum history and common chronological origins. Require at least one historical endpoint pair per horizon and at least two common origins, all with every requested target in the original equal-gap schedule. Each model and target horizon is fixed before any receipts. The planned target is a later, separately committed relation observation of the same declared relation instrument, **not** a second independently authenticated source. No real data admission or prospective timestamp claim. The observation protocol's existing retention and scope rules continue to apply.

Two models share the exact same known-origin risk sets:

- Persistence: predict present with probability zero for an observed absent tie and one for an observed present tie.
- Direct transition frequency: estimate the fraction of observed present target endpoints conditional on each known origin state, pooling all prior endpoint pairs at the requested gap. This is a simple empirical-frequency baseline from the existing canonical bitset transition counts, not a graph-learning engine. Fit each horizon directly; do not multiply a one-step transition matrix or feed simulated future observations into later horizons. No training support in a state stratum means an unavailable probability, not a guessed zero, smoothing prior or fallback.

The existing `_period_report` supplies all nine endpoint counts. Accumulate the counts over the eligible historical pairs, retain unknown-state counts, training endpoint pair count and observed origin risk denominators. Emit only two state-conditioned probabilities per model/horizon, never raw dyad rows or predicted actor identities. A disagreement between relation and behavior actor status at a selected closed endpoint withholds its relation observations. Missing behavior by itself does not establish a relation-status disagreement; the separate relation stream remains the source of directed dyad measurements.

## Exact receipt policy and API

```python
from sociolab.network_horizon_forecast import (
    freeze_network_forecast_plan, issue_network_forecast,
    score_network_forecast, evaluate_network_forecasts,
)

plan = freeze_network_forecast_plan(
    frozen, initial_history_waves=3, horizons=[1, 2],
)
forecast = issue_network_forecast(
    observation_store_path, plan, origin_wave_id="w2",
    history_cursors=closed_history_cursors,
)
score = score_network_forecast(
    observation_store_path, plan, forecast,
    target_cursors=[later_closed_target_1, later_closed_target_2],
)
evaluation = evaluate_network_forecasts(
    observation_store_path, plan, ordered_complete_fold_manifest,
)
```

Each manifest entry contains a saved forecast and its ordered target_cursors list. Use the original stopped-store exclusive replay for this first network-target slice; no new persistent store, writer, scheduler, raw RPC or graph reconstruction. Reuse the closed-point capture shared with existing cross-store forecasts and timeline observation arithmetic.

For this strict baseline, choose the exact registered receipt-deadline checkpoint of each historical and target wave. An operator can commit an advance at that instant when necessary. A checkpoint before closure or after the deadline is not this version; never silently select a later correction. The current actual replayed store head must equal the last historical cursor at issuance. The registered receipt deadline strictly precedes the next wave observation, so the actual origin head cannot include later target packets. At scoring, every selected target cursor is a distinct strictly later commit; retain the original historical pins, metadata hash and issued head. Reproduce the closed-form historical counts/probabilities exactly to verify the saved numeric artifact; no new estimator fitting and no future target used in this reconstruction. Check sticky withdrawal from the entire currently replayed store even when scoring an older saved artifact. Withdrawal blocks issue/score/evaluation, not retroactive erasure of caller-owned artifacts. Reuse identical historical/target wave cursor versions across all planned folds; reject missing or reordered folds. This deliberately conservative exact-deadline profile may abstain when a deadline checkpoint does not exist. Later source corrections do not silently become targets for the original plan.

## Scoring and coverage

For each target horizon, calculate the actual nine-state transition counts from origin and selected later relation endpoint. Observed absent-to-present and present-to-absent count as endpoint formations/dissolutions, not continuous intervening events. For each model and origin-state stratum, Brier loss is the count-weighted squared probability error. Report planned origin-known dyads, known target count, missing target count, missing prediction count, observed scored count, and observed-only error; report the complete-risk-set error only if every required target and prediction is known and the denominator is positive. Empty or unsupported strata have null metrics. The full origin-known risk set excludes unknown-origin dyads by the predeclared estimand, not future-dependent selection.

Pool the complete-risk-set Brier scores across *all* predeclared origins for each horizon, weighted by each origin's planned dyad count. If any origin lacks complete coverage, withhold that model/horizon's primary metric and paired comparison. No overlapping actor/dyad rows treated as IID, probability calibration, confidence interval, automatic winner, transfer or causal claim. Probability estimates here are uncalibrated research baselines; the report explicitly marks calibration and empirical accuracy as unestablished.

## Native acceptance

One substantive actual R5 stopped-store control declares seven waves and three common forecast origins. Two disjoint four-edge directed patterns alternate over twelve possible dyads. Independently specified expected one-gap direct probabilities are 0.5/0 and two-gap probabilities 0/1 for origin absent/present. Expected first-origin one-gap Brier scores are 2/3 for persistence and 1/6 for the direct frequency baseline; two-gap endpoint persistence is exact. The final target has one unknown previously present tie: it is missing target coverage, not dissolution, and withholds the whole two-gap comparison. Issue before the later target commits. Reject pre-closure issuance, backdated issuance, target cursors at/before the origin, forged probability artifact, incomplete manifest and a late correction substituted for its original deadline target. Verify an unsupported historical state stratum stays unavailable, original target version replays unchanged after a late correction, and a later sticky withdrawal stops evaluation. All fixtures are synthetic and aggregate only. One added substantive method, 539 methods and twenty workloads passed [Native CI #53](https://github.com/qigao/SocioLab/actions/runs/46287509514) at exact head `402b31e2edcc0fd4feef5a21b11199e66747c0c8`. [Retained actual native evidence](experiments/2026-11-28-llm/native-run-53-network-horizon-validation.json). No empirical qualification claimed.

## Next R6f.3b

[R6f.3b](observation-network-structural-forecast.md) extends the same direct-horizon target with frozen dyad-history, reciprocal and shared-outgoing-neighbor strata, v2 artifacts and matched coverage. The earlier two-model v1 contract is retained here as the historical design, not a second implementation. Integrate live access using the existing verified consumer's receipt history rather than a second service. Keep direct versus recursively simulated horizons distinct. Community/centrality forecast estimands, drift/error monitoring, online training and calibration require separate explicit qualification.
