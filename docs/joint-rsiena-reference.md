# R4l: Independent RSiena fixed-parameter numerical reference

Refs #23, [R4k matched budget comparison](joint-budget-comparison.md), and the existing [joint coevolution adapter](coevolution.md).

## Actual preceding result

[Budget Comparison CI #1](https://github.com/qigao/SocioLab/actions/runs/46212944065) passed 290 core and 11 native methods at `bc73d159`. Archive the exact [full-budget comparison](experiments/2026-11-28-llm/native-run-1-joint-budget-comparison.json), including all four matched trajectories and independent fixed-estimate checks; result hash `sha256:6473fb1bd50d83e1a970000706a28f7a40471e86db1a7f88c0799a9e06b0907b`.

All 882,156 new period paths completed. The original 9,216-replicate fits converged 0/4; upstream-default 65,320-replicate fits converged 4/4. All four full-budget estimates passed an independent same-simulator moment screen. Mean independent overall moment ratio decreased from 0.61531689 to 0.07543579. However, selection RMSE increased from 0.12663767 to 0.14999724, and behavior-similarity RMSE from 0.54500214 to 0.85851690; all four matched behavior-similarity absolute errors increased. This distinguishes numerical optimization of realized sample moments from recovery of the generating coefficient. More simulation is not proof of better statistical inference.

## Independent reference gate

Stop increasing same-implementation synthetic simulation budgets. First compare the statistical meaning and simulated moment behavior of the existing joint profile against the separate R/C++ RSiena implementation. This gate is deliberately **fixed-parameter simulation, not independent estimator equivalence**. A discrepancy in target semantics or simulated moments must be visible before a comparison of fitted coefficients can be interpreted.

Use the exact CRAN mirror source [RSiena 1.5.0 at a4145a5d](https://github.com/cran/RSiena/tree/a4145a5d4dbfddc74222320fabc76cea2edc612f). The source version is pinned; the Ubuntu R runtime and installed R dependencies are recorded by sessionInfo rather than claiming a bit-identical R toolchain. Construct and execute the actual package in an isolated reference job; no R dependency in the default Python package. The original cusna runtime remains pinned as in R4i–R4k. The [RSiena 1.5.0 siena07 documentation](https://github.com/cran/RSiena/blob/a4145a5d4dbfddc74222320fabc76cea2edc612f/man/siena07.Rd) defines the output target and simulation-deviation fields. No actual human panel, s50 download, or fabricated reference output.

## Frozen comparison design

Recheck all prior archive fingerprints. Use two previously frozen constructed panel designs, each from design seed 17:

| Actors | Waves | Free parameters |
| ---: | ---: | ---: |
| 20 | 2 | 11 |
| 40 | 4 | 15 |

Use exact R4i panel matrices, ordered actors, ordinal values, parameter layout, and original sample-derived calibration (not the R4j research-only calibration override). Use the same known numerical truth, including separate rates per period, simX=0.4 and beh avSim=0.75. Rebuild and verify each actual cusna design against the archive. Two predeclared independent seed pairs (cusna/RSiena: 20261208/20261209 and 20261210/20261211). Each engine executes 4,096 full-panel replicates per design and seed block; 16,384 replicate vectors and 32,768 nominal period paths per engine. The cusna paths retain its original complete CPU path audit. RSiena supplies its actual completed Phase-3 replicate count; no separate RSiena ministep/truncation audit is claimed. Cross-engine seeds do not imply a common RNG or paired individual simulation paths.

## Model alignment and comparison

The R runner accepts the synthetic adjacency/behavior matrices and frozen named parameter vector in a private temporary directory. Use sienaDependent with allowOnly=FALSE for both dependent variables; construct net/level effects with density, reciprocity, transitive triplets, alter, ego and network similarity, plus behavioral linear, quadratic and avSim. Require exactly the specified effect identities, dependent-variable names, covariate interaction names, periods and non-fixed/non-tested effect rows. Map every parameter by its semantic key (rates identified by dependent variable and period), not by the order R happens to return.

Set the requested initialValue entries to the frozen parameter vector; use sienaAlgorithmCreate with cond=FALSE, simOnly=TRUE, useStdInits=FALSE, dolby=FALSE, nsub=0, n3=4096 and the registered seed. Call siena07 with no cluster. Require successful termination, exact Phase-3 count and actual returned theta equal to the requested vector. No estimation or reoptimization. Read actual returned requestedEffects, targets and sf. The sf matrix contains deviations from observed targets, so add the targets back before calculating the unadjusted moment means, SDs and covariance. Report actual R package/runtime metadata, range and similarity centering. No path-level data leave the private temporary directory. Do not replace the RSiena result with cusna or manually calculated values.

Compare all target components at absolute tolerance 1e-8. Compare unadjusted simulation mean differences using combined independent Monte Carlo mean SE sqrt(sd_cusna^2/n_cusna + sd_RSiena^2/n_RSiena), not a paired SE. Retain the actual differences, standardized differences, SD ratios, covariance matrices, and centering differences. Use a predeclared descriptive 4-Monte-Carlo-SE screen; it is neither a multiplicity-adjusted hypothesis test nor a proof of distributional equivalence. Zero-variance components retain explicit equal/different status and undefined standardized differences. Target disagreements, adverse moment screens and missing standardized values are research results, not silently repaired. A missing or malformed reference result, mismatched parameter vector or incomplete run fails the native contract. A complete run can be green while recording scientific disagreements.

## Validation

Seven new core tests plus 290 prior (297 planned). Two new native tests plus nine prior low-cost native tests (11 planned). Preserve complete earlier actual R4i/R4j/R4k archive verification and the original model/calibration boundaries; do not repeat the high-cost design, trajectory and budget experiments in this workflow. Run the genuine fixed-parameter comparison and retain aggregate framed plan, rows and summary with result hashes, source revision and runtime logs. No new default dependencies, installer/consumer tests, real data downloads, graph writes, independent-estimator equivalence claims, empirical parameter or causal qualification, or forecasting validation. Actual native CI pending.

Next gate: inspect observed target and fixed-parameter simulation differences effect by effect. Only after the common numerical semantics are established, compare fitted results against the independent RSiena optimizer on exactly matched panels; preserve both engines' convergence and estimate uncertainty. Do not confuse a finite set of matched simulation moments with full statistical equivalence.
