"""Endpoint observation counts for a fixed directed, partially observed panel.

This module constructs no graph and imputes no dyad. Unknown states are the
declared complement of the two observed sets, not absent relationships.
"""

from __future__ import annotations

from dataclasses import dataclass
from .partial_panels import PartialNetworkPanel


_STATES = ("absent", "present", "unknown")


@dataclass(frozen=True, slots=True)
class _EndpointWave:
    time_index: int
    source_revision: str
    masks: tuple[tuple[int,int], ...]  # known, positive per source actor


def _endpoint_wave(wave,positions):
    # The public partial panel declares individual measured pairs. Convert
    # those sparse pairs once into the same endpoint arithmetic used by
    # canonical relation blocks; do not enumerate the unknown universe.
    known=[0]*len(positions)
    positive=[0]*len(positions)
    for source,target in wave.observed_present:
        i,j=positions[source],positions[target]
        known[i]|=1<<j
        positive[i]|=1<<j
    for source,target in wave.observed_absent:
        known[positions[source]]|=1<<positions[target]
    return _EndpointWave(wave.time_index,wave.source_revision,tuple(zip(known,positive)))


def _period_report(before: _EndpointWave, after: _EndpointWave, dyad_count: int) -> dict[str, object]:
    aa=ap=au=pa=pp=pu=ua=up=union=0
    old_known_count=new_known_count=old_positive_count=new_positive_count=0
    for (ok,op),(nk,np) in zip(before.masks,after.masks):
        oa,na=ok ^ op,nk ^ np
        aa+=(oa & na).bit_count()
        ap+=(oa & np).bit_count()
        au+=(oa & ~nk).bit_count()
        pa+=(op & na).bit_count()
        pp+=(op & np).bit_count()
        pu+=(op & ~nk).bit_count()
        ua+=(na & ~ok).bit_count()
        up+=(np & ~ok).bit_count()
        union+=(ok | nk).bit_count()
        old_known_count+=ok.bit_count()
        new_known_count+=nk.bit_count()
        old_positive_count+=op.bit_count()
        new_positive_count+=np.bit_count()
    uu=dyad_count-union
    transition_counts = {
        "absent": {"absent": aa, "present": ap, "unknown": au},
        "present": {"absent": pa, "present": pp, "unknown": pu},
        "unknown": {"absent": ua, "present": up, "unknown": uu},
    }
    return {
        "before_time_index": before.time_index,
        "after_time_index": after.time_index,
        "before_source_revision": before.source_revision,
        "after_source_revision": after.source_revision,
        "transition_counts": transition_counts,
        "known_overlap": aa + ap + pa + pp,
        "observed_hamming_distance": ap + pa,
        "observed_additions": ap,
        "observed_removals": pa,
        "observed_absent_both": aa,
        "observed_present_both": pp,
        "coverage_gained": ua + up,
        "coverage_lost": au + pu,
        "unknown_both": uu,
        "observed_before": old_known_count,
        "observed_after": new_known_count,
        "positive_count_before": old_positive_count,
        "positive_count_after": new_positive_count,
        "positive_count_change": new_positive_count - old_positive_count,
        "positive_net_change_decomposition": {
            "observed_additions_minus_removals": ap - pa,
            "coverage_gained_present_minus_lost_present": up - pu,
            "sum": (ap - pa) + (up - pu),
        },
    }


def partial_panel_report(panel: PartialNetworkPanel) -> dict[str, object]:
    """Count all nine directed endpoint transitions without completing a graph.

    Only observed absent -> present and present -> absent count as observed
    additions/removals. Unknown-to-known transitions gain coverage and the
    reverse lose coverage; unknown at both endpoints remains unknown. Equal
    endpoint states do not establish that a relation stayed unchanged during
    the interval. Source and population declarations are not authenticated.
    """
    if not isinstance(panel, PartialNetworkPanel):
        raise TypeError("partial observation report requires a PartialNetworkPanel")
    actor_count = len(panel.actors)
    dyad_count = actor_count * (actor_count - 1)
    waves = []
    for wave in panel.waves:
        present, absent = len(wave.observed_present), len(wave.observed_absent)
        waves.append({
            "time_index": wave.time_index,
            "source_revision": wave.source_revision,
            "state_counts": {"absent": absent, "present": present, "unknown": dyad_count - present - absent},
            "observed_dyad_count": present + absent,
        })
    positions={actor:i for i,actor in enumerate(panel.actors)}
    endpoints=[_endpoint_wave(wave,positions) for wave in panel.waves]
    return {
        "kind": "PARTIAL_NETWORK_OBSERVATION_REPORT",
        "dataset_id": panel.dataset_id,
        "dataset_hash": panel.content_hash,
        "origin": panel.origin,
        "source_reference": panel.source_reference,
        "relation": panel.relation,
        "population_definition": panel.population_definition,
        "observation_definition": panel.observation_definition,
        "actor_count": actor_count,
        "wave_count": len(panel.waves),
        "dyad_universe_count": dyad_count,
        "state_order": list(_STATES),
        "reported_scope": "fixed directed offdiagonal declared actors",
        "waves": waves,
        "periods": [
            _period_report(before, after, dyad_count)
            for before, after in zip(endpoints, endpoints[1:])
        ],
        "graph_analyses": {"status": "NOT_RUN", "reason": "observation-state counts only; no graph constructed"},
        "unknown_dyads_imputed": False,
        "endpoint_comparison_only": True,
        "source_claim_verified": False,
        "population_boundary_qualified": False,
        "model_fitted": False,
        "causal_effect_identified": False,
        "meaning": "declared endpoint observations and coverage changes; no intermediate event counts or causal attribution",
    }
