# R6c — Community membership correspondence and observed ordinal behavior

## Verified predecessor

[PR #96](https://github.com/qigao/SocioLab/pull/96) passed [native CI #35](https://github.com/qigao/SocioLab/actions/runs/46264186609) at `3a633cdd638ef27b982d171a1f21e36ca3265328`: 526 test methods, twelve core and eight actual service workloads. [Retained actual R6b evidence](experiments/2026-11-28-llm/native-run-35-relation-turnover-validation.json). This remains synthetic engineering evidence.

## Research question

How do changes in separately observed ordinal task behavior co-occur with changes in a topology-derived community partition at adjacent closed planned waves? Community labels and arbitrary display matching choices are not persistent social identities. The new report uses the existing nonempty overlap lineage for the same fixed roster and the existing observed behavior values. It does not infer a tie or group membership from the behavior measure.

For each observable member, its old and new group intersection has one of four structural lineage categories:

| Category | Meaning |
| --- | --- |
| same_member_set | Identical old and new member sets |
| split_only | Old group overlaps multiple new groups; new group overlaps only one old group |
| merge_only | Old group overlaps only one new group; new group overlaps multiple old groups |
| split_and_merge | Both conditions hold |

These are endpoint partition categories, not evidence of an intentional group departure, merger event or individual influence.

A separate correspondence table uses the integer overlap counts already retained by the original lineage. An anchor is a pair that is each other's unique strictly largest positive overlap. The five mutually exclusive categories, in precedence order, are:

- same_member_set: exactly unchanged membership.
- tied_largest_overlap: either incident group has multiple equal largest overlap choices.
- reciprocal_anchor: this intersection is a reciprocal unique-largest pair.
- between_distinct_anchors: both incident groups have reciprocal anchors, but not with each other. This is a descriptive migration candidate under the local overlap rule, not a verified identity transition.
- unresolved_correspondence: none of the above, including a smaller split branch without its own reciprocal destination anchor.

Do not use the original maximum-weight display matching to decide movement. This local rule does not claim a globally unique assignment, and other scientifically justified correspondence definitions may differ.

## Measurement and output

For every adjacent pair, joint_community_behavior reports the 3-by-4 ordinal-direction/lineage table and 3-by-5 ordinal-direction/correspondence table. Both use the same actors with two available partitions and known behavior at both endpoints. The tables have the same marginal ordinal counts. Missing behavior does not remove a valid standalone structural analysis. If both partitions are valid but behavior has no common measurements, return NO_KNOWN_OVERLAP. If either partition cannot be computed under existing complete coverage, actor status or graph budget requirements, return NOT_RUN and null tables; distinguish known behavior with unavailable community analysis from both missing. Do not bridge skipped waves. Withdrawal and external data withholding remain unchanged.

The existing community lineage call now returns the original public summary and private actor-aligned categories; only aggregate counts leave the compute process. Reuse the existing lineage cache for unchanged partitions, and cache the joint table separately by categories and behavior values. No extra graph matching or detection pass, authoritative writer work, new RPC, new dependency or persisted format. Timeline/advance v5, analysis-result v4, core benchmark v4 and service benchmark v5 replace prior derived formats.

## Native acceptance

Extend actual detected merge/split tests to assert ties, ordinal marginals and missing behavior. Add one independent hand-counted six-actor partition fixture for reciprocal anchors, cross-anchor migration candidate, unchanged reordered membership, unresolved smaller split branch and coverage. Extend real child and IPC tests. Preserve original structural summaries, all earlier correctness/work/storage gates, no extra lineage invocation and zero joint calls on writer/recovery/catch-up paths. Twelve core and eight real matched IPC/mTLS workloads must verify coverage, exact ordinal marginals, label-invariant table accounting and cross-transport/core equality with the existing audit gate. [Native CI #36](https://github.com/qigao/SocioLab/actions/runs/46265375407) passed at `1c8fb94f04206b96c96d28b15745e84c761c1dc6`: 527 methods and twenty workloads. [Retained actual community tables and report hashes](experiments/2026-11-28-llm/native-run-36-community-behavior-validation.json). No empirical qualification claimed.

## Next

[R6d.1](observation-aligned-source-layers.md) begins aligned independent source-layer analysis on the existing verified semantic panel. Reuse existing event and annotation contracts instead of inferring ties from language or treating a co-participation projection as friendship. Do not expand the synthetic packet schema without specifying measurement, eligibility, time binding and source admission. No claim of causal influence, actual motives or predictive validity.
