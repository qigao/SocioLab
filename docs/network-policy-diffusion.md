# R7e — Multi-step threshold diffusion policy reference

Refs #25, #26. Stacked on [R7d #137](https://github.com/qigao/SocioLab/pull/137)
at exact HEAD `1f0a6f39f53732e3823ed85c1856dbd57fb8243f`, [native CI #83](https://github.com/qigao/SocioLab/actions/runs/46377218865)
SUCCESS. [Retained actual evidence](experiments/2026-11-28-llm/native-run-83-network-policy-robustness.json)
preserves the complete native robustness report: deterministic minimax
regret 1 vs 7/6 for the original positive-joint maximizer. These are
conditional synthetic results.

## Response and policy boundary

Freeze a separate threshold-diffusion study from the same authenticated
baseline and original six frozen allocation-policy supports. Register
2–4 positive thresholds, 2–8 synchronous propagation steps, a uint32
upstream seed and at most 256 actual engine cases before any trial
collection. The original numerical task-score records are not
diffusion adoption observations and are not used in this evaluation.
Only the baseline observation is consumed; its sticky withdrawal
blocks evaluation. Parent plan identity and prospective source-empty
checks preserve the registered comparison, not external authentication.

NDlib ThresholdModel uses incoming-neighbor exposure on directed graphs.
To preserve the earlier explicitly declared outgoing-neighbor response
direction, project each baseline edge i→j to a *synthetic opportunity*
j→i. The original journal is not modified. The direction is explicit
and bound to the projected dataset hash. No relationship, contact
opportunity, observed behavior or true transmission is inferred.
Use the original NDlib 6.0.1 model and original report reconstruction.
Every independent allocation/threshold case constructs a fresh model;
one bounded child process runs all cases to avoid repeated interpreter
startup and isolate the caller's NumPy RNG. The existing single-report
API delegates to the same worker; replace its private transport rather
than maintain two engines. No new project dependency: the existing CI
installs already-declared NDlib/six and runs original diffusion tests.

The registered seed set is adopted at step zero; report mean adopted
fraction and group adoption counts at each step, terminal value and
gap to a finite per-threshold exact oracle. The oracle is a model
reference allowed to vary across thresholds, not a frozen deployable
policy or an empirical optimization guarantee. Do not turn terminal
model status into an observed outcome or use the prior recorded-policy
estimates as diffusion validation. Report aggregate allocation traces
and policy distributions, not individual adopted identities.

## Native acceptance

Extend the actual six-actor two-triangle fixture, with baseline C→D
explicitly projected to D→C. Register thresholds .25, .5 and 1.0,
three propagation steps, two seeds and all 15 feasible allocations:
45 actual original NDlib model cases. Independently derive all four
adoption-count endpoints for each allocation from the fixed geometry,
including one-way bridge direction and delayed cascade from the
E,F seed pair at .25. At .5 cross-group seeds reach six by step two;
at 1.0 the maximum reachable count is three. Compare all traces,
every frozen policy mean trajectory and finite oracle gap with the
independent reference; reject changed orientation and invalid/late
registration. Check caller RNG and the original diffusion regression,
and an actual baseline withdrawal. Preserve previous record and
robustness acceptance; no new workflow, compatibility layer, custom
propagation engine or generic optimizer.

Exact-head native CI pending; no full local native execution. No
empirical qualification, dynamic network rewiring, latent motive
inference, multistep real-world prediction or real intervention claim.

Next: R7f — independent propagation observations and registered
multi-horizon model comparison, with source eligibility and explicit
direction/measurement contracts.
