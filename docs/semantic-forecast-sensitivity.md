# R4e: Matched-outcome retrospective forecast sensitivity

Refs #23. [R4d native CI #1](https://github.com/qigao/SocioLab/actions/runs/46206253624) passed all 196 native contract methods on `d94e6746`, including the actual NetworkX four-person scenario test: alternative selected support networks exhibit opposite edge-count changes (-1 and +1), different community partitions and B's normalized unweighted betweenness of 1/6 versus zero. This establishes the synthetic calculation, not measured human interpretations or behavior.

## Research question

Does a conclusion about the incremental predictive value of selected expression features depend on which intact semantic review alternative is used? Hold the cohort, measurement source, outcome versions, time windows, fitting procedure and metric fixed. Reuse R4d's verified alternative projections and the original outcome journal selectors and NumPy least-squares fitting.

**Retrospective conditional sensitivity only.** R4d is assembled at a common retrospective source prefix from two complete review bundles. Neither bundle supplies independently attested historical feature availability. Even when the label journal has valid time boundaries, these alternative features may use hindsight or later content revisions. This procedure does not issue prospective forecasts, establish predictive validity, prove independent source measurements, or measure a causal effect. Do not insert hypothetical review alternatives into the admitted expression store or reuse these results as evidence of production model accuracy.

## Frozen plan

Require a complete replay of the R4d plan and both sealed review bundles on the same exact synthetic feature journal. Use its fixed cohort, action catalog, and contiguous equal-duration source windows. Select one action, a separate synthetic outcome EventDataset with matching source clock and distinct declared source system, and a fixed integer measurement scale. Choose at least three initial history windows and two subsequent target folds. Declare one outcome receipt cutoff and UTC availability time per planned window, strictly increasing. For UTC source time, measurement occurs at the source window end and no later than its receipt deadline; each target end must follow its origin deadline. For tick clocks, do not infer a UTC mapping.

Freeze with the exact first-origin outcome receipt prefix; the later target cutoffs are declarations only. Validate earlier prefix availability declarations, and select the history measurements as known at each actual fold's specified history cutoff, not at their original historical receipt versions. Replay the complete plan, source binding, and outcome prefix before evaluation. Every historical and target measurement must be exactly one effective, bounded integer point attribute per canonical fixed actor. No missing-label imputation, unknown-to-zero mapping, silent duplicate selection or dropped folds.

```python
from sociolab.semantic_forecast_sensitivity import (
    freeze_review_forecast, evaluate_review_forecasts,
)

# One declared slot for each of the original sensitivity windows.
slots = [
    {"wave_id": wave_id, "as_of": receipt_deadline, "outcome_cutoff": cutoff}
    for wave_id, receipt_deadline, cutoff in declared_schedule
]
plan = freeze_review_forecast(
    feature_dataset, cases, independent_study_plan, review_bundles,
    sensitivity_plan, first_origin_outcomes,
    outcome_source={
        "system": "independent-observer", "attribute": "constructed_level",
        "minimum": 0, "maximum": 99, "measurement_reference": "synthetic:study",
    },
    action="support", initial_history_waves=3, outcome_schedule=slots,
)
report = evaluate_review_forecasts(
    feature_dataset, cases, independent_study_plan, review_bundles,
    sensitivity_plan, later_outcomes, plan,
)
```

## Model comparison

For both reviewer alternatives use the identical history label vector and next-window target version.

| Fixed model | Origin features |
| --- | --- |
| persistence | Own observed outcome |
| own_lag_ols | Intercept and own outcome |
| language_ols | Own-lag OLS plus selected person-to-topic expression count |
| language_expression_network_ols | Language OLS plus distinct selected outgoing person neighbors |

The last model is **not** the earlier R3u language/co-attendance model; here the added network feature is a direct expression-network out-neighbor count, not co-attendance, observed friendship or influence. Keep typed layers separate and select only one action. Count features come from both-resolved common cases; they are not population-complete observations. Do not treat a no-comparable-case window as zero. Degree/count features remain available when expensive community or betweenness analysis exceeds its budget. If a required feature is missing or the model is rank deficient or underdetermined, report it as not estimable. No model substitution, feature selection, tuning or fallback.

For each fold, slice to origin-and-earlier feature windows before constructing training and prediction matrices. Fit both alternatives before reading the scoring target. Check the common baseline feature hashes and fit the two shared baselines only once. Reuse the existing raw measurement-stream gate (including retracted future assertions), target fact ancestry and declared first-receipt timestamp checks. Target identity resolution must be unchanged from the history prefix. Bind the exact common history outcome prefix/evidence, target prefix/evidence, training-label hash and each scenario's train/origin feature hashes. A later target correction outside the selected cutoff cannot alter the report. These are consistent within supplied journals; actual timing and independence are not authenticated.

## Metrics

Retain full-fold raw/clipped MAE and RMSE, fit diagnostics, and per-scenario coverage. Pair the clipped predictions in memory for the fixed actors, reporting mean/maximum absolute difference and count differing beyond the frozen numerical tolerance 1e-9. Report the two scenario MAEs, their range and signed B-minus-A difference. Compare each scenario's MAE against the common own-lag baseline, classify direction using the same numerical tolerance, and identify whether the direction agrees across the two alternatives. Pool across every planned actor-forecast, with RMSE pooled through squared errors. If either alternative cannot estimate a planned fold, the full paired metrics and relative comparison are null, and coverage/unavailable-fold counts remain visible. Individual prediction rows and source text are not exported. The report retains only aggregate metrics, model diagnostics and hashes; treat the plan as private. Range means observed minimum/maximum over two declared alternatives, not an uncertainty interval or probability.

## Native validation

Twelve new test methods plus 196 prior (208 planned). A fixed authored synthetic four-person, five-window study uses two intact alternative review sets; independent-declared outcome values are generated by the known law `y_next = y + 1 + 2 * topic_count + outgoing_neighbors` for the first alternative's predeclared patterns. The second alternative changes expression choices. Outcomes are generated from fixed fixture patterns, not fitted values or extracted graph features, and are identical across the two models; this is deliberately an in-family synthetic control, not independent empirical measurement. With two planned target folds (eight actor-forecasts), the first alternative should recover the known coefficients and zero numerical error, whereas the changed alternative should lose the improvement over own history. Retain actual aggregate control metrics in native logs. Additional tests cover shared baselines, origin-only matrices, missing versus zero feature windows, rank deficiency, complete fold aggregation, exact initial prefix, future stream, backdated/relabelled target ancestry, duplicate target values, later-revision replay and non-admission.

No new model or corpus downloads, LLM calls, new default dependencies, installer/consumer tests or graph writes. Exact-head CI pending. Actual empirical validation still requires authorized source data, independently prepared human annotations, genuinely time-available feature snapshots and independent repeated behavior measurement.
