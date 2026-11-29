"""Private read-only wave checkpoints on a frozen observation protocol.

Reuse partial endpoint and community analysis. This is not event-time
tracking, source authentication, participant admission or causal inference.
"""
from collections import Counter
from copy import deepcopy
from importlib.metadata import version

import networkx as nx

from . import observation_protocol as op
from .changes import _component_structure
from .communities import community_report, compare_communities
from .partial_changes import _period_report, _EndpointWave
from . import relation_blocks as blocks
from .semantic_llm import _digest

ENDPOINT_SCHEMA="sociolab.observation-endpoint-timeline.v1"
SCHEMA="sociolab.observation-timeline.v5"
ADVANCE="sociolab.observation-timeline-advance.v5"
MAX_COMMUNITY_NODES=1000
MAX_COMMUNITY_EDGES=2000
MAX_CENTRALITY_WORK=2_000_000


def _usable(packet):
    return packet is not None and packet["on_time"]


def _relation_wave(protocol_hash,wave,actors,packet):
    masks=blocks.row_masks(packet["data"]["measurements"]) if _usable(packet) else ((0,0),)*len(actors)
    revision=_digest([protocol_hash,wave["wave_id"],"relation",
        packet["hash"] if _usable(packet) else None])
    return _EndpointWave(wave["time_index"],revision,masks)


def _behavior_values(packet,n):
    return packet["data"]["measurements"][:] if _usable(packet) else [None]*n


def _behavior_summary(values):
    known=[v for v in values if v is not None]
    return {"known_actor_count":len(known),"unknown_actor_count":len(values)-len(known),
        "observed_level_counts":{str(k):v for k,v in sorted(Counter(known).items())},
        "status":"OBSERVED" if known else "NO_KNOWN_BEHAVIOR"}


def _behavior_changes(before,after):
    pairs=[(a,b) for a,b in zip(before,after) if a is not None and b is not None]
    return {"status":"COMPARABLE" if pairs else "NO_KNOWN_OVERLAP",
        "known_overlap":len(pairs),"increased":sum(b>a for a,b in pairs),
        "decreased":sum(b<a for a,b in pairs),"same":sum(a==b for a,b in pairs),
        "coverage_gained":sum(a is None and b is not None for a,b in zip(before,after)),
        "coverage_lost":sum(a is not None and b is None for a,b in zip(before,after)),
        "unknown_both":sum(a is None and b is None for a,b in zip(before,after)),
        "meaning":"ORDINAL_ENDPOINT_DIRECTION_NOT_BEHAVIOR_EVENT_COUNT"}


def _incident_partner_changes(before,after):
    """Exact gains/losses on complete fixed-roster incident dyads, by direction."""
    n=len(before.masks)
    full=(1<<n)-1
    missing_incoming=0
    outgoing=[]
    for i,((ok,opos),(nk,npos)) in enumerate(zip(before.masks,after.masks)):
        expected=full^(1<<i)
        missing=expected & ~(ok & nk)
        missing_incoming|=missing
        outgoing.append(None if missing else
            ((npos & ~opos).bit_count(),(opos & ~npos).bit_count()))
    # Only complete incoming columns are comparable. Count gains and losses
    # independently from changed positive bits; never expand unknown dyads.
    complete_incoming=full & ~missing_incoming
    gained=[0]*n
    lost=[0]*n
    for (_,opos),(_,npos) in zip(before.masks,after.masks):
        changed=(opos^npos)&complete_incoming
        while changed:
            bit=changed & -changed
            target=bit.bit_length()-1
            (gained if npos&bit else lost)[target]+=1
            changed^=bit
    incoming=[(gained[i],lost[i]) if complete_incoming&(1<<i) else None
        for i in range(n)]
    return incoming,outgoing


def _joint_degree_behavior_changes(before,after,old_behavior,new_behavior,conflict):
    """Aggregate paired ordinal, degree and partner-set changes on known endpoints.

    Each direction has its own complete fixed-roster incident-dyad exposure
    denominator. No partial degree, imputation, individual output or model.
    """
    n=len(old_behavior)
    result={"actor_count":n,
        "meaning":"PAIRED_OBSERVED_ENDPOINT_DIRECTIONS_NOT_CAUSAL_OR_PREDICTIVE"}
    if conflict:
        return {**result,"status":"NOT_RUN","reason":"actor_status_disagreement",
            "incoming":None,"outgoing":None}
    directions=("decreased","same","increased")
    turnover_states=("unchanged","additions_only","removals_only",
        "mixed_balanced","mixed_net_increase","mixed_net_decrease")
    def direction(a,b):
        return directions[1+(b>a)-(b<a)]
    behavior=[None if a is None or b is None else direction(a,b)
        for a,b in zip(old_behavior,new_behavior)]
    incoming,outgoing=_incident_partner_changes(before,after)

    def joint(changes):
        counts={b:{d:0 for d in directions} for b in directions}
        turnover={b:{state:0 for state in turnover_states} for b in directions}
        partner_changes={b:{"additions":0,"removals":0} for b in directions}
        compared=relation_missing=behavior_missing=both_missing=0
        for b,pair in zip(behavior,changes):
            if b is None and pair is None:
                both_missing+=1
            elif pair is None:
                relation_missing+=1
            elif b is None:
                behavior_missing+=1
            else:
                additions,removals=pair
                degree=direction(removals,additions)
                if additions and removals:
                    state=("mixed_balanced" if additions==removals else
                        "mixed_net_increase" if additions>removals else "mixed_net_decrease")
                elif additions:
                    state="additions_only"
                elif removals:
                    state="removals_only"
                else:
                    state="unchanged"
                counts[b][degree]+=1
                turnover[b][state]+=1
                partner_changes[b]["additions"]+=additions
                partner_changes[b]["removals"]+=removals
                compared+=1
        return {"status":"COMPARABLE" if compared else "NO_KNOWN_OVERLAP",
            "comparable_actors":compared,"relation_coverage_missing_only":relation_missing,
            "behavior_coverage_missing_only":behavior_missing,"both_coverage_missing":both_missing,
            "counts":counts,"turnover_counts":turnover,"partner_change_counts":partner_changes}
    incoming=joint(incoming)
    outgoing=joint(outgoing)
    return {**result,"status":"COMPARABLE" if (incoming["comparable_actors"] or
        outgoing["comparable_actors"]) else "NO_KNOWN_OVERLAP","reason":None,
        "incoming":incoming,"outgoing":outgoing}


def _structure_summary(actors,wave,coverage,conflict):
    if coverage["status"]!="ON_TIME" or coverage["present_actors"]!=len(actors) or coverage["unknown"]:
        return {"status":"NOT_RUN","reason":"incomplete_relation_coverage"},None,None
    if conflict:
        return {"status":"NOT_RUN","reason":"actor_status_disagreement"},None,None
    edges=sum(positive.bit_count() for _,positive in wave.masks)
    nodes=len(actors)
    reason=("structure_node_budget_exceeded" if nodes>MAX_COMMUNITY_NODES else
            "structure_edge_budget_exceeded" if edges>MAX_COMMUNITY_EDGES else None)
    if reason is not None:
        return {"status":"NOT_RUN","reason":reason,
            "directed_edge_count":edges,"directed_density":edges/(nodes*(nodes-1))},None,None
    graph=nx.DiGraph()
    graph.add_nodes_from(actors)
    graph.add_edges_from(blocks.mask_edges(actors,wave.masks))
    structure=_component_structure(graph)
    community=community_report(graph,algorithm="louvain",seed=0,resolution=1.0,weight=None)
    centrality_work=nodes*(nodes+edges)
    top=None
    maximum=positive_count=top_count=None
    centrality_reason=None
    if centrality_work>MAX_CENTRALITY_WORK:
        centrality_reason="exact_betweenness_work_budget_exceeded"
    else:
        centrality=nx.betweenness_centrality(graph,normalized=True,weight=None)
        maximum=max(centrality.values())
        top={a for a,v in centrality.items() if v==maximum} if maximum>0 else set()
        positive_count=sum(v>0 for v in centrality.values())
        top_count=len(top)
    result={"status":"OK","reason":None,"directed_edge_count":edges,
        "directed_density":float(nx.density(graph)),
        "weak_component_count":structure["weak_component_count"],
        "strong_component_count":structure["strong_component_count"],
        "isolate_count":len(structure["isolates"]),
        "community_status":community["status"],"community_count":community["community_count"],
        "community_sizes":sorted(len(g) for g in community["communities"]),
        "modularity":community["modularity"],
        "centrality_status":"OK" if centrality_reason is None else "NOT_RUN",
        "centrality_reason":centrality_reason,
        "centrality_work_units":centrality_work,
        "maximum_unweighted_betweenness":maximum,
        "positive_betweenness_actor_count":positive_count,
        "positive_maximum_betweenness_actor_count":top_count}
    return result,community["communities"],top


def _community_changes(actors,before,after,top_before,top_after):
    if before is None or after is None:
        return {"status":"NOT_RUN","reason":"adjacent_complete_structure_required"},None
    lineage=compare_communities(before,after,observable=actors)
    splits={x["before_index"] for x in lineage["lineage"] if "split" in x["events"]}
    merges={x["after_index"] for x in lineage["lineage"] if "merge" in x["events"]}
    centrality_comparable=top_before is not None and top_after is not None
    summary={"status":"OK","reason":None,
        "same_partition":lineage["membership_stability"]["same_partition"],
        "matched_member_fraction":lineage["membership_stability"]["matched_member_fraction"],
        "split_source_community_count":len(splits),"merge_destination_community_count":len(merges),
        "equal_weight_matching_candidate_count":len(lineage["matching_ambiguity"]["equal_weight_candidates"]),
        "centrality_status":"OK" if centrality_comparable else "NOT_RUN",
        "centrality_reason":None if centrality_comparable else "adjacent_exact_centrality_required",
        "positive_maximum_betweenness_set_same":top_before==top_after if centrality_comparable else None,
        "positive_maximum_betweenness_set_overlap_count":len(top_before&top_after) if centrality_comparable else None,
        "positive_maximum_betweenness_set_entered_count":len(top_after-top_before) if centrality_comparable else None,
        "positive_maximum_betweenness_set_left_count":len(top_before-top_after) if centrality_comparable else None,
        "meaning":"PARTITION_AND_STRUCTURAL_POSITION_CHANGE_NOT_INFLUENCE"}
    # The original lineage already contains the nonempty membership
    # intersections. Identify reciprocal strict local maxima independently
    # of the display matching; tied maxima never become migration evidence.
    old_candidates={}
    new_candidates={}
    def offer(candidates,group,other,weight):
        prior=candidates.get(group)
        if prior is None or weight>prior[0]:
            candidates[group]=(weight,[other])
        elif weight==prior[0]:
            prior[1].append(other)
    for cell in lineage["lineage"]:
        i,j=cell["before_index"],cell["after_index"]
        offer(old_candidates,i,j,cell["overlap_count"])
        offer(new_candidates,j,i,cell["overlap_count"])
    anchors={i:js[0] for i,(_,js) in old_candidates.items()
        if len(js)==1 and new_candidates[js[0]][1]==[i]}
    anchored_after=set(anchors.values())
    membership={}
    for cell in lineage["lineage"]:
        i,j=cell["before_index"],cell["after_index"]
        split,merge=i in splits,j in merges
        event=("split_and_merge" if split and merge else
            "split_only" if split else "merge_only" if merge else "same_member_set")
        if event=="same_member_set":
            alignment="same_member_set"
        elif len(old_candidates[i][1])>1 or len(new_candidates[j][1])>1:
            alignment="tied_largest_overlap"
        elif anchors.get(i)==j:
            alignment="reciprocal_anchor"
        elif i in anchors and j in anchored_after:
            alignment="between_distinct_anchors"
        else:
            alignment="unresolved_correspondence"
        for actor in cell["members"]:
            membership[actor]=(event,alignment)
    # Private actor-aligned categories stay inside the compute cache.
    return summary,tuple(membership[actor] for actor in actors)


def _joint_community_behavior(membership,old_behavior,new_behavior):
    """Cross-tab observed ordinal direction with label-invariant membership."""
    n=len(old_behavior)
    known=sum(a is not None and b is not None for a,b in zip(old_behavior,new_behavior))
    meaning="PARTITION_MEMBERSHIP_AND_ORDINAL_ENDPOINT_ASSOCIATION_NOT_CAUSAL_OR_PREDICTIVE"
    if membership is None:
        return {"status":"NOT_RUN","reason":"adjacent_complete_structure_required",
            "actor_count":n,"comparable_actors":0,"community_unavailable_only":known,
            "behavior_missing_only":0,"both_missing":n-known,
            "lineage_counts":None,"alignment_counts":None,"meaning":meaning}
    directions=("decreased","same","increased")
    events=("same_member_set","split_only","merge_only","split_and_merge")
    alignments=("same_member_set","reciprocal_anchor","between_distinct_anchors",
        "tied_largest_overlap","unresolved_correspondence")
    lineage_counts={b:{state:0 for state in events} for b in directions}
    alignment_counts={b:{state:0 for state in alignments} for b in directions}
    for (event,alignment),a,b in zip(membership,old_behavior,new_behavior):
        if a is not None and b is not None:
            direction=directions[1+(b>a)-(b<a)]
            lineage_counts[direction][event]+=1
            alignment_counts[direction][alignment]+=1
    return {"status":"COMPARABLE" if known else "NO_KNOWN_OVERLAP","reason":None,
        "actor_count":n,"comparable_actors":known,"community_unavailable_only":0,
        "behavior_missing_only":n-known,"both_missing":0,
        "lineage_counts":lineage_counts,"alignment_counts":alignment_counts,"meaning":meaning}


def observation_endpoint_timeline(frozen,packets,*,as_of):
    """Build endpoint observations without any graph analyses."""
    protocol,spec,instant,selected,withdrawal=op._collect_packets(frozen,packets,as_of)
    return _endpoint_timeline(frozen,protocol,spec,instant,selected,withdrawal,as_of)


def observation_timeline(frozen,packets,*,as_of):
    """Explicit full analysis of closed synthetic observations."""
    protocol,spec,instant,selected,withdrawal=op._collect_packets(frozen,packets,as_of)
    endpoints=_endpoint_timeline(frozen,protocol,spec,instant,selected,withdrawal,as_of)
    return _analyze_timeline(endpoints,protocol,selected)


class _TimelineCache:
    """Process-local result cache owned by one endpoint writer or analysis worker."""
    def __init__(self):
        self.entries={}
        self.hits=0
        self.misses=0

    def remember(self,key,signature,compute):
        prior=self.entries.get(key)
        if prior is not None and prior[0]==signature:
            self.hits+=1
            return deepcopy(prior[1])
        value=compute()
        self.misses+=1
        self.entries[key]=(deepcopy(signature),deepcopy(value))
        return value


def _endpoint_timeline(frozen,protocol,spec,instant,selected,withdrawal,as_of,*,cache=None):
    preflight=op._preflight(frozen,protocol,spec,instant,selected,withdrawal,as_of)
    result={"schema":ENDPOINT_SCHEMA,"protocol_hash":frozen["protocol_hash"],"as_of":as_of,
        "preflight":preflight,"analysis_status":"OK","analysis_reason":None,
        "structural_analysis_included":False,
        "waves":[],"adjacent_changes":[],
        "semantic_status":"NOT_REQUESTED_NO_MESSAGE_EVIDENCE",
        "activity_projection_status":"NOT_REQUESTED_NO_ACTIVITY_OBSERVATIONS",
        "source_time_policy":"CLOSED_PLANNED_WAVES_ONLY",
        "interpretation":"OBSERVED_ENDPOINT_AND_COVERAGE_CHANGES_NOT_CONTINUOUS_EVENTS",
        "authorization_verified":False,"observations_admitted":False,
        "historical_timestamp_authenticated":False,"individual_measurements_exported":False,
        "actor_tokens_exported":False,"model_fitted":False,"forecast_validated":False,
        "causal_effect_identified":False,"graph_mutated":False,"public_release_safe":False}
    if withdrawal:
        if cache is not None:
            cache.entries.clear()
        result.update(analysis_status="WITHHELD",analysis_reason="withdrawal_requires_governance_review")
    elif protocol["origin"]!="synthetic":
        result.update(analysis_status="WITHHELD",analysis_reason="external_observation_requires_separate_admission")
    else:
        actors=protocol["actors"]
        n=len(actors)
        previous=None
        for wave,coverage in zip(protocol["waves"],preflight["waves"]):
            if not coverage["receipt_window_closed"]:
                continue
            wid=wave["wave_id"]
            relation=_relation_wave(frozen["protocol_hash"],wave,actors,selected.get((wid,"relation")))
            behavior=_behavior_values(selected.get((wid,"behavior")),n)
            signature=(frozen["protocol_hash"],relation,behavior,
                coverage["stream_coverage"],coverage["actor_status_disagreement_count"])
            def wave_result():
                return {"wave_id":wid,"time_index":wave["time_index"],
                    "relation_observation_fingerprint":relation.source_revision,
                    "relation_coverage":deepcopy(coverage["stream_coverage"]["relation"]),
                    "behavior_coverage":deepcopy(coverage["stream_coverage"]["behavior"]),
                    "actor_status_disagreement_count":coverage["actor_status_disagreement_count"],
                    "behavior":_behavior_summary(behavior)}
            result["waves"].append(wave_result() if cache is None else
                cache.remember(("wave",wid),signature,wave_result))
            if previous is not None:
                old_id,old_relation,old_behavior=previous
                def pair_result():
                    changes=_period_report(old_relation,relation,n*(n-1))
                    changes["status"]="COMPARABLE" if changes["known_overlap"] else "NO_KNOWN_OVERLAP"
                    return {"from_wave_id":old_id,"to_wave_id":wid,
                        "relation":changes,"behavior":_behavior_changes(old_behavior,behavior)}
                pair_signature=(frozen["protocol_hash"],old_relation,relation,old_behavior,behavior)
                result["adjacent_changes"].append(pair_result() if cache is None else
                    cache.remember(("pair",old_id,wid),pair_signature,pair_result))
            previous=wid,relation,behavior
        if not result["waves"]:
            result.update(analysis_status="PENDING",analysis_reason="no_closed_planned_wave")
    result["result_hash"]=_digest(result)
    return result


def _analyze_timeline(endpoints,protocol,selected,*,cache=None):
    """Enrich an admitted, immutable endpoint checkpoint outside the writer."""
    result=deepcopy(endpoints)
    result.pop("result_hash")
    result.pop("structural_analysis_included")
    result["schema"]=SCHEMA
    result["analysis_settings"]={"engine":"networkx","engine_version":version("networkx"),
            "algorithm":"louvain","seed":0,"resolution":1.0,"weight":None,
            "maximum_community_nodes":MAX_COMMUNITY_NODES,
            "maximum_community_edges":MAX_COMMUNITY_EDGES,
            "centrality_algorithm":"networkx.betweenness_centrality",
            "centrality_mode":"EXACT_UNWEIGHTED_NORMALIZED",
            "maximum_centrality_work_units":MAX_CENTRALITY_WORK,
            "centrality_work_formula":"nodes*(nodes+edges)",
            "joint_degree_behavior_mode":"COMPLETE_INCIDENT_DYADS_AT_BOTH_ADJACENT_ENDPOINTS",
            "partner_turnover_mode":"OBSERVED_ABSENT_PRESENT_AND_PRESENT_ABSENT_ENDPOINTS",
            "community_behavior_alignment":"RECIPROCAL_STRICT_LOCAL_OVERLAP_MAXIMA_NOT_GLOBAL_IDENTITIES"}
    if result["analysis_status"]=="WITHHELD":
        if cache is not None:
            cache.entries.clear()
    else:
        actors=protocol["actors"]
        planned={wave["wave_id"]:wave for wave in protocol["waves"]}
        partitions={}
        joint_inputs={}
        for row in result["waves"]:
            wid=row["wave_id"]
            relation=_relation_wave(result["protocol_hash"],planned[wid],actors,
                selected.get((wid,"relation")))
            coverage=row["relation_coverage"]
            conflict=row["actor_status_disagreement_count"]
            signature=(result["protocol_hash"],relation,coverage,conflict)
            def structure_result():
                return _structure_summary(actors,relation,coverage,conflict)
            structure,partition,top=(structure_result() if cache is None else
                cache.remember(("structure",wid),signature,structure_result))
            row["network_structure"]=structure
            partitions[wid]=(partition,top)
            joint_inputs[wid]=(relation,_behavior_values(selected.get((wid,"behavior")),len(actors)),conflict)
        for pair in result["adjacent_changes"]:
            old_id,wid=pair["from_wave_id"],pair["to_wave_id"]
            before,top_before=partitions[old_id]
            after,top_after=partitions[wid]
            def pair_result():
                return _community_changes(actors,before,after,top_before,top_after)
            signature=(result["protocol_hash"],before,after,top_before,top_after)
            structure,membership=pair_result() if cache is None else cache.remember(
                ("lineage",old_id,wid),signature,pair_result)
            pair["structure"]=structure
            old_relation,old_behavior,old_conflict=joint_inputs[old_id]
            new_relation,new_behavior,new_conflict=joint_inputs[wid]
            def community_behavior_result():
                return _joint_community_behavior(membership,old_behavior,new_behavior)
            signature=(result["protocol_hash"],membership,old_behavior,new_behavior)
            pair["joint_community_behavior"]=community_behavior_result() if cache is None else cache.remember(
                ("joint_community_behavior",old_id,wid),signature,community_behavior_result)
            def joint_result():
                return _joint_degree_behavior_changes(old_relation,new_relation,
                    old_behavior,new_behavior,bool(old_conflict or new_conflict))
            signature=(result["protocol_hash"],joint_inputs[old_id],joint_inputs[wid])
            pair["joint_degree_behavior"]=joint_result() if cache is None else cache.remember(
                ("joint_degree_behavior",old_id,wid),signature,joint_result)
    result["result_hash"]=_digest(result)
    return result


def advance_observation_timeline(frozen,packets,previous,*,as_of):
    """Replay the entire prior checkpoint; reject silent past edits or receipts.

    The caller retains original packets and checkpoint privately. This does
    not authenticate receipt times or persist data, and is not a deletion API.
    """
    if type(previous) is not dict or previous.get("schema")!=SCHEMA:
        raise ValueError("previous observation timeline required")
    if previous.get("protocol_hash")!=frozen["protocol_hash"]:
        raise ValueError("previous timeline protocol mismatch")
    old=op._time(previous["as_of"])
    if op._time(as_of)<=old:
        raise ValueError("advance requires a strictly later analysis instant")
    # Validate all packets before selecting the historical receipt prefix.
    _,_,_,selected,_=op._collect_packets(frozen,packets,as_of)
    prior=[p["data"] for p in selected.values() if op._time(p["data"]["received_at"])<=old]
    if observation_timeline(frozen,prior,as_of=previous["as_of"])!=previous:
        raise ValueError("previous timeline does not replay exactly from retained receipts")
    current=observation_timeline(frozen,packets,as_of=as_of)
    new=[p for p in selected.values() if op._time(p["data"]["received_at"])>old]
    before_closed=sum(w["receipt_window_closed"] for w in previous["preflight"]["waves"])
    after_closed=sum(w["receipt_window_closed"] for w in current["preflight"]["waves"])
    result={"schema":ADVANCE,"protocol_hash":frozen["protocol_hash"],
        "previous_result_hash":previous["result_hash"],"next":current,
        "new_packet_count":len(new),"new_late_packet_count":sum(not p["on_time"] for p in new),
        "newly_closed_wave_count":after_closed-before_closed,
        "historical_receipt_prefix_replayed":True,"external_timestamp_authenticated":False,
        "retained_previous_report_erased":False,"graph_mutated":False}
    result["result_hash"]=_digest(result)
    return result
