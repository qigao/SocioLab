# R6e.3b — Predeclared nonlinear forecasts and bounded numeric tree artifacts

## Verified predecessor

[PR #103](https://github.com/qigao/SocioLab/pull/103) passed [native CI #42](https://github.com/qigao/SocioLab/actions/runs/46272522185) at `a64e29ebfceeffeb2645484d7b6efcfc9b26328f`: 532 tests and twenty workloads. [Retained actual regularized controls](experiments/2026-11-28-llm/native-run-42-regularized-forecast-validation.json). Raw pooled MAE across twelve held-out actor predictions per control:

| Model | R5 zero effect | R5 positive effect |
| --- | ---: | ---: |
| Matched full OLS | 1.805962786723588e-14 | 5.477100254817439e-14 |
| Ridge | 0.7499758776697334 | 0.9184578512676635 |
| Lasso | 0.34478746770215657 | 0.36746486051458466 |
| Elastic Net | 0.750976794703865 | 0.8863546351638959 |

OLS correctly recovers these noiseless linear laws; the fixed penalties introduce bias. Do not infer that regularization is inferior on noisy, collinear or empirical data.

## Single candidate registration and matched predictors

Replace regularized_algorithms with candidate_algorithms at the existing freeze_semantic_forecast_plan entry point. Directly migrate the existing callers and plan field; no compatibility alias or old-schema reader. The same explicit subset now selects Ridge, Lasso, Elastic Net, Gradient Boosting and Random Forest. Every candidate uses the identical registered full OLS feature columns and identical training/origin matrix hashes, actor rows and time-held-out folds. No target-informed selection, tuning, imputation, fallback or row dropping.

Both nonlinear estimators use the existing optional scikit-learn==1.9.1 dependency, raw nonintercept feature columns, and the upstream tree predictor's float32 input convention. Training uses the original historical rows only. The common candidate policy requires more training rows than columns and all required measurements; the OLS rank requirement remains specific to OLS. Nonlinear candidates do not rescue a failed OLS comparison. A missing candidate or baseline fold makes their full-plan difference unavailable.

| Candidate | Frozen settings |
| --- | --- |
| GradientBoostingRegressor | squared-error loss, 32 trees, learning_rate=0.1, depth<=3, min_samples_leaf=2, subsample=1.0, random_state=0, default constant mean initialization |
| RandomForestRegressor | squared-error criterion, 32 trees, depth<=3, min_samples_leaf=2, max_features=1.0, bootstrap=true, random_state=0, n_jobs=1 |

These settings are bounded engineering choices, not optimized research hyperparameters. All other estimator behavior is bound by the recorded pinned runtime. Neither estimator claims probabilities or extrapolative validity.

## Numeric prediction artifacts

Fit the original sklearn estimators. Export a strict JSON ensemble containing an initial scalar and exactly the frozen number of trees. Each tree has at most 15 nodes at the frozen depth. A node is a five-element array (left index, right index, feature index, threshold, leaf value); only the leaf value is populated for a leaf, and only child indices, feature and threshold for a split. Validate finite numbers, canonical leaf/split shape, feature bounds, forward children, no sharing, full reachability and maximum depth before prediction. No Python estimator object or executable code is serialized or loaded. Missing-feature and insufficient-row artifacts have null ensembles.

The numeric prediction adapter follows the exported thresholds using float32 inputs and accumulates leaf values with float64 arithmetic in saved order. Boosting starts at the verified training-label mean and sums each tree scaled by the frozen learning rate. Forest predicts the arithmetic mean of the trees. This is only evaluation of upstream learned numeric structure, not a new training algorithm. Apply the original output clipping and MAE/RMSE policies. Replay at scoring must reproduce the saved numeric prediction without fitting or calling an estimator. As with saved OLS coefficients, the artifact and digest prove consistency, not externally authenticated training. Do not claim that a rehashed but internally consistent alternative learned structure is independently authenticated.

Plan, artifact, score and evaluation v5 replace v4. The existing independent outcome receipt, target ancestry, semantic/R5 cursor, withdrawal, runtime and all-fold coverage gates remain unchanged.

## API

```python
study = freeze_semantic_forecast_plan(
    dataset, store, panel_plan, initial_outcomes,
    outcome_source=declared_independent_outcome,
    action="support", initial_history_waves=4,
    source_feature=registered_source_feature,
    r5_feature=registered_r5_feature,
    candidate_algorithms=[
        "ridge", "lasso", "elastic_net", "gradient_boosting", "random_forest",
    ],
)
```

Use the original issue, score and evaluation calls. No new dependency, workflow, predictor service or stored executable object.

## Native acceptance

Extend the actual R5 positive and negative controls across the three future origins with both nonlinear candidates and the original matched regularized and OLS models. Require identical input hashes, complete twelve-prediction coverage, explicit missing-feature behavior and existing cursor/revision/withdrawal gates. Do not expect trees to outperform OLS on the noiseless linear laws.

Add one substantive test that compares numeric predictions with direct upstream fits on the real hand-counted semantic-panel feature matrix, round-trips the JSON, scores without fitting or estimator prediction, rejects rehashed malformed topology, unreachable nodes, feature bounds, altered ensemble size, altered initial prediction and forged predictions, and withholds unavailable candidates. A separate designed binary factorial AND interaction within that test compares the original linear fit with both nonlinear learners on held-out replicated design combinations, testing nonlinear interpolation capacity only; this is not an independent population or temporal-generalization experiment. [Native CI #43](https://github.com/qigao/SocioLab/actions/runs/46273795062) passed at exact head `ac5ab435ff32258f9d503b1f1f7f35aa5da6568f`: 533 methods and twenty workloads. [Actual nonlinear and R5 control evidence](experiments/2026-11-28-llm/native-run-43-nonlinear-forecast-validation.json). No empirical qualification claimed.

## Next R6e.4

[R6e.4a](observation-forecast-replication.md) freezes synthetic replicate conditions and measures descriptive study-level error dispersion under noise and distribution shift. Independent empirical source admission and inferential uncertainty remain separate gates. No actual human behavior prediction, causal qualification or automatic model selection is established by this stage.
