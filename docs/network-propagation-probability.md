# R7h — Finite threshold uncertainty and probability validation

Refs #25, #26. Stacked on [R7g #140](https://github.com/qigao/SocioLab/pull/140)
at exact HEAD `33b0ab10790993e238b8979b1358324280c02abd`.
[Native #87 SUCCESS](https://github.com/qigao/SocioLab/actions/runs/46384599619);
[retained actual native evidence](experiments/2026-11-28-llm/native-run-87-network-propagation-calibration.json)
confirms .5 selection, complete 36-cell held-out gain 5/12 and incomplete
final validation.

## Model-conditional probability

For the already registered ordered m (2–4) threshold values, run the
same original NDlib trajectory per threshold and eligible trial. Keep
persistence and all deterministic thresholds; add exactly m+1 finite
mixture candidates, uniform weights (1,...,1) and one candidate for
each threshold with weight 2 on that threshold and 1 elsewhere. The
entire candidate family is frozen before any collection and replayed
with the existing source and forecast identities. For a particular
actor and step, p = sum(w_j * I_j) / sum(w_j), where I_j is the existing
NDlib binary trajectory at threshold j. This is a mixture over a
global threshold for an entire trial, not independent node-level
threshold draws or edge transmission probabilities. No extra engine
cases, stochastic draws, optimizer, dependency or workflow.

Encode all private forecasts as integer numerators over the registered
per-model denominator (1 for deterministic candidates). Replace the
observation/forecast/score/calibration/validation schema versions;
one canonical reader, no legacy decoder. Selection still requires a
unique minimum pooled Brier loss on complete registered calibration
cells, including persistence. A selected mixture freezes its entire
weight vector; no continuous parameter fitting or re-selection.

## Probability reliability and validation

Use exact fractional squared loss (p-y)^2 for every candidate,
deterministic or probabilistic. One common scoring implementation
accumulates counts and observed positives in exact registered
probability bins for each horizon and pooled. Report the probability,
count, positives, empirical observed fraction and signed
observed-minus-predicted calibration gap, retaining empty bins as
unknown, not zero observed probability. This is descriptive bin
reliability, not a significance test or an additional calibration fit.
Actor-step cells from one trial are dependent. The incomplete-cell
Brier and paired gain completion ranges retain the full planned
denominator and conservative [0,1] and [-1,1] missing-cell bounds.

Validate only the frozen winner versus persistence on later disjoint
trials, including reliability and paired gains. Positive complete
held-out gain is improvement against persistence alone; it does not
prove calibration, superiority over every threshold, transportability
or causal effects. Missing forecasts/targets block complete validation.
No individual forecast or outcome export, real-source qualification,
external timestamp attestation, inferred transmissions or intervention.

## Native acceptance (expected, not observed on new HEAD)

Reuse the existing eight-trial six-actor fixture and exact independent
test-only trajectory arithmetic, with 4/6/8 registered looks. Change the
first four synthetic truth thresholds to [.25,1,.5,.25] before
collection; subsequent trials use .5. Keep the last two ineligible
issuances and the single discordant target in trial six. Eight
candidates use three actual NDlib trajectories per eligible trial.
Expected unique calibration winner is mixture_emphasis_2, weights
[1,1,2] over [.25,.5,1], loss sum 103/16 over 72 cells (Brier 103/1152).
Complete two-trial holdout persistence loss 16, selected loss 4,
gain 12/36 = 1/3. Final holdout only 36/72 scored; withhold complete
gain and positive validation status. Check all integer forecasts,
every exact probability-bin count/gap, all per-horizon/pooled score
arithmetic and held-out gains independently; retain actual source-head,
missingness, changed artifact, correction, withdrawal gates and prior
policy tests. R7g's different actual synthetic schedule is preserved
as exact evidence, not overwritten by the R7h fixture.

New exact-head native CI required; no full local native execution.
