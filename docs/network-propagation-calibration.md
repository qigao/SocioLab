# R7g — Frozen propagation calibration and independent held-out validation

Refs #25, #26. Stacked on [R7f #139](https://github.com/qigao/SocioLab/pull/139)
at exact HEAD `0d7b6dc7bfc749d4fc7efa6ccbafa49c1aa7560a`,
[native CI #85 SUCCESS](https://github.com/qigao/SocioLab/actions/runs/46381360732).
[Actual R7f native evidence](experiments/2026-11-28-llm/native-run-85-network-propagation-observation.json)
retains five issuances, 89/144 scored cells and one error at threshold .5,
without selection or empirical qualification.

## Registration and selection

The original observation plan now registers the first analysis prefix as
calibration and all strictly later registered looks as validation. At
least two distinct registered looks are mandatory. All candidates (seed
persistence and the frozen original NDlib thresholds), roster, horizon,
source protocols and trial order are bound before collection. This
replaces the v1 observation plan rather than adding a parallel decoder;
historical evidence remains evidence for its own exact version.

At the first registered look, calibrate_propagation_forecasts uses the
existing receipt replay, actual source heads under the original writer
locks, original assignment verification and private forecast replay.
Reject late calibration as soon as a required source head advances.
For deterministic binary forecasts select the unique minimum pooled
Brier error on the full calibration block only. Incomplete planned
coverage or a tie with any candidate yields no selected model. The
persistence reference is a candidate: it can win without any propagation
gain. Do not fit extra thresholds, optimize a classification cutoff,
impute missing data or use the independent task-score records.

The caller retains the original calibration artifact and forecasts.
Artifact identity binds the plan, exact calibration receipt/forecast
hashes, scores, selection and threshold. A digest is not independent
timestamp attestation; replay detects changes to content but cannot
establish a real external observer or a secure issuance time.

## Independent validation

validate_propagation_calibration requires a later registered look,
replays the calibration artifact against only its registered prefix,
and scores the selected candidate and seed persistence on the disjoint
subsequent trials. It never reselects using validation targets.
Compute per-horizon and pooled paired Brier gain (persistence loss minus
selected loss) on the identical observed/issued cells. For planned N,
scored K and sum of paired gains D, report the exact known-cell D/K
when K>0 and complete-planned D/N only if K=N. The conservative
planned completion interval is [(D-(N-K))/N, (D+(N-K))/N].
It is not a sampling confidence interval or causal identification bound;
actor-step cells within a trial are dependent. With missing cells
withhold positive validation status even when a descriptive gain is
positive. Complete held-out positive gain is synthetic-only evidence;
a tie or loss is no improvement. No selection produces no selected
comparison; selecting persistence provides no propagation improvement.

Earlier pinned validation is immutable under later ordinary revisions;
actual sticky withdrawal invalidates even historical validation. No
individual predictions/outcomes in public reports, new dependency,
parallel propagation engine, inference of actual transmission events,
real-source qualification or automated intervention.

## Native acceptance (expected until exact new HEAD succeeds)

Reuse the existing six-actor, eight-trial native fixture and independent
test-only trajectory arithmetic, with preregistered looks 4, 6, 8. The
first four trials are complete (72 planned calibration cells);
the next two are complete (36 held-out cells). The last two deliberately
have mismatched/unknown initial states and one missing measured target;
the discordant observed target is in trial six. Thus the final
all-candidate descriptive score expects six issuances, 108/144 scored
cells and one error at .5. This is a different synthetic observation
schedule from R7f, whose actual evidence is retained unchanged.

Expect selection of .5 solely from complete calibration. The held-out
two-trial comparison expects a gain of 15/36 (5/12); the final
four-trial held-out block has 36/72 scored cells and must withhold
complete-planned gain and positive validation status. Test explicit
missing calibration and validation artifacts, no-selection validation,
late calibration, rehashed selection changes, invalid look, exact
per-horizon independent arithmetic, late correction and actual
withdrawal. The existing R7f forecast and governance gate remains
substantive. No new CI workflow or second synthetic simulator.

New exact-head native CI is required; no full local native run.
Synthetic held-out evidence is not statistical significance, model
transportability, calibrated probabilities, causal identification or
permission to make intervention decisions.
