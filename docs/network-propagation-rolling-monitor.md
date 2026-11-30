# R7i.3b — Rolling propagation performance monitoring

Refs #25, #26. Stacked on [R7i.3a #144](https://github.com/qigao/SocioLab/pull/144)
at `64059d28d05ae4b814337da63c12894b6818b1ae`. Native CI on
#141–#144 has not yet been observed. All preceding exact-head
acceptance gates remain prerequisites.

## Registered monitoring contract

Freeze the monitor plan before collection, against the rolling plan
identity. The first held-out trials form the fixed reference block.
Later contiguous rolling blocks cannot overlap that reference.
Require at least two whole trials in each block and enough scheduled
validation trials. Register explicit positive integer basis-point
thresholds for Brier increase, coverage drop, reliability gap increase,
and current-versus-fixed gain drop. These thresholds express descriptive
effect-size gates, not statistical tests or learned operating points.

Reuse the live consumer's retained per-trial scores. Each closed trial
is the measurement unit. Cache aggregate reference and rolling windows
and comparisons; no historical trajectory execution or actor rescoring.
Report issuance, known outcome and matched score coverage against
the full scheduled denominator. Outcome coverage remains independent
of issuance. Require every planned trial and cell to be scored in both
windows before comparing complete-trial mean Brier, current model
weighted absolute probability-bin calibration gap and paired mean
gain versus fixed topology. The calibration gap is descriptive on the
registered probability bins, not a test of empirical calibration.
Keep evidence identities for topology, forecast and score artifacts.

## Signals

- `WARMUP`: a complete later comparison window has not matured.
- `OBSERVATION_REVIEW`: incomplete coverage in either window;
  suppress model-error and gain conclusions, even when known cells
  show favorable or unfavorable error.
- `RECALIBRATION_REVIEW`: complete coverage and an explicit
  deterioration threshold crossed for current-model Brier, its
  weighted absolute reliability gap, or its gain over fixed topology.
  Comparator Brier changes are reported separately.
- `WITHIN_THRESHOLDS`: no registered deterioration threshold crossed
  with complete coverage.

No automatic parameter refit, promotion, intervention, or causal
interpretation. Ordinary revisions cannot change admitted pins.
Withdrawal or terminal source failure clears monitoring and existing
live model state. In-memory cache is bounded by the trial schedule;
persistent restart recovery is not introduced in this stage.

## Native acceptance (expected)

Extend the existing seven-service live fixture with reference trials
five and six and rolling trials seven and eight; all four thresholds
are 1000 basis points (0.10 absolute). The reference has 36/36
scored cells and current-model Brier 11/144, gain 5/144 versus fixed.
The later block has 0/36 scored cells because no paired forecast was
issued. Require observation review with coverage decline and error,
reliability, and gain signals not estimable. Check incomplete late
start reference, unchanged refresh without aggregation/recomparison,
and actual withdrawal clearing the monitor cache.

A separate arithmetic control in the same native test uses explicit
synthetic probability/target arrays and the existing scorer, not a
second diffusion engine. Four complete trials have two persistent
seeds and four susceptible actors; forecasts remain fixed while the
susceptible outcomes change between the two chronological blocks.
Expected current Brier and weighted absolute gap each rise by 1/3;
current-versus-fixed gain falls by 1/3, with unchanged fixed Brier
and full coverage. Require recalibration review. This control is not
new observed network evidence.

No new dependency or workflow. Full native execution remains pending.
Next: R7i.3c — independently validate replacement parameters on
subsequent untouched trials before any controlled model promotion.
