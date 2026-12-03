# R4g: Fixed-design joint moment recovery

Refs #23 and [receipt-aligned joint modeling](journal-coevolution.md).

## Prior native result

[Journal Coevolution CI #1](https://github.com/qigao/SocioLab/actions/runs/46207882359) passed all 256 core methods and 2 actual cusna runtime tests at `8cb1a64d`. The original [native fit report](experiments/2026-11-28-llm/native-run-1-journal-coevolution.json) is retained without relabeling its convergence result. On the 20-person, two-wave synthetic input, the estimator audited all 576 paths, with maximum 131 steps and no truncated paths. Both the derivative and statistic covariance had numerical rank 11, but maximum absolute individual convergence ratio was 0.6537846759 and the overall ratio was 1.4964489204. Both exceed the existing numerical gate (0.1 and 0.25). The result was NOT_CONVERGED. A full numerical rank does not establish precise parameter recovery, and runtime success does not establish fit success.

## Fixed-design recovery experiment

Use the same upstream `cusna==0.1.0` CPU simulator, the same two-journal panel bridge and existing joint-effect model. For this **synthetic method-of-moments self-recovery experiment**, the target is a Monte Carlo mean of simulated moments under a known parameter vector, not the moments of an observed panel.

Why keep the design fixed? Upstream behavior preprocessing centers the behavior and pairwise similarity using the supplied waves, and infers ordinal bounds from their observed endpoints. Generating terminal networks and behaviors, then feeding them back as a different panel would silently change that preprocessing and the meaning of several generating parameters. The present experiment retains the original observed starts, original design waves, masks, parameter order, scale, centering and moment-statistic conventions. The design panel remains the existing upstream synthetic 20-person example with constructed 1–5 behavior values. It is not claimed to be a draw from the specified joint process.

The pinned upstream [MomEstimator implementation](https://github.com/artemmaltsev74-techcom/cusna/blob/313c3d2623c99ed15c1eb6fe713593c6d3915d1d/prototype/cusna/saom/mom.py) uses `self.targets` in all three estimation phases. In an isolated fresh experimental estimator only, explicitly replace that vector with the independently simulated reference mean and call the original `estimate(theta0=...)` with the frozen starting vector. The production observed-panel fit is unchanged. Do not create fake observed data, refit an observed panel, implement another optimizer, change the original simulation or repair numerical matrices. The target override is an experimental use of the pinned upstream implementation, not a supported general-purpose observed-data API.

The first study freezes the following 11-parameter vectors **before** its native run, in original upstream order:

| Parameter | Truth | Initial |
| --- | ---: | ---: |
| Network rate | 2.5 | 2.1 |
| Behavior rate | 1.5 | 1.3 |
| density | -1.3 | -1.0 |
| recip | 0.25 | 0 |
| transTrip | 0.08 | 0 |
| altX | 0.15 | 0 |
| egoX | 0.10 | 0 |
| simX | 0.4 | 0 |
| beh linear | 0.10 | 0 |
| beh quad | -0.12 | 0 |
| beh avSim | 0.75 | 0 |

Separate declared RNG streams: reference seed 20261129, fit seed 1234, validation seed 4321. The validation truth and estimate use the same validation seed (common random numbers) to compare their moment means on matched simulation streams; the validation seed is distinct from reference and fit seeds. These are simulation streams, not independent estimators or human samples.

| Stage | Full-panel replicates |
| --- | ---: |
| Reference at truth | 8192 |
| Original Robbins–Monro fit | 35328 |
| Validation at truth | 8192 |
| Validation at estimate | 8192 |
| Total for the one-period fixture | 59904 |

Explicit fit settings: n1=1024, nD=1024, n3=2048, batch2=256, n2=[20,20,30,40]. No retry, performance-based seed choice or automatic budget escalation. The API bounds reference/validation batches, fit budgets, parameter inputs and total period-path budget. All simulation batches use the existing CPU path completion/truncation audit. Invalid results fail; valid nonconverged estimates are not silently promoted. An estimate outside the declared simulation envelope is rejected rather than clipped or substituted.

## API and outputs

```python
from sociolab.joint_moment_recovery import (
    freeze_joint_moment_recovery, run_joint_moment_recovery,
)
plan = freeze_joint_moment_recovery(network_journal, outcome_journal,
    joint_panel_bundle, config)
result = run_joint_moment_recovery(network_journal, outcome_journal,
    joint_panel_bundle, plan)
```

Rebuild the original joint panel bundle on every replay and verify design, specification, runtime and preprocessing against the frozen plan. Freeze complete known and initial parameter vectors, all seeds and budgets. Retain plan, reference mean and Monte Carlo standard errors, upstream score-function derivative and statistic covariance, ranks, singular values and condition number of the derivative after row scaling by simulation standard deviation (parameter units themselves are unchanged). Zero simulation variance yields no standardized derivative. Rank is a numerical diagnostic of the estimated moment map, not proof of global identification. Retain original estimator convergence diagnostics, trace, per-parameter signed error, RMSE and maximum absolute error. The independent validation run compares truth and estimated moment means with paired Monte Carlo standard errors and differences in truth SD units. No statistical equivalence threshold, no empirical qualification, and no proof of parameter recovery from individual observed trajectories.

## Native validation

Six new pure contract tests, 256 preceding core methods (262 planned); two new runtime tests in the optional pinned cusna job plus two prior runtime tests. Retain original prior nonconverged fit evidence. The new native experiment verifies design replay, exact model parameters and reference target use, path budgets, independent validation and unchanged production inputs. Record actual results including unfavorable recovery or convergence metrics. No model/corpus downloads, new default dependency, installer/consumer test, graph mutation, actual participant measurements, causal claim or forecast validation.

Actual new native results pending. Next gate after inspecting this experiment: repeated simulated-design recovery (vary independent reference draws and starting designs), distinguish practical parameter nonidentification from numerical failures, and independently reproduce matched estimands against an established reference implementation. For observed-panel recovery, preserve generating parameter semantics under sample-dependent preprocessing rather than pretending fixed-design moment recovery proves it.
