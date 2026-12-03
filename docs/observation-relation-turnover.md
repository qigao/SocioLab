# R6b — Observed directed partner turnover and ordinal behavior

## Verified predecessor

[PR #95](https://github.com/qigao/SocioLab/pull/95) passed [native CI #34](https://github.com/qigao/SocioLab/actions/runs/46263224463) at `a1e1fd07ff37ba727732228b522d6eb89aa83ecd`: 526 test methods, twelve core and eight actual matched RPC workloads. [Retained joint tables and benchmark hashes](experiments/2026-11-28-llm/native-run-34-joint-endpoint-validation.json). This is synthetic engineering evidence, not a validated empirical association.

## Question and measurement

A fixed-roster actor may have the same number of measured collaboration partners at two adjacent closed waves, but a different partner set. R6a's net degree direction alone cannot distinguish that situation from the same observed set. Retain the R6a incoming/outgoing denominators and behavior directions and distinguish partner-set changes in the very same analysis.

For a comparable direction let A be the number of partners observed absent before and present after, and R the number observed present before and absent after. Net degree change is A minus R. The mutually exclusive states are:

| State | Definition |
| --- | --- |
| unchanged | A=0 and R=0 |
| additions_only | A>0 and R=0 |
| removals_only | A=0 and R>0 |
| mixed_balanced | A=R>0 |
| mixed_net_increase | A>R>0 |
| mixed_net_decrease | R>A>0 |

Unchanged includes a known empty set at both endpoints; it does not prove stability during the interval. Mixed states describe observed gains and losses, not a pairing of individual new and old partners or a causal substitution. In particular, mixed_balanced does not imply the same relationships, and equal observed degree is not evidence of a stable social relationship.

Within each incoming or outgoing direction, retain the 3-by-3 ordinal-versus-degree direction table, add a 3-by-6 ordinal-versus-turnover table, and sum observed partner additions and removals by ordinal direction over the same comparable actors. These are directed actor-partner incidences within each direction; do not sum incoming and outgoing totals as unique dyads. The joint counts are not the population-wide turnover totals when some actors lack coverage. Use the existing endpoint transition table for all jointly observed dyads, including the partial-coverage cases. No unknown dyad, absent actor or missing behavior is converted to zero or an inferred dissolution.

Require full relevant off-diagonal incident coverage at both endpoints and known ordinal measurement at both endpoints, separately for each direction. Preserve disjoint missingness counts and whole-period conflict withholding. A zero comparable denominator means NO_KNOWN_OVERLAP; zero table cells are not evidence that no change occurred. External observations, withdrawals, late measurements and missing planned waves keep the original admission and withholding rules. The data remain private aggregate synthetic evidence; no actor-specific scores, influence ranking, prediction, or claim of continuous event timing.

## Single implementation and version binding

Extend the R6a joint function rather than add a new analysis path. Compute outgoing additions/removals by bitset differences, and incoming counts by distributing changed positive bits only to fully observed incoming columns. Derive net degree and turnover from these same counts, reusing the existing adjacent-input cache. No dense unknown expansion, extra graph traversal, new writer work, model, RPC, dependency, or storage format. The original endpoint timeline, receipts, cache and authoritative event hashes remain unchanged. The existing exact-cursor analysis RPC and offline analyze command return the enriched derived timeline. Timeline/advance v4 and analysis-result v3 replace earlier derived formats. Core benchmark v3 and service benchmark v4 replace their preceding report formats, preserving the original workload and parity gates.

## Native acceptance

Extend the existing hand-counted asymmetric fixture for all six turnover states, including reversing the fixture for net decrease and checking direction-specific missingness. The original four-actor rotating partner fixture has equal degrees but all four actors in mixed_balanced, in each direction. The actual spawned child and IPC regressions must return that result. The existing missing-coverage fixture must not invent partner changes for excluded actors. No additional test methods.

Retain the same twelve core and eight service workloads. For complete rotating graphs, every comparable actor loses exactly one measured partner and gains exactly one partner per adjacent pair and direction; the ordinal stratification remains the existing deterministic expectation. The partial thousand-actor workload has no complete incident direction, so the joint tables have no comparable actors. Assert exact counts and separate additions/removals totals; retain the R6a degree gate, original correctness/work/storage gates, zero joint computations on authoritative writer paths, cross-transport equality and audit validation. [Native CI #35](https://github.com/qigao/SocioLab/actions/runs/46264186609) passed at `3a633cdd638ef27b982d171a1f21e36ca3265328`: 526 methods and all twenty workloads. [Retained actual turnover evidence](experiments/2026-11-28-llm/native-run-35-relation-turnover-validation.json). No empirical qualification claimed.

## Next

[R6c](observation-community-behavior.md) binds community membership changes to ordinal behavior observations using partition overlap and explicit correspondence ambiguity rather than arbitrary community labels. Keep group-level structural changes separate from personal psychological or causal interpretation. Real source admission, language/activity observations and independent model validation remain separate gates.
