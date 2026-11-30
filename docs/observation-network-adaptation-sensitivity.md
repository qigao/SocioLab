# R6f.5b — Matched adaptation-policy sensitivity

Refs #23. Stacked on [R6f.5a PR #118](https://github.com/qigao/SocioLab/pull/118),
[native CI #60](https://github.com/qigao/SocioLab/actions/runs/46322817053)
SUCCESS at exact head `24552cb426d4c0d28ac9a6f2f688f55831ef930b`.
[Native evidence](experiments/2026-11-28-llm/native-run-60-network-adaptation.json)
retains the actual R6f.5a aggregates, refit epochs and logical work,
the selected #59 monitor policy, and the declared prior study seeds.
This is a bounded synthetic sensitivity experiment, not policy selection
or a production update contract.

## Register matched scenarios and variants

```python
from sociolab.network_adaptation_sensitivity import (
    freeze_network_adaptation_sensitivity, run_network_adaptation_sensitivity,
)

plan = freeze_network_adaptation_sensitivity(
    [{"scenario_id": "weak", "study": weak_study},
     {"scenario_id": "moderate", "study": moderate_study}],
    selected_policy=selected_policy,
    excluded_seeds=declared_prior_seeds,
    variants=[
        {"variant_id": "reference", "rolling_history_waves": 4,
         "minimum_refit_gap_waves": 2, "minimum_known_pairs_per_state": 8},
        {"variant_id": "frequent", "rolling_history_waves": 4,
         "minimum_refit_gap_waves": 1, "minimum_known_pairs_per_state": 8},
        {"variant_id": "longer_window", "rolling_history_waves": 6,
         "minimum_refit_gap_waves": 2, "minimum_known_pairs_per_state": 8},
        {"variant_id": "unsupported", "rolling_history_waves": 4,
         "minimum_refit_gap_waves": 2, "minimum_known_pairs_per_state": 10000}],
    reference_variant="reference")
report = run_network_adaptation_sensitivity(plan)
```

Each scenario is a frozen R6f.4b monitor study. Require distinct IDs,
rate schedules and seeds, the same other frozen study settings, and
disjoint declared prior seeds. The existing synthetic generator retains
stationary, increased paired-direction flip regime and observation-loss
conditions. The original R6f.5b acceptance varies sustained shift severity only;
[R6f.5c](observation-network-adaptation-phases.md) extends the same API
to explicitly registered phased rate schedules.
Different severity scenarios use distinct trajectories; their
differences are descriptive, not a controlled within-trajectory
comparison across severity. Within a scenario all policy variants
are matched exactly on each trajectory.

Bound registration to 2–4 scenarios, 2–6 distinct policy variants and
at most 36 trajectories total. Replay the original adaptation plan
validation for each variant. Freeze the explicitly named comparison
variant, never select it using results. The support-floor stress variant
is intentionally impossible for the small test roster/history; it
exercises unavailability, not a proposed default.

## Execute one committed trajectory per seed

Refactor the original R6f.5a receipt runner orchestration so its single
registered policy and the sensitivity experiment share the same
`_run_policies` implementation. Construct one research tracker for each
variant, advance each at the same actual committed deadline, and finish
using the original adaptation evaluator. All variants consume identical
canonical forecast/score and monitor records. No second random draw,
receipt stream, predictor or estimator per variant. Retain the original
single-policy report schema and arithmetic.

Each compact sensitivity replicate binds its scenario/seed, forecast
and monitor plans, exact final checkpoint, canonical forecast hashes
and score hashes, receipt/forecast/score counts and the digest of the
complete original adaptation result. Retain every horizon's original
all-origin and fixed-late-origin arm summaries, refit indices, decision
counts and logical work. Full nested epoch and score objects are used
during evaluation, but not duplicated in this compact report; raw
temporary receipt stores are removed by the original runner. The
digests identify computed artifacts, not external attestations or
a standalone persisted replay archive.

## Matched evaluation

For each scenario, condition, variant and horizon:
- Retain original fixed/expanding/rolling/triggered comparisons.
- Compare drift-triggered Brier to the corresponding registered
  reference variant on the same complete full-universe risk and origins,
  using trajectory-level paired differences. Report lower/equal/higher
  counts on available pairs, with the number planned and available.
  If even one planned pair is unavailable, withhold pooled mean and range;
  never silently choose complete cases.
- Compare logical fit counts and training endpoint-pair counts, not elapsed
  time or actual CPU savings. The sensitivity runner necessarily executes
  all experimental arms.
- Report refits and first post-change update delay, including number of
  trajectories updated. Stationary refits are inappropriate-update
  observations; pre-change refits are separate from post-change ones.
  The nominal split index is retained even for stationary conditions,
  but change-relative delay is only summarized for the true regime-change
  condition. Unupdated trajectories have null delay; no imputation.
- Preserve per-origin decision-status counts so missing measurements,
  unsupported training and minimum-gap suppression remain inspectable.

No policy chosen from these outcomes. No statistical significance, real
data qualification or production update authorization. A finite weak
change may fail to cross the selected persistence Brier threshold; that
is an observed limitation to retain, not a reason to retune the threshold.

## Native acceptance

Extend the existing network-horizon native test file by one substantive
matched experiment: two sustained shift severities .16 and .32 with
baseline .06, two new seeds per condition per severity (12 trajectories),
12 actors and 20 waves each, 480 planned actual receipt commits. Three
direct horizons, six initial history waves, 12 common forecast origins,
36 scores per variant per trajectory, fixed late segment w12–w16.
Change or outgoing-row loss starts at w12, with three missing rows in
the loss condition. Four variants share those 12 actual trajectories,
not 48 separate receipt runs. Retain the exact prior #59 thresholds
.12/.10/.20. No independent threshold tuning.

Assert source/forecast/score parity across variants, exact receipt and
policy counts, minimum update gaps, logical training work, reference
paired aggregation, unsupported-probability abstention, no post-loss
refit and withheld incomplete-risk Brier. Do not assert that one
window/gap wins, or that all weak shifts are detected. The test verifies
the arithmetic and gates against real generated and committed outcomes.
The exact new HEAD's native CI is the validation gate; no full local
native test has been run for this slice. Existing raw local storage
path allows 20 waves; live IPC bridge's eight-wave budget is unchanged.
No new workflow, dependency, installer or consumer project.

[Native CI #61](https://github.com/qigao/SocioLab/actions/runs/46325658051) SUCCESS at exact head `d89ae5714531d2dbc2ffe94dd4176b5455fa705b`.
[Retained native evidence](experiments/2026-11-28-llm/native-run-61-network-adaptation-sensitivity.json) records all matched variants' late-origin differences, work differences and refit timing.
In the weak-shift reference control, 0/2, 2/2 and 2/2 trajectories had a post-onset refit at horizons 1, 2 and 3; the third horizon also produced two stationary refits. The moderate-shift reference control updated both trajectories at all horizons. More frequent updates and a longer window do not uniformly improve error. These are finite synthetic results, not production false-alarm estimates.

## Next R6f.5c

[R6f.5c](observation-network-adaptation-phases.md) registers gradual, transient and recurrent rate schedules and separates pure-phase forecast intervals, boundary crossings and origin-time update decisions. It retains the previous detector and adaptation policies for evaluation; no recovery-aware switching is implemented yet.
