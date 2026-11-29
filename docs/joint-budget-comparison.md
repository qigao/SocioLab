# R4k: Matched optimizer budget and independent moment check

Refs #23 and [R4j repeated trajectory recovery](joint-trajectory-recovery.md).

## Actual preceding result

[Trajectory Recovery CI #1](https://github.com/qigao/SocioLab/actions/runs/46211234079) passed 283 core and 11 native tests at `754171b4`. Archive the exact [native trajectory report](experiments/2026-11-28-llm/native-run-1-joint-trajectory-recovery.json), including all eight generated trajectories' aggregate fingerprints and all sixteen actual fitted results. Result hash: `sha256:95fa2aa8ca433913abd11cfbc0028b675dd664fbc39c4c79c4749024d69bb7b0`. All 294,936 new period paths completed, all sixteen fits had valid diagnostics, but none met the registered numerical convergence screen.

| Actors | Waves | simX RMSE | beh avSim RMSE |
| ---: | ---: | ---: | ---: |
| 40 | 2 | 0.5382 | 5.6204 |
| 40 | 4 | 0.1691 | 2.4056 |
| 80 | 2 | 0.0947 | 2.7199 |
| 80 | 4 | 0.1266 | 0.5450 |

The RMSE values describe valid but nonconverged fits; they are not a sampling distribution of converged estimators. Adding waves lowered behavior-similarity absolute error in three of four trajectories at each size, and worsened it in one. Selection RMSE increased at 80 actors. All observed paths are synthetic.

## Focused follow-on experiment

Before running, select the 80-actor, four-wave cell because it had the smallest behavior-similarity local SD range in R4i. Include all four prior trajectories in that cell, not a selection based on individual recovery errors. Do not extrapolate the result to the other twelve fits or to real participants.

Replay the exact two preceding archives, previous plan and generating templates. Reconstruct each selected trajectory with the original generation seeds, and require the complete aggregate generation result and trajectory fingerprints to match. Keep the original fitted panel, target statistics, parameter names, frozen generating calibration, natural sample calibration, upstream default starting vector and fit seed identical. Reuse the original R4j low-budget fit from the native archive instead of rerunning it. Run one new fit on each of the same four panels using the original upstream MomEstimator default budgets:

| Budget | Baseline | Full |
| --- | ---: | ---: |
| n1 | 512 | 1000 |
| nD | 512 | 1000 |
| n3 | 1024 | 4000 |
| batch2 | 128 | 256 |
| n2 | [8,8,12,16] | [40,40,60,80] |
| Full-panel replicates per fit | 9216 | 65320 |

This is a one-shot comparison of two complete budget settings, not an automatic retry, a continuation of the prior estimate, or a factorial study that isolates individual optimizer settings. The four new fits use the original cusna CPU estimator and unchanged convergence criteria. Record valid nonconvergence, recognized numerical failure, all attempt counts, estimates, diagnostics, and focal errors. Do not use truth as an initial estimate or silently replace numerical failures.

## Independent fixed-estimate moment check

For each trajectory derive a new validation seed disjoint from all R4j generation and fitting streams, and use it for both the baseline and full-budget estimates on that trajectory. The shared seed is a common-random-number comparison within the same model and design, not an independent estimator. Evaluate each fixed estimate with 4096 simulated full-panel moment vectors using the exact same calibration and targets. No fitting or data updates occur during this check.

Let d be the independent simulated moment mean minus the original observed target, and S the sample covariance of these simulated moments. Report individual ratios d_i / sqrt(S_ii), the overall whitened norm sqrt(d' S^-1 d), and mean Monte Carlo standard errors. Use a Cholesky solve after a full-rank positive-definite covariance check. A rank-deficient or non-positive-definite covariance gives an unavailable check, not a repaired matrix or a passing result. Apply the same numerical thresholds 0.1 and 0.25 descriptively to the independent moment check, keeping it distinct from the optimizer's own convergence report.

Only finite estimates inside the already declared bounded simulation envelope (positive rates <=10 and absolute parameter values <=20) are eligible for independent simulation. An invalid fit or out-of-envelope estimate retains an explicit unavailable validation record. No clipping, fallback or replacement. Structural contract errors and incomplete CPU paths fail validation.

Report paired focal absolute-error changes, original fit convergence-ratio changes, independent moment-ratio changes, complete coverage counts and full-coverage summaries. Preserve converged-subset diagnostics separately, not as a replacement for the planned denominator. A lower numerical moment residual does not guarantee lower parameter recovery error on a single random trajectory.

Maximum new period paths: 12 regenerations + 783840 full-budget fit paths + 98304 independent validation paths = 882156. Historical baseline fit paths are not counted again. Every completed simulation batch retains its original CPU path audit. All four selected trajectories are mandatory even if an earlier fit does not converge.

## Native validation

Seven new core tests plus the 283 preceding (290 planned). Verify archived results, exact budget accounting, analytic covariance whitening, unavailable covariance handling, paired complete denominator and nonreplacement of invalid estimates. Two new genuine native runtime tests verify the frozen comparison plan and execute all four full-budget fits and eight independent validation batches (as available). Retain six earlier low-cost runtime tests and three earlier actual native model/design/calibration boundary tests (11 runtime methods planned overall). The previous expensive R4i design-grid and R4j sixteen-fit experiments are not repeated in this workflow; their complete actual archives are checked in core regression and their dedicated workflows remain unchanged. Their results are historical evidence, not newly executed tests. Pin the original cusna, NumPy, Numba and Python runtime.

The new CI and actual budget comparison results are pending. This remains a four-trajectory same-implementation synthetic pilot. It cannot establish an empirical sample-size requirement, independent estimator equivalence, real-world selection/influence identification, causal effects or future-behavior prediction. No new default dependencies, installer/consumer tests, corpus/model downloads, production graph mutation, numerical repair, automatic retries or convergence criterion changes.

Next: distinguish insufficient numerical optimization from finite-observation estimation uncertainty using the matched results. Independent reference implementation verification is still required before claiming externally validated joint estimation.
