# R4d: Sensitivity of network evolution to alternative semantic reviews

Refs #23. [R4c corrected CI #4](https://github.com/qigao/SocioLab/actions/runs/46205072430) passed all 186 native contract methods on `69cc2ee4`, including independent action measurement and retained CEDAR evidence replay. Actual external review and semantic qualification remain unestablished.

## Research question and boundary

If two independently prepared human full-message action decisions differ, which selected expression-network conclusions remain stable under these two interpretations? This study is descriptive sensitivity analysis on synthetic data only. The two complete review bundles define intact alternatives A and B. Do not combine individual disputed labels into a preferred network, assign equal probabilities, infer confidence bounds, manufacture human consensus or turn these alternatives into admitted observations. R4c review artifacts and their validation are reused; a model prediction is not needed to create these hypothetical alternatives.

## Fixed analysis scope

Freeze an explicit retrospective plan after review. All test cases must share the same exact synthetic EventDataset; replay the original independent study and both complete review bundles. Fix one common source receipt prefix and declared analysis instant, a cohort of 2–200 canonical persons, selected registered action types, deterministic community seed/resolution, and explicit structural budgets. All source records must be available at the declared analysis instant. Rebind every selected context at this common prefix, reject stale content, ambiguous identities, conflicting catalogs and duplicate source interaction facts. Require each test target to belong to exactly one of 2–32 contiguous equal-duration, half-open source-time windows. The tick clock is not mapped to calendar time. UTC windows must end by the declared analysis instant. This is a retrospective common-prefix study, **not** a sequence of independently issued historical predictions.

```python
from sociolab.semantic_sensitivity import (
    freeze_review_sensitivity, evaluate_review_sensitivity,
)

settings = {
    "actors": ["A", "B", "C", "D"],
    "actions": ["support", "disagreement"],
    "seed": 0, "resolution": 1.0,
    "max_nodes": 20, "max_edges": 100,
}
windows = [
    {"wave_id": "w1", "start": 0, "end": 4},
    {"wave_id": "w2", "start": 4, "end": 8},
]
plan = freeze_review_sensitivity(dataset, cases, independent_study_plan,
    [review_a, review_b], as_of=analysis_utc, windows=windows, settings=settings)
result = evaluate_review_sensitivity(dataset, cases, independent_study_plan,
    [review_a, review_b], plan)
```

Within every window retain the common case scope: both reviewers must have resolved the whole target (CANDIDATES or NO_IN_SCOPE_ACTION). An UNRESOLVED decision by either reviewer withholds the entire case from both scenarios, preserving withheld counts and IDs. Resolved cases may still disagree; those differences are the subject of this study. Preserve every planned window. A window with no common resolved cases is NO_COMPARABLE_CASES; its structure and sensitivity are null and no adjacent evolution calculation crosses that gap. A resolved common window with zero selected expressions yields a legitimate edgeless graph on the fixed cohort, not missing data.

## Independent expression views

For each intact reviewer alternative, reuse the existing semantic eligibility check: only direct, affirmed, asserted, resolved, non-self expressions with a selected action and in-cohort actor/person subject contribute. Report noneligible candidate reasons and out-of-scope counts. Preserve event identifiers and normalized evidence offsets. Build typed person–person and person–topic expression counts. Shared topics never create person-person edges. Different actions are not summed into a universal relationship score, and count weights are not path distances. No journal/sidecar mutation or admission.

Use the original directed NetworkX graph, Louvain community, structural reachability and unweighted betweenness helpers for the person–person view. Key persons are all exact ties at a positive maximum for incoming expression count, outgoing expression count or unweighted betweenness. No positive maximum means no key persons for that measure. Community stability compares co-membership rather than display labels. Respect graph budgets: retain count and topic features if expensive structure is skipped, and return null structural comparisons. The person-topic view has counts only, no community or inferred person projection.

For each window compare edge presence in the two scenarios, count range, community-count range, co-membership changes, actor centrality ranges and top-set stability. In each adjacent comparable window pair calculate per-scenario signed changes of typed edge counts, person-person counts, actor centrality and person-topic expression counts, and compare community lineage per scenario. Mark whether the two scenario count changes share a direction. Compute the range over the two **coherent** trajectories, not independently chosen extrema in each window. A shared edge or direction is stable under these alternatives only, not established real-world truth. Changes can also reflect different selected-case coverage across windows; report planned/common/withheld counts and do not interpret counts as rates, causal effects, influence or transmission.

The report is private synthetic research material containing IDs and evidence coordinates, not a public anonymized aggregate. No raw message bytes or review identities are emitted. Scenario minima/maxima are not statistical uncertainty intervals; the two alternatives are not exhaustive. No real source admission, inferred relationship, behavioral forecast, outcome measurement or probability calibration.

## Native validation

Ten new tests plus 186 prior methods (196 planned). The authored fixture has four invented people, nine target messages, four windows and two authored complete review bundles; these are not independently gathered human labels. The first two windows deliberately exchange a B-to-C support expression between reviewer alternatives. Expected results include opposite edge-count change directions (-1 vs +1), a B betweenness maximum of 1/6 versus zero in the alternative, different community partitions, a preserved person-topic edge, rejection of reported and conditional expressions, an unscorable unresolved window and a separate resolved edgeless window. Tests also cover budget skips, cohort exclusions, exact plan replay, stale source and non-synthetic rejection. No new model calls, model downloads, raw corpus acquisition, installer/consumer tests or dependency changes. Retain archived source evidence regression. Exact-head native CI pending.

Next: if these contracts pass, compare alternative feature trajectories in the synthetic forecast protocol using matched outcome receipts, without letting alternative semantic reviews enter the admitted expression store. Real longitudinal qualification still requires authorized multi-message source data, genuinely independent reviews and an independently observed repeated behavioral outcome.
