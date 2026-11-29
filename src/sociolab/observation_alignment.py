"""Explicit synthetic cross-store alignment of selected committed observations.

No source identity inference, clock guessing, new store or individual output.
The R5 owner must be stopped: replay the authoritative store once under its
existing exclusive lock and capture only the explicitly selected wave inputs.
"""
from copy import deepcopy

from . import observation_store as receipts
from . import observation_protocol as op
from . import observation_timeline as timeline
from .observation_changes import CURSOR, _cursor
from .events import parse_time
from .semantic_llm import _digest
from .semantic_panel import (verify_semantic_panel, _aligned_source_layer_series,
    _change_directions, _paired_direction_table)
from .tracking_store import _locked_store

BINDING="sociolab.synthetic-cross-store-binding.v1"
REPORT="sociolab.synthetic-cross-store-analysis.v1"


def _bind(dataset,plan,frozen,binding):
    op._fields(binding,"schema protocol_hash plan_hash actor_map clock wave_map state_directions",
        "cross-store binding")
    if (binding["schema"]!=BINDING or binding["protocol_hash"]!=frozen["protocol_hash"] or
            binding["plan_hash"]!=plan["plan_hash"]):
        raise ValueError("binding must identify the exact frozen protocol and semantic plan")
    protocol=frozen["protocol"]
    actors=protocol["actors"]
    mapping=binding["actor_map"]
    if (type(mapping) is not dict or set(mapping)!=set(actors) or
            any(type(a) is not str for a in mapping.values()) or
            sorted(mapping.values())!=plan["settings"]["actors"]):
        raise ValueError("explicit bijection between both complete frozen actor rosters required")
    clock=binding["clock"]
    if dataset.clock["kind"]=="utc":
        op._fields(clock,"kind","UTC clock binding")
        if clock["kind"]!="utc":
            raise ValueError("UTC journal requires explicit UTC alignment")
        def aligned(value):
            return parse_time(value,dataset.clock)
    else:
        op._fields(clock,"kind run_id epoch_utc tick_seconds","tick clock binding")
        if (clock["kind"]!="ticks" or clock["run_id"]!=dataset.clock["run_id"] or
                type(clock["tick_seconds"]) is not int or clock["tick_seconds"]<=0):
            raise ValueError("explicit matching tick clock and positive seconds per tick required")
        epoch=op._time(clock["epoch_utc"])
        def aligned(value):
            return epoch+parse_time(value,dataset.clock)*clock["tick_seconds"]*1000000
    state_directions=binding["state_directions"]
    if (type(state_directions) is not dict or set(state_directions)!={"cooperation","trust"} or
            any(type(v) is not bool for v in state_directions.values())):
        raise ValueError("explicit cooperation and trust direction required")
    schedule=plan["schedule"]
    wave_map=binding["wave_map"]
    planned={w["wave_id"]:w for w in protocol["waves"]}
    if (type(wave_map) is not dict or set(wave_map)!={w["wave_id"] for w in schedule} or
            any(type(v) is not str or v not in planned for v in wave_map.values())):
        raise ValueError("explicit mapping of every semantic planned wave required")
    points=[planned[wave_map[slot["wave_id"]]] for slot in schedule]
    for i,(slot,point) in enumerate(zip(schedule,points)):
        if i and point["time_index"]!=points[i-1]["time_index"]+1:
            raise ValueError("mapped observation points must be consecutive and ordered")
        if aligned(slot["start"])!=op._time(point["observed_at"]):
            raise ValueError("mapped observation point must equal aligned window start")
        if max(aligned(slot["end"]),op._time(point["receipt_deadline"]))>op._time(slot["as_of"]):
            raise ValueError("window end and observation closure must precede common availability")
    return protocol,points,[plan["settings"]["actors"].index(mapping[a]) for a in actors]


def analyze_cross_store_alignment(path,dataset,store,plan,panel,*,binding,cursors):
    """Compare R5 exact selected prefixes with saved semantic wave receipts.

    Selected declared availability is not attested actual history. The latest
    replayed R5 head controls sticky withdrawal even for older selections.
    """
    saved=verify_semantic_panel(dataset,store,plan,panel)
    issued=saved["waves"]
    if type(cursors) is not list or len(cursors)!=len(issued):
        raise ValueError("one exact observation cursor per issued semantic wave required")
    wanted={}
    last=-1
    for i,cursor in enumerate(cursors):
        op._fields(cursor,"schema protocol_hash sequence checkpoint_hash","observation cursor")
        seq=cursor["sequence"]
        if (cursor["schema"]!=CURSOR or type(seq) is not int or
                not last<seq<=receipts.MAX_REQUESTS):
            raise ValueError("selected observation cursor sequences must strictly increase")
        wanted[seq]=i
        last=seq
    selected={}
    protocol=points=positions=None
    def capture(state):
        nonlocal protocol,points,positions
        head=state["head"]
        seq=head["sequence"]
        if seq==0:
            protocol,points,positions=_bind(dataset,plan,state["frozen"],binding)
        if seq not in wanted:
            return
        i=wanted[seq]
        cursor=_cursor(head,state["frozen"]["protocol_hash"])
        if cursor!=cursors[i]:
            raise ValueError("selected cursor does not identify an exact replayed commit")
        as_of=head["timeline"]["as_of"]
        if op._time(as_of)>op._time(issued[i]["as_of"]):
            raise ValueError("selected observation receipt exceeds common availability")
        point=points[i]
        wid=point["wave_id"]
        coverage=next(w for w in head["timeline"]["preflight"]["waves"] if w["wave_id"]==wid)
        if not coverage["receipt_window_closed"]:
            raise ValueError("selected observation cursor precedes mapped wave closure")
        relation=timeline._relation_wave(cursor["protocol_hash"],point,protocol["actors"],
            state["active"].get((wid,"relation")))
        behavior=timeline._behavior_values(state["active"].get((wid,"behavior")),len(protocol["actors"]))
        metadata={"semantic_wave_id":issued[i]["wave_id"],"semantic_wave_hash":issued[i]["wave_hash"],
            "semantic_as_of":issued[i]["as_of"],"semantic_window":deepcopy(issued[i]["window"]),
            "journal_cutoff":issued[i]["journal_cutoff"],
            "observation_cutoff":issued[i]["observation_cutoff"],"observation_wave_id":wid,
            "observed_at":point["observed_at"],"observation_as_of":as_of,"cursor":cursor,
            "stream_coverage":deepcopy(coverage["stream_coverage"]),
            "actor_status_disagreement_count":coverage["actor_status_disagreement_count"]}
        selected[i]=(relation,behavior,metadata)
    with _locked_store(path) as root:
        state,_=receipts._load(root,visitor=capture,cache=timeline._TimelineCache())
        current=_cursor(state["head"],state["frozen"]["protocol_hash"])
        withdrawn=state["withdrawal"]
    if len(selected)!=len(issued):
        raise ValueError("selected observation cursor not found in replayed history")
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "binding_hash":_digest(binding),"plan_hash":plan["plan_hash"],"panel_hash":saved["panel_hash"],
        "protocol_hash":current["protocol_hash"],"checked_observation_head":current,
        "actor_count":len(positions),"pending_wave_ids":saved["pending_wave_ids"],
        "status":"WITHHELD" if withdrawn else "OK" if issued else "PENDING",
        "reason":"withdrawal_requires_governance_review" if withdrawn else None,
        "state_directions":dict(binding["state_directions"]),
        "source_layer_result_hash":None,"waves":[],"adjacent_changes":[],
        "identity_and_clock_authority":"CALLER_DECLARED_NOT_EXTERNALLY_VERIFIED",
        "external_availability_attested":False,
        "expression_scope":"SELECTED_CANDIDATES_NOT_POPULATION_COMPLETE",
        "observations_admitted":False,"future_prediction":False,
        "causal_effect_identified":False,"public_release_safe":False}
    if not withdrawn:
        source,series=_aligned_source_layer_series(dataset,plan,saved,
            state_directions=binding["state_directions"])
        result["source_layer_result_hash"]=source["result_hash"]
        for i in range(len(issued)):
            result["waves"].append({**selected[i][2],
                "semantic_measurements":source["waves"][i]["measurements"]})
        for i in range(1,len(issued)):
            old_relation,old_behavior,old_meta=selected[i-1]
            relation,behavior,meta=selected[i]
            conflict=bool(old_meta["actor_status_disagreement_count"] or meta["actor_status_disagreement_count"])
            if conflict:
                left={name:[None]*len(positions) for name in
                    ("r5_ordinal_behavior","r5_incoming_degree","r5_outgoing_degree")}
            else:
                incoming,outgoing=timeline._incident_partner_changes(old_relation,relation)
                def degree(changes):
                    return _change_directions([None if p is None else p[1] for p in changes],
                        [None if p is None else p[0] for p in changes])
                left={"r5_ordinal_behavior":_change_directions(old_behavior,behavior),
                    "r5_incoming_degree":degree(incoming),"r5_outgoing_degree":degree(outgoing)}
            right={name:_change_directions([series[i-1][name][p] for p in positions],
                [values[p] for p in positions]) for name,values in series[i].items()}
            result["adjacent_changes"].append({
                "from_wave_id":issued[i-1]["wave_id"],"to_wave_id":issued[i]["wave_id"],
                "contiguous_windows":source["adjacent_changes"][i-1]["contiguous_windows"],
                "r5_status":"NOT_RUN_ACTOR_STATUS_DISAGREEMENT" if conflict else "MEASURED_ENDPOINT_DIRECTIONS",
                "tables":[_paired_direction_table(a,b,av,bv)
                    for a,av in left.items() for b,bv in right.items()]})
    result["result_hash"]=_digest(result)
    return result
