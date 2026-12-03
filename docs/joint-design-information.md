# R4i: Actor-count and wave-count design information

Refs #23 and [R4h joint effect identification](joint-effect-identification.md).

## Actual preceding result

[Identification CI #1](https://github.com/qigao/SocioLab/actions/runs/46209244211) passed 269 core and six optional native runtime tests on `969fccfd`. Preserve the complete [actual two-seed report](experiments/2026-11-28-llm/native-run-1-joint-identification.json), result hash `sha256:fddfe840d8ffaadd82982b8fed50b355171ac19ef3f6fe484c636dae86f2c9b1`.

Both 8,192-replicate joint-truth blocks had full whitened rank 11, nuisance rank 9, and residual focal rank 2. Selection-similarity local single-path SD was 0.950094 / 0.944441, and behavior average-similarity SD was 5.077219 / 4.672634. The local focal covariance correlations were 0.041056 / 0.042739, with focal condition numbers 5.348750 / 4.952421. The two directions are numerically distinct in this particular fixed design, but the behavior direction is much weaker. This is not empirical proof of homophily/influence separation, a confidence interval, or a sample-size requirement.

## Controlled design grid

Measure whether changing the fixed design rather than merely increasing the number of Monte Carlo draws changes local sensitivity. The experiment uses the original pinned cusna 0.1.0 CPU simulator and the existing full-covariance-whitened derivative and QR nuisance profiling, with the same known numerical evaluation coefficients as R4h.

| Actors | Observed-design waves | Periods | Free parameters |
| ---: | ---: | ---: | ---: |
| 20 | 2 | 1 | 11 |
| 20 | 4 | 3 | 15 |
| 40 | 2 | 1 | 11 |
| 40 | 4 | 3 | 15 |
| 80 | 2 | 1 | 11 |
| 80 | 4 | 3 | 15 |

Use two explicit design seed blocks (17 and 29). Build each actor-count design independently with separate seeded topology and ordinal-label RNG streams. Every directed row has exactly four different non-self outgoing neighbors. Replace exactly one old outgoing neighbor per actor each later wave, choosing its replacement outside the original row; the endpoint Hamming distance is exactly twice the actor count. Each wave permutes an equal number of ordinal levels 1 through 5, independently of topology. The two-wave design is an exact prefix of the corresponding four-wave design. The fixed level marginals preserve within-size behavior mean and similarity centering (subject only to floating summation roundoff); compare the actual upstream preprocessing and reject within-size discrepancies. Report centering and the original parameter layout for every design.

These are *constructed complete synthetic design states*, not a generated SAOM trajectory, a fixed-population random sample, or copies of the earlier R4h network. They go through the existing typed LongitudinalPanel and CoevolutionSpec and actual upstream model construction. No journal or semantic store is mutated. The marginal mean outdegree is controlled, not graph density: density changes with population size, and topology and cross-size similarity centering can change. The design comparison cannot isolate a pure effect of actor count or justify real sample-size advice.

For each period assign the same known network rate 2.5 and behavior rate 1.5, but keep the two rate parameters per period independently free in the derivative. Retain all nine evaluation parameters (including simX=0.4 and beh avSim=0.75). A four-wave design has 15 free parameters, not 11. The comparison profiles 9 or 13 nuisance columns respectively. No equal-rate restriction is imposed to make the longer designs look more informative.

For each of the twelve fixed panel designs run 4,096 full-panel replicates under each of the same two new simulation seed labels (20261202 and 20261203). This yields 24 batches, 98,304 full-panel replicates and 196,608 period paths. Seed labels are paired for comparison; they do not establish the same individuals or a common random-number coupling between different panel dimensions. The simulator starts each period at the supplied design wave, not at a previously simulated terminal state. Do not interpret extra periods as an unbroken generated future trajectory.

## Measurement

At each cell, retain actual simulated moment means, covariance and score-function derivative, the prior local geometry calculation, focal single-full-panel-vector linearized SDs, ranks, singular values, and complete CPU path audit. No coefficient fitting, no change to the original estimator, no numerical repair. A cell can be NOT_ESTIMABLE; retain its reason and available diagnostics.

Report six actor/wave group summaries, each over the four design/stream combinations. Compare adjacent actor counts within each fixed wave count, and two versus four waves within each fixed actor count. For every matched design/stream label, calculate larger-design SD / smaller-design SD for both focal coefficients. Report the range and the number of lower/higher/tied SD pairs. A value below one describes lower *local model-implied moment uncertainty* for that particular design comparison, not actual estimator sampling error. Full group range or comparison summaries are unavailable if any planned cell/pair is unavailable; keep counts and available individual pairs. Neither monotonic improvement nor a particular effect size is a pass criterion. The ranges across the four combinations are descriptive, not statistical intervals.

Freeze and replay the exact prior evidence digest, all controlled panel hashes, wave manifests, parameter mappings, actual upstream descriptors, runtime, seeds and budgets. Pin the previous Python 3.12.16 / NumPy 2.3.5 / Numba 0.68.1 / cusna 0.1.0 environment in the optional native job; keep the existing core runtime unchanged. Export framed aggregate moment rows, the frozen plan and summary, bound by one complete result digest. No individual simulated paths exported.

```python
from sociolab.joint_design_information import (
    freeze_joint_design_information, run_joint_design_information,
)

plan = freeze_joint_design_information(archived_r4h_report)
result = run_joint_design_information(archived_r4h_report, plan)
```

## Validation

Seven new core methods plus the 269 preceding (276 planned); two new genuine optional cusna methods plus six preceding (eight planned). The analytic tests cover balanced design states, exact wave-prefix retention, extra free-rate layout, matched comparisons, missing/rank-deficient cells, duplicate/missing coverage and preservation of adverse comparisons. The new native tests verify actual upstream preprocessing and parameter layout, replay of the frozen design and all 24 original-simulator moment batches. The 196,608 new period paths are planned, not yet executed. No new default dependency, installer/consumer tests, corpus/model downloads, fallback, source mutation, empirical qualification, or actual sample-size recommendation.

Next gate: use the measured design-grid comparisons to select a bounded follow-on experiment on repeated generated observed trajectories, with correct generating/estimation preprocessing semantics. Compare actual estimator variability and convergence rather than treating local linearized SDs as observed sampling errors. Independently established measurement and reference-estimator validation remain open.
