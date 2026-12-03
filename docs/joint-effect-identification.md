# R4h: Separate selection and behavior similarity in a fixed joint-moment design

Refs #23 and [R4g fixed-design recovery](joint-moment-recovery.md).

## Actual preceding result

[CI #1](https://github.com/qigao/SocioLab/actions/runs/46208682769) passed 262 core and four genuine cusna runtime tests at `6a2bf1d0`. The new recovery experiment checked all 59,904 paths, fit RMSE 0.0054889965, maximum absolute parameter error 0.0156249604, max absolute individual convergence ratio 0.0566264368 and overall ratio 0.0852542683 (CONVERGED). Preserve the exact [native report](experiments/2026-11-28-llm/native-run-1-joint-moment-recovery.json).

The precision of a fit to an average of 8,192 independent simulated moment vectors does not imply precise inference from a single observed panel. In particular, selection-similarity simX recovered 0.39592975 versus truth 0.4, but its fitted standard error was 0.99604294; behavior avSim recovered 0.75148751 versus truth 0.75, with fitted standard error 4.54710446. The reference standardized derivative was full rank (11), with condition number 144.9390. These diagnostics motivate direct examination of the two similarity effects in the existing fixed model. They do not establish empirical nonidentification or causal influence.

## Experimental design

Rebuild the exact archived recovery plan, input journal bundle, original 20-person two-wave design and runtime. Reuse the original cusna 0.1.0 CPU model, its fixed 11-parameter layout, centering and ordinal bounds. No new estimator, changes to the underlying behavior data, or redefinition of the two effects.

Freeze four parameter vectors before running:

| Condition | Network simX | Behavior avSim |
| --- | ---: | ---: |
| neither | 0 | 0 |
| selection_only | 0.4 | 0 |
| behavior_only | 0 | 0.75 |
| both | 0.4 | 0.75 |

The other nine parameters remain exactly at the prior known truth, including both rates, density, reciprocity, transitivity, ego/alter and linear/quadratic behavior terms. These are two specific modeled similarity effects; zeroing them does not remove all possible network-behavior interactions in the joint process. Direction of exposure remains ego's outgoing network ties as implemented upstream.

Run each condition with 8,192 full-panel replicates at each of two distinct RNG seeds, 20261130 and 20261201. Seeds differ from all prior recovery streams. Use common random numbers within each seed block across all four conditions, and separate streams between the two blocks. Total 65,536 one-period paths. All simulator calls preserve the existing completion and truncation audit. No estimation, automatic budget escalation, new seed selection or performance-based resampling.

For each block compute paired per-replicate contrasts: selection with and without behavior similarity, behavior with and without selection similarity, and the finite factorial interaction (both minus selection-only minus behavior-only plus neither). Retain all 11 moment components, paired mean standard errors, and differences scaled by the joint-condition moment SDs. Compare contrast means across the two independent seed blocks with combined Monte Carlo standard errors. Zero variance has undefined standardized difference, not invented zero. These are descriptive simulation contrasts, not tests of empirical or statistical equivalence.

## Local moment geometry

At the full known-truth condition, use the original upstream score-function moment derivative D and the covariance S of a single simulated full-panel statistic vector. Require a full-rank, symmetric positive-definite covariance and use its Cholesky root L. Whiten the derivative W = solve(L,D). This accounts for the scales and covariance of the moments, not the units of the parameters.

Take the two focal columns of W (simX and beh avSim). Remove the column space of the remaining nine nuisance parameter directions using a full-rank QR basis, then compute the residual columns R, their numerical rank, singular values, condition number, norms and cosine. Rank uses the full whitened map scale, preventing a residual consisting only of round-off from qualifying another direction. This measures local distinguishability in the fixed design. A rank of two is not a guarantee of global identification, strong finite-sample precision or real-world separation of homophily and influence.

If the entire square whitened map and both profiled focal directions have full rank, compute the local linearized method-of-moments covariance by solving W X = I and forming X X-transpose. Retain the focal 2x2 covariance, correlation, and local SD under independent simulated moment averages of sizes 1, 16, 128, and 8192 (divide the single-path SD by the square root of the sample size). These sample sizes count independently simulated full-panel vectors, **not people, waves, or actual observed panels**. The formula describes first-order fixed-design moment uncertainty only; it is not a Fisher information claim, an empirical standard error or a confidence interval. The ratios of known focal effect sizes to single-path local SDs are descriptive. If covariance or rank checks fail, preserve NOT_ESTIMABLE with the reason and available diagnostics; no regularization, pseudoinverse, covariance repair or replacement estimate.

## API

```python
from sociolab.joint_identification import (
    freeze_joint_identification, run_joint_identification,
)

plan = freeze_joint_identification(network_journal, outcome_journal,
    joint_panel_bundle, archived_recovery_report,
    seeds=[20261130, 20261201], replicates=8192)
result = run_joint_identification(network_journal, outcome_journal,
    joint_panel_bundle, archived_recovery_report, plan)
```

Retain exact plan, condition/contrast definitions, moment covariance and derivative, per-block sensitivity, independent-seed comparison, and full path count. Individual simulated paths are not exported. The original production estimator, observed-panel input bridge and semantic admission rules remain unchanged.

## Validation

Seven new core methods plus 262 preceding (269 planned). Analytic controls verify whitening and nuisance projection against the full inverse covariance and the profiled Gram identity, orthogonal directions, sample-size scaling, degenerate-rank/indefinite covariance behavior, factorial pairing and independent-stream uncertainty. Two new optional-runtime tests plus four prior (six planned); reproduce the frozen recovery design, enforce distinct seed and plan bindings, and run all eight actual simulator batches. No new default dependencies, installer/consumer tests, model/corpus downloads, graph mutation, causal identification, observed-panel recovery qualification or independent-estimator equivalence claim. Actual CI pending.

Next gate: use the measured local sensitivity and replicated contrast results to decide whether a larger observed design or repeated independent simulated panel trajectories are needed. A separate parameter-recovery experiment must evaluate variability across generated observed trajectories without changing generating parameter semantics through sample-dependent preprocessing. Independent reference validation and genuine observed relation/behavior measurement remain open.
