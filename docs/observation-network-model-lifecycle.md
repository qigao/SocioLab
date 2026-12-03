# R6f.6a — Opt-in live model lifecycle on verified observation receipts

Refs #23. Stacked on [R6f.5e PR #122](https://github.com/qigao/SocioLab/pull/122), [native CI #65](https://github.com/qigao/SocioLab/actions/runs/46331009176) SUCCESS at exact HEAD `e9bde8b97cb119b40deda7e1a3728c01e5dc225f`. The [retained evidence](experiments/2026-11-28-llm/native-run-65-network-recovery-calibration.json) records the Compact selection and independent synthetic holdout results. This is not production qualification.

## One live consumer and existing model logic

```python
from sociolab.network_model_lifecycle import freeze_network_model_lifecycle_plan
from sociolab.network_horizon_forecast import NetworkForecastConsumer

lifecycle = freeze_network_model_lifecycle_plan(
    forecast_plan, monitor_plan,
    monitor_policy=selected_monitor_policy,
    recovery_policy=selected_recovery_policy,
    authorization_ref="synthetic-live-operator",
    rolling_history_waves=3,
    minimum_known_pairs_per_state=8,
    minimum_refit_gap_waves=2)

consumer = NetworkForecastConsumer(
    path, address, forecast_plan,
    monitor_plan=monitor_plan, lifecycle_plan=lifecycle)
report = consumer.refresh(cursors=consecutive_registered_deadline_pins)
```

The existing consumer remains the single sampled-head reader and canonical
forecast/monitor path. The optional lifecycle plan explicitly binds exact
forecast and monitor plan hashes, selected monitor/recovery policy identities,
operator authorization reference, training window, support floor and activation
gap. Validate the policy content hashes, the selected monitor thresholds and
the recovery bounds. No caller-supplied latent regime data enters this plan or
decision path. The authorization reference is a locally declared research
opt-in, not an externally verified approval or attestation that the selected
policy is appropriate for this schedule. The training history in this short
IPC control differs from the previous 20-wave study.

The recovery-aware active epoch is the explicitly selected research strategy;
the existing four matched comparison arms remain available to evaluate it.
Reuse the existing epoch trainer, score arithmetic, bounded archive and
prospective recovery decision. The original monitor is the sentinel. Its
automatic_model_update flag remains false because the monitor itself never
updates models. The opt-in lifecycle alone applies the registered research
activation rule at refresh. No new service, writer, generator, scheduler,
predictor, dependency or production update path.

## Exact-head lifecycle and failure boundaries

An operator invokes refresh at each registered deadline with the exact
consecutive cursor pins. Reuse the canonical consumer's private same-account
file ownership, service head verification, immutable prefix and withdrawal
gates. The tracker now accepts the actual sampled current cursor explicitly.
Score earlier issued forecasts once as their target pins mature, before any
new issuance. Only issue at a scheduled origin whose cursor equals the actual
sampled head and whose canonical forecast was issued. Repeated refresh at the
same head does not refit, rescore or activate again. The synthetic experiment
runner uses the same tracker and still requires its complete schedule.

Initialize the first model only at the first registered origin. If that
opportunity was missed, report MISSED_INITIALIZATION and block later lifecycle
issuances instead of backdating or silently changing the initial training
design. The separate canonical forecast/monitor path continues to report
its actual issuances. If an initialized consumer later misses an origin,
preserve the active model; report missed issuance, withhold incomplete matched
summaries, and never synthesize a missing shadow score. A subsequent genuine
origin may issue using the retained model and actual available history. An
ACTIVE status means an initialized epoch, not necessarily complete probabilities
or a valid full-risk score.

Once initialized, the existing recovery policy independently handles each
horizon: retain the initial and active epochs, score only previously issued
shadows, require contiguous matured complete-risk evidence, enforce activation
gap and supported complete rolling training history for refits, and reuse an
archived epoch only with the registered gain. No switch is authorized by an
unavailable sentinel or incomplete evidence. A later receipt does not alter
a previously pinned forecast, epoch, activation decision or score. Return
owned deep copies. At sticky withdrawal, reject refresh and clear retained
derived forecasts, scores, comparator epochs, refits, recovery archives,
activation indices, shadow evidence and monitor caches. Previously delivered
caller copies cannot be revoked; the original receipt store retention and
governance contract is unchanged.

## Reports and capacity

The live report migrates to sociolab.network-horizon-live-report.v3 with a
lifecycle field (null when no lifecycle registered). Canonical forecast,
score and monitor contents are unchanged. The nested lifecycle report binds
the plan, policy hashes, sampled head, pin count and exact forecast/score
artifacts, target availability, current active epoch, last activation
origin and retained epochs by horizon. Complete-schedule or matured-summary
Brier is withheld if any corresponding required origin is absent; the
original full-universe risk gates are preserved.

This is a bounded operator-process memory model, not durable model registry
or restart recovery. On process restart, historical lifecycle issuance cannot
be reconstructed. A new consumer that has missed the first origin is blocked.
No deletion of receipt data is implied. No latency, CPU savings or real-world
accuracy claim; comparison arms and shadow scoring do actual additional work.

## Native acceptance

Extend the existing network-horizon suite by one discovered test method
(eleven total). Use the actual IPC owner, eight waves, four actors, a
one-horizon forecast, three initial/rolling history waves, support eight and
gap two. The fixed synthetic network changes at w6, then one dyad target
is missing at w7. Register the exact selected Compact archive settings and
monitor thresholds from #65. Check the uninitialized empty refresh, explicit
plan binding and tampering, five genuine issuances and five matured targets,
initial epoch at w2, refit at w6, expected supported rolling probabilities,
matched canonical reports, historical decision and hash ownership, a cold
missed initialization, and a warm reader skipping w4. The missed origin
blocks complete matched evidence for a later switch. Confirm no repeated
fit/score/activation, late-revision immutability and withdrawal eviction
of all derived model state. The w7 incomplete target is scored only on its
observed risk and cannot establish complete Brier.

The current eight-wave bridge limit provides no sufficient later issuance
opportunity for two complete post-refit shadows followed by a restoration.
Do not claim a live archived-epoch restoration acceptance from this fixture.
The actual prospective archive reuse tests in #64/#65 remain the independent
long-sequence synthetic evidence. The live reuse path is shared, but its
native IPC acceptance requires a separate capacity/lifecycle extension.
No production limits, dependencies or workflows changed.

[Native CI #66](https://github.com/qigao/SocioLab/actions/runs/46332666507) SUCCESS at exact HEAD `2536a7dd48855ddcf146135fc4f50a09c9209042`. All eleven network test methods executed. [Retained actual evidence](experiments/2026-11-28-llm/native-run-66-network-live-lifecycle.json) confirms five forecasts, five scores, first refit at w6, cold-start refusal, late-revision immutability and withdrawal clearing. The eight-wave acceptance fixture does not validate live restoration.

## Next R6f.6b

[Long-schedule native lifecycle](observation-network-long-lifecycle.md) aligns the bridge capacity with the existing sixteen fixed-view limit and exercises real archive restoration, eviction and observation-owner restart without losing the retained consumer. Persistent consumer restart remains separate.
