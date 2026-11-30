# R6f.5c — Prospective adaptation through gradual, transient and recurring changes

Refs #23. Stacked on [R6f.5b PR #119](https://github.com/qigao/SocioLab/pull/119), [native CI #61](https://github.com/qigao/SocioLab/actions/runs/46325658051) SUCCESS at exact head `d89ae5714531d2dbc2ffe94dd4176b5455fa705b`. [Retained native evidence](experiments/2026-11-28-llm/native-run-61-network-adaptation-sensitivity.json) records the actual weak/moderate results and prior seed exclusions.

## One registered transition-rate schedule

Replace the scalar changed_flip_rate argument to freeze_network_monitor_study with regime_phases. Every existing caller is migrated. The monitor study plan/report and adaptation sensitivity plan/report use v2; the adaptation study report is v2 because it now contains phase summaries. No legacy decoder, alternate generator or compatibility alias. Historical native evidence is not rewritten; its hashes identify the original versions.

```python
study = freeze_network_monitor_study(
    forecast_plan, monitor_plan, seeds=declared_seeds,
    change_wave_index=11, baseline_flip_rate=.06,
    regime_phases=[
        {"phase_id": "pulse", "flip_rates": [.5, .5]},
        {"phase_id": "recovery", "flip_rates": [.06] * 7},
    ],
    missing_rows=3)
```

The list must cover exactly the registered destination waves from onset through the final wave. Phase names are distinct and cannot use reserved prechange or boundary_crossing labels. Probabilities are explicit, below 1 and at or above the baseline; each phase is either entirely elevated or entirely baseline-rate. The first phase starts elevated. A gradual phase may have varying elevated probabilities. The sustained control is one constant elevated phase, preserving the original random draw sequence. Calibration keeps its original scope: one sustained constant elevated phase in each split; it must not treat recovered observations as positive change targets.

The sole existing generator consumes the registered probability for each destination wave, retaining the paired-direction toggle mechanism, initial random edge states, common wave shocks and seeded RNG. Stationary and observation-loss conditions retain the baseline latent rate throughout; only the latter suppresses measured rows. A recovery phase restores the baseline transition-rate mechanism, **not** the previous relationship topology, community assignments or individual behavior. No different latent social mechanism or real-data inference is claimed.

Three prespecified new scenarios use 20 waves, a .06 baseline and onset w11:

| Scenario | Destination-wave rate schedule after onset |
| --- | --- |
| Gradual | .09, .14, .22, .35 at w11–w14; .35 at w15–w19 |
| Transient | .50 at w11–w12; .06 at w13–w19 |
| Recurring | .45 at w11–w12; .06 at w13–w14; .45 at w15–w16; .06 at w17–w19 |

## Separate forecast and update time

At each actual deadline, use the original canonical forecast and monitor, and the same prospective adaptation trackers on the same trajectory. The update decision never sees phase labels or the latent rate. No recovery-aware rule, threshold recalibration or model restoration is added.

For a forecast issued at index i for horizon h, evaluate the interval of destination waves i+1 through i+h. A pure-phase forecast has every destination wave within one registered phase; otherwise classify it as boundary_crossing. This partitions every planned origin exactly once per horizon. Keep empty groups (zero planned origins, null Brier), including pulses shorter than a horizon. Full-universe scoring and unavailable-risk rules are unchanged. The phase summaries retain the original arm comparisons, and the sensitivity report compares every variant with the registered reference on matching phase origins. Do not pool across differing phase schedules or silently drop incomplete trajectories.

Separately group actual update decisions by issuance origin phase, recording refit indices, number of origins and refits, first update offset and count of active epochs trained before the current phase. The epoch-age count describes provenance, not proof that the epoch is wrong. A refit during recovery may be responding to a previous shock; do not call it a false update merely because the rate is back to baseline. For stationary and missingness controls the phase ranges are nominal evaluation bins, not true mechanism changes. Only phase-aware descriptive analysis is added; original pre/post-onset and all-origin summaries remain available.

## Native acceptance

One substantive native test in the existing network-horizon suite uses 18 new trajectories (two seeds per condition per scenario), 12 actors, 20 waves, 720 planned actual receipt commits, three horizons, 13 common origins and 39 scores per variant/trajectory. Reference and frequent policies share each committed trajectory; both use rolling length four, support eight, and gaps two and one. Use the original #59 thresholds and exclude the declared earlier seeds. No parameters chosen from the new results.

An independent count oracle draws the seeded number of paired flips and compares it with changes of the actual committed deadline endpoint masks on 288 fully observed consecutive transitions. Validate explicit rate coverage, phase identity, actual receipt parity, exactly-once target partition, original full Brier reconstruction from phase-level scores, recovery and short-pulse opportunity counts, and origin-phase refit partition. No refits after observation loss. No superiority assertion, no threshold selection, no statistical or real-population claim.

[Native CI #62](https://github.com/qigao/SocioLab/actions/runs/46326910297) SUCCESS at exact head `3c3ec7b74239158045d4a6f3d9a92786bce4008c`. [Retained native evidence](experiments/2026-11-28-llm/native-run-62-network-adaptation-phases.json) preserves the actual phase-matched summaries, selected policy and declared seed exclusions. In the transient regime-change reference variant the recovery-phase Brier difference versus fixed is +0.1069418638, +0.1372851097 and +0.0993519486 for horizons 1, 2 and 3, respectively. These two-trajectory descriptive results motivate a prospective archive comparison, not selection of a deployment policy. Existing local raw receipt route, 20-wave study limit, eight-wave IPC bridge limit, dependencies and CI workflows unchanged.

## Next R6f.5d

[R6f.5d](observation-network-recovery-study.md) adds an explicitly bounded archive and prospective shadow-score comparison on new disjoint trajectories. The original drift-triggered arm is retained as the matched comparator. No production deployment or policy qualification is claimed.
