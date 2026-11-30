# R7a — Fixed-network randomized exposure reference

Refs #25, #26. Engineering predecessor [R6f.6k #133](https://github.com/qigao/SocioLab/pull/133)
at exact HEAD `040f0b175c5912d5f93575b70aa845d503379a93`, [native CI #79](https://github.com/qigao/SocioLab/actions/runs/46360923595)
SUCCESS. [Actual archive performance evidence](experiments/2026-11-28-llm/native-run-79-network-archive-performance.json)
retains eight measured refreshes per authority, 11.842498 ms / 11.901513 ms
median, 81 archived receipt files, 3,087,535 bytes per locked scan and
zero stable historical JSON decodes/semantic replays. These are bounded
instrumented fixture measurements, not production latency estimates.

## Design and identification

Begin the causal research track with one explicitly frozen complete
synthetic observation network (2–8 actors), one allocation and one later
generated numerical task score. Freeze at an actual closed baseline
receipt head, bind its exact protocol, network masks, observed behavior
and metadata. Declare treatment and outcome source times after baseline.
Subsequent source corrections do not rewrite the original design;
sticky withdrawal prevents evaluation. Partial relations or behavior
cannot enter the reference experiment. No new observation writer,
background service, learned model, real-person intervention or outcome
admission is introduced.

The assignment is uniformly random over every binary allocation with a
declared allowed treated count. This is a finite reference design, not
independent Bernoulli assignment. Exposure e=(z,g) combines own assignment
z with whether at least one baseline outgoing neighbor is assigned
treatment g. Direction is explicit; incoming edges and post-treatment
relations are not used. Assume the fixed network and exposure mapping
are sufficient, treatment versions consistent, outcomes complete, and
the registered allocation distribution executed. These assumptions
define the synthetic law; they are not claims established about people.

For each actor i and exposure e, enumerate the exact inclusion
probability p_i(e). The finite-population target is mu(e)=sum_i Y_i(e)/n.
Estimate it using the Horvitz–Thompson mean
sum_i I(E_i=e) Y_i / (n p_i(e)). A zero inclusion probability for
any actor makes that full-population exposure mean unavailable; do
not substitute a supported subpopulation. Contrast 10–00 and 11–01
for direct effects, and 01–00 and 11–10 for spillover. Compute exact
expectation and design variance over the declared allocation set,
using paired allocation-level contrasts rather than independent dyad
variances. Retain rational arithmetic for the finite reference.

## Known-truth controls and independent draws

Generate the outcome from the independently declared additive law
baseline observed behavior + d*z + s*g. This is a synthetic numerical
task score, not an admitted future ordinal behavior measure. Use
three fixed conditions: null (0,0), direct-only (d,0), spillover-only
(0,s). The estimator only receives assigned exposures, realized
outcomes and exact design counts, not the law's coefficients. The
analytic potential-outcome means are a separate reference. Register
2–4 distinct seeds and 128–2048 draws per block; randomize independent
whole-network allocations with replacement and use identical draws
across the three conditions within each block. Report draw hashes,
means, sample standard errors and exact design standard errors.
Repeated allocations of one fixed synthetic population do not constitute
independent empirical populations or a confidence-interval validation.

## Native acceptance

Use one actual four-actor directed cycle observation journal. Freeze
the 14-allocation design (one, two or three treated actors), plus a
restricted all-on/all-off design with unsupported off-diagonal exposures.
For each condition check all four exact exposure means, four controlled
contrasts and their allocation-level variances against independent
tuple enumeration; check the actual sampled means and standard errors
against independently generated seed draws. Two blocks of 512 draws
each, matched across conditions (3,072 condition draws). Reject
invalid source-time order, incomplete baseline and retroactive freeze.
Replay after a later partial observation without changing the original
report; actual withdrawal blocks evaluation. Preserve unsupported
contrasts as NOT_ESTIMABLE and all research qualification flags false.

No new dependency, CI workflow or generic causal engine. The reference
does not yet estimate from external treatment/outcome records or prove
real-world causal validity, heterogeneous effects, dynamic interference
or calibration. Exact-head native CI pending; no full local native run.

Next: R7b — independently generated, separately receipt-bound randomized
allocation and outcome records; freeze observation/support policy and
validate missing outcome and noncompliance boundaries before considering
a broader causal estimator. Keep #25 empirical acceptance separate.
