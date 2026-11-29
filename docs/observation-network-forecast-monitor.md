# R6f.4a — Frozen rolling monitoring of live network forecasts

Refs #23. Stacked on [R6f.3c PR #114](https://github.com/qigao/SocioLab/pull/114),
[native CI #55](https://github.com/qigao/SocioLab/actions/runs/46290536739)
SUCCESS at exact head `9ddbdc62799493f8b835db2c0ec65374b6fd6888`.
Synthetic research only; no real-source admission, statistical drift
qualification or adaptive production model selection.

## Registered monitoring design

```python
from sociolab.network_horizon_forecast import (
    freeze_network_forecast_plan, freeze_network_monitor_plan,
    NetworkForecastConsumer,
)
plan = freeze_network_forecast_plan(
    frozen_protocol, initial_history_waves=3, horizons=[1, 2])
monitor = freeze_network_monitor_plan(
    plan, reference_origins=2, rolling_origins=2,
    brier_increase=.20, coverage_drop=.04,
    transition_rate_change=.20)
consumer = NetworkForecastConsumer(path, address, plan, monitor_plan=monitor)
report = consumer.refresh(cursors=closed_wave_cursor_prefix)
```

The monitor plan is independently hashed, bound to the exact forecast plan,
and replay-verified at consumer construction. Thresholds are explicit
descriptive effect-size choices in (0,1], not defaults learned on the same
evaluation data. The above numbers are synthetic acceptance settings, not
recommended real-world thresholds.

The first two or more **planned** origins are the fixed reference for each
horizon; each later contiguous rolling window has its registered length and
does not overlap the reference. Both window sizes must be at least two and
their sum must fit the planned schedule. Windows become mature by the exact
target pins, not by the arrival of a favorable score. Different horizons
mature independently. Report WARMUP until the first full later window.
Catch-up reports every newly matured window, not only the latest. No
selection, shifting the reference, or skipping missed issuances.

## Independent quantities and signals

- **Issuance and observation coverage:** scheduled issued origins / planned
  origins; known origin dyads / full fixed-roster directed dyad universe;
  known target dyads / origin-known dyads. Retain the entire nine-state
  observed transition table. For missed issuances, compute the same
  canonical endpoint count from the pinned observations, so missing
  predictions do not erase observed transitions.
- **Predictive error:** use the existing per-model complete Brier on the
  origin-known risk set and nested paired baseline differences. A window
  with any missed issuance withholds the aggregate Brier comparison.
  Error-increase and paired-relative-error signals require full origin
  coverage and complete matched risk scoring in both windows. A paired
  difference increasing means deterioration relative to the registered
  baseline, not necessarily deterioration of both absolute losses.
- **Model score coverage:** report scored / issued origin-known risk,
  unknown required-feature counts and unsupported strata separately.
  Compare coverage only if neither window has a missed issuance.
- **Observed structure:** retain actual formation and dissolution counts.
  Formation rate divides absent-to-present by origin-absent dyads;
  dissolution rate divides present-to-absent by origin-present dyads.
  Require complete origin roster dyad coverage and complete target
  observation in the relevant origin-state stratum; undefined zero
  denominators and incomplete rates remain unavailable.

For coverage, a drop at least the threshold crosses the gate. For Brier
and paired error difference, an increase at least the threshold crosses
the gate. For formation/dissolution rates, the absolute difference must
reach the threshold. Signals retain reference, rolling, delta and
THRESHOLD_CROSSED, WITHIN_THRESHOLD or NOT_ESTIMABLE. No compound alarm
conflates observation loss with prediction deterioration or observed
structure changes. WITHIN_THRESHOLD is not evidence of stationarity;
crossing does not establish a statistically significant change, a causal
mechanism, or a calibrated retraining trigger. Network transitions and
overlapping time windows need not be independent.

## Live report and ownership

Migrate the newly introduced live report to
`sociolab.network-horizon-live-report.v2` with an explicit monitoring field
(null if no monitor registered). The v2 forecast plan, forecast, score and
evaluation artifacts are otherwise unchanged. Monitoring uses the original
receipt reader, feature model and score rows, not a second estimator.
`sociolab.network-horizon-monitor-report.v1` includes plan hashes, exact
origin/target pins and score-row hashes, threshold settings, window summaries
and a result hash. Observation counts remain available for matured missed
origins while error comparisons remain withheld.

Cache each completed window summary once per horizon and scheduled range.
Reaggregate the fixed-size new window (including missed-origin endpoint
counts where necessary); report assembly still traverses cached windows.
No incremental estimator or statistical change-point test is claimed.
A repeated refresh or late correction cannot rewrite monitoring at pinned
deadlines. Sticky withdrawal refuses the refresh and clears monitoring
alongside derived forecasts, scores and points. Results returned to the
caller are deep copies. There is no new service, writer, dependency, CI
workflow, automatic retraining or persistent forecast/alert ledger.

## Native acceptance

[Native CI #56](https://github.com/qigao/SocioLab/actions/runs/46291271239)
failed on the new test's IPC startup; the two original network tests passed.
The new nine-wave fixture exceeds the existing journal bridge MAX_WAVES=8
contract. Startup stderr was not retained by that version of the test.
Keep all production budgets and guards unchanged; expose child output on
premature startup exit.

Keep existing #55 tests and extend the same network-horizon test module by
one real IPC control. Use eight independently generated four-actor waves:
A remains fixed through w5, disjoint four-edge B starts at w6, and w7 loses
one measured dyad (0,2). Four common planned origins, direct horizons 1 and
2, two reference origins and two rolling origins. A second consumer of the
same committed IPC store registers only horizon 1, with five origins,
allowing the next overlapping rolling window within the eight-wave budget.
Check warm-up/maturity independently, old-window immutability, separate
score/coverage/structure signals, missed issuance without loss of observed
counts, plan tampering, late-revision stability and withdrawal eviction.

Verified by [native CI #57](https://github.com/qigao/SocioLab/actions/runs/46293219421) SUCCESS at exact head `a5cdf27027e9da2bb24c7f43ebe9b747356ade3e`: first rolling one-wave persistence Brier
1/3 vs reference zero, formation .25, dissolution .5. The two-wave rolling
window has 7 observed formations and 8 dissolutions, target coverage 23/24,
complete dissolution rate 1 but unavailable complete formation rate and
Brier. The single-horizon consumer's first comparison matches the dual
horizon consumer, and its second window detects the last target's coverage
loss without fabricating complete Brier. Count new window computations
(0,0,0,0,1,1,1,1) for the dual-horizon consumer and
(0,0,0,0,1,0,1,1) for the single-horizon consumer. Unchanged refresh and
late revision add no window computations. No new production code, limits,
dependencies, test methods or workflows in the fix. Full local checkout
unavailable due to GitHub DNS failure; native CI remains the acceptance
gate. No merge claimed.

## Next

[R6f.4b](observation-network-monitor-study.md) executes registered dependent-network replications, measuring study-level false alerts, detection delay and unavailability under stationary, changed and missing-observation conditions. Threshold tuning and independent holdout qualification remain subsequent work.
