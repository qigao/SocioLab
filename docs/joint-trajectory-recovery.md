# R4j: Repeated generated joint trajectories and calibrated parameter recovery

Refs #23 and [R4i design information](joint-design-information.md).

## Actual preceding result

[Design Information CI #1](https://github.com/qigao/SocioLab/actions/runs/46210217529) passed 276 core and eight optional native runtime tests at `667181d8`. Archive the exact [native design report](experiments/2026-11-28-llm/native-run-1-joint-design-information.json), including all 24 moment covariance/derivative rows, plan and summary, with result hash `sha256:b5f9bea2c0f76fab3612a0d02091782857b4ccdfa1f50b10ce51e1696e4dea93`. All 196,608 new period paths completed. All 24 local geometries were estimable.

For 20/40/80 actors and two waves, behavior-similarity single-panel local SD ranges were 4.956–5.522, 4.284–5.241 and 2.208–3.297. For four waves they were 2.677–3.422, 2.349–2.411 and 1.354–1.703. All twelve matched two-to-four-wave comparisons reduced local behavior-similarity SD; one of four two-wave 20-to-40-actor comparisons increased it. These were local fixed-design moment results, not observed sampling distributions.

## New experiment

Predeclare a bounded pilot using 40 and 80 actors, design seeds 17 and 29, and two generation seed labels 20261204/20261205. Rebuild the exact four-wave R4i design templates and verify their hashes, upstream descriptors, wave summaries, runtime and known truth against the archive. Use the first template state as the initial state of each independently generated trajectory. Subsequent waves are not the R4i constructed design states: the actual pinned cusna CPU simulator generates one endpoint per period under the known coefficients, and that endpoint is the exact network and ordinal-behavior start of the next period. Record independent derived period seeds, start/end state fingerprints, audited path counts and endpoint change summaries. No individual generated states are exported.

Each four-wave generated trajectory is fitted using its first two waves and using all four waves. Thus there are eight generated trajectories, four per actor count, and sixteen separate fits. There are exactly eleven parameters in the two-wave fit and fifteen in the four-wave fit; per-period network and behavior rates remain independently estimated. Generation uses the unchanged R4i known rates (2.5 and 1.5) and nine evaluation coefficients, including simX=0.4 and beh avSim=0.75.

### Calibration boundary

The upstream ordinary model constructor calculates centering from the fitted sample. A random trajectory generally changes both behavior means and similarity means. Recomputing these for fitting would change the parameterization relative to the generator. Freeze the exact five calibration constants (bounds, range, overall mean and similarity mean) from the R4i four-wave design *before* simulation. Use them for all three generated periods and both nested fits. Both bounds must still be present in the initial state. The template supplies complete masks and fixed effect configuration, not the subsequent trajectory states.

A small refactor separates the existing validated joint-data constructor from the original upstream model-binding function. The normal observed-panel `_prepare_model` still composes the same functions with the original sample-derived calibration, estimator and report. Only the new isolated research entry point replaces two centering attributes on a fresh upstream BehaviorData instance **before** the upstream MomEstimator constructs targets and dynamic tables. Preserve both the naturally computed sample calibration and the actual frozen calibration in research fit diagnostics; relabel research preprocessing explicitly. Do not mutate the original panel, production model, user-supplied observations or semantic store. Check each actual upstream dynamic table, independently recompute target statistics using the original upstream functions, and compare first-period direct CPU generation against the original period wrapper with the same seed. This experiment knows its calibration by construction; it is not an ordinary observed-data estimator validation.

### Estimation and budgets

Use the original upstream unconditional joint estimator, default sample-derived starting coefficient vector and unchanged Robbins–Monro routine; do not provide the true coefficient vector to the optimizer. Freeze distinct derived fit seeds separately from generation seeds.

Each fit uses n1=512, nD=512, n3=1024, batch2=128, n2=[8,8,12,16], giving 9,216 full-panel replicates. The new experiment has at most 294,936 period paths: 24 sequential generation paths plus 294,912 fit paths. Extra small native boundary checks are separate from this experiment's path budget. No automatic retries, seed or result selection, convergence threshold changes, parameter clipping, fallback estimates, matrix repair, or imputation. Preserve valid nonconverged fits, with the original convergence criteria and complete diagnostics. A recognized numerical linear algebra failure or unusable numerical diagnostic yields an explicit failed-fit record with its reason and successfully audited path count; structural contract violations and incomplete/truncated CPU paths fail the test, rather than being silently reclassified.

### Reporting

Report all sixteen planned fits, convergence and numerical-failure counts, and full-valid-coverage bias, RMSE, mean absolute error and descriptive error SD for both focal parameters. Report converged-only statistics separately, with their actual subset sizes; they cannot replace a full-coverage result. For each actor count compare absolute focal errors for the two-wave versus four-wave fit on the same generated trajectory, and retain improvement/worsening counts only if all planned pairs are valid. Report missing full-coverage metrics as null. Keep hashes, known truth, natural and actual calibration, initial estimates, actual fitted statistics, path audits, numerical error and convergence diagnostics. Archive framed aggregate JSON for later replay. No success criterion requires convergence or a favorable recovery trend: the experiment tests the declared execution and measurement contract and retains unfavorable scientific results.

Four trajectories per actor count are a small synthetic pilot, not a precise sampling distribution, independently replicated real-world inference, or empirical study-size recommendation. R4i used independently simulated periods starting from designed states; R4j uses sequentially generated trajectories. Accordingly, their local SDs and realized recovery errors are informative but not directly interchangeable.

## Native validation

Seven new core tests plus 276 previous (283 planned). Three new actual upstream tests plus eight previous (11 planned). Verify exact preceding evidence, distinct stream seeds, bounded states, nested prefixes, complete summary denominator and known numerical failure classification. Verify actual first-period equivalence, exact sequential state links, fixed calibration prior to target construction, unchanged ordinary model and all sixteen genuine fits. Preserve original pinned cusna/Python/NumPy/Numba environment and previous regression. No new default dependencies, installer/consumer tests, corpus/model downloads, independent estimator equivalence claim, causal identification, forecasting qualification or graph writes.

Actual CI pending. Next gate: interpret convergence and effect-specific error variability before deciding whether more independent trajectories, richer initial designs, or independent-estimator comparison are required.
