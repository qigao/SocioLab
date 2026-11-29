"""Read-only synthetic receipt-to-event-journal projection.

Replay the original immutable store, use the existing fixed and temporal
tracking engines. Measurements describe points, not intervals of persistence.
"""
from copy import deepcopy

from . import observation_protocol as op
from . import observation_store as store
from .events import EventDataset, ingest_records
from .network_tracking import initialize_network_tracking, apply_network_tracking_batch
from .temporal_tracking import initialize_temporal_tracking, advance_temporal_tracking, _format_time
from .snapshots import NetworkSnapshot
from .tracking_store import _locked_store
from .semantic_llm import _digest

SCHEMA="sociolab.observation-journal-bridge.v1"
POPULATION="registered-study-cohort"
LAYER="measured-directed-relation"
MAX_ACTORS=20
MAX_WAVES=8
MAX_CHECKPOINTS=65
MAX_DERIVED_RECORDS=12000
ANALYSIS={"algorithm":"louvain","seed":0,"resolution":1.0}


def _view(at=None):
    result={"schema":"sociolab.view.v1","population":POPULATION,"layer":LAYER,
        "mode":"state","directed":True}
    if at is not None:
        result["at"]=at
    return result


def _fact(system,fact_id,kind,at,payload,evidence,interval=None):
    return {"fact_id":fact_id,"kind":kind,"occurred_at":at,"valid_interval":interval,
        "source":{"system":system,"record_id":fact_id,"revision":evidence,
            "evidence_ref":"synthetic:observation-bridge:"+evidence},"payload":payload}


def _system(protocol_hash):
    # Declared packet source systems are restricted to opaque identifiers
    # without colons; this projection namespace cannot collide with them.
    return "observation-bridge:"+protocol_hash


def _entities(protocol,protocol_hash):
    return [_fact(_system(protocol_hash),"entity:"+a,"entity.observed",
        protocol["registered_at"],{"entity_id":a,"entity_type":"person"},protocol_hash)
        for a in protocol["actors"]]


def _desired(state):
    """Project effective *closed* points. Keep membership as registered eligibility."""
    frozen=state["frozen"]
    protocol=frozen["protocol"]
    ph=frozen["protocol_hash"]
    actors=protocol["actors"]
    network,behavior=_entities(protocol,ph),_entities(protocol,ph)
    if state["withdrawal"]:
        return network,behavior
    timeline=state["head"]["timeline"]
    for wave,coverage in zip(protocol["waves"],timeline["preflight"]["waves"]):
        if not coverage["receipt_window_closed"]:
            continue
        wid=wave["wave_id"]
        at=wave["observed_at"]
        # Existing membership and coverage records need valid intervals.
        # The UTC clock's minimum unit is one microsecond. This half-open
        # interval represents exactly one discrete source-time instant.
        interval=[at,_format_time(op._time(at)+1,op.UTC)]
        for actor in actors:
            network.append(_fact(_system(ph),wid+":member:"+actor,"membership.observed",at,
                {"actor":actor,"population":POPULATION,"status":"present"},ph,interval))
        relation=state["active"].get((wid,"relation"))
        behavior_packet=state["active"].get((wid,"behavior"))
        relation_coverage=coverage["stream_coverage"]["relation"]
        conflict=coverage["actor_status_disagreement_count"]
        complete=(relation_coverage["status"]=="ON_TIME" and
            relation_coverage["present_actors"]==len(actors) and
            relation_coverage["unknown"]==0 and not conflict)
        status="complete" if complete else (
            "partial" if relation_coverage["known"] else "unobserved")
        # The coverage fact is a derived declaration, not a measurement.
        coverage_revision=_digest([ph,wid,relation_coverage["packet_hash"],status,conflict])
        network.append(_fact(_system(ph),wid+":coverage","coverage.observed",at,
            {"population":POPULATION,"layer":LAYER,"actors":actors,"status":status},
            coverage_revision,interval))
        if relation is not None and relation["on_time"]:
            raw=relation["data"]
            for i,row in enumerate(raw["measurements"]):
                for j,value in enumerate(row):
                    if value is not None:
                        network.append(_fact(raw["source_system"],
                            wid+":relation:"+actors[i]+":"+actors[j],"relation.observed",at,
                            {"layer":LAYER,"source":actors[i],"target":actors[j],"directed":True,
                                "strength":value},relation["hash"]))
        if behavior_packet is not None and behavior_packet["on_time"]:
            raw=behavior_packet["data"]
            name=protocol["behavior"]["specification"]["behavior"]["variable"]
            for actor,value in zip(actors,raw["measurements"]):
                if value is not None:
                    behavior.append(_fact(raw["source_system"],wid+":behavior:"+actor,
                        "actor.attribute.observed",at,{"actor":actor,"name":name,"value":value},
                        behavior_packet["hash"]))
    return network,behavior


def _key(record):
    return (record["source"]["system"],record["fact_id"])


def _body(record):
    return {k:record[k] for k in ("fact_id","kind","occurred_at","valid_interval","source","payload")}


def _batch(dataset,desired,checkpoint):
    """Retain source fact identity and exact predecessor even after retraction."""
    latest={_key(record):record for record in dataset.records}
    return _batch_from_heads(latest,desired,checkpoint)


def _batch_from_heads(latest,desired,checkpoint):
    """Share canonical diff ordering with the owned effective-head index."""
    targets={_key(record):record for record in desired}
    if len(targets)!=len(desired):
        raise RuntimeError("duplicate derived observation fact")
    raw=[]
    def append(body,operation,prior):
        value={**deepcopy(body),"operation":operation,
            "supersedes":None if prior is None else prior["record_id"]}
        value["record_id"]=_digest([checkpoint["content_hash"],value])
        raw.append(value)
    # Entities must be declared before reference-bearing assertions. The
    # desired sequence always starts with the immutable registered entities.
    for key,body in targets.items():
        prior=latest.get(key)
        if prior is not None and prior["operation"]=="assert" and _body(prior)==body:
            continue
        append(body,"assert",prior)
    for key,prior in latest.items():
        if key in targets or prior["operation"]!="assert":
            continue
        body=_body(prior)
        body["payload"]=None
        body["source"]={**body["source"],"revision":checkpoint["content_hash"],
            "evidence_ref":"synthetic:observation-bridge-retraction:"+checkpoint["content_hash"]}
        append(body,"retract",prior)
    return raw


def _empty(protocol,protocol_hash,stream):
    return EventDataset.from_mapping({"schema":"sociolab.events.v1",
        "dataset_id":protocol["study_id"]+"-"+stream+"-bridge",
        "origin":"synthetic","source_revision":protocol_hash,"clock":op.UTC,"records":[]})


def _limits(protocol):
    if len(protocol["actors"])>MAX_ACTORS or len(protocol["waves"])>MAX_WAVES:
        raise ValueError("journal bridge prototype supports at most 20 actors and eight waves")
    if any(op._time(b["observed_at"])-op._time(a["observed_at"])<2
            for a,b in zip(protocol["waves"],protocol["waves"][1:])):
        raise ValueError("journal bridge point probes require wave gaps of at least two microseconds")


def _snapshot_summary(view):
    snapshot=NetworkSnapshot.from_mapping(view["snapshot"])
    value=snapshot.to_dict()
    return _snapshot_summary_value(view,value)


def _snapshot_summary_value(view,value):
    # Value is already validated by the caller, or created by the owned
    # stream. The summary neither mutates nor exports its private records.
    return {"view_id":view["view_id"],"snapshot_hash":value["content_hash"],
        "source_time":value["view"]["at"],"complete":value["coverage"]["complete"],
        "registered_person_count":len(value["persons"]),"edge_count":len(value["edges"]),
        "unknown_membership_count":len(value["population"]["unknown"]),
        "coverage_actor_counts":{k:list(value["coverage"]["actors"].values()).count(k)
            for k in ("complete","partial","unobserved")},
        "graph_fingerprint":view["fingerprints"]["graph"],
        "coverage_fingerprint":view["fingerprints"]["coverage"]}


def _verify_projection(state,network_state,behavior_dataset,*,lookup=None,_owned=False):
    """Cross-check the existing materializer against independent packet counts."""
    timeline=state["head"]["timeline"]
    protocol=state["frozen"]["protocol"]
    actors=protocol["actors"]
    if lookup is None:
        network=EventDataset.from_mapping(network_state["dataset"])
        active=network.as_known()
        outcome=behavior_dataset.as_known()
        def lookup(kind,at):
            records=active if kind=="relation.observed" else outcome
            return [r for r in records if r["kind"]==kind and op._time(r["occurred_at"])==at]
    rows=[]
    for view,wave,report in zip(network_state["views"],protocol["waves"],timeline["preflight"]["waves"]):
        # Keep independent packet checks on every wave. Only the private
        # stream may reuse a snapshot validated at creation or restoration.
        value=view["snapshot"] if _owned else NetworkSnapshot.from_mapping(view["snapshot"]).to_dict()
        at=op._time(wave["observed_at"])
        relations=lookup("relation.observed",at)
        measures=lookup("actor.attribute.observed",at)
        available=report["receipt_window_closed"] and not state["withdrawal"]
        rc,bc=(report["stream_coverage"][s] for s in op.STREAMS)
        positives=sum(r["payload"]["strength"]==1 for r in relations)
        zeros=sum(r["payload"]["strength"]==0 for r in relations)
        complete=bool(available and rc["status"]=="ON_TIME" and
            rc["present_actors"]==len(actors) and rc["unknown"]==0 and
            not report["actor_status_disagreement_count"])
        if (len(relations)!=(rc["known"] if available else 0) or
                positives!=(rc["observed_positive"] or 0 if available else 0) or
                zeros!=(rc["observed_zero"] or 0 if available else 0) or
                len(measures)!=(bc["known"] if available else 0) or
                value["coverage"]["complete"]!=complete or
                value["persons"]!=(actors if available else []) or
                len(value["edges"])!=positives):
            raise RuntimeError("event bridge disagrees with original packet coverage")
        # Compare actual identity/value content, not just totals. These
        # private structures are never emitted in the returned report.
        if available:
            rel=state["active"].get((wave["wave_id"],"relation"))
            expected={(actors[i],actors[j]):x for i,row in enumerate(rel["data"]["measurements"])
                for j,x in enumerate(row) if x is not None} if rel is not None and rel["on_time"] else {}
            actual={(r["payload"]["source"],r["payload"]["target"]):r["payload"]["strength"] for r in relations}
            packet=state["active"].get((wave["wave_id"],"behavior"))
            expected_behavior={a:x for a,x in zip(actors,packet["data"]["measurements"])
                if x is not None} if packet is not None and packet["on_time"] else {}
            actual_behavior={r["payload"]["actor"]:r["payload"]["value"] for r in measures}
            if (actual!=expected or actual_behavior!=expected_behavior or
                    {(e["source"],e["target"]) for e in value["edges"]}!={p for p,x in expected.items() if x==1}):
                raise RuntimeError("projected relation or ordinal values differ from source packet")
        rows.append({**_snapshot_summary_value(view,value),"known_dyad_count":len(relations),
            "explicit_zero_dyad_count":zeros,"known_behavior_count":len(measures)})
    return rows


def _comparison_summary(comparison):
    if comparison["status"]!="OK":
        return None
    report=comparison["report"]
    relations=report["relations"]
    communities=report["communities"]
    lineage=communities["lineage"]
    return {"observed_additions":len(relations["added"]),"observed_removals":len(relations["removed"]),
        "before_community_count":communities["before"]["community_count"],
        "after_community_count":communities["after"]["community_count"],
        "same_partition":lineage["membership_stability"]["same_partition"],
        "matched_member_fraction":lineage["membership_stability"]["matched_member_fraction"],
        "split_source_community_count":len({x["before_index"] for x in lineage["lineage"] if "split" in x["events"]}),
        "merge_destination_community_count":len({x["after_index"] for x in lineage["lineage"] if "merge" in x["events"]})}


def _transition_summary(transition):
    return {"status":transition["status"],
        "source":{k:transition["source"][k] for k in ("appended_record_count",
            "new_assertion_count","revised_assertion_count","retraction_count","appended_records_hash")},
        "views":[{k:v[k] for k in ("view_id","before_snapshot_hash","after_snapshot_hash",
            "observed_graph_changed","population_changed","coverage_changed","evidence_changed",
            "before_complete","after_complete")} | {"comparison_status":v["comparison"]["status"],
            "comparison_reason":v["comparison"].get("reason"),
            "aggregate_comparison":_comparison_summary(v["comparison"])} for v in transition["views"]]}


class _Projection:
    def __init__(self):
        self.network_state=None
        self.behavior=None
        self.rows=[]
        self.last=None

    def _load_network(self):
        return EventDataset.from_mapping(self.network_state["dataset"])

    def _initialize_network(self,dataset,registration):
        return initialize_network_tracking(dataset,registration)

    def _apply_network(self,dataset,batch,at):
        return apply_network_tracking_batch(self.network_state,batch,received_at=at)

    def _batches(self,n,b,network,behavior,checkpoint):
        return _batch(n,network,checkpoint),_batch(b,behavior,checkpoint)

    def _ingest_behavior(self,dataset,batch,at):
        return ingest_records(dataset,batch,received_at=at)

    def _verify(self,state):
        return _verify_projection(state,self.network_state,self.behavior)

    def visit(self,state):
        checkpoint=state["head"]
        frozen=state["frozen"]
        protocol=frozen["protocol"]
        _limits(protocol)
        if len(self.rows)>=MAX_CHECKPOINTS:
            raise ValueError("journal bridge checkpoint budget exceeded")
        network,behavior=_desired(state)
        at=checkpoint["timeline"]["as_of"]
        if self.network_state is None:
            n=_empty(protocol,frozen["protocol_hash"],"relation")
            b=_empty(protocol,frozen["protocol_hash"],"behavior")
        else:
            n=self._load_network()
            b=self.behavior
        nb,bb=self._batches(n,b,network,behavior,checkpoint)
        if len(n.records)+len(b.records)+len(nb)+len(bb)>MAX_DERIVED_RECORDS:
            raise ValueError("journal bridge derived receipt budget exceeded")
        transition=None
        if self.network_state is None:
            n=ingest_records(n,nb,received_at=at)
            registration={"schema":"sociolab.network-tracking-spec.v1",
                "views":[{"view_id":w["wave_id"],"view":_view(w["observed_at"]),
                    "analysis":deepcopy(ANALYSIS)} for w in protocol["waves"]]}
            self.network_state=self._initialize_network(n,registration)
        else:
            result=self._apply_network(n,nb,at)
            self.network_state=result["state"]
            transition=_transition_summary(result["transition"])
        self.behavior=self._ingest_behavior(b,bb,at)
        # Keep raw values inside the bridge only.
        waves=self._verify(state)
        self.rows.append({"receipt_sequence":checkpoint["sequence"],"receipt_checkpoint_hash":checkpoint["content_hash"],
            "as_of":at,"operation":"initialize" if checkpoint["request"] is None else checkpoint["request"]["operation"],
            "network_knowledge_cutoff":self.network_state["knowledge_cutoff"],
            "behavior_knowledge_cutoff":len(self.behavior.records),
            "network_state_hash":self.network_state["content_hash"],
            "behavior_journal_hash":self.behavior.content_hash,
            "network_records_appended":len(nb),"behavior_records_appended":len(bb),
            "withdrawal_seen":state["withdrawal"],"waves":waves,"tracking_transition":transition})
        self.last=state

    def report(self):
        protocol=self.last["frozen"]["protocol"]
        network=EventDataset.from_mapping(self.network_state["dataset"])
        # Execute the original source-time engine on the *final receipt
        # prefix*, separately from receipt advancement. Probe exactly at
        # each planned point and one clock tick later.
        registration={"schema":"sociolab.temporal-tracking-spec.v1",
            "initial_cursor":protocol["waves"][0]["observed_at"],"source_time_unit":"microsecond",
            "views":[{"view_id":"point-state","view":_view(),"window_width":None,
                "analysis":deepcopy(ANALYSIS)}]}
        temporal=initialize_temporal_tracking(network,registration)
        probes=[]
        for wave in protocol["waves"]:
            for kind,at in (("POINT",wave["observed_at"]),
                    ("AFTER_POINT",_format_time(op._time(wave["observed_at"])+1,op.UTC))):
                advanced=advance_temporal_tracking(temporal,at)
                temporal=advanced["state"]
                view=temporal["views"][0]
                summary=_snapshot_summary(view)
                if kind=="AFTER_POINT" and (summary["edge_count"] or summary["complete"] or
                        summary["registered_person_count"]):
                    raise RuntimeError("point observation leaked into subsequent source time")
                probes.append({"wave_id":wave["wave_id"],"probe":kind,
                    "cursor":temporal["cursor"],"knowledge_cutoff":temporal["knowledge_cutoff"],
                    "snapshot":summary,"transition":_transition_summary(advanced["transition"])})
        # Separate traversal directly between adjacent planned points.
        # Never skip an incomplete wave: the original comparison gate
        # must withhold that pair instead of bridging the observation gap.
        temporal=initialize_temporal_tracking(network,registration)
        adjacent=[]
        closed={w["wave_id"] for w in self.last["head"]["timeline"]["preflight"]["waves"]
            if w["receipt_window_closed"]}
        original={(c["from_wave_id"],c["to_wave_id"]):c for c in self.last["head"]["timeline"]["adjacent_changes"]}
        for before,after in zip(protocol["waves"],protocol["waves"][1:]):
            if after["wave_id"] not in closed:
                break
            advanced=advance_temporal_tracking(temporal,after["observed_at"])
            temporal=advanced["state"]
            transition=_transition_summary(advanced["transition"])
            summary=transition["views"][0]
            pair=(before["wave_id"],after["wave_id"])
            if summary["aggregate_comparison"] is not None:
                expected=original[pair]
                aggregate=summary["aggregate_comparison"]
                if (aggregate["observed_additions"]!=expected["relation"]["observed_additions"] or
                        aggregate["observed_removals"]!=expected["relation"]["observed_removals"] or
                        aggregate["same_partition"]!=expected["structure"]["same_partition"] or
                        aggregate["split_source_community_count"]!=expected["structure"]["split_source_community_count"] or
                        aggregate["merge_destination_community_count"]!=expected["structure"]["merge_destination_community_count"]):
                    raise RuntimeError("original tracker disagrees with packet endpoint analysis")
            adjacent.append({"from_wave_id":pair[0],"to_wave_id":pair[1],"transition":transition})
        return {"network_journal_hash":network.content_hash,
            "behavior_journal_hash":self.behavior.content_hash,
            "network_knowledge_cutoff":len(network.records),"behavior_knowledge_cutoff":len(self.behavior.records),
            "source_time_probes":probes,"adjacent_point_tracking":adjacent}


def replay_observation_journal_bridge(path):
    """Read and replay the complete private synthetic store under its lock."""
    projection=_Projection()
    with _locked_store(path) as root:
        state,head=store._load(root,visitor=projection.visit)
        tail=projection.report()
    result={"schema":SCHEMA,"protocol_hash":state["frozen"]["protocol_hash"],
        "head_checkpoint_hash":head["content_hash"],"head_sequence":head["sequence"],
        "checkpoints":projection.rows,**tail,"withdrawal_seen":state["withdrawal"],
        "source_time_scope":"DISCRETE_UTC_POINT_ONLY_NO_INTERWAVE_PERSISTENCE",
        "membership_scope":"DECLARED_FIXED_COHORT_NOT_PHYSICAL_PRESENCE",
        "receipt_scope":"DERIVED_PROJECTION_COMMIT_INSTANT_NOT_ORIGINAL_SOURCE_RECEIPT",
        "coverage_scope":"PARTIAL_DYADS_RETAINED_AS_EVIDENCE_NO_COMPLETE_GRAPH_IF_UNKNOWN",
        "actual_fixed_tracker_executed":True,"actual_temporal_tracker_executed":True,
        "automatic_wall_clock_tracking":False,"raw_journals_exported":False,
        "actor_tokens_exported":False,"external_timestamp_authenticated":False,
        "observations_admitted":False,"model_fitted":False,"forecast_validated":False,
        "causal_effect_identified":False,"graph_mutated":False,"public_release_safe":False}
    result["result_hash"]=_digest(result)
    return result
