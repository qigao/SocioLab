# R6d.1 — Aligned source-layer observations on the frozen semantic panel

## Verified predecessor

[PR #97](https://github.com/qigao/SocioLab/pull/97), exact head `1c8fb94f04206b96c96d28b15745e84c761c1dc6`, passed [native CI #36](https://github.com/qigao/SocioLab/actions/runs/46265375407): 527 methods and all twenty workloads. [Retained R6c community tables and report hashes](experiments/2026-11-28-llm/native-run-36-community-behavior-validation.json). The existing observation service is synthetic-only.

## Measurement and alignment

Reuse the existing immutable-by-replay semantic panel, its frozen schedule, canonical cohort, activity links, selected reviewed-expression features and exact journal/sidecar receipt prefixes. Use the original snapshot materializer at those prefixes to add independent source layers. Do not add a second journal, observation store, semantic classifier, graph projection or provider. This is a separate derived research report, not an alteration of the semantic-panel input, registration or forecast schema. The caller explicitly supplies the two state-layer directions; these are report settings bound into its hash, not independently preregistered scientific hypotheses.

| Measurement | Source-time scope | Unit |
| --- | --- | --- |
| cooperation | exact window start | positive observed outgoing neighbors (directed) or incident neighbors (undirected) |
| trust | exact window start | same distinct relation unit; independent trust source |
| communication | half-open window | source-coded utterance/reply outgoing event count |
| conflict | half-open window | source-coded conflict outgoing event count |
| attendance | half-open window | complete declared activity incidence count, original selected roles |
| expression_person:action | half-open window | selected outgoing reviewed expressions to cohort persons |
| expression_topic:action | half-open window | selected outgoing reviewed expressions to topics |

The state point and window are deliberately distinct. The state counts describe observed positive ties, not weighted strength or inferred relationships. Undirected counts are actor incidences, not unique edge counts. All window count comparisons use the frozen equal-duration schedule. Each original source snapshot must have the exact fixed eligible roster; for windows the entire cohort must have full-window membership exposure. Require its own complete declared coverage before reporting a relation or event count; otherwise all actor values for that layer are null. This first profile deliberately withholds a nonmatching roster instead of silently changing the denominator or selecting an induced subset. Attendance uses the original complete-view incidences and matching native population; it shares the membership window, not communication coverage. Reviewed expressions are selected-candidate observations only, and their counts do not establish population completeness, absence of speech or true psychological state. Never treat a language label as a source-coded conflict event, a topic as an activity, or co-participation as a tie.

Compute paired 3-by-3 direction counts for each of the four source-network measures versus the remaining distinct measures, with a single comparable actor denominator per pair and disjoint left/right/both missing counts. Do not add weights or combine different units into one score. Preserve adjacent issued waves, explicit gaps, pending slots, selected source prefixes, snapshot hashes, panel hash and report digest. A gap between equal-duration windows is not continuous evolution. Only aggregates leave the analysis API; no actor rows, raw text, topic identities, or individual edges. The source declarations and candidate selections remain unqualified.

## API

```python
from sociolab.semantic_panel import analyze_aligned_source_layers

report = analyze_aligned_source_layers(dataset, store, plan, panel,
    state_directions={"cooperation": True, "trust": False})
```

The supplied plan and panel must replay exactly through the existing verifier. The direction map is mandatory; no inference or automatic fallback. The fixed cohort has an explicit 1,000-actor bound. The report uses the existing 2–32 wave schedule and selected action types. No new runtime dependency, RPC, writer work or changes to authoritative schemas.

## Native acceptance

Extend the existing semantic-panel test suite with one fictional case that adds independently declared relation and event sources, checks exact state and event counts, distinguishes attendance and selected topic expressions, changes trust coverage in a later receipt, retains the first issued wave exactly, checks paired direction counts and missingness, and rejects a narrower cohort as a comparable native population. Preserve original semantic-panel and forecast tests; 528 planned native methods and the same twenty original service/core workloads. [Native CI #37](https://github.com/qigao/SocioLab/actions/runs/46266497727) passed at `5b9d1669e6f45518f2cac93f8b493d9bc980a8ae`: 528 methods and twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-37-aligned-source-layers-validation.json). No real human data admission or empirical, causal or predictive qualification claimed.

## Next R6d.2

[R6d.2](observation-cross-store-alignment.md) implements explicit identity, source-clock, observation-point/window and receipt bindings between this semantic panel and the separate R5 observation service's closed relation/ordinal packets. Do not assume tick-to-UTC conversion, shared actor identity from similar labels, identical population scope, or that independently issued receipts are simultaneously available. First qualify a synthetic bridge and its mismatch/withdrawal controls; actual source governance and scientific validation remain separate.
