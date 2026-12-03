# R6f.5e — Registered recovery-policy selection and untouched holdout

Refs #23. Stacked on [R6f.5d PR #121](https://github.com/qigao/SocioLab/pull/121), [native CI #64](https://github.com/qigao/SocioLab/actions/runs/46329547111) SUCCESS at exact HEAD `60ed8b998de03dd10c0cbb95b3f52b799c5781e0`. The new recovery test actually ran in the nine-method network suite. [Retained native evidence](experiments/2026-11-28-llm/native-run-64-network-recovery.json) records the previous mixed gains/losses and declared seed exclusions.

## Register before executing

```python
from sociolab.network_recovery_calibration import (
    freeze_network_recovery_calibration, run_network_recovery_calibration,
)

plan = freeze_network_recovery_calibration(
    calibration_scenarios, holdout_scenarios,
    candidates=[
        {"candidate_id": "compact", "shadow_origins": 2,
         "minimum_brier_gain": .01, "archive_capacity": 2},
        {"candidate_id": "reference", "shadow_origins": 2,
         "minimum_brier_gain": .01, "archive_capacity": 3},
        {"candidate_id": "cautious", "shadow_origins": 3,
         "minimum_brier_gain": .03, "archive_capacity": 3},
    ],
    maximum_recovery_brier_excess=.35,
    maximum_all_origin_brier_excess=.20,
    maximum_null_switches=6,
    maximum_shadow_scores_per_origin=2.5)
report = run_network_recovery_calibration(plan)
```

Register two to four distinct candidates and the actual frozen recovery
scenarios in both splits. Each candidate must satisfy the existing recovery
plan validation. Both splits share forecast/monitor/adaptation settings,
scenario IDs and ordering; their seeds and explicit rate schedules may differ.
All seeds must be disjoint between splits and from declared prior studies.
The combined budget is 36 trajectories. Each scenario/horizon needs at
least one planned pure baseline-return target opportunity. The plan digest
covers every setting, scenario and gate.

The numerical gates shown here are permissive synthetic integration-test
settings, not qualified production requirements. Signed Brier excess ceilings
may be negative to require improvement. There is no threshold/model reselection
using held-out observations.

## Execute matched candidates without repeating receipts

Refactor the existing adaptation runner to supply the registered variant
identity to its tracker factory. The recovery runner evaluates all registered
parameter variants on each actual committed synthetic trajectory once, using
the same estimator, monitor, canonical forecasts and score arithmetic.
Single-policy recovery uses this same runner. No separate prediction engine,
posthoc re-fit or second generator. The selected candidate alone is executed
on the held-out receipts, after the policy hash has been frozen.

## Selection and work gates

The recovery metric is recovery-aware minus the original drift-triggered
Brier on all pure post-onset baseline-rate-return target phases combined,
weighted by the planned full-universe dyad counts within each trajectory.
Empty phase bins remain visible, but unavailable nonempty bins withhold the
aggregate. Cross-boundary targets are excluded from this estimand and remain
in the all-origin metric. Aggregate equally over matched trajectories,
requiring complete pairs. Use the worst scenario/horizon mean for the
regime-change recovery metric, and the worst scenario/horizon/condition
mean for the stationary and regime-change all-origin metric. Never treat
the observation-loss condition's unavailable Brier as zero.

Count refit and archived-model reuse as switches. Null-period switches are
all stationary switches and switches before the registered onset in changed
or missing-observation controls. Use the maximum per trajectory and horizon.
Any post-onset loss-condition switch blocks eligibility. These are descriptive
synthetic decision counts, not estimates of a real-world false-switch rate.

Count actual shadow candidate score rows from the matured forecast artifacts,
including the active candidate, and separately count additional inactive
candidate rows and scored dyads. Take the maximum mean candidate scores per
scheduled origin across trajectories/horizons as the work gate. Retain peak
archive size and logical training work. These are measured counts of
evaluation records, not CPU, memory or wall-time savings. Do not equate
logical fits with the total cost of running the archive policy.

Also count trajectories with baseline-return issuance opportunities and
without reuse in those intervals, for each scenario/condition/horizon.
No reuse does not prove missed recovery: the active model may already be
appropriate, and some target recovery phases have no remaining issuance
opportunity. Latent phase labels are used for evaluation only, not by
the original recovery decision.

Eligible policies meet all four registered ceilings and the zero post-loss
switch gate. Rank eligible policies by smallest worst recovery Brier excess,
then smallest worst all-origin excess, then smallest worst shadow work,
then smallest worst null switches, then candidate ID. Preserve all candidate
metrics and gates. If none qualify, do not run the holdout. Otherwise bind
the selected policy to its calibration report and holdout plan digests;
execute only that policy on holdout. A failed holdout is reported without
reselection. No statistical significance, empirical accuracy or deployment
qualification is claimed.

## Native acceptance

Extend the existing network suite by one discovered test method. The test
registers 12 calibration and 12 held-out trajectories, 12 actors, 20 waves
each, three horizons and 14 issuance origins. Both splits use transient and
recurring schedules with onset w10, baseline .06 and three missing rows
in loss controls. Calibration pulses have rate .45; holdout uses altered
pulse duration and rates .35/.40. Register all settings before execution.
Three candidates share 12 calibration trajectories; only the selected
candidate sees the 12 holdout trajectories. 960 planned actual receipt
commits, not 48 separate trajectory streams for the three candidates and
holdout.

Independently verify actual shared canonical hashes, candidate score and
dyad counts, full-risk phase-weighted differences, null and loss switch
counts, gate arithmetic, selection ranking, immutable policy and split
execution order. An impossible -1 recovery ceiling reuses the actual
calibration reports to assert that the holdout runner is not called.
Verify the ten-method suite actually discovers the new test. Do not assert
that independent holdout gates must pass. No new CI workflow, dependency,
legacy API, installer/consumer project or production update. Existing
raw local receipt route and eight-wave live IPC limit unchanged.

[Native CI #65](https://github.com/qigao/SocioLab/actions/runs/46331009176) SUCCESS at exact HEAD `e9bde8b97cb119b40deda7e1a3728c01e5dc225f`. All ten network test methods actually executed. The selected Compact policy (capacity 2, shadow window 2, gain .01) met all registered independent synthetic gates: worst recovery Brier excess -0.0062205048, worst all-origin Brier excess +0.0001447212, zero null and post-loss switches, worst mean shadow candidate scores per origin 1.5. [Retained native evidence](experiments/2026-11-28-llm/native-run-65-network-recovery-calibration.json) binds the observed result and selected policies. These gates are permissive synthetic research constraints, not production qualification.

## Next R6f.6a

[Live model lifecycle](observation-network-model-lifecycle.md) connects the same prospective tracker to the existing verified live consumer under an explicit synthetic operator authorization. The eight-wave IPC limit remains; no external source admission or production automatic update.
