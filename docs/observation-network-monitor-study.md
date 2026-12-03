# R6f.4b — Registered dependent-network monitor replication study

Refs #23. Stacked on [R6f.4a PR #115](https://github.com/qigao/SocioLab/pull/115),
[native CI #57](https://github.com/qigao/SocioLab/actions/runs/46293219421)
SUCCESS at exact head `a5cdf27027e9da2bb24c7f43ebe9b747356ade3e`.
This is synthetic operating-characteristic evaluation, not empirical
qualification, a calibrated hypothesis test, or automatic model updating.

## Design and execution

```python
from sociolab.network_monitor_study import (
    freeze_network_monitor_study, run_network_monitor_study,
)

study = freeze_network_monitor_study(
    forecast_plan, monitor_plan,
    seeds={"stationary": [101, 102, 103, 104],
           "regime_change": [201, 202, 203, 204],
           "observation_loss": [301, 302, 303, 304]},
    change_wave_index=9, baseline_flip_rate=.04,
    regime_phases=[{"phase_id": "changed", "flip_rates": [.8] * 5}],
    missing_rows=3)
report = run_network_monitor_study(study)
```

Register the exact forecast and monitoring designs, equal groups of 2–8
distinct seeds per condition, change index, probabilities and row loss
before execution. Actor budget 4–64; use the existing raw protocol wave
limit and explicitly require pre-change and fully post-change rolling
windows for every horizon. Thresholds are not fitted or selected on the
study results. A distinct study-local actor roster and protocol hash are
derived for each seed. The reproducible generator is Python's seeded
Random, with declared initial edge probability .5, paired-direction flip
events and a shared per-wave random shock around the declared probability.
Each unordered pair uses one flip event to toggle both directed states.
Thus outcomes have serial dependence, reciprocal dependence and a shared
time-varying shock; dyads and overlapping windows are not independent
replicates. This is one deliberately simple network-generating family,
not a realistic calibrated social process.

Conditions:

- stationary: the same baseline flip mechanism across all waves;
- regime_change: follow the registered destination-wave probability phases,
  without removing measurements. The original sustained control uses one
  constant elevated phase; [R6f.5c](observation-network-adaptation-phases.md)
  migrates the input to explicit phases and permits gradual increases and
  returns to the baseline transition rate. Postchange means post-onset,
  not necessarily an elevated rate throughout;
- observation_loss: retain the baseline latent mechanism but suppress
  a fixed seed-selected subset of outgoing measurement rows from that
  wave onward. Keep actor status PRESENT; unknown measurements are not
  negative relations. A separate random stream selects the loss rows.

Use the actual R5 private local receipt writer, two commits per wave at
observation and receipt-deadline instants. Capture the actual deadline
head and use the same extracted issuance/score advancement routine as
NetworkForecastConsumer. Execute monitoring at every deadline, with
only matured target pins available. No fabricated cursor or caller
supplied score. Close and replay the committed receipt history, verify
the final head identity and complete planned issue/score count. Temporary
private replicate stores are removed when the run ends. Reports contain
aggregate signals, hashes, seeds and receipt counts, not actor-level data.

The raw receipt store supports the 14-wave experiment. This does NOT
increase the eight-wave live journal bridge/IPC capacity. Real IPC
equivalence remains the previous R6f.3c/R6f.4a validation; R6f.4b uses
local stopped-service storage. The timeline, estimator, horizon score,
monitor window and threshold arithmetic are reused. No new dependency,
CI workflow, raw export, service or alternative prediction engine.

## Measurement

For each horizon and registered signal retain every rolling-window
status, reference, value, delta and target wave index. A stationary
trajectory's entire sequence is the no-change control; in the other
two conditions, pre-change windows end before the registered change and
post-change windows end at or after it, including straddling windows.
The first observed crossing after the change is counted separately from
pre-change alerts. Delay is target wave index minus change wave index,
not wall-clock latency or the start of the rolling window.

The trajectory is the unit of aggregation. A period with any observed
crossing is ALARM; only if all scheduled windows were available and none
crossed is it NO_ALARM; otherwise it is NOT_ESTIMABLE. Report numbers of
planned, alarm, no-alarm and unavailable trajectories. Withhold a single
all-planned alarm fraction if any trajectory is indeterminate; give the
logical lower/upper fractions treating unresolved trajectories as all
no-alarm or all alarm, respectively. These are not confidence intervals.
Delay summaries are conditional on detected trajectories and include
their denominator. No IID dyad confidence intervals or hypothesis test.

Interpret a persistence error increase and complete formation/dissolution
rate change as targeted signals under the latent flip-regime control.
Observation coverage loss is targeted under the missingness control.
Other model signals are descriptive; improved relative prediction under
change is possible. No single aggregate alarm or claim of causal attribution.
In particular, unavailable error under observation loss is not a successful
negative error alarm. Distinguish its uncertainty from a genuine no-alarm.

## Native acceptance

Extend the original network-horizon native test file with one substantive
registered experiment, twelve distinct trajectories, 12 actors and 14
waves each, direct horizons 1 and 2, four initial history waves, nine
common scheduled origins, two reference and two rolling origins.
Use fixed thresholds .2 Brier increase, .1 coverage loss and .2 transition
rate change. Baseline probability .04, changed probability .8, change at
w9, loss of three of twelve outgoing rows. No tuning on these seeds.
Check every receipt and report identity, all 28 commits and nine forecasts
per trajectory, complete six rolling comparisons per horizon, invalid
registration/tampering and explicit gates.

[Native CI #58](https://github.com/qigao/SocioLab/actions/runs/46294318325) SUCCESS at exact head `5e5c623e58070024058525b1590f9dd9e26e9445`. Actual report hash `sha256:141234cb8df8bca26c87b284f7eca7c3105729d33da0bf5203672e81b38b9976`. Verified expectations:
persistence has zero false alerts in four stationary trajectories and
four detections in the changed condition, at the first changed target
wave for each horizon. Both complete origin and target coverage remain
stable in the regime change. All four loss trajectories trigger target
and origin coverage, with target delay zero and origin delay one/two
waves; full Brier and formation signals are unavailable. No issuance
loss in this generator. These are strong engineering controls with
small sample size, not estimates of real false-alarm rates or a qualified
production detector. Full local checkout was blocked by GitHub DNS; actual native CI is the acceptance evidence.

## Next R6f.4c

[R6f.4c](observation-network-monitor-calibration.md) registers separate calibration and holdout seeds, candidate thresholds and a selection rule; evaluates the frozen selected policy on a weaker shift without reselection.
No adaptive model update until a separately qualified future-outcome
protocol establishes its value.
