# R7b — Receipt-bound randomized assignment and separately observed outcome

Refs #25, #26. Stacked on [R7a #134](https://github.com/qigao/SocioLab/pull/134)
at exact HEAD `eaec4296be473ddd4c04e9f282dd46e6bf91d8df`; [native CI #80](https://github.com/qigao/SocioLab/actions/runs/46364422849)
SUCCESS. [Retained native evidence](experiments/2026-11-28-llm/native-run-80-network-randomized-interference.json)
contains the actual 14-allocation, 3,072-condition-draw reference,
known-truth means and variances, unsupported exposure cells and recorded
seed estimates. All 15 network test methods passed.

## Registered observation and assignment

Keep the existing finite exposure design and exact Horvitz–Thompson
arithmetic as the sole estimator. Register a complete, synthetic
baseline at its actual closed receipt head, and three distinct
synthetic observation protocols and private journal roots: assignment,
received treatment, outcome. Each uses the original behavior packet
and receipt writer with a declared measurement role and distinct
source system. Assignment and received treatment are binary; the
outcome is a separately declared bounded numerical score. There is
no automatic conversion to a social relationship, ordinal model fit,
or inferred motive. No new source schema or writer.

Bind the same explicit synthetic actor order, ordered aligned trial
IDs and nonoverlapping assignment/receipt/outcome availability windows,
4–16 trials, one uniform finite allocation distribution, seed, and
predeclared analysis prefixes including the full schedule. All
source protocols must be registered before first assignment, and
actual collection stores must be empty at plan freeze. The actual
recorded assignment must match the frozen deterministic random draw;
unknown assignments are rejected rather than filled from the seed.
This is synthetic design reproducibility, not external randomization
or clock authentication. The registered trial-reset independence and
assignment-exposure sufficiency assumptions remain unverified.

Replay each source under its existing writer lock. Select exactly one
closed deadline cursor per trial per source. Require the exact frozen
protocol; reject nonmeasurement packet streams and mismatched receipt
lineage. Sticky withdrawal in any source or baseline blocks research.
Later corrections do not rewrite earlier pinned observations. Source
locks do not create a cross-store transaction or external authority
attestation.

## Estimation and missingness

The estimator uses only actual assigned exposures, observed outcome
and exact finite-design probabilities. The received-treatment stream
provides separate noncompliance and unknown-receipt counts. Do not
substitute actual uptake for randomized assignment, exclude
noncompliant actors, or estimate a causal as-treated effect. The
reported estimand is an assignment-exposure intention-to-treat
contrast under the declared exposure and reset assumptions; it is
not a biological/behavioral treatment effect under noncompliance.

The shared Horvitz–Thompson function retains every planned actor and
trial in the registered look. With supported exposure and complete
realized outcomes for the contrast, report the rational mean and a
whole-network allocation-level sample standard error. Do not claim
exact design variance from only realized outcomes. If a required
realized outcome is missing, report NOT_ESTIMABLE for that contrast,
with no point estimate or standard error. Compute the minimum and
maximum of the *realized HT statistic* across possible completions
within the registered score scale by substituting its endpoints in
the same estimator. This is a deterministic missing-score range,
**not** a causal partial-identification interval or a confidence
interval. Unsupported population exposure cells remain null. No
complete-case denominator, imputation, inverse-observation weighting
or unsupported exposure extrapolation.

## Native acceptance

Extend the existing suite with one real private baseline and three
separately committed source journals, eight randomized trial records,
and frozen looks at four and eight. Generate the test records with
independent tuple-based allocation arithmetic; include two known
assignment/uptake mismatches, one unknown uptake and one later
missing outcome. Compare every supported contrast's rational mean,
range and complete-case-free standard error to independently
computed values; require late revision parity, incorrect cursor
rejection, rejection of a different prospectively frozen random
allocation schedule against the same actual records, prospective
registration and actual withdrawal gating.
No participant-level outcomes are emitted. Preserve the previous
known-truth controls unchanged. The test does not qualify real
randomization, cross-person treatment interference assumptions, or
empirical causal effects.

No new dependency, workflow, fallback or second causal estimator.
Exact-head native CI pending; no full local native run performed.

Next: R7c — separate allocation-policy value from controlled exposure
contrasts, assess heterogeneous network support and model-conditional
counterfactual comparisons under explicitly registered assumptions.
