# R6e.1 — Predeclared aligned-source feature and independent outcome validation

## Verified predecessor

[PR #100](https://github.com/qigao/SocioLab/pull/100) passed [native CI #39](https://github.com/qigao/SocioLab/actions/runs/46268982220) at `8008ada64b115e90e673a1916c74b73a4c8e6558`: 529 methods and twenty workloads, including actual live IPC alignment and exact incremental work-count gates. [Retained native evidence](experiments/2026-11-28-llm/native-run-39-live-alignment-validation.json).

## Research question

Does one predeclared independently measured relation/event layer add out-of-time predictive information about a separately observed ordinal task outcome, beyond own history, selected language and co-participation features? Keep the original independent outcome journal, issued semantic waves, registered action, expanding past-only folds, exact target ancestry and receipt controls, NumPy least-squares fit and no-refit scoring. No replacement predictor, extra store, dependency or automatic model selection.

A registration may explicitly select one aligned source layer (cooperation, trust, communication or conflict), with the original mandatory cooperation/trust direction declarations. None means that the research comparison does not request an independent source feature; it is not a missing-data fallback. The selected feature uses the existing R6d.1 aligned source series at the exact issued wave prefixes, retaining its own native cohort, exposure, coverage and measurement unit. Cooperation/trust are positive neighbor counts at window start; communication/conflict are separately coded outgoing event counts over the window. Do not derive these features from language, sum incompatible units or infer social motives. No real observation admission. The source feature is fixed before fitting; the forecast plan hash binds it and the model columns.

## Model comparisons

| Model | Frozen predictors |
| --- | --- |
| persistence | own last observed outcome |
| own_lag_ols | intercept, own outcome |
| language_ols | preceding + selected topic expression count |
| language_network_ols | preceding + coattendance neighbors |
| source_ols (selected source only) | intercept, own outcome, aligned source value |
| language_network_source_ols (selected source only) | intercept, own outcome, selected topic expression count, coattendance neighbors, aligned source value |

The two additional models use the same actual outcome rows and folds. The primary loss remains clipped pooled MAE across all planned folds; retain raw MAE and pooled RMSE. Compare source against own-lag, augmented against language/network, and augmented against source alone. Missing required features, insufficient rows or rank-deficient designs remain NOT_ESTIMABLE. No row dropping, inferred zero or replacement prediction; incomplete-fold model metrics and comparisons remain unavailable.

The verified aligned-source result hash is included in the forecast input, alongside feature matrix and label hashes; replay at scoring must reproduce it before evaluating saved predictions. No fitting at score time. Plan/artifact/score/evaluation v2 replace their previous schemas, with no legacy decoder. The original four model definitions and source-free numerical results remain unchanged. The private prediction artifact is not a calibrated probability, independent attestation, or evidence of causation.

## API

```python
study = freeze_semantic_forecast_plan(
    dataset, store, panel_plan, initial_outcomes,
    outcome_source=declared_independent_outcome,
    action="support", initial_history_waves=4,
    source_feature={
        "layer": "cooperation",
        "state_directions": {"cooperation": True, "trust": False},
    },
)
```

Use the existing issue, score and evaluate functions without a new predictor API. The registered panel history and separate later target prefixes remain mandatory.

## Native acceptance

Extend the original known-law controls with actual source-coded, directed cooperation point observations and their complete coverage. The source pattern is independently declared, not inferred from support or attendance. The four invented actors and six origin waves retain their original language and attendance patterns. Add two controls with the outcome law y(t+1)=y(t)+1+2L(t)+N(t)+cC(t), where c is fixed at 0 or 2. Generate the separate outcome journal from the predeclared fixture patterns, not from fitted features. Fit on preceding transitions and issue three predictions before the three target receipt batches. In the positive case the full model must recover all five coefficients and near-zero held-out error; the original language/network model must have greater than 0.1 raw MAE. In the zero-source-effect case both full and original models must recover the known outcome law, with no claimed additional benefit. These are designed arithmetic controls, not blinded empirical tests.

Extend the existing missing-feature regression to require explicit unavailable source models, retain persistence, verify source result hash replay, reject invalid layer/direction declarations, and score without refitting. Preserve the original receipt-leakage and rewritten-history regressions, existing CI workflow and twenty original service/core workloads. [Native CI #40](https://github.com/qigao/SocioLab/actions/runs/46270206352) passed at exact head `7c76e1ed589725cc95c97f0c04b024ddb04b6350`: 530 methods and all twenty workloads. [Actual positive/negative control evidence](experiments/2026-11-28-llm/native-run-40-aligned-forecast-validation.json). No empirical accuracy or probability calibration claimed.

## Next R6e.2

[R6e.2](observation-cursor-forecast.md) binds the selected R5 closed observation cursor features to the same frozen independent outcome forecast, using explicit cross-store identity/clock/availability and withdrawal control. Keep the selected historical feature versions fixed and reject future receipts. Separately qualify actual out-of-time prediction with admitted independently collected data, a predeclared estimand, uncertainty and appropriate scoring/calibration. No synthetic control can qualify a real population.
