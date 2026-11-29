# R6a — Joint observed network-degree and ordinal behavior endpoint changes

## Native starting point

R5q.7d [PR #94](https://github.com/qigao/SocioLab/pull/94) passed [native CI #33](https://github.com/qigao/SocioLab/actions/runs/46261811903) at `a6b26ed6315e462a8263c175ded24b2445332366`: 525 tests and twelve core plus eight actual matched IPC/mTLS workloads, including verified bounded audit archival. [Retained native evidence](experiments/2026-11-28-llm/native-run-33-observation-audit-archive-validation.json). This establishes the existing synthetic observation runtime gate; it does not qualify a real population, external deployment or predictive model.

## Research question and measurement

For two adjacent closed planned observation waves, how do observed changes in a person's directed relation degree and independently declared ordinal task behavior co-occur? Keep the original frozen fixed roster, direction, separate relation/behavior instruments, on-time packet rules and exact commit/cursor provenance. Do not derive relation observations from language, attendance or model labels. No real participant measurements are admitted.

Two tables are reported separately: change in incoming degree against behavior direction, and change in outgoing degree against behavior direction. In either table, include an actor only when its entire relevant off-diagonal incident dyad set is known at both endpoints and its ordinal measurement is known at both endpoints. Incoming and outgoing denominators can differ. Unknown or nonpresent alters invalidate affected degree measurements rather than being treated as zero or removed from the fixed roster. No relative or partial degree is presented as full degree. A cross-source actor-status disagreement at either endpoint withholds the joint period. Missing packets remain explicit unknown coverage; comparisons never bridge a missing planned wave. External or withdrawn observations retain the existing whole-timeline withholding behavior.

The table has three ordinal directions (decreased, same, increased) crossed with three exact directed degree directions. Each direction reports its own comparable count and disjoint exclusions: relation coverage missing only, behavior coverage missing only, and both missing. Counts sum to the fixed roster when the period is not withheld; table cells sum to the comparable count. A zero comparable denominator is NO_KNOWN_OVERLAP rather than a finding of no change. No statistical significance, causal direction, influence/selection effect, latent motivation, trajectory between endpoints or forecast is asserted. No actor identifiers or individual measurements are returned; aggregate data remain private.

## Implementation and exact cursor binding

Enrich the existing timeline inside the existing standalone analysis and supervised latest-only compute worker. Use the already constructed canonical known/positive row masks. Outgoing eligibility comes from full known coverage in each source row; incoming eligibility uses the union of missing off-diagonal target bits. Compute incoming degree differences from changed positive bits only in fully known incoming columns. Existing protocol bounds apply (1,000 actors and 20 waves). Reuse the worker timeline cache for unchanged adjacent inputs, keyed by the two relation observations, behavior values and conflict states. No additional writer work, new RPC, model, graph solver, dependency, journal or persistence schema. Joint results are part of the existing result hash and are bound to the exact cursor and endpoint hash.

The derived timeline and advance report schemas move to v3, and analysis-result to v2; prior derived reports are historical, not compatibility inputs. The authoritative endpoint timeline, receipt, cursor, cache and journal formats stay unchanged. Request the existing observation analysis RPC for the current committed cursor, or run the existing offline analyze command against a stopped store. Each adjacent_changes entry includes joint_degree_behavior.

## Acceptance

One focused independent direction/coverage case supplements existing tests. Four invented actors have ordinal changes increase/same/decrease/decrease, outgoing degree directions decrease/same/increase/increase, and incoming directions increase/same/same/same. The exact joint tables are checked. Remove one measured dyad and one behavior measurement to verify distinct incoming/outgoing denominators. Extend existing partial coverage, missing relation/behavior, roster disagreement, actual spawned worker and actual IPC lifecycle tests. No duplicate algorithm or extra workflow.

Extend all twelve existing core workloads with actual joint-call measurement and expected counts from the deterministic rotating-degree workloads; require zero joint calls in authoritative write/recovery/catch-up paths. Keep all original correctness/work/storage equality gates against native #18 intact. The eight actual RPC workloads must match the new core joint tables and each other, with full TLS audit and exact cursor parity. Core benchmark schema v2 adds a separate joint summary and service benchmark v3 carries the new correctness field. Old native evidence is not rewritten. 526 planned test methods and twenty workloads. New native CI pending; no local full execution claimed.

## Next

R6b should distinguish measured network position turnover from net degree change (observed additions/removals even with unchanged degree), and predeclare a scientifically interpretable use-case and independent reference before fitting or prediction. R6a remains fictional engineering validation only; real data collection/admission, language meaning, activities, latent motives and causality remain separate research gates.
