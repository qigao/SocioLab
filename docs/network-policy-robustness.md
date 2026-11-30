# R7d — Heterogeneous response, finite-scenario policy robustness and logging precision

Refs #25, #26. Stacked on [R7c #136](https://github.com/qigao/SocioLab/pull/136)
at exact HEAD `f4cf612b088e3474ece28376b77713d9b2bdb6ed`; [native CI #82](https://github.com/qigao/SocioLab/actions/runs/46375349056)
SUCCESS. [Actual native evidence](experiments/2026-11-28-llm/native-run-82-network-fixed-budget-policy.json)
retains the validated six-actor policy comparisons. Positive joint bridge
value 6 and uniform 5.6; adverse bridge value 8/3 and uniform 46/15.
The one recorded bridge hit among eight trials yields ESS 1 and very
large SE (10.625), not a qualified estimate of real intervention benefit.

## Freeze a finite uncertainty set

Reuse the exact R7c frozen baseline, policy distributions, registered
budget, source locks, trial verification and additive response arithmetic.
Refactor the common response kernel and policy summary; existing R7a–c
report contracts remain unchanged. Register 3–8 distinct explicit scenarios
before any trial collection, with a bounded integer own-assignment and
spillover coefficient per declared baseline group. Require heterogeneity
in at least one coefficient vector and both exposure mappings:
any assigned outgoing neighbor, or count of assigned outgoing neighbors.
The latter is a separate model assumption, not an estimate that the former
mapping was wrong. All outcomes across all feasible allocations must
remain within the registered score bounds; fail without clipping.

Retain all five original policies, including the fixed positive-joint
maximizer. Compare one new finite deterministic reference: minimize
maximum regret against each scenario's own oracle over all feasible
fixed-budget allocations, then maximize worst-case value and break
remaining ties by canonical roster order. Report per-scenario exact
value and gap, worst value, maximum regret and counts of strict gains
and losses against uniform. No probability distribution over scenarios,
no global optimality claim for randomized policies or larger networks,
no optimization from the observed outcome records. The registered
scenarios are hypothetical mechanisms, not inferred human traits.

## Independent logging precision sensitivity

For the same fixed-budget feasible set, compare exact hypothetical
logging laws p: uniform, half uniform/half group-balanced, and balanced
only. For each frozen target policy q and scenario-specific whole-network
generated outcome Y(z), enumerate the complete finite distribution of
q(z)Y(z)/p(z). Require all q-positive allocations supported; retain
missing structural support separately from no realized positive weight.
Report exact expectation, single-draw variance, variance of a mean at
registered trial counts, maximum weight, asymptotic ESS fraction
1/E_p[(q/p)^2], and probability of zero positive-weight draws
(1-P_p(q(Z)>0))^m for independent repeated draws. These are synthetic
design calculations, not empirical standard errors or proof of trial
independence. Alternative loggers are not executed. No unsupported value
is extrapolated. Reuse the existing recorded-policy estimator on the
original actual randomized records for every candidate, including the
minimax allocation, with its existing zero-weight and missingness gates.
Preserve original recorded estimates exactly.

## Native acceptance

Extend the existing six-actor directed fixture rather than adding another
source setup. Before collecting its eight trials, freeze four mechanisms:
positive any-neighbor (direct [1,1], spillover [2,2]); mixed any-neighbor
([2,0], [1,-1]); reverse count-neighbor ([0,2], [-1,1]); adverse
any-neighbor ([1,1], [-2,-2]). Compare independent tuple enumeration of
all 15 allocations; the expected deterministic minimax reference is A,E
with maximum regret 1, compared with 7/6 for the previous C,D maximizer.
Check every scenario value and all hypothetical logging moments for
8/16 draws against independent exact arithmetic, unsupported balanced
logging and missing outcome handling on actual records. Verify both
registered looks, source immutability, invalid score law, stale derived
support hash, late freeze rejection and sticky withdrawal. No additional
test fixture, dependency, workflow, general solver or real intervention.
No model-based attribution of personal motivation or observed heterogeneity.

The additive one-step law is not NDlib's threshold diffusion or cusna's
dynamic process. Do not silently substitute either engine. A subsequent
registered diffusion comparison must define propagation, observation
horizon and outcome contract explicitly. Exact-head native CI pending;
no full local native execution. Scientific qualification remains open.

Next: R7e — explicitly registered multi-step diffusion response model
and independent policy comparison using the existing NDlib engine,
rather than reimplementing propagation.
