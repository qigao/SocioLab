# R6e.3a — Predeclared matched regularized forecast comparison

## Verified predecessor

[PR #102](https://github.com/qigao/SocioLab/pull/102) passed [native CI #41](https://github.com/qigao/SocioLab/actions/runs/46271532388) at exact head `18c7c51b3e7640e696a22f30b9f04df5d0fd85d0`: 531 methods and twenty workloads. [Actual native control evidence](experiments/2026-11-28-llm/native-run-41-cursor-forecast-validation.json). Positive R5 signal raw pooled MAE without/with the R5 feature was 1.0006666037454697 / 5.477100254817439e-14; zero-effect control was 9.917992353318065e-15 / 1.805962786723588e-14. Each control contains twelve future actor predictions. These designed synthetic laws qualify arithmetic, not empirical accuracy.

## Scope

Extend the one existing independent-outcome forecast pipeline, not a parallel predictor. Keep the frozen cohort and outcome journal, exact semantic and R5 cursor/issuance bindings, future target ancestry, no-refit scoring, and complete planned-fold coverage. The question is whether regularization changes out-of-time error for an identical set of predictors. A caller explicitly registers any subset of the three supported regularized algorithms before fitting. The baseline is the widest original OLS feature bundle selected by the frozen source/R5 configuration. All candidate feature columns and their training and origin matrix hashes must equal that baseline's; no feature selection, automatic tuning, missing-value imputation, fallback or row dropping.

## Frozen algorithm policies

| Candidate | Upstream estimator | Fixed parameters |
| --- | --- | --- |
| Ridge | sklearn.linear_model.Ridge | alpha=1, solver=svd |
| Lasso | sklearn.linear_model.Lasso | alpha=0.1, max_iter=10000, tol=1e-8, selection=cyclic |
| Elastic Net | sklearn.linear_model.ElasticNet | alpha=0.1, l1_ratio=0.5, max_iter=10000, tol=1e-8, selection=cyclic |

All fit an unpenalized intercept. StandardScaler is fitted only to the nonintercept training columns; origin and future observations never participate in scaling or model fitting. Penalty settings are explicit engineering choices for this profile, not optimized scientific hyperparameters. Require more training rows than columns, and all required historical and origin measurements. Unlike OLS, regularized candidates may fit a rank-deficient design: the original OLS result remains unavailable rather than silently substituting a candidate. Propagate nonconvergence and nonfinite fit failures. Use the existing optional `network-prediction` dependency (scikit-learn==1.9.1); no new mandatory package. The existing native workflow installs that version for actual candidate acceptance. Record sklearn and scipy runtime versions when the plan includes candidates.

Convert upstream fitted standardized coefficients to an affine predictor in the original feature units; persist only finite numeric coefficients and the existing numeric prediction artifact, not pickle or an estimator executable. Apply the same bounded output rule as OLS. Score by exact feature/receipt replay and multiplication using the saved coefficients without refitting or fitting a scaler. The declared coefficients and hashes provide consistency, not external training authentication. Rank, singular values and condition number fields are null for these candidates, not OLS diagnostics. Unavailable candidates retain explicit missing-feature or insufficient-row reasons. The full-plan metric and candidate-minus-matched-OLS clipped MAE difference remain null unless both models cover all planned folds. Retain raw and clipped MAE/RMSE separately; no winning model is selected based on the held-out results.

## API

```python
study = freeze_semantic_forecast_plan(
    dataset, store, panel_plan, initial_outcomes,
    outcome_source=declared_independent_outcome,
    action="support", initial_history_waves=4,
    source_feature=registered_source_feature,
    r5_feature=registered_r5_feature,
    candidate_algorithms=["ridge", "lasso", "elastic_net"],
)
```

The existing issue, score and evaluation calls remain the single pipeline. [R6e.3b](observation-nonlinear-forecast.md) expands candidate_algorithms to include bounded nonlinear models and moves plan, artifact, score and evaluation to v5; old schemas are historical evidence, not accepted inputs. The optional algorithm selection defaults to no regularized candidates, an explicit scope decision rather than fallback from a failed fit.

## Native acceptance

Extend the real R5 positive/negative controls to compare the three candidates to the identical full OLS bundle over all three future origins. Retain the original OLS exact-law checks and all historical cursor, late-revision, future-head, and withdrawal gates. Check identical training/origin matrix hashes, complete twelve-prediction coverage, and matched metric differences. One substantive new test uses the rank-deficient real semantic-panel fixture, verifies actual upstream Ridge/Lasso/ElasticNet predictions against a hand-specified feature matrix and upstream scaler/estimators, checks missing-feature exclusion, forged saved predictions, frozen candidate selection and no-refit scoring. Preserve all prior regressions and twenty original workloads: [Native CI #42](https://github.com/qigao/SocioLab/actions/runs/46272522185) passed at exact head `a64e29ebfceeffeb2645484d7b6efcfc9b26328f`: 532 methods and twenty workloads. [Actual regularized control evidence](experiments/2026-11-28-llm/native-run-42-regularized-forecast-validation.json). No empirical performance or calibration claimed.

## Next R6e.3b

[R6e.3b](observation-nonlinear-forecast.md) adds fixed, bounded upstream nonlinear candidate algorithms with a non-executable numeric prediction artifact and explicit no-refit scoring validation. Do not deserialize pickle or treat arbitrary learned executable objects as study artifacts. Separately establish genuinely independent empirical data and evaluation, uncertainty and calibration where justified. The present regularized comparison is point prediction on synthetic data only.
