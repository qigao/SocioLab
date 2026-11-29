# R6f.3c — Online network endpoint forecast and per-horizon evaluation

Refs #23; stacked on [PR #113](https://github.com/qigao/SocioLab/pull/113), exact head
`2459b36006d4e76b3b28a14c3ec3f9487bfe3efa`,
[native CI #54](https://github.com/qigao/SocioLab/actions/runs/46288810745) SUCCESS.
No new external source admitted; retain the synthetic-only profile.

## One receipt reader and one estimator

Extract the existing live sampled-head replay from CrossStoreAlignmentConsumer.
Both the original semantic alignment consumer and NetworkForecastConsumer use
the same private owned directory/file checks, authorized service head, immutable
checkpoint replay, explicit pins, incremental tail and sticky withdrawal gate.
Reuse exact network point capture, all five v2 direct-horizon estimators,
origin-known risk sets, per-horizon score arithmetic, and paired Brier summaries
with the stopped-store path. No new writer, RPC, dependency or workflow.
Existing v2 plan, issue, score and evaluation artifacts are unchanged.

```python
from sociolab.network_horizon_forecast import (
    freeze_network_forecast_plan, NetworkForecastConsumer,
)

plan = freeze_network_forecast_plan(
    frozen_protocol, initial_history_waves=3, horizons=[1, 2])
consumer = NetworkForecastConsumer(observation_store_path, service_address, plan)
# Call after each registered deadline has committed, including warm-up.
# The caller extracts the exact CURSOR from each committed wave deadline receipt.
report = consumer.refresh(cursors=closed_wave_cursor_prefix)
```

Each refresh samples a single service head, then verifies the local receipt tail
and captures exact frozen relation endpoints at the supplied consecutive deadline
pins. A selected pin must identify the committed point, match the frozen protocol,
and precede no required closure or exceed the registered availability instant.
Previously pinned waves cannot be replaced or dropped. A warm reader cannot
retroactively select an old unpinned checkpoint it has passed. A caller may start
a fresh reader with a complete historical prefix, but it cannot reconstruct
missed online issuances. No polling scheduler or external issuance attestation
is added. The caller controls refresh timing; same-account local immutable
receipt access and optional existing mTLS head access are retained. IPC is the
new native acceptance case, not a new mTLS acceptance claim.

At the actual sampled origin head, issue one immutable v2 forecast using only
the selected history. Never backdate an issuance or use a later observation as
an origin feature. Report an origin already passed without issuance as
`MISSED_ISSUANCE`, not a retrospectively issued result. Keep the previous
forecast unchanged while the writer advances. As each target pin arrives, score
only that matured horizon using the original saved probabilities and origin
feature masks. A horizon does not wait for the other horizons of its origin.
Never refit a saved forecast during live scoring. A repeat refresh at the same
head and pins neither rereads checkpoint files, refits nor rescores.

## Live report

`sociolab.network-horizon-live-report.v1` binds the frozen plan, sampled head
and as-of, count of selected wave pins, and each scheduled origin with its
immutable forecast (if issued), per-horizon target-pinned flag, status and
original score row. Distinguish pending origin, missed issuance, pending
target and scored. "SCORED" means the evaluation arithmetic ran, not that
every model has a complete risk set or that a forecast is calibrated.
The shared report exposes per-horizon planned, matured (target pin supplied),
scored and missed origin counts. Provide a matured-summary only when all
matured origins have a score; a missed issuance cannot improve a reported
comparison by disappearing from its denominator. Report complete-schedule
summary only once every planned target is pinned and scored. Existing
missing-target, unknown-feature and unsupported-stratum gates withhold
complete Brier comparisons exactly as offline. Matured-prefix summaries are
not final study estimates. All forecasts and reports are copies, not mutable
aliases of the consumer's saved artifacts.

A later correction does not change the exact deadline pins, predictions or
scores. At a sampled sticky withdrawal, refuse issuance and evaluation, clear
retained forecasts, scores and derived point measurements. Prior caller-owned
artifacts cannot be erased; a later withdrawal can arrive after the sampled
head. The reader is not a cross-store transaction. Neither target predictions
nor their outcomes are automatically written into the observation journal.

Retain one forecast per frozen origin and one score per origin/horizon in
operator-process memory, bounded by the existing protocol schedule. No
persistent forecast ledger or restart restoration; restarting can miss an
issuance and cannot reconstruct it as online. The existing expanding-history
frequency estimator still recomputes the complete training counts on each
new origin; this is incremental receipt access and scoring, not incremental
estimation. Report assembly and copying still traverse accumulated results.
No latency or throughput SLA. No individual predicted edge export, empirical
accuracy, calibrated probability, causal effect, or automated intervention.

## Native acceptance

Extend the existing seven-wave alternating-law actual receipt control with a
mirrored store served by the actual running IPC owner. Compare exact committed
cursors, three issued forecast artifacts and all six scored horizon rows
against the stopped-store implementation. Verify the one-wave target scores
before the two-wave target arrives; the final paired summaries must equal
offline, including the withheld two-wave missing-target comparison.
Assert the following planned work counts (checkpoint reads, origin fits,
horizon scores): (4,0,0), (3,0,0), (3,1,0), (3,1,1), (3,1,2),
(3,0,2), (3,0,1). Repeated unchanged refresh must add zero to all three
counts. A real later revision reads one receipt without refit or rescore;
reject pin rewind/replacement, detect a cold missed issuance, verify
returned-artifact ownership, refuse and clear derived state on withdrawal.
Preserve the independently generated structural-law test and existing native
workflow and workloads. [Native CI #55](https://github.com/qigao/SocioLab/actions/runs/46290536739) completed successfully at exact head `9ddbdc62799493f8b835db2c0ec65374b6fd6888`; the assertions passed. Full checkout/local native run unavailable here
because GitHub clone DNS fails; no new test methods, no installer/consumer
projects and no merge claimed.

## Next

[R6f.4a](observation-network-forecast-monitor.md) adds frozen rolling error, coverage and observed structure-change monitoring to the live report; statistical drift qualification remains separate.
Separately define degree/community estimands and validate larger independent
synthetic designs before empirical admission or model updating.
