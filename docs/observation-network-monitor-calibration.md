# R6f.4c — Registered threshold calibration and untouched synthetic holdout

Refs #23. Stacked on [R6f.4b PR #116](https://github.com/qigao/SocioLab/pull/116),
[native CI #58](https://github.com/qigao/SocioLab/actions/runs/46294318325)
SUCCESS at exact head `5e5c623e58070024058525b1590f9dd9e26e9445`.
This is bounded synthetic operating-policy selection, not empirical
qualification, probability calibration, or statistical control of false alarms.

## Register all choices before the study runs

```python
from sociolab.network_monitor_calibration import (
    freeze_network_monitor_calibration, run_network_monitor_calibration,
)

experiment = freeze_network_monitor_calibration(
    calibration_study, holdout_study,
    candidates={
        "brier_increase": [.05, .12, .20, .35, .90],
        "coverage_drop": [.05, .10, .20, .30],
        "transition_rate_change": [.05, .10, .20, .35, .90]},
    maximum_false_alarm=1/3, minimum_detection=2/3)
result = run_network_monitor_calibration(experiment)
```

The two inputs are actual frozen R6f.4b study plans; require the same
measurement, forecast, monitoring-window and generator settings except
seeds and the declared changed-regime flip probability. The migrated
R6f.5c study input is an explicit phase schedule; this calibration design
requires a single constant elevated phase in each split. Enforce disjoint
seed sets across every condition and split. Both study plans, 2–12 sorted
distinct candidate thresholds per family, positive detection floor, false
alarm ceiling and the complete selection rule are hashed before execution.
No default empirical threshold, external timestamp attestation or
holdout-driven changes. The above permissive gates and small samples are
engineering experiment settings, not production service requirements.

Three threshold families have fixed primary signals and change targets:

| Family | Primary signals | Target condition |
| --- | --- | --- |
| Brier increase | Persistence model's complete Brier increase | Regime change |
| Coverage drop | Origin coverage and target coverage on origin risk | Observation loss |
| Transition rate change | Absolute complete formation and dissolution rate change | Regime change |

One threshold per family is shared across every planned horizon and its
primary signals. This does not select a predictive model. Persistence is
a declared sentinel; the original study still reports other models,
relative error, model-score coverage and issuance coverage, but these
are not separately optimized or qualified by the primary selection.
Do not combine error and coverage into a single drift alarm.

## Selection uses only calibration trajectories

Execute the existing seeded study once for calibration. Every candidate
uses the same receipt-derived window reference and rolling values and
calls the existing monitor threshold function; no generator re-execution,
model refit or alternate score. The calibration report retains its
original template monitor statuses and full numeric series. Candidate
metrics reclassify those values at the registered thresholds. Missing
values remain NOT_ESTIMABLE.

For each horizon and each primary signal calculate trajectory-level
false-alert counts on the entire stationary sequence and on the pre-change
segments of both intervention conditions. Coverage also treats the
post-change regime-change segment as a null because no observations are
removed there. Do not count unavailable error/structure after measurement
loss as a successful negative alarm. Those raw outcomes remain in both
study reports. Detection counts are the targeted post-change period,
including windows that straddle the change. Use the existing ALARM,
NO_ALARM, NOT_ESTIMABLE period aggregation and logical bounds over all
planned trajectories. Take the worst false-alert upper bound and worst
detection lower bound across each family's signal/horizon/condition
strata, rather than pooling correlated dyads, horizons or windows.

Only candidates meeting both registered gates are eligible. Rank eligible
candidates lexicographically by:

1. Largest worst detection lower bound.
2. Smallest worst false-alert upper bound.
3. Smallest worst mean miss-penalized delay.
4. Largest threshold for exact ties.

Actual detection delay is the first observed post-change alarm's target
wave index minus change index. Report delay conditional on detected
trajectories with the denominator. For the ranking objective only, assign
each undetected or indeterminate trajectory a penalty equal to one wave
beyond its last post-change opportunity; report the all-planned mean
penalty separately. This is a declared decision loss, not an estimated
latent detection time or survival analysis. No confidence intervals,
p-values, calibrated alpha, multiplicity guarantee or population transfer
claim.

## Holdout and ownership

If any family lacks an eligible threshold, report NO_ELIGIBLE_POLICY,
all calibration candidates, and null selected policy/holdout. Do not
execute holdout. Otherwise freeze the three chosen thresholds in a
policy bound to calibration plan/report and selected holdout study and
monitor plan hashes, before executing the holdout with exactly its
registered seeds and weaker or other explicitly specified shift.

Execute holdout once using the actual selected monitor, then report each
family's observed gates and HELDOUT_GATES_MET or HELDOUT_GATES_NOT_MET.
Retain the frozen policy even when validation fails. Never reselect using
holdout outcomes. Both actual study reports, candidate metrics, policy
identity, held-out metrics and result hash are returned; no caller-supplied
score summaries, new estimator, dependency, workflow or persisted service.
The same local R5 receipt route is used; the eight-wave IPC capacity is
unchanged. A passing synthetic gate does not qualify a production detector
or adaptive refit policy.

## Native acceptance

Extend the existing network-horizon test file by one substantive study:
nine calibration and nine held-out trajectories, three seeds per condition,
12 actors, 14 waves, 28 actual receipt commits and nine forecast origins
per trajectory, direct horizons 1 and 2. All 18 trajectories are frozen
before execution. Baseline flip probability .06; changed regime .45 in
calibration and .24 in holdout, change at w9, loss of three outgoing
measurement rows. This is less extreme than R6f.4b's .8 positive control.
The thresholds and gates above are the registered test design.

Check disjointness, tampering, actual execution order, selected policy and
holdout plan identity, all candidate eligibility/ranking and actual
held-out score aggregation parity. Coverage threshold .10 is expected
under the declared tie-break and miss-penalized delay objective; verify
unchanged coverage in the regime change and unavailable Brier under
observation loss. Retain any actual failure of a held-out gate; the test
does not require all held-out gates to pass. Reuse the real calibration
artifact in an impossible-grid orchestration test to establish that no
holdout execution occurs when the policy is unavailable. The main test
executes the real receipt studies, not mocks of their scores. No new
workflow, no installer/consumer projects. [Native CI #59](https://github.com/qigao/SocioLab/actions/runs/46295771672) SUCCESS at exact head `e4b318cfa2d1963ead45385df7f9cb6630940f00`. Actual report status HELDOUT_GATES_MET; selected thresholds .12 Brier, .10 coverage and .20 transition rate. Worst heldout detection lower bounds 1 for each family; false-alert upper bounds 0, 0 and 1/3 respectively. See [retained native evidence](experiments/2026-11-28-llm/native-run-59-network-monitor-calibration.json). Three trajectories per condition; no real-population or statistical qualification.

## Next R6f.5a

[R6f.5a](observation-network-adaptation-study.md) compares fixed, expanding, rolling and drift-triggered training epochs on new committed trajectories using this selected policy. No production model replacement.
