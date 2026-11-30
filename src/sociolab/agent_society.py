"""Agent-driven fictional society: one realized event journal, no forecast gate.

Policies choose; a bounded explicit institution resolves actions. Existing
SocioLab observation APIs materialize the resulting networks. No policy
can write another agent's state or an authoritative graph directly.
"""
from copy import deepcopy
from itertools import combinations

from .events import EventDataset, ingest_records
from .snapshots import content_hash, materialize_snapshot

REVISION="agent-society.v1"
POPULATION="society"
BEHAVIOR="declared_behavior_level"
LAYERS=("cooperation","participation","cooperation_actions")
MAX_ACTORS=64


def _level(value):
    if type(value) is not int or not 0<=value<=4:
        raise ValueError("declared fictional behavior level must be an integer in [0,4]")
    return value


def _record(tick,index,kind,payload,evidence,interval=None):
    key=f"agent:{tick}:{index}"
    return {"record_id":key,"fact_id":key,"operation":"assert","supersedes":None,
        "kind":kind,"occurred_at":tick,"valid_interval":interval,
        "source":{"system":"agent-society","record_id":key,"revision":REVISION,"evidence_ref":evidence},
        "payload":payload}


def initialize_society(run_id,initial_behavior,*,received_at=None):
    """Declare an initially disconnected fictional society with a fixed roster."""
    if type(initial_behavior) is not dict or not 2<=len(initial_behavior)<=MAX_ACTORS:
        raise ValueError("initial society requires 2 to 64 fictional actors")
    for actor,value in initial_behavior.items():
        if type(actor) is not str or not actor or actor.strip()!=actor or actor.startswith("@activity:"):
            raise ValueError("invalid fictional actor ID")
        _level(value)
    actors=sorted(initial_behavior)
    base=EventDataset.from_mapping({"schema":"sociolab.events.v1","dataset_id":run_id,
        "origin":"simulation_export","source_revision":REVISION,
        "clock":{"kind":"ticks","run_id":run_id},"records":[]})
    evidence=content_hash({"run_id":run_id,"initial_behavior":initial_behavior})
    records=[]
    def add(kind,payload,interval=None):
        records.append(_record(0,len(records),kind,payload,evidence,interval))
    for actor in actors:
        add("entity.observed",{"entity_id":actor,"entity_type":"person"})
    for actor in actors:
        add("membership.changed",{"actor":actor,"population":POPULATION,"status":"present"})
        add("actor.attribute.observed",{"actor":actor,"name":BEHAVIOR,"value":initial_behavior[actor]})
    for layer in LAYERS:
        add("coverage.observed",{"population":POPULATION,"layer":layer,
            "actors":actors,"status":"complete"},[0,None])
    return ingest_records(base,records,received_at=received_at)


def _state_view(tick):
    return {"schema":"sociolab.view.v1","population":POPULATION,"layer":"cooperation",
        "mode":"state","directed":False,"at":tick}


def observe_society(dataset,tick):
    """Three observed surfaces at one source tick, using the original journal."""
    relation=materialize_snapshot(dataset,_state_view(tick))
    levels={}
    for record in dataset.as_known():
        if record["occurred_at"]<=tick and record["kind"]=="actor.attribute.observed":
            payload=record["payload"]
            if payload["name"]==BEHAVIOR:
                levels[payload["actor"]]=payload["value"]
    participation=None
    interactions=None
    if tick:
        common={"schema":"sociolab.view.v1","population":POPULATION,"start":tick,"end":tick+1}
        participation=materialize_snapshot(dataset,{**common,"layer":"participation",
            "mode":"participation","directed":False})
        interactions=materialize_snapshot(dataset,{**common,"layer":"cooperation_actions",
            "mode":"events","directed":True,"actions":["cooperation"]})
    return {"tick":tick,"relation":relation,"behavior":levels,
        "participation":participation,"interactions":interactions}


def _opportunity(value,actors):
    if value is None:
        return None
    if type(value) is not dict or set(value)!={"activity_type","invited","capacity"}:
        raise ValueError("social policy must return an activity opportunity or None")
    name,invited,capacity=(value[k] for k in ("activity_type","invited","capacity"))
    if type(name) is not str or not name or name.strip()!=name:
        raise ValueError("activity type must be nonempty text")
    if (type(invited) is not list or any(type(a) is not str or a not in actors for a in invited)
            or len(set(invited))!=len(invited) or type(capacity) is not int or not 1<=capacity<=len(invited)):
        raise ValueError("opportunity requires distinct eligible invitations and bounded capacity")
    return deepcopy(value)


def _decision(value,actor,actors,invited,neighbors):
    if type(value) is not dict or set(value)!={"attend","behavior","collaborate_with","withdraw_from"}:
        raise ValueError("personal policy must return only its declared decisions")
    if type(value["attend"]) is not bool or (value["attend"] and actor not in invited):
        raise ValueError("attendance requires an invitation")
    _level(value["behavior"])
    for key,allowed in (("collaborate_with",set(invited)-{actor}),("withdraw_from",set(neighbors))):
        choices=value[key]
        if (type(choices) is not list or any(type(a) is not str or a not in allowed for a in choices)
                or len(set(choices))!=len(choices)):
            raise ValueError(f"invalid personal {key} decision")
    if value["collaborate_with"] and not value["attend"]:
        raise ValueError("activity collaboration requires an attendance intention")
    return deepcopy(value)


def advance_society(dataset,social_policy,personal_policies,*,received_at=None):
    """Run one synchronous decision/resolution round and return its journal and audit.

    Social policy receives the immutable committed fictional journal. Each
    personal policy receives only its own prior declared state, neighbors,
    own realized participation/interaction history and the current invitation.
    Policy call order does not alter the committed prefix presented to agents.
    A caller must keep policy functions free of shared mutable side effects.
    """
    if (not isinstance(dataset,EventDataset) or dataset.origin!="simulation_export"
            or dataset.source_revision!=REVISION or dataset.clock["kind"]!="ticks"):
        raise ValueError("agent society requires its own fictional simulation journal")
    records=dataset.records
    actors=sorted(a for a,k in dataset.entities_at().items() if k=="person")
    if type(personal_policies) is not dict or set(personal_policies)!=set(actors):
        raise ValueError("one explicit personal policy per declared fictional actor required")
    before_tick=max(r["occurred_at"] for r in records)
    tick=before_tick+1
    before=observe_society(dataset,before_tick)
    before["relation"].require_complete()
    graph=before["relation"].to_graph()
    opportunity=_opportunity(social_policy(dataset,tick),actors)
    invited=[] if opportunity is None else opportunity["invited"]
    decisions={}
    for actor in actors:
        history=[r for r in records if
            (r["kind"]=="participation.observed" and r["payload"]["actor"]==actor) or
            (r["kind"]=="interaction.observed" and actor in (r["payload"]["actor"],r["payload"]["target"]))]
        neighbors=sorted(graph.neighbors(actor))
        perception={"tick":tick,"actor":actor,"behavior":before["behavior"][actor],
            "neighbors":neighbors,"history":history,
            "opportunity":deepcopy(opportunity) if actor in invited else None}
        decisions[actor]=_decision(personal_policies[actor](deepcopy(perception)),
            actor,actors,invited,neighbors)
    willing=[a for a in invited if decisions[a]["attend"]]
    attended=[] if opportunity is None else willing[:opportunity["capacity"]]
    previous={tuple(sorted(edge)) for edge in graph.edges}
    withdrawals={tuple(sorted((a,b))) for a,d in decisions.items() for b in d["withdraw_from"]}
    mutual={tuple(sorted((a,b))) for a,b in combinations(attended,2)
        if b in decisions[a]["collaborate_with"] and a in decisions[b]["collaborate_with"]}
    realized=mutual-withdrawals
    added=realized-previous
    removed=withdrawals&previous
    audit={"schema":"sociolab.agent-society-round.v1","tick":tick,
        "previous_journal_hash":dataset.content_hash,"opportunity":opportunity,
        "decisions":decisions,"attended":attended,"capacity_denied":willing[len(attended):],
        "realized_collaborations":[list(e) for e in sorted(realized)],
        "added_relations":[list(e) for e in sorted(added)],
        "removed_relations":[list(e) for e in sorted(removed)],
        "scope":"FICTIONAL_AGENT_ACTIONS_NOT_HUMAN_OBSERVATIONS"}
    audit["decision_hash"]=content_hash(audit)
    raw=[]
    def add(kind,payload):
        raw.append(_record(tick,len(raw),kind,payload,audit["decision_hash"]))
    if opportunity is not None:
        activity=f"@activity:{tick}"
        add("entity.observed",{"entity_id":activity,"entity_type":"activity"})
        add("activity.observed",{"activity":activity,"activity_type":opportunity["activity_type"],
            "status":"held" if attended else "cancelled"})
        for actor in invited:
            add("participation.observed",{"actor":actor,"activity":activity,"role":"participant",
                "status":"attended" if actor in attended else "absent"})
        for a,b in sorted(realized):
            for source,target in ((a,b),(b,a)):
                add("interaction.observed",{"actor":source,"target":target,
                    "action":"cooperation","topic":opportunity["activity_type"]})
    for strength,edges in ((0,removed),(1,added)):
        for a,b in sorted(edges):
            add("relation.changed",{"layer":"cooperation","source":a,"target":b,
                "directed":False,"strength":strength})
    for actor,d in decisions.items():
        add("actor.attribute.observed",{"actor":actor,"name":BEHAVIOR,"value":d["behavior"]})
    updated=ingest_records(dataset,raw,received_at=received_at)
    audit["journal_hash"]=updated.content_hash
    return updated,audit
