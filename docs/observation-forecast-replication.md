# R6e.4a — Frozen synthetic forecast replication and descriptive uncertainty

## Verified predecessor

[PR #104](https://github.com/qigao/SocioLab/pull/104) passed [native CI #43](https://github.com/qigao/SocioLab/actions/runs/46273795062) at exact head `ac5ab435ff32258f9d503b1f1f7f35aa5da6568f`: 533 methods and twenty workloads. [Actual native evidence](experiments/2026-11-28-llm/native-run-43-nonlinear-forecast-validation.json) retains the complete matched R5 controls and the designed factorial interaction. In the latter, the linear MAE was 1.0, gradient boosting 0.05150525730438771, and random forest 0.0. This is interpolation of a designed interaction on replicated feature combinations. On the noiseless linear R5 positive control, full OLS MAE was near zero, gradient boosting 5.2779105044545, and random forest 6.0081349206349195. These are deliberately different synthetic tasks, not a population model ranking.

## Why replication precedes external inference

The existing [forecast source admission review](forecast-source-admission.md) and [Mauldin audit](mauldin-source-admission.md) do not admit those sources into the complete, fixed-roster, independent-outcome forecast profile. Knecht has documented composition/missingness and outcome-use boundaries, and the existing Mauldin audit documents incompatible wave measurements, unresolved eligibility and licensing declarations. Hypertext contacts do not establish independent observed behavior or attendance absence. This stage does not re-audit those archives or claim their current legal/access conditions; it does not download, admit, transform or forecast identifiable real people. Do not change synthetic admission flags, discard missing outcomes or select a cohort by future response availability.

The immediately implementable research question is whether the existing frozen forecast procedure exhibits stable error across *declared synthetic replicates* under specified conditions. A replicate is the whole study (all its chronological folds), not a person-time row. Different dataset IDs and declared seeds are source/provenance checks, not proof of independent empirical sampling. In particular, an experiment may reuse a designed feature pattern while generating separate stochastic outcome paths; that is conditional replication, not transport to a new population.

## Frozen contract

```python
from sociolab.forecast_replication import (
    freeze_forecast_replication, evaluate_forecast_replication,
)

replication = freeze_forecast_replication([
    {
        "replicate_id": "stationary-17",
        "condition": "stationary_noise",
        "seed": 17,
        "dataset": initial_feature_journal,
        "store": initial_expression_store,
        "panel_plan": frozen_semantic_panel_plan,
        "outcomes": initial_independent_outcome_journal,
        "plan": frozen_forecast_plan,
    },
    # Other declared studies in fixed order.
])
# Each study now provides the extended source journals and existing saved
# chronological fold manifest, plus r5_path (None if R5 was not selected).
report = evaluate_forecast_replication(replication, completed_studies)
```

Freeze 2–32 studies, at least two per named condition, unique study IDs, distinct declared uint32 seeds and distinct feature/outcome dataset IDs. If R5 is selected, its frozen protocol hash cannot be reused across studies. Each original forecast plan must verify exactly against its initial source registration prefixes. Require the same roster size, source clock kind, complete frozen schedule, panel settings, outcome instrument/scale, action, selected layer/point measurement definitions, feature columns, candidate algorithm settings, history length and planned folds across studies. R5 measure, instruments and explicit clock/direction policy remain fixed; identities and protocol hashes remain study-specific. Require every registered study in its original order at evaluation. Reconstruct the plan from actual sources and original plans before scoring. A declaration is not independently attested preregistration and does not verify that a generator used a stated seed.

Call the original `evaluate_semantic_forecasts` for every study, using its saved forecasts and separate target versions. No caller-supplied score summary, extra fit, model selection, duplicate prediction engine, new storage or source-admission bypass. All original independent outcome/receipt/target ancestry, exact source version, R5 withdrawal and full-fold gates remain in force.

## Estimands and uncertainty boundary

Keep each condition separate. For each model, report equal-weight distribution of the original study-level pooled raw/clipped MAE and RMSE across all registered replicates: mean, sample standard deviation, minimum and maximum. The mean of study RMSEs is a macro RMSE, not a pooled RMSE. Also report per-origin clipped MAE distributions across studies with complete coverage of that origin. This reveals error differences in the held-out shift condition without pretending repeated observations are new people.

For each previously frozen comparison, use the paired within-study clipped pooled MAE difference, then summarize that difference across studies. Count lower/higher errors and ties using a frozen numerical tolerance of 1e-9. If any replicate lacks the required whole-plan model coverage, its condition-wide summary and corresponding paired comparison are unavailable, with the missing replicate IDs retained. Per-origin summaries require all replicates for that origin separately. Do not pick the best study, drop inconvenient folds or select a winning model from held-out data.

No IID actor-time standard error, confidence interval, significance test, probability calibration or cross-population transfer claim. With two replicates per condition, even a cluster bootstrap would provide very limited information; descriptive dispersion is the deliberately modest current estimand. Future inferential uncertainty must specify the independent sampling unit and justify dependence assumptions. An observed difference across these deliberately constructed conditions is not an identified causal effect.

## Native acceptance

Extend the existing known-law control suite with one substantive four-study synthetic replication case. Freeze both conditions and all four seeds before creating outcome batches. Use the existing actual semantic feature journals, reviewed sidecar and independent outcome receipts with distinct dataset identities; the feature patterns are the same fixed experimental design. Each condition has two seeded outcome paths. Stationary paths use the original additive law plus independently generated bounded integer noise; shifted paths change the intercept and language coefficient beginning with the first held-out target. Issue before supplying each of two future target batches. Evaluate all registered models, with no assertion that any candidate must win. Check study-level paired mean, sample SD, origin summaries, plan/order/duplicate-source/seed rejection and no refit. A genuine later partial cooperation coverage version at the second origin of one replicate must withhold its condition-wide model and paired metrics while retaining complete earlier-origin summaries and the other condition.

[Native CI #44](https://github.com/qigao/SocioLab/actions/runs/46275945118) passed at exact head `faa511a9fd84ec4dfeb074220ee2cace1ab2da08`: 534 methods and all twenty workloads. [Actual replication evidence](experiments/2026-11-28-llm/native-run-44-replicate-forecast-validation.json). No independent empirical qualification claimed. The new replication API supports original R5-enabled plans; the new noisy/shifted fixture uses the R6d.1 cooperation layer, while R5 model and provenance controls remain in their existing tests.

## Next R6e.4b

[R6e.4b.1](adaptive-task-source-audit.md) supplies a local corrected adaptive-network task source review-package and scalar coverage audit. The actual archive, DDI and study governance still require independent review before any empirical forecast. Obtain authorized source evidence, establish a defensible roster and repeated measurements, bind outcome independence and time availability, and predeclare a missing-target policy. Separate prospective qualification from retrospective public data analysis. No candidate is admitted merely because an archive is public. A later uncertainty or probabilistic forecast gate must be justified by the actual independent sampling design, rather than relabeling descriptive synthetic ranges as confidence intervals.
