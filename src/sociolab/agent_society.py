"""Agent-driven fictional society: one realized event journal, no forecast gate.

Policies choose; a bounded explicit institution resolves actions. Existing
SocioLab observation APIs materialize the resulting networks. No policy
can write another agent's state or an authoritative graph directly.
"""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations

from .events import EventDataset, ingest_records, SPEECH_ACTS, RESPONSE_ACTS, INFORMATION_ACTS, STANCE_ACTS, NORM_CONDUCT_ACTS, NORM_PROPOSAL_ACTS, NORM_REFERENCE_ACTS
from .snapshots import content_hash
from .agent_state import SocietyState
from . import agent_collectives as collectives
from . import agent_environment as environment
from . import agent_population as population

REVISION="agent-society.v21"
POPULATION="society"
BEHAVIOR="declared_behavior_level"
GOAL="declared_goal"
LAYERS=("cooperation","trust","participation","cooperation_actions","communication","conflict")
MAX_ACTORS=population.MAX_PERSONS
MAX_SOCIAL_AGENTS=16
MAX_RESOURCE_UNITS=1000000
MAX_MESSAGES=8
MAX_MESSAGE_BYTES=4096


def _level(value):
    if type(value) is not int or not 0<=value<=4:
        raise ValueError("declared fictional behavior level must be an integer in [0,4]")
    return value


def _text(value,name,limit):
    if type(value) is not str or not value.strip() or len(value.encode("utf-8"))>limit:
        raise ValueError(f"{name} requires nonempty bounded UTF-8 text")
    return value


def _message_hash(text):
    return "sha256:"+sha256(text.encode("utf-8")).hexdigest()


def _record(tick,index,kind,payload,evidence,interval=None):
    key=f"agent:{tick}:{index}"
    return {"record_id":key,"fact_id":key,"operation":"assert","supersedes":None,
        "kind":kind,"occurred_at":tick,"valid_interval":interval,
        "source":{"system":"agent-society","record_id":key,"revision":REVISION,"evidence_ref":evidence},
        "payload":payload}


def initialize_society(run_id,initial_agents,*,received_at=None):
    """Declare an initially disconnected fictional society."""
    if type(initial_agents) is not dict or not 2<=len(initial_agents)<=MAX_ACTORS:
        raise ValueError("initial society requires 2 to 64 fictional actors")
    for actor,value in initial_agents.items():
        if type(actor) is not str or not actor or actor.strip()!=actor or actor.startswith("@activity:"):
            raise ValueError("invalid fictional actor ID")
        if type(value) is not dict or set(value)!={"behavior","goal"}:
            raise ValueError("initial agent requires its own declared behavior and goal")
        _level(value["behavior"])
        _text(value["goal"],"goal",1024)
    actors=sorted(initial_agents)
    base=EventDataset.from_mapping({"schema":"sociolab.events.v1","dataset_id":run_id,
        "origin":"simulation_export","source_revision":REVISION,
        "clock":{"kind":"ticks","run_id":run_id},"records":[]})
    evidence=content_hash({"run_id":run_id,"initial_agents":initial_agents})
    records=[]
    def add(kind,payload,interval=None):
        records.append(_record(0,len(records),kind,payload,evidence,interval))
    for actor in actors:
        add("entity.observed",{"entity_id":actor,"entity_type":"person"})
    for actor in actors:
        add("membership.changed",{"actor":actor,"population":POPULATION,"status":"present"})
        add("actor.attribute.observed",{"actor":actor,"name":BEHAVIOR,"value":initial_agents[actor]["behavior"]})
        add("actor.attribute.observed",{"actor":actor,"name":GOAL,"value":initial_agents[actor]["goal"]})
    for layer in LAYERS:
        add("coverage.observed",{"population":POPULATION,"layer":layer,
            "actors":actors,"status":"complete"},[0,None])
    return ingest_records(base,records,received_at=received_at)


def _state_view(tick,layer,directed):
    return {"schema":"sociolab.view.v1","population":POPULATION,"layer":layer,
        "mode":"state","directed":directed,"at":tick}


def observe_society(dataset,tick,*,_collective_replay=None,_state_replay=None):
    """Materialize the current society's independent observed layers."""
    if (not isinstance(dataset,EventDataset) or dataset.origin!="simulation_export" or
            dataset.source_revision!=REVISION or dataset.clock["kind"]!="ticks"):
        raise ValueError("observation requires the current fictional society journal")
    if type(tick) is not int or not 0<=tick<=max(r["occurred_at"] for r in dataset.records):
        raise ValueError("observation tick must belong to the committed journal")
    # Historical point queries must not see person declarations received
    # in future ticks, which would otherwise create unknown membership.
    all_records=dataset.records
    cutoff=sum(r["occurred_at"]<=tick for r in all_records)
    records=all_records[:cutoff]
    state=(SocietyState() if _state_replay is None else _state_replay).refresh(records,tick,LAYERS)
    transition=state.transition
    active=state.active
    views=[_state_view(tick,"cooperation",False),_state_view(tick,"trust",True)]
    if tick:
        common={"schema":"sociolab.view.v1","population":POPULATION,"start":tick,"end":tick+1}
        views.extend((
            {**common,"layer":"participation","mode":"participation","directed":False},
            {**common,"layer":"cooperation_actions","mode":"events","directed":True,"actions":["cooperation"]},
            {**common,"layer":"communication","mode":"events","directed":True,"actions":["utterance","reply"]},
            {**common,"layer":"conflict","mode":"events","directed":True,"actions":["conflict"]}))
    relation,trust,*windows=state.snapshots(dataset,views,cutoff,all_records)
    levels={actor:state.behavior[actor] for actor in state.behavior if actor in active}
    goals={actor:state.goals[actor] for actor in state.goals if actor in active}
    participation=interactions=communication=conflict=None
    speech_acts=[]
    institutional=[]
    institution_decisions=[]
    public_context=None
    conditions=None
    if tick:
        participation,interactions,communication,conflict=windows
        points=state.points
        speech_acts=deepcopy(list(state.current_speech))
        descriptions={r["payload"]["activity"]:r["payload"] for r in points
            if r["kind"]=="activity.observed"}
        participants={}
        for r in points:
            if r["kind"]=="participation.observed" and r["payload"]["status"]=="attended":
                p=r["payload"]
                participants.setdefault(p["activity"],[]).append(p["actor"])
        for r in points:
            if r["kind"]=="institution.decision.observed":
                institution_decisions.append({**r["payload"],"evidence_record_id":r["record_id"]})
            elif r["kind"]=="society.context.observed":
                public_context={"description":r["payload"]["description"],"evidence_record_id":r["record_id"]}
            elif r["kind"]==environment.KIND:
                if conditions is not None:
                    raise ValueError("one environmental decision per tick")
                conditions={**r["payload"],"evidence_record_id":r["record_id"]}
            if r["kind"]!="activity.opportunity.observed":
                continue
            p=r["payload"]
            attended=sorted(participants.get(p["activity"],[]))
            used=len(attended)*p["resource_per_attendee"]
            description=descriptions[p["activity"]]
            institutional.append({**p,"activity_type":description["activity_type"],
                "status":description["status"],"attended":attended,
                "resource_used":used,"resource_remaining":p["resource_budget"]-used,
                "evidence_record_id":r["record_id"]})
    if conditions is not None:
        limits=conditions["institution_limits"]
        environment.validate_roster(limits,[d["organizer"] for d in institution_decisions
            if not d["organizer"].startswith(collectives.ORGANIZER_PREFIX)],len(levels))
        for offer in institutional:
            if not offer["organizer"].startswith(collectives.ORGANIZER_PREFIX):
                if offer["organizer"] not in limits:
                    raise ValueError("external offer lacks committed environmental limits")
                environment.validate_offer(offer,limits[offer["organizer"]])
    groups=(collectives.collective_state(records,tick) if _collective_replay is None
        else _collective_replay.refresh(records,tick))
    return {"tick":tick,"relation":relation,"behavior":levels,"goals":goals,
        "participation":participation,"interactions":interactions,"communication":communication,
        "trust":trust,"conflict":conflict,"speech_acts":speech_acts,
        "collectives":groups,"organization_network":collectives.organization_network(groups),
        "institutional":institutional,"institution_decisions":institution_decisions,
        "public_context":public_context,"environment":conditions,"population_transition":transition}


class SocietyReplay:
    """Derived latest observation owner for a single immutable journal lineage.

    Exact historical reconstruction remains observe_society. The current
    owner retains the organization resolver state and current observation,
    never accepts externally supplied derived state, and advances only after
    all observation materialization succeeds.
    """
    def __init__(self):
        self._dataset=None
        self._observed=None
        self._collectives=collectives.CollectiveReplay()
        self._state=SocietyState()

    def fork(self):
        other=SocietyReplay()
        other._dataset=self._dataset
        other._observed=self._observed
        other._collectives=self._collectives.fork()
        other._state=self._state.fork()
        return other

    def observe(self,dataset,tick):
        if self._dataset is dataset and self._observed["tick"]==tick:
            return deepcopy(self._observed)
        if self._dataset is not None:
            if not dataset._extends(self._dataset) or tick<self._observed["tick"]:
                raise ValueError("society replay requires the exact append-only journal prefix")
            if dataset._receipt_count==self._dataset._receipt_count and tick==self._observed["tick"]:
                return deepcopy(self._observed)
        if not dataset.records or dataset.records[-1]["occurred_at"]!=tick:
            raise ValueError("society replay requires a closed current journal head")
        staged=self._collectives.fork()
        state=self._state.refresh(dataset.records,tick,LAYERS)
        observed=observe_society(dataset,tick,_collective_replay=staged,_state_replay=state)
        self._dataset=dataset
        self._observed=observed
        self._collectives=staged
        self._state=state
        return deepcopy(observed)

    def roster(self):
        return set(self._state.known),set(self._state.active)

    def actor_history(self,actor):
        return self._state.actor_history(actor)

    def recent(self,start):
        return deepcopy(self._state.recent(start))

    def message_memory(self,bodies,actors):
        return self._state.message_memory(bodies,actors)


def _opportunity(value,actors,organizer,tick,index):
    if value is None:
        return None
    fields={"activity_type","invited","capacity","resource_budget","resource_per_attendee"}
    if type(value) is not dict or set(value)!=fields:
        raise ValueError("social policy must return a resource-bounded activity opportunity or None")
    name,invited,capacity=(value[k] for k in ("activity_type","invited","capacity"))
    budget,cost=(value[k] for k in ("resource_budget","resource_per_attendee"))
    if type(name) is not str or not name or name.strip()!=name:
        raise ValueError("activity type must be nonempty text")
    if type(invited) is not list or not invited:
        raise ValueError("opportunity requires a nonempty invitation list")
    if any(type(a) is not str or a not in actors for a in invited):
        raise ValueError("opportunity invitation names an ineligible actor")
    if len(set(invited))!=len(invited):
        raise ValueError("opportunity invitations must be distinct")
    # Capacity counts available seats, not invitations. Attendance remains
    # limited by actual invitees, their voluntary choices and resources.
    if type(capacity) is not int or not 1<=capacity<=len(actors):
        raise ValueError("opportunity seat capacity exceeds the society bounds")
    if (type(budget) is not int or not 0<=budget<=MAX_RESOURCE_UNITS or
            type(cost) is not int or not 1<=cost<=MAX_RESOURCE_UNITS):
        raise ValueError("activity resource budget and cost must be bounded integer units")
    return {"activity":f"@activity:{tick}:{index}","organizer":organizer,**deepcopy(value)}


def _decision(value,actor,opportunities,neighbors,contacts,trust,memory,groups):
    if type(value) is not dict or set(value)!={"activity","behavior","goal","collaborate_with","withdraw_from","messages","trust_updates",
            "collective_proposal","collective_responses","collective_motion","collective_votes"}:
        raise ValueError("personal policy must return only its declared decisions")
    activity=value["activity"]
    if activity is not None and (type(activity) is not str or activity not in opportunities):
        raise ValueError("activity choice requires an invitation")
    invited=[] if activity is None else opportunities[activity]["invited"]
    _level(value["behavior"])
    _text(value["goal"],"goal",1024)
    for key,allowed in (("collaborate_with",set(invited)-{actor}),("withdraw_from",set(neighbors))):
        choices=value[key]
        if (type(choices) is not list or any(type(a) is not str or a not in allowed for a in choices)
                or len(set(choices))!=len(choices)):
            raise ValueError(f"invalid personal {key} decision")
    messages=value["messages"]
    if type(messages) is not list or len(messages)>MAX_MESSAGES:
        raise ValueError("personal message budget exceeded")
    reachable=set(contacts)|set(invited)
    received={m["speech_act_record_id"]:m for m in memory if m["target"]==actor}
    for message in messages:
        if type(message) is not dict or set(message)!={"target","text","language","topic","act","reference_record_id"}:
            raise ValueError("message requires target, exact text, language, topic and explicit speech act")
        target=message["target"]
        if type(target) is not str or target==actor or target not in reachable:
            raise ValueError("message target requires a prior contact or shared invitation")
        _text(message["text"],"message",MAX_MESSAGE_BYTES)
        _text(message["language"],"language",64)
        if message["topic"] is not None:
            _text(message["topic"],"topic",256)
            if message["topic"].strip()!=message["topic"]:
                raise ValueError("message topic must be trimmed")
        if message["language"].strip()!=message["language"]:
            raise ValueError("message language must be trimmed")
        act=message["act"]
        if type(act) is not str or act not in SPEECH_ACTS:
            raise ValueError("invalid personal speech act")
        reply=message["reference_record_id"]
        if act in RESPONSE_ACTS:
            if type(reply) is not str or reply not in received:
                raise ValueError("response requires a received prior proposal")
            proposal=received[reply]
            if (proposal["act"] not in {"proposal","counterproposal"} or
                    proposal["sender"]!=target or proposal["topic"]!=message["topic"]):
                raise ValueError("response must address its exact received proposal and topic")
        elif act in INFORMATION_ACTS | NORM_REFERENCE_ACTS:
            if type(reply) is not str or reply not in received:
                raise ValueError(f"{act} requires a received prior message")
            original=received[reply]
            if act=="forward":
                if target==original["sender"] or any(message[k]!=original[k] for k in ("text","language","topic")):
                    raise ValueError("forward must preserve exact received content and address a third party")
            elif message["topic"]!=original["topic"]:
                raise ValueError("information expression requires an exact received message and its topic")
            elif act=="restate" and message["text"]==original["text"]:
                raise ValueError("restatement requires newly expressed content")
            elif act in NORM_REFERENCE_ACTS:
                if original["root_act"] not in NORM_PROPOSAL_ACTS:
                    raise ValueError("norm reference requires an exact received norm proposal")
                if act=="norm_alternative" and message["text"]==original["text"]:
                    raise ValueError("norm alternative requires newly expressed content")
        elif reply is not None:
            raise ValueError("unreferenced speech act cannot bind a prior message")
    updates=value["trust_updates"]
    if (type(updates) is not dict or any(target==actor or target not in reachable|set(trust)
            for target in updates)):
        raise ValueError("trust updates require eligible contacts or previously declared own trust")
    for level in updates.values():
        if type(level) is not int or not 0<=level<=4:
            raise ValueError("declared trust level must be an integer in [0,4]")
    collectives.validate_decision(value["collective_proposal"],value["collective_responses"],
        actor,reachable,groups)
    motion=value["collective_motion"]
    collectives.validate_governance_decision(motion,value["collective_votes"],actor,groups)
    if motion is not None and motion["kind"]=="constitution":
        reference=motion["terms"]["norm_reference_record_id"]
        if reference is not None and (reference not in received or
                received[reference]["root_act"] not in NORM_PROPOSAL_ACTS):
            raise ValueError("constitution norm reference requires an exact earlier received norm proposal")
    return deepcopy(value)


def _speech_entries(records,roots):
    """Join exact speech-act, content and interaction records without inferring intent."""
    by_id={r["record_id"]:r for r in records}
    contents={r["record_id"] for r in records if r["kind"]=="content.observed"}
    bound=set()
    interactions=set()
    entries=[]
    for record in records:
        if record["kind"]!="speech_act.observed":
            continue
        speech=record["payload"]
        content_id=speech["content_record_id"]
        if content_id in bound:
            raise ValueError("ambiguous fictional speech act binding")
        bound.add(content_id)
        payload=by_id[content_id]["payload"]
        interaction=by_id[payload["interaction_record_id"]]
        if interaction["record_id"] in interactions:
            raise ValueError("ambiguous fictional message content binding")
        interactions.add(interaction["record_id"])
        action=interaction["payload"]
        root=roots[speech["reference_record_id"]] if speech["act"]=="forward" else speech["act"]
        roots[record["record_id"]]=root
        entries.append({"speech_act_record_id":record["record_id"],"root_act":root,
            "interaction_record_id":interaction["record_id"],"content_record_id":content_id,
            "tick":record["occurred_at"],"sender":action["actor"],"target":action["target"],
            "topic":action["topic"],"language":payload["language"],"content_hash":payload["content_hash"],
            "length":payload["length"],"act":speech["act"],"reference_record_id":speech["reference_record_id"]})
    if bound!=contents:
        raise ValueError("fictional content requires exactly one explicit speech act")
    return entries


def _message_memory(dataset,bodies,actors):
    """Historical reconstruction uses the same indexed message binding."""
    records=dataset.records
    state=SocietyState().refresh(records,records[-1]["occurred_at"],LAYERS)
    return state.message_memory(bodies,actors)


def advance_population(dataset,*,arrivals,departures,bodies,received_at=None,_replay=None):
    """Commit an explicit population-only boundary on the same society clock.

    Arrivals have fresh identities and declared initial behavior/goal. No
    policy runs during this boundary; existing approved activities must first
    execute in a normal round. No synthetic withdrawal votes or graph writes.
    """
    tick=max(r["occurred_at"] for r in dataset.records)+1
    replay=SocietyReplay() if _replay is None else _replay
    before=replay.observe(dataset,tick-1)
    known,active=replay.roster()
    following=population.validate_transition(known,active,arrivals,departures)
    for value in arrivals.values():
        if type(value) is not dict or set(value)!={"behavior","goal"}:
            raise ValueError("arriving person requires its own declared behavior and goal")
        _level(value["behavior"])
        _text(value["goal"],"goal",1024)
    if collectives.approved_activities(before["collectives"]):
        raise ValueError("population boundary requires settlement of previously approved activities")
    replay.message_memory(bodies,active)
    audit={"schema":"sociolab.agent-society-round.v21","tick":tick,
        "previous_journal_hash":dataset.content_hash,"kind":"population_transition",
        "arrivals":deepcopy(arrivals),"departures":sorted(departures),"active":following,
        "scope":"FICTIONAL_AGENT_ACTIONS_NOT_HUMAN_OBSERVATIONS"}
    audit["decision_hash"]=content_hash(audit)
    raw=[]
    def add(kind,payload,interval=None):
        raw.append(_record(tick,len(raw),kind,payload,audit["decision_hash"],interval))
    for actor in sorted(arrivals):
        add("entity.observed",{"entity_id":actor,"entity_type":"person"})
    for actor in sorted(arrivals):
        add("membership.changed",{"actor":actor,"population":POPULATION,"status":"present"})
    for actor in sorted(departures):
        add("membership.changed",{"actor":actor,"population":POPULATION,"status":"absent"})
    if arrivals:
        for layer in LAYERS:
            add("coverage.observed",{"population":POPULATION,"layer":layer,
                "actors":sorted(arrivals),"status":"complete"},[tick,None])
    for actor in following:
        value=arrivals[actor] if actor in arrivals else {
            "behavior":before["behavior"][actor],"goal":before["goals"][actor]}
        add("actor.attribute.observed",{"actor":actor,"name":BEHAVIOR,"value":value["behavior"]})
        add("actor.attribute.observed",{"actor":actor,"name":GOAL,"value":value["goal"]})
    updated=ingest_records(dataset,raw,received_at=received_at)
    # Resolve the resulting boundary through the same canonical replay before
    # exposing a new journal to callers.
    replay.observe(updated,tick)
    audit["journal_hash"]=updated.content_hash
    return updated,audit,dict(bodies)


def advance_society(dataset,social_policies,personal_policies,*,bodies,public_context=None,received_at=None,organization_policy=None,institution_limits=None,_replay=None):
    """Run one synchronous decision/resolution round and return its journal and audit.

    Named social policies receive (journal, tick, public_context) and
    propose concurrent opportunities against the same immutable committed
    journal. Public context is an explicit fictional environmental input,
    not an instruction to produce any social outcome. Personal policies receive their own prior
    declared state, local history and language, and visible invitations.
    They may select at most one activity per tick or none. Return journal,
    private audit and caller-owned message bodies. Policies must not share
    mutable side effects. An optional organization_policy observes each prior
    formed group, recommends strategy and/or selects an activity within a
    prior committed mandate. Advice is not adopted until a later member motion;
    a valid delegated activity enters the existing resolver in this tick.
    Optional institution_limits constrain exactly the external social policies
    for this round and are committed as exogenous environment evidence.
    """
    if (not isinstance(dataset,EventDataset) or dataset.origin!="simulation_export"
            or dataset.source_revision!=REVISION or dataset.clock["kind"]!="ticks"):
        raise ValueError("agent society requires its own fictional simulation journal")
    records=dataset.records
    before_tick=records[-1]["occurred_at"]
    tick=before_tick+1
    replay=SocietyReplay() if _replay is None else _replay
    before=replay.observe(dataset,before_tick)
    _,active=replay.roster()
    actors=sorted(active)
    if type(personal_policies) is not dict or set(personal_policies)!=set(actors):
        raise ValueError("one explicit personal policy per active fictional actor required")
    if type(social_policies) is not dict or len(social_policies)>MAX_SOCIAL_AGENTS:
        raise ValueError("at most sixteen named external social policies allowed")
    for organizer in social_policies:
        _text(organizer,"organizer",128)
        if organizer.strip()!=organizer or organizer.startswith(collectives.ORGANIZER_PREFIX):
            raise ValueError("external organizer ID must be trimmed and not reserved for collectives")
    if institution_limits is not None:
        environment.validate_roster(institution_limits,social_policies,len(actors))
    if public_context is not None:
        _text(public_context,"public society context",2048)
        if public_context.strip()!=public_context:
            raise ValueError("public society context must be trimmed")
    memory=replay.message_memory(bodies,actors)
    organization_context=collectives.organization_relations.public_context(before["organization_network"])
    advice=collectives.organization_strategy.recommend(organization_policy,before["collectives"],
        before,tick,public_context,organization_context)
    approved=[*collectives.approved_activities(before["collectives"]),
        *collectives.delegated_activities(before["collectives"],advice,tick)]
    if len(social_policies)+len(approved)>MAX_SOCIAL_AGENTS:
        raise ValueError("external institutions and approved collective activities exceed the round budget")
    before["relation"].require_complete()
    graph=before["relation"].to_graph()
    trust_graph=before["trust"].to_graph()
    prior_trust={a:{b:int(data["strength"]) for b,data in trust_graph[a].items()} for a in actors}
    prior_contacts={a:(set(graph.neighbors(a))|{m["sender"] if m["target"]==a else m["target"]
        for m in memory[a]})&active for a in actors}
    opportunities={}
    institution_decisions=[]
    for index,(organizer,policy) in enumerate(sorted(social_policies.items())):
        proposal=_opportunity(policy(dataset,tick,public_context),actors,organizer,tick,index)
        if proposal is not None:
            if institution_limits is not None:
                environment.validate_offer(proposal,institution_limits[organizer])
            opportunities[proposal["activity"]]=proposal
        institution_decisions.append({"organizer":organizer,
            "action":"decline" if proposal is None else "offer",
            "activity":None if proposal is None else proposal["activity"]})
    executions=[]
    for index,item in enumerate(approved,start=len(social_policies)):
        proposal=_opportunity(item["opportunity"],actors,item["organizer"],tick,index)
        opportunities[proposal["activity"]]=proposal
        institution_decisions.append({"organizer":item["organizer"],"action":"offer","activity":proposal["activity"]})
        executions.append({"motion_record_id":item["motion_record_id"],"activity":proposal["activity"]})
    decisions={}
    groups_by_id={g["proposal_record_id"]:g for g in before["collectives"]}
    for actor in actors:
        history,attributes=replay.actor_history(actor)
        neighbors=sorted(graph.neighbors(actor))
        visible={key:p for key,p in opportunities.items() if actor in p["invited"]}
        perception={"tick":tick,"actor":actor,"behavior":before["behavior"][actor],
            "goal":before["goals"][actor],"neighbors":neighbors,"contacts":sorted(prior_contacts[actor]),
            "trust":prior_trust[actor],"history":history,
            "collectives":collectives.personal_collectives(before["collectives"],actor,actors),
            "membership_options":collectives.membership.public_options(before["collectives"],actor),
            "organization_context":organization_context,
            "state_history":attributes,
            "public_context":public_context,
            "messages":memory[actor],"opportunities":list(visible.values())}
        decisions[actor]=_decision(personal_policies[actor](deepcopy(perception)),
            actor,visible,neighbors,prior_contacts[actor],prior_trust[actor],memory[actor],before["collectives"])
        motion=decisions[actor]["collective_motion"]
        if motion is not None and motion["kind"]=="membership_invite" and motion["terms"]["candidate"] not in active:
            raise ValueError("membership invitation requires an active population member")
    previous={tuple(sorted(edge)) for edge in graph.edges}
    withdrawals={tuple(sorted((a,b))) for a,d in decisions.items() for b in d["withdraw_from"]}
    outcomes=[]
    actual_activity={}
    realized=set()
    for key,p in opportunities.items():
        willing=[a for a in p["invited"] if decisions[a]["activity"]==key]
        limit=min(p["capacity"],p["resource_budget"]//p["resource_per_attendee"])
        attended=willing[:limit]
        denied=[{"actor":a,"reason":"CAPACITY" if i>=p["capacity"] else "RESOURCE_BUDGET"}
            for i,a in enumerate(willing) if i>=limit]
        for a in attended:
            actual_activity[a]=key
        cooperation={tuple(sorted((a,b))) for a,b in combinations(attended,2)
            if b in decisions[a]["collaborate_with"] and a in decisions[b]["collaborate_with"]}-withdrawals
        realized.update(cooperation)
        used=len(attended)*p["resource_per_attendee"]
        outcomes.append({**p,"attended":attended,"denied":denied,
            "resource_used":used,"resource_remaining":p["resource_budget"]-used,
            "realized_collaborations":[list(e) for e in sorted(cooperation)]})
    added=realized-previous
    removed=withdrawals&previous
    delivered=[]
    blocked=[]
    realized_trust=[]
    blocked_trust=[]
    group_proposals=[]
    blocked_group_proposals=[]
    group_responses=[]
    payloads=dict(bodies)
    def contact(actor,target):
        return target in prior_contacts[actor] or (actor in actual_activity and
            actual_activity[actor]==actual_activity.get(target))
    # All decisions see the same committed prefix. Language is an action,
    # not a shortcut to changing a tie or another agent's private goal.
    for actor,d in decisions.items():
        for message in d["messages"]:
            body=message["text"]
            key=_message_hash(body)
            target=message["target"]
            event={"sender":actor,"target":target,"content_hash":key,
                "language":message["language"],"topic":message["topic"],
                "act":message["act"],"reference_record_id":message["reference_record_id"]}
            if contact(actor,target):
                delivered.append(event)
                payloads[key]=body
            else:
                blocked.append({**event,"reason":"NO_REALIZED_CONTACT"})
        for target,level in sorted(d["trust_updates"].items()):
            update={"source":actor,"target":target,"strength":level}
            if contact(actor,target) or target in prior_trust[actor]:
                realized_trust.append(update)
            else:
                blocked_trust.append({**update,"reason":"NO_REALIZED_CONTACT"})
        proposal=d["collective_proposal"]
        if proposal is not None:
            entry={"proposer":actor,**proposal}
            unreachable=[a for a in proposal["invitees"] if not contact(actor,a)]
            if unreachable:
                blocked_group_proposals.append({**entry,"unreachable":unreachable,"reason":"NO_REALIZED_CONTACT"})
            else:
                group_proposals.append(entry)
        for key,response in sorted(d["collective_responses"].items()):
            group_responses.append({"proposal_record_id":key,"actor":actor,"response":response,
                "reference_record_id":collectives.membership.reference(groups_by_id[key],actor,response)})
    motions,blocked_motions,votes=collectives.resolve_motion_intents(decisions,before["collectives"])
    decision_audit={a:{**d,"messages":[{**{k:v for k,v in m.items() if k!="text"},
        "content_hash":_message_hash(m["text"])} for m in d["messages"]]} for a,d in decisions.items()}
    audit={"schema":"sociolab.agent-society-round.v21","tick":tick,"kind":"decisions",
        "previous_journal_hash":dataset.content_hash,"activities":outcomes,
        "public_context":public_context,"institution_limits":deepcopy(institution_limits),
        "institution_decisions":institution_decisions,
        "decisions":decision_audit,
        "delivered_messages":delivered,"blocked_messages":blocked,
        "realized_trust_updates":realized_trust,"blocked_trust_updates":blocked_trust,
        "collective_proposals":group_proposals,"blocked_collective_proposals":blocked_group_proposals,
        "collective_responses":group_responses,
        "collective_motions":motions,"blocked_collective_motions":blocked_motions,
        "organization_advice":advice,
        "collective_votes":votes,"collective_executions":executions,
        "realized_collaborations":[list(e) for e in sorted(realized)],
        "added_relations":[list(e) for e in sorted(added)],
        "removed_relations":[list(e) for e in sorted(removed)],
        "scope":"FICTIONAL_AGENT_ACTIONS_NOT_HUMAN_OBSERVATIONS"}
    audit["decision_hash"]=content_hash(audit)
    raw=[]
    def add(kind,payload):
        raw.append(_record(tick,len(raw),kind,payload,audit["decision_hash"]))
    if public_context is not None:
        add("society.context.observed",{"description":public_context})
    if institution_limits is not None:
        add(environment.KIND,{"institution_limits":deepcopy(institution_limits)})
    for p in outcomes:
        activity=p["activity"]
        attended=p["attended"]
        add("entity.observed",{"entity_id":activity,"entity_type":"activity"})
        add("activity.opportunity.observed",{k:p[k] for k in
            ("activity","organizer","invited","capacity","resource_budget","resource_per_attendee")})
        add("activity.observed",{"activity":activity,"activity_type":p["activity_type"],
            "status":"held" if attended else "cancelled"})
        for actor in p["invited"]:
            add("participation.observed",{"actor":actor,"activity":activity,"role":"participant",
                "status":"attended" if actor in attended else "absent"})
        for a,b in p["realized_collaborations"]:
            for source,target in ((a,b),(b,a)):
                add("interaction.observed",{"actor":source,"target":target,
                    "action":"cooperation","topic":p["activity_type"]})
    for decision in institution_decisions:
        add("institution.decision.observed",decision)
    for execution in executions:
        add(collectives.EXECUTION,execution)
    for message in delivered:
        interaction_id=f"agent:{tick}:{len(raw)}"
        add("interaction.observed",{"actor":message["sender"],"target":message["target"],
            "action":"reply" if message["act"] in RESPONSE_ACTS else "utterance","topic":message["topic"]})
        key=message["content_hash"]
        body=payloads[key]
        content_id=f"agent:{tick}:{len(raw)}"
        add("content.observed",{"interaction_record_id":interaction_id,
            "content_ref":key,"content_revision":REVISION,"content_hash":key,
            "language":message["language"],
            "length":{"unicode_codepoint":len(body),"utf8_byte":len(body.encode("utf-8"))}})
        add("speech_act.observed",{"content_record_id":content_id,"act":message["act"],
            "reference_record_id":message["reference_record_id"]})
        if message["act"]=="conflict":
            add("interaction.observed",{"actor":message["sender"],"target":message["target"],
                "action":"conflict","topic":message["topic"]})
    for item in advice:
        add(collectives.organization_strategy.ADVICE,item)
    for proposal in group_proposals:
        add(collectives.PROPOSAL,proposal)
    for response in group_responses:
        add(collectives.RESPONSE,response)
    for motion in motions:
        add(collectives.MOTION,motion)
    for motion in collectives.delegated_negotiations(before["collectives"],raw,motions,tick):
        add(collectives.MOTION,motion)
    for vote in votes:
        add(collectives.VOTE,vote)
    for update in realized_trust:
        add("relation.changed",{"layer":"trust","directed":True,**update})
    for strength,edges in ((0,removed),(1,added)):
        for a,b in sorted(edges):
            add("relation.changed",{"layer":"cooperation","source":a,"target":b,
                "directed":False,"strength":strength})
    for actor,d in decisions.items():
        add("actor.attribute.observed",{"actor":actor,"name":BEHAVIOR,"value":d["behavior"]})
        add("actor.attribute.observed",{"actor":actor,"name":GOAL,"value":d["goal"]})
    updated=ingest_records(dataset,raw,received_at=received_at)
    audit["journal_hash"]=updated.content_hash
    return updated,audit,payloads
