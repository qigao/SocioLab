# R6e.2 — Exact historical R5 point features in independent outcome forecasts

## Verified predecessor

[PR #101](https://github.com/qigao/SocioLab/pull/101) passed [native CI #40](https://github.com/qigao/SocioLab/actions/runs/46270206352) at `7c76e1ed589725cc95c97f0c04b024ddb04b6350`: 530 methods and twenty workloads. [Retained native control evidence](experiments/2026-11-28-llm/native-run-40-aligned-forecast-validation.json). Across twelve held-out actor predictions per authored control, the positive cooperation signal case yielded raw pooled MAE 1.1760083595461215 for the prior language/network model and 7.253457094217689e-15 with the added source feature. The zero-effect case yielded 1.3618735768735254e-14 and 1.3026616822268503e-14, respectively. These are numerical checks of designed synthetic laws, not independent empirical accuracy.

## Frozen feature contract

Select one R5 point measure before fitting: ordinal_behavior, incoming_degree or outgoing_degree. Bind the verified frozen synthetic R5 protocol, complete actor bijection, exact point/window clock mapping, consecutive planned waves and declared direction policy using the existing R6d.2 binding. If a separate R6d.1 source-layer feature is also selected, its state directions must agree. Reject outcome source systems equal to either R5 measurement system. R5 registration must precede or equal semantic registration; the declared clock mapping must place each target measurement strictly after its forecast origin. None is an explicit decision not to request an R5 feature, not a missing-feature fallback.

Ordinal observations use the selected packet's existing coverage semantics. Incident degree counts use the original R6b bitset gains/losses against an arithmetic zero-positive reference with identical known masks; unknown incident dyads remain unknown. This reference is not an observation or an imputation. A cross-source actor-status conflict withholds the entire selected point's R5 feature. Reorder private values through the explicit identity bijection. The existing forecast's matrix and feature hashes bind these values. No new raw RPC or graph solver.

## Exact issuance and scoring

The first profile operates on the stopped, exclusively available R5 store. Reuse the original offline replay/capture path: read and verify the complete numbered checkpoint history once per forecast or score. The registered binding and one exact selected cursor per issued semantic wave determine the historical feature series. At issuance, the actual replayed R5 head must be available no later than the forecast origin. Bind this head, its declared availability, selected cursors, selected point metadata digest and feature-series digest. At scoring, replay the original issuance head and original selected cursors, even when later receipts exist. The saved feature evidence must reproduce exactly before scoring. A later correction cannot silently rewrite issued predictors. Across folds, retain the exact earlier cursor prefix and nondecreasing issuance-head sequence, alongside the existing issued semantic-wave and outcome-prefix gates.

Any sticky withdrawal in the currently replayed R5 history requires governance review before an R5-enabled forecast, score or evaluation; no fallback to an easier model. This is the existing synthetic governance boundary, not retroactive erasure of prior artifacts. A selected historical receipt is not independently attested or proof of actual issuance. No live forecast owner, atomic cross-store read, automated predictor or newly persisted feature cache.

## Matched models

Use existing NumPy least-squares fit, private forecast artifact, separate future outcome journal, saved-prediction verification without refitting, and pooled MAE/RMSE scoring.

- Existing four baseline models and R6e.1 source models retain their definitions.
- r5_ols: intercept, own outcome, one registered R5 point value.
- language_network_r5_ols: original language/network columns plus that R5 point value.
- language_network_source_r5_ols: when both independent source and R5 features were registered, the full nested comparison.

Missing measurements, insufficient rows and rank deficiency yield explicit NOT_ESTIMABLE. No row dropping or silent replacement predictions. Complete planned-fold coverage is required for pooled comparisons. Plan/artifact/score/evaluation v3 replace v2; no historical decoder.

## API

```python
study = freeze_semantic_forecast_plan(
    dataset, store, panel_plan, initial_outcomes,
    outcome_source=declared_independent_outcome,
    action="support", initial_history_waves=4,
    source_feature=registered_source_feature,
    r5_feature={
        "frozen": frozen,
        "binding": explicit_cross_store_binding,
        "measure": "outgoing_degree",
    },
)
forecast = issue_semantic_forecast(
    origin_dataset, origin_store, panel_plan, issued_history_panel,
    history_outcomes, study, fold_id="w5",
    r5_path=observation_store_path, r5_cursors=selected_history_cursors,
)
score = score_semantic_forecast(
    later_dataset, later_store, panel_plan, issued_history_panel,
    later_outcomes, study, forecast, target_cutoff=target_receipt_cutoff,
    r5_path=observation_store_path,
)
```

The evaluation API receives the same R5 path and the existing ordered fold manifest. Selected cursors and issuance heads are taken from saved forecasts, not replaced by a new caller selection during scoring.

## Native acceptance

One substantive additional known-law test commits actual synthetic R5 relation and ordinal packets across six feature waves and separate outcome batches across seven waves. Explicit nonidentity actor mapping; the independent relation pattern is not derived from language, attendance or cooperation features. Positive and negative laws use y(t+1)=y(t)+1+2L(t)+N(t)+C(t)+cR(t), with c=0 or 2 fixed before fitting. Fit on prior transitions, issue each of three folds before providing the corresponding target. Verify six full-model coefficients, complete twelve-forecast coverage and near-zero raw MAE; require a positive-case error for the model without R5, and no improvement claim in the zero-effect case.

Check incoming-degree and ordinal feature hashes against independent hand-specified values. A genuinely committed late relation revision makes the affected alternative feature unavailable; original pins still score exactly. Reject a current head later than the issuance origin, a forged issuance head, rewritten earlier R5 pins across folds, nonseparate outcome source and current withdrawal. No refitting at score/evaluate time. Preserve all original tests and twenty workloads in the existing workflow. [Native CI #41](https://github.com/qigao/SocioLab/actions/runs/46271532388) passed at exact head `18c7c51b3e7640e696a22f30b9f04df5d0fd85d0`: 531 methods and twenty workloads. [Actual R5 forecast control evidence](experiments/2026-11-28-llm/native-run-41-cursor-forecast-validation.json). No empirical qualification claimed.

## Next

[R6e.3a](observation-regularized-forecast.md) compares predeclared regularized models on held-out origins using the same independent target journal, fixed feature versions and missingness rules. R6e.3b follows with nonlinear candidates. Add probability forecasts only with an explicit probabilistic estimand and appropriate calibration evaluation. Actual admitted real-world outcomes, empirical predictive performance and causal validity remain unqualified.

[R6f.1](observation-live-forecast.md) extends the existing exact forecast issue API with the already bound live consumer, preserving identical forecast artifacts and the original stopped-store scoring path. No new writer, raw RPC or estimator.
