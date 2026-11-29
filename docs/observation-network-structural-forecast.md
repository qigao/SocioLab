# R6f.3b — Nested dyad-history and structural direct-horizon forecasts

Refs #23. [PR #112](https://github.com/qigao/SocioLab/pull/112), [native CI #53](https://github.com/qigao/SocioLab/actions/runs/46287509514), exact head `402b31e2edcc0fd4feef5a21b11199e66747c0c8`, passed 539 methods and twenty workloads after the shared capture argument migration. [Retained actual native evidence](experiments/2026-11-28-llm/native-run-53-network-horizon-validation.json). One-wave pooled Brier was 0.6666666666666666 for persistence and 0.16666666666666666 for the original state-only direct frequency. The two-wave primary comparison was withheld because one of the 36 planned origin-known dyads lacked its target. These are synthetic control results, not empirical prediction.

## One fixed direct-horizon pipeline

Extend the existing network horizon plan/issue/score/evaluate APIs and canonical relation endpoint masks. Replace v1 plan/forecast/score/evaluation with v2; no compatibility decoder, parallel engine or new dependency. Freeze all five model feature bundles and compare nested candidates on the same registered origin-known risk set, same horizon, same exact receipt deadline checkpoints:

| Model | Required endpoint predictors |
| --- | --- |
| persistence | current focal directed relation |
| direct_transition_frequency | current focal directed relation |
| direct_history_frequency | current and immediately previous focal relation |
| direct_reciprocal_frequency | current, previous and current reverse-direction relation |
| direct_shared_neighbor_frequency | current, previous, reverse and binary shared outgoing neighbor |

A shared outgoing neighbor is a third actor with an outgoing positive edge from both focal actors at the source endpoint. It is not a directed two-step path, community label, degree or causal effect. A known positive witness establishes presence even under partial coverage. Absence requires that no witness is possible with the remaining unknown dyads. Otherwise the feature is unknown. The reverse feature is unknown if that directed dyad was not measured. The previous focal state is unknown at the first historical endpoint or when its prior observation is incomplete.

All current-known dyads are partitioned into disjoint bit masks by the required nested feature state (absent/present/unknown). Unknown focal origin dyads remain outside the declared risk set; unknown *additional features* remain inside it, with unavailable predictions. This distinction avoids favorable complete-case selection. For each direct horizon and past source-target endpoint pair, accumulate known target absence/presence and unknown target counts in each feature stratum. The first historical wave is included as an explicit unknown-previous stratum, not retroactively completed. A probability is the observed fraction present in a fully known stratum with at least one known target. No smoothing, fallback to coarser models, guessed zero or use of future feature states. No one-step recursion. For a long horizon the earliest origin may have insufficient supported history for the enhanced models; retain it as unavailable rather than silently changing the frozen schedule.

The baseline training transition count remains the canonical nine-state descriptive summary. The new per-model risk tables and probabilities are aggregate feature-stratum counts, never actor identities or individual predicted edges. No new persisted store or raw export. The v2 artifact binds model features, selected receipt metadata, per-stratum training counts, planned origin risk and exact probabilities; verify that all historical arithmetic replays before scoring. Unknown required-feature and unsupported-stratum origin counts are separate from target-missing counts. Every model retains the identical known-origin denominator, with unavailable predictions contributing to missing coverage, not loss zero. The full-risk-set Brier metric and nested paired comparison are available only with all required coverage across all planned origins. No actor/dyad IID claim, calibration, empirical qualification or automated model selection.

## Native acceptance

Migrate the original alternating relation control to the v2 artifact; its one-gap history feature must solve the alternating known law. Its existing two-gap missing-target/unsupported-stratum guards and deadline, tamper, late correction, withdrawal gates remain. Add one substantive synthetic actual receipt control with twelve planned waves, eight initial waves and four common one-gap origins. Generate the next relation by an independently specified Boolean law: exactly one of the reverse tie or shared outgoing-neighbor indicator is true. The four initial directed edges are fixed in the test; no model determines the generated target. Expect full 48-dyad evaluation for every model, exact zero Brier for the full known-law feature group, and improvement over history-only and reciprocal-only features. Inspect known-positive versus unresolved shared-neighbor witnesses, proven absence, unknown reverse direction, disjoint partition counts, missing feature and unsupported strata. The fixture is a designed structural law, not evidence that real network evolution obeys it.

540 planned methods and twenty original workloads, existing workflow, no new external libraries or new CI workflow. Exact-head native CI pending; no full local native execution, merge or empirical qualification claimed. New actual report emitted by existing horizon test suite.

## Next R6f.3c

Connect network endpoint prediction to the existing verified live receipt consumer or a shared receipt reader. Reuse exact deadline pins, current withdrawal, immutable history and caller-controlled scoring, without a second writer or independent persistence system. Then study degree/community forecast estimands, larger independent synthetic designs and R6f.4 drift monitoring. This slice still uses the stopped-store access profile; it does not claim live network-target issuance, centrality or community predictions, or incremental model updates.
