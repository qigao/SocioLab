# R4f: Receipt-aligned joint network and behavior model

Refs #23 and the existing [joint coevolution adapter](coevolution.md).

## R4e verified result

[Forecast sensitivity CI #1](https://github.com/qigao/SocioLab/actions/runs/46206928224) passed 208/208 methods at `84cfb3ea`. Preserve the exact [native result](experiments/2026-11-28-llm/native-run-1-review-forecast-sensitivity.json).

On two synthetic target folds (eight actor-forecasts), own-lag MAE was 1.079513 in both alternatives; language OLS MAE 0.492282 vs 1.040138; language plus expression-network OLS MAE approximately zero vs 1.136384. All eight joint-feature predictions changed between alternatives. The latter model changed from better than own history to worse. This is an authored known-law control, not empirical prediction.

## Why a separate joint-model bridge

The existing `cusna==0.1.0` adapter already implements unconditional, directed network/ordinal-behavior SAOM fitting. Do not invent a second estimator. Connect its existing `LongitudinalPanel` and `CoevolutionSpec` inputs to the event journal with provenance and distinct observed outcome measurements.

Semantic-action candidates and reviewed expression-count networks are *not* complete observed binary relation states. Do not threshold them, reverse their arrows, treat missing expressions as absent ties, or turn language labels into ordinal behavior measurements. They remain separate descriptive/forecast research inputs. This first bridge accepts synthetic relation-state and ordinal-outcome journals only; the original external panel adapter and its research restrictions are unchanged.

## Inputs and receipt alignment

Use two distinct `EventDataset` journals with exactly matching source clocks, a declared fixed roster of 2–200 canonical people, one population and observed relation layer, one behavior-source system/attribute, and the existing typed `CoevolutionSpec`. The source system of the ordinal attribute must be distinct from the supplied network-journal systems at each selected prefix. The outcome journal admits identity and attribute observations only. Cross-journal ID correspondence and source independence are caller declarations, not authenticated facts.

Freeze 2–32 explicit waves. Source times and time indices must increase at constant gaps; UTC receipt deadlines strictly increase, network cutoffs are nondecreasing, outcome cutoffs strictly increase. Each prefix must exist and be available by its declared deadline. For UTC source clocks the wave point must precede or equal the receipt deadline; the existing point-measurement gate rejects receipt before occurrence. Tick clocks do not imply a calendar mapping. Each journal's cohort identity resolution (including aliases mapping to that cohort) must be stable across the selected prefixes.

At each wave, use the existing directed `state` snapshot materializer (relation.observed and relation.changed only). Require declared complete coverage, exact roster, nonbipartite directed view and unit positive strengths. Zero-state evidence remains absence evidence; missing coverage is never treated as an absent edge. Select exactly one effective bounded integer point attribute for each fixed actor from the separate declared outcome source. Reject independent duplicate observations, interval attributes, missing or fractional measurements and identity drift. Preserve explicit source revisions rather than resolving differences by arrival order. Both declared ordinal endpoints must occur in the fit sample, as required by the existing upstream adapter. Its actual model construction still rejects wholly symmetric panels rather than silently changing the directed process.

```python
from sociolab.coevolution_input import CoevolutionSpec
from sociolab.journal_coevolution import (
    freeze_joint_journal_panel, replay_joint_journal_panel,
    inspect_joint_journal_model, fit_joint_journal_model,
)

spec = CoevolutionSpec(
    behavior_variable="ordinal",
    minimum=1, maximum=5,
    measurement_reference="synthetic:separate-survey",
    research_question="Exercise the joint model on declared observations.",
)
bundle = freeze_joint_journal_panel(
    relation_journal, outcome_journal,
    actors=ordered_actor_ids, population="cohort", layer="friendship",
    behavior_source={"system": "separate-survey", "attribute": "ordinal"},
    specification=spec,
    schedule=[
        {"time_index": index, "at": source_time, "as_of": receipt_deadline,
         "network_cutoff": relation_prefix, "outcome_cutoff": measurement_prefix}
        for index, source_time, receipt_deadline, relation_prefix, measurement_prefix
        in declared_slots
    ],
)
panel, spec = replay_joint_journal_panel(relation_journal, outcome_journal, bundle)
model = inspect_joint_journal_model(relation_journal, outcome_journal, bundle)
fit = fit_joint_journal_model(
    relation_journal, outcome_journal, bundle,
    seed=1234, n1=64, nD=64, n3=128, batch2=16, n2=(2, 2, 2, 2),
)
```

Bundle manifests bind the exact per-wave journal and identity prefix hashes, source snapshot, selected behavior evidence, time declarations and resulting panel/specification hashes. Replay rebuilds every original wave from the supplied journal prefixes. Later appended corrections do not rewrite an earlier bundle; using newer cutoffs explicitly creates another version. Treat bundles as private measurement artifacts. Hash consistency and declared receipt deadlines do not prove historical availability, authentic human identity, observation quality or real-data authorization.

## Joint estimation

Inspection and fitting replay the same frozen panel and pass it directly to the existing cusna model. Retain its parameter layout, targets, preprocessing, rates, parameter/uncertainty diagnostics, audited simulation path counts, numerical convergence screen and limitations. No change in the model's original six network and three behavior effects, no new model-selection logic, imputation, calibration, or fallback. For (P) transitions the existing free-parameter layout has (2P+9) parameters (separate network and behavior rates per transition). The existing model uses current simulated behavior in network choices and current simulated network in behavior choices. These are modeled associations and stochastic choices, not identified causal influence or observed behavioral probabilities. Fit is retrospective, not an issued forecast. Valid nonconvergence remains visible; invalid diagnostics are errors.

## Native validation

The regular source-runtime workflow runs 208 preceding semantic contracts, the existing 16 journal-forecast and 20 coevolution input/numerical boundary tests, and 12 new joint-bridge tests (256 planned). The optional cusna job uses the previously documented Linux x64/Python 3.12 runtime versions from the local November 27 validation, installing the optional library separately from the core regression. Two new native tests exercise the actual upstream model and low-budget CPU fit on the original upstream 20-person synthetic example, reconstructing exact network matrices and ordinal values via the two journals. Assert equality of model targets and parameter ordering with the direct upstream construction. Preserve actual fit diagnostics and 576 audited simulated period paths; a completed valid fit is not required to meet the numerical convergence screen. The second test preserves upstream rejection of wholly symmetric directed states. This is runtime integration, not parameter recovery or empirical qualification.

No new default dependency, installer/consumer test, model/corpus download, language-derived tie admission, source journal mutation, or causal claim. The new native CI and actual upstream results are pending.

Next gate: after this bridge passes, use the existing complete observed relation and independent ordinal panel to examine joint model numerical identification and known-law/independent-reference validation. Keep semantic context as a separately qualified feature; adding it as an SAOM covariate needs its own measurement and upstream effect contract. Genuine empirical joint modeling requires repeated authorized relation and behavior observations and independent verification.
