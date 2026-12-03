# R5b: Coverage-aware observation timeline and checkpoint advance

Refs #23 and [R5a observation protocol](longitudinal-observation-protocol.md).
[Observation Protocol CI #1](https://github.com/qigao/SocioLab/actions/runs/46221031137) passed all 316 methods at `9e5bbda4`; the freeze/template/preflight CLI example also completed (artifact 15294331065).

## Boundaries

Reuse the existing frozen protocol and exact packet validation without changing its preflight report. This is a private, read-only **closed-wave endpoint** analysis, not the existing event journal's live source-time tracker, a continuous event stream, a new observation-admission path, or an estimator. Synthetic packets may exercise the analysis. External observation declarations still receive preflight only and require separate admission before graph or behavior analysis. A withdrawal in any available packet (including late packets) withholds current timeline analysis and requires the separately governed review. It does not erase prior outputs.

No real participant data, raw utterances, activity records or semantic labels are introduced. Consequently the timeline does not run language analysis, person–activity projections or a joint behavior model. The relation stream must contain actual declared relation measurements, not edges inferred from speech, shared topics, attendance or behavior. The independent behavior stream remains separately measured. No participant-level ranking, inferred motives, causal influence, private actor identifiers, raw matrices or individual measurement rows are exported. Aggregate reports are still private, not certified anonymous or suitable for public release.

## Closed-wave computation

Include only waves whose declared receipt deadlines have passed at the explicit analysis instant, retaining all closed planned waves in order. Use only on-time packets that are available by the supplied instant. Pending waves remain in preflight and are not compared; missing or late packets yield entirely unknown observations, not zeros. All comparisons are between adjacent closed planned waves, never across a missing wave to a later available wave.

For each relation wave create the existing `PartialNetworkWave` from explicitly observed present/absent dyads. Reuse the nine-state endpoint comparison in `partial_changes` for every adjacent pair:
- absent to present and present to absent are observed endpoint additions and removals, not counts of intervening events;
- unknown to known and known to unknown are coverage changes, not new or lost relations;
- no known overlap is explicit, even when observed change counts are zero.

Compute NetworkX directed structure and Louvain communities (seed 0, resolution 1.0, unweighted) only for complete relation coverage on the fixed roster with no available cross-source actor-status disagreement. Missing behavior alone does not block a complete relation graph. The timeline community/component budget is 1,000 nodes and 2,000 positive edges. Exact unweighted normalized betweenness has a separate work bound of 2,000,000 units, defined as N × (N + E); exceeding it with an admitted community graph leaves the community result intact and explicitly marks centrality unavailable. The general snapshot comparison engine retains its independent 200-node/2,000-edge full-analysis budget. See [R5p structural analysis](observation-large-structure-analysis.md). A completely observed edgeless graph remains a valid graph. Reuse the existing component and community comparison helpers. Retain aggregate edge density, weak/strong component counts, isolate count, community sizes, modularity, and aggregate unweighted betweenness measures. Compare adjacent available partitions by membership overlap, and report counts of split-source and merge-destination communities and changes in the set of actors attaining positive maximum betweenness, without their identities. A zero maximum has no positive-maximum actors. An unexecuted centrality analysis instead has null measurements and an explicit NOT_RUN status; comparisons involving it retain community lineage and report unavailable centrality comparisons. The timeline and advance report schemas are v5 after [R6c community and ordinal behavior enrichment](observation-community-behavior.md), extending the original [R6a joint endpoint analysis](observation-joint-endpoint-analysis.md) and [R6b partner turnover](observation-relation-turnover.md). The authoritative endpoint format is unchanged. Community matching is descriptive, not persistent community identity or causal attribution.

For behavior, retain a sparse aggregate histogram of observed ordinal levels and the known/unknown counts. Compare direction of change only for actors with measurements at both adjacent endpoints, preserving increased, decreased, same, coverage gained/lost and unknown-both counts. These are ordinal direction counts, not a continuous behavior score or event count. Both stream-specific summaries preserve their coverage and status discrepancies; they are not merged into a causal or predictive model.

## Receipt checkpoint API

```python
from sociolab.observation_timeline import observation_timeline, advance_observation_timeline

first = observation_timeline(frozen, available_packets, as_of=first_utc)
transition = advance_observation_timeline(
    frozen, all_retained_packets, first, as_of=later_utc,
)
next_checkpoint = transition["next"]
```

Advancement requires a strictly later explicit UTC analysis instant. Validate all supplied packets against the same frozen protocol, reconstruct the complete earlier receipt subset (declared received_at no later than the earlier checkpoint), and replay the earlier report exactly. Reject deletion, silent modification, backdated insertion or a fabricated earlier report that does not match retained observations. No new packet can silently rewrite the earlier issued checkpoint. A newly arrived late packet can change receipt coverage metadata but cannot supply on-time measurements. Advance records the previous result fingerprint, complete new checkpoint, newly available packet counts and newly closed wave count. The caller retains packets/checkpoints in authorized private storage. These are hash-linked, deterministic local reports, not authenticated external timestamps, persistent storage, access controls, a tamper-proof audit ledger or a deletion API. The protocol's initial sealed-packet/no-duplicate rule still applies; corrections and withdrawals require separately governed handling.

## Reproducible fictional CLI example

Use only the checked-in fictional protocol; its packet builder invents data for demonstration and is not an actual research instrument or participant collector.

```bash
export PYTHONPATH=src
python -m sociolab observation freeze examples/observation/fictional.protocol.json > frozen.json
python examples/observation/build_fictional_packets.py > fictional-packets.json
printf '[]\n' > empty.json
python -m sociolab observation timeline frozen.json empty.json --as-of 2027-01-01T00:00:00Z > first.json
python -m sociolab observation advance frozen.json fictional-packets.json first.json --as-of 2027-01-30T00:00:00Z > advance.json
python -m sociolab observation timeline frozen.json fictional-packets.json --as-of 2027-01-30T00:00:00Z > timeline.json
```

The invented second wave has one unknown dyad and one unknown behavior measurement. All four planned waves close. The missing dyad loses and subsequently regains coverage; it cannot count as a relation removal and re-addition. Community comparisons adjacent to the partial wave are unavailable. The third-to-fourth complete relation comparison can run. The example requires the advance's next checkpoint to equal the independently replayed timeline.

## Validation

Twelve new methods plus the 316 preceding methods (328 planned). Verify unchanged original preflight, actual NetworkX community merge/split, centrality change counts, complete edgeless versus missing graph, graph budget, partial relation/behavior coverage, no gap bridging, conflicting actor statuses, external-data and withdrawal withholding, exact prior-receipt replay, late receipts, changed/deleted/backdated packets and actual CLI calls. Run the complete fictional CLI example in CI and retain only invented aggregate example artifacts. Previous independent model results remain archived and dedicated numerical workflows remain unchanged. No new default dependencies, model/corpus downloads, installer/consumer tests, graph mutation, observation admission or new estimator claims. Actual native CI pending.

Next: establish a separately reviewed authorized collection process and append-only receipt/version handling, including explicit governed corrections and withdrawal review, before connecting real observations to the analysis path. Language and activity observations require their own authorized measurement/coverage and evidence-binding protocols; do not infer them from this relation/behavior instrument.
