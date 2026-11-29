# R6f.5a — Prospective adaptive direct network forecasting study

Refs #23. Stacked on [R6f.4c PR #117](https://github.com/qigao/SocioLab/pull/117),
[native CI #59](https://github.com/qigao/SocioLab/actions/runs/46295771672)
SUCCESS at exact head `e4b318cfa2d1963ead45385df7f9cb6630940f00`.
[Native evidence](experiments/2026-11-28-llm/native-run-59-network-monitor-calibration.json)
retains the actual selected policy and heldout gate summary, with declared
prior seed exclusions transcribed from the exact test design. All three
families passed their small synthetic holdout gates. Not a production
detector or a real-world model qualification.

## One estimator, four registered training policies

```python
from sociolab.network_adaptation_study import (
    freeze_network_adaptation_study, run_network_adaptation_study,
)

experiment = freeze_network_adaptation_study(
    new_synthetic_study,
    selected_policy=previous_selected_policy,
    excluded_seeds=declared_prior_study_seeds,
    rolling_history_waves=4,
    minimum_known_pairs_per_state=8,
    minimum_refit_gap_waves=2)
report = run_network_adaptation_study(experiment)
```

Reuse the direct transition-frequency model (current known relation state
as predictor) and the exact same canonical transition-count, frequency
and Brier routines used by network_horizon_forecast. No new estimator,
model selection or independently duplicated prediction algorithm.
Persistence remains the separately monitored sentinel, not the trained
candidate. Four prospective strategies share the same risk, targets,
training support floor, origins and source receipts:

| Strategy | Training epoch |
| --- | --- |
| Fixed | Initial history only; freeze for the entire schedule |
| Expanding | All committed history through current origin |
| Rolling | Last registered number of committed waves |
| Drift-triggered | Initialize from fixed; replace only after a fresh qualifying sentinel alarm |

The registered study binds the selected policy's exact content hash and
thresholds, disjoint declared prior seeds, minimum known training dyad
observations per state, rolling length and refit gap. The history must
support every horizon at initial issuance. Hash matching verifies content
identity, not external attestation that a declared policy passed independent
validation. Native acceptance uses the retained actual #59 policy. The
research API does not claim provenance beyond these supplied declarations.

Each epoch binds exact training cursor prefix/range, observed transition
counts, state support, full-history coverage, probabilities and hash.
All strategies withhold a stratum probability below the registered minimum
known training support. A fixed or adaptive epoch remains unchanged between
updates. Expanding uses the original fit counts; rolling uses the same
factored direct count and probability helpers. When available, share the
already computed rolling epoch rather than refitting it for the adaptive
arm. A current origin may use only data actually committed through that
origin. Later source observations are never predictors for that forecast.

## Refit decision and temporal boundary

At each actual deadline the existing local R5 runner issues canonical
forecasts, scores matured earlier targets and evaluates the original
monitor. Invoke the research tracker on that verified chronological
prefix. Score saved adaptation forecasts only against canonical newly
matured target counts, before recording the current origin's new forecast.
For each horizon independently, the current alarm must be a newly matured
rolling comparison whose final target receipt is the actual current head.

A replacement requires a complete Brier sentinel comparison crossing the
registered threshold, complete current rolling training history, supported
absent and present strata, and the declared minimum gap since the active
epoch. Unknown origin/target observations withhold the sentinel, not a
negative or positive drift label. Coverage loss cannot authorize an
update. Record why an epoch was retained (warmup, unavailable sentinel,
within threshold, minimum gap, incomplete history, unsupported training)
or replaced. A sustained fresh alarm may authorize another refit after the
gap; this is not an adaptive threshold or a change-point significance test.

Initial training occurs at first issuance. A refit at a committed origin
can use outcomes already observed at that origin to predict strictly later
targets. It cannot change any prior origin's prediction or evaluation.
Forecasts bind canonical forecast identity, actual issuance head, each
horizon's training epochs and decision evidence. Scores bind the saved
forecast, actual future target cursor, canonical score hash and observed
transition counts. No hidden relabeling or score-dependent historical
rewrites. No fallback to a different model if a probability is unavailable.

## Prospective comparison

Report Brier on the full fixed-roster directed dyad universe, not a selected
complete-case subset. Retain known-origin and scored counts, unavailable
origins and reasons from the original per-stratum score. Withhold a
full-universe aggregate or paired difference if any planned origin's
full risk set is not estimable. Compare drift-triggered minus each other
arm on all planned origins and on the fixed late-origin segment starting
at the registered change index, for all conditions including stationary.
Do not select only origins where refitting occurred or where it helped.
Aggregate matched trajectory-level differences, retaining unavailable
replicates rather than selecting a favorable subset. Negative difference
means lower Brier. No significance or population-transfer claim.

Count distinct logical epoch fits and training endpoint pairs per strategy.
These describe the registered policies, not elapsed time or independent
physical estimator invocations (some work is deliberately shared).
Retain refit wave indices and monitor evidence for delay inspection.
No live IPC expansion, scheduled retraining, persistent model registry
or production update. R6f.5a uses the existing raw committed synthetic
receipt path; the IPC bridge still has its eight-wave limit.

## Native acceptance

Nine new trajectories (three per stationary, regime change and observation
loss condition), 12 actors, 16 waves, two direct horizons, four initial
waves, 11 common origins and 22 score rows per trajectory. 288 planned
actual receipt commits. New seeds 601–603, 611–613, 621–623; baseline
flip probability .06, change to .40 at w9, or three missing outgoing
rows. Reuse actual #59 thresholds .12, .10, .20. Four-wave rolling
history, eight known training dyad observations per state, two-wave
minimum refit gap.

Assert chronological epoch and forecast hashes, training and target receipt
indices, fixed/expanding/rolling/triggered work counts, and score arithmetic
against saved probabilities and actual target counts. In this registered
control, expect no refits under stationarity or observation loss and refits
at w9, w11 and w13 under the changed regime, separately per horizon.
Check full Brier unavailability under incomplete coverage and exact
fixed/triggered equality without refits. Do not require the adaptive
model to outperform all comparators; preserve actual paired differences.
An independent local calculation of generated complete endpoint changes
was used to check the expected alarm schedule; full local checkout fails
GitHub DNS. [Native CI #60](https://github.com/qigao/SocioLab/actions/runs/46322817053) SUCCESS at exact head `24552cb426d4c0d28ac9a6f2f688f55831ef930b`. The [retained native evidence](experiments/2026-11-28-llm/native-run-60-network-adaptation.json) verifies all asserted schedules. On changed-regime late origins, the mean drift-triggered minus fixed Brier is -0.0754066/-0.0975793 at horizons 1/2; versus expanding -0.0355333/-0.0445306; versus rolling +0.00221054/+0.00502337. Four logical fits per horizon including initialization versus 11 for rolling/expanding. Stationary and observation-loss conditions have no refits. Full-risk scores under missing observations remain unavailable. These are synthetic comparisons, not actual execution-time savings. No new
dependency or workflow, no installer/consumer tests.

## Next R6f.5b

[R6f.5b](observation-network-adaptation-sensitivity.md) compares matched training-window, minimum-gap and support-floor variants across weak/moderate sustained flip-rate shifts and three horizons. Transient, gradual and recovery mechanisms remain separate work before production policy qualification.
