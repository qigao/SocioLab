# R7c — Fixed-budget model-conditional and recorded allocation policy value

Refs #25, #26. Stacked on [R7b #135](https://github.com/qigao/SocioLab/pull/135)
at exact HEAD `c9d5c96a8d89fd6c4addaad806a812b2eb23c0c7`, [native CI #81](https://github.com/qigao/SocioLab/actions/runs/46369372752)
SUCCESS. [Actual native evidence](experiments/2026-11-28-llm/native-run-81-network-recorded-interference.json)
retains the eight-trial outcome/uptake/assignment records' aggregate
results, two noncompliance mismatches, one unknown uptake, one missing
outcome and unchanged pinned replay. Scientific acceptance remains open.
The finite fixture was preregistered in [#26](https://github.com/qigao/SocioLab/issues/26#issuecomment-7271130847)
with [independent combinatorial reference](https://github.com/qigao/SocioLab/issues/26#issuecomment-7271151015).

## Registered allocation policies

Reuse the R7b complete synthetic baseline, canonical trial-source and
assignment verification, frozen analysis prefixes and finite uniform
logging distribution. Extract the common recorded-trial loader, preserving
the existing exposure estimator and its report semantics. Freeze the
policy plan at the actual baseline and before the independent measurement
journals begin collecting. Bind the original record-plan hash, declared
partition of the canonical roster, fixed cardinality budget, model
conditions, actual NetworkX version and exact policy-support hashes.
No candidate policy depends on observed evaluation outcomes.

The candidate distribution is uniform over its frozen feasible support:
uniform all fixed-budget allocations; deterministic highest incoming
degree; deterministic highest directed unweighted betweenness (original
NetworkX); uniform allocations with group counts differing by at most
one; and deterministic exact model maximizer at the registered positive
joint condition. Break deterministic ties by lexicographic canonical
actor order. Declared groups are not inferred social identities. Each
policy has the same roster and budget; no actor recommendation or
intervention action is exported. Exhaustive enumeration is explicitly
bounded to the existing 2–8 actor reference scope, not a generic solver.

## Two distinct policy quantities

1. The model-conditional value is the exact mean of the declared
   generated whole-network outcome over the policy distribution q.
   Reuse the prior additive synthetic response function with own
   assignment and any assigned outgoing baseline neighbor. Compare
   null, direct-only, spillover-only, joint, and adverse-spillover
   conditions. Recompute each condition's oracle value and report
   the fixed registered policies' gaps; do not retune them. All
   modeled outcomes must lie in the registered measurement bounds.
2. The recorded policy statistic is the mean across actual pinned
   trials of q(Z)/p(Z) times the observed whole-network mean, where
   p is the registered uniform logging policy. Check full allocation
   support, not merely whether individual exposure cells are possible.
   Return null for any target allocation outside p's support. Retain
   all trials, including zero-weight trials. Report positive/zero
   weight counts, exact sum/max weights and ESS. With no positive
   observed weight, withhold estimate and SE rather than claiming a
   zero real effect. A paired contrast against the uniform policy
   uses signed weight difference on the same observed trial; uncertainty
   is calculated across whole-network trials under the declared reset
   assumptions, not independent people.

Missing outcomes on nonzero-weight trials withhold point estimates/SE.
Use declared score endpoints and signed weights to obtain the exact
range of the realized statistic over possible completions. Zero
weights, including exact cancellation, cannot introduce missingness.
These are not causal identification or confidence bounds. Model values
remain available in a synthetic scenario even when the logged assignment
design does not support a policy; never substitute them for observed
estimates. Noncompliance remains assignment-policy interpretation,
not a treatment-received effect. Source identity, clock, independent
reset, exposure adequacy and empirical causal validity are not externally
qualified.

## Native acceptance

One real six-actor fixed graph with bidirectional ABC/DEF triangles
and C→D, two treatment slots and all 15 feasible logging allocations.
Independently enumerate total neighbor exposure 57 across uniform
support and 37 across the nine balanced allocations; C,D uniquely
maximize coverage at five. Eight randomized recorded trials, frozen
looks at 4/8, one actual uptake exchange and one missing outcome
on a balanced but not bridge allocation. Check every model value
and gap against independent tuple arithmetic, including equal-budget
null/direct controls and adverse spillover loss of joint optimality.
Check exact observed policy estimates, paired signed ranges, allocation
SE and weight ESS. Distinguish no positive observed weight from
structurally unsupported logging allocations (same prospectively
registered alternative three-slot target budget), and missing outcomes
on zero-weight trials from missing outcomes in paired comparisons.
Uniform-minus-itself stays zero. Verify immutable earlier evaluation,
late registration rejection, rehashed changed law rejection and
actual source withdrawal. Preserve R7a/R7b native controls and all
research qualification flags.

No new dependency, workflow, optimizer, writer, compatibility layer
or real intervention. Exact new HEAD native CI pending; no full local
native run performed.

Next: R7d — sensitivity to heterogeneous network exposure and response
assumptions, independent policy logging support/precision comparison,
and bounded comparison to an existing diffusion model only where its
registered semantics match.
