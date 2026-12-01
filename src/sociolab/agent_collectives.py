"""Voluntary fictional collectives derived only from committed proposal/response facts.

A proposal commits its author. Others decide independently in later rounds.
Ratified activity motions delegate one bounded institutional offer to the
existing society resolver. Ratified contributions and actual attendance
derive a persistent fictional treasury; no membership creates authority
over another person.
"""
from copy import deepcopy
from itertools import groupby
from . import agent_organization_relations as organization_relations
from . import agent_joint_activities as joint_activities
from . import agent_organization_strategy as organization_strategy
from . import agent_organization_delegation as organization_delegation
from . import agent_organization_negotiation as organization_negotiation
from . import agent_collective_membership as membership
from .agent_governance_archive import GovernanceArchive

MAX_INVITEES=7
MAX_RESPONSES=8
PROPOSAL="collective.proposal.observed"
RESPONSE="collective.response.observed"
MOTION="collective.motion.observed"
VOTE="collective.vote.observed"
EXECUTION="collective.motion.executed"
ORGANIZER_PREFIX="@collective:"
MAX_MEMBER_UNITS=125000
MAX_RESOURCE_UNITS=1000000
ACTIVITY_RULES=("unanimous","majority")
AGREEMENT_KINDS=("agreement_offer","agreement_accept","agreement_end")


def allowed_responses(group,actor):
    consent=group["consents"].get(actor)
    if group["status"]=="pending":
        if consent=="pending":
            return ["accept","reject"]
        if consent=="accepted":
            return ["withdraw"]
    elif group["status"]=="formed":
        return membership.responses(group,actor)
    return []


def _active_motion(group):
    return any(m["status"] in {"pending","approved"} for m in group["motions"])


def can_propose_motion(group,actor):
    return group["status"]=="formed" and actor in group["members"] and not _active_motion(group)


def can_vote(motion,actor):
    return motion["status"]=="pending" and actor in motion["electorate"] and actor not in motion["votes"]


def _motion_terms(motion,members):
    terms=motion["terms"]
    if motion["kind"] in membership.KINDS:
        membership.validate_terms(motion["kind"],terms)
        return
    if motion["kind"] in organization_negotiation.KINDS:
        organization_negotiation.validate_terms(motion["kind"],terms)
        return
    if motion["kind"] in organization_delegation.KINDS:
        organization_delegation.validate_terms(motion["kind"],terms)
        return
    if motion["kind"]==organization_strategy.KIND:
        organization_strategy.validate_terms(terms)
        return
    if motion["kind"]=="constitution":
        if type(terms) is not dict or set(terms)!={"charter","activity_rule"}:
            raise ValueError("constitution motion requires charter and activity rule")
        charter=terms["charter"]
        if (type(charter) is not str or not charter or charter.strip()!=charter or
                len(charter.encode("utf-8"))>1024 or terms["activity_rule"] not in ACTIVITY_RULES):
            raise ValueError("invalid collective constitution terms")
        return
    if motion["kind"] in joint_activities.KINDS:
        joint_activities.validate_terms(motion["kind"],terms)
        return
    if motion["kind"] in organization_relations.KINDS:
        organization_relations.validate_terms(motion["kind"],terms)
        return
    if motion["kind"] in AGREEMENT_KINDS:
        if motion["kind"]=="agreement_offer":
            if (type(terms) is not dict or set(terms)!={"counterparty","purpose","resource_units"} or
                    type(terms["counterparty"]) is not str or not terms["counterparty"] or
                    type(terms["purpose"]) is not str or not terms["purpose"] or
                    terms["purpose"].strip()!=terms["purpose"] or len(terms["purpose"].encode("utf-8"))>256 or
                    type(terms["resource_units"]) is not int or not 0<=terms["resource_units"]<=MAX_RESOURCE_UNITS):
                raise ValueError("invalid organizational agreement offer terms")
        elif (type(terms) is not dict or set(terms)!={"offer_record_id"} or
                type(terms["offer_record_id"]) is not str or not terms["offer_record_id"]):
            raise ValueError("organizational agreement requires an exact offer record")
        return
    if (motion["kind"]!="activity" or type(terms) is not dict or
            set(terms)!={"activity_type","capacity","resource_budget","resource_per_attendee"}):
        raise ValueError("collective motion requires typed activity or constitution terms")
    activity=terms["activity_type"]
    if (type(activity) is not str or not activity or activity.strip()!=activity or
            len(activity.encode("utf-8"))>256):
        raise ValueError("collective motion requires a bounded activity type")
    if type(terms["capacity"]) is not int or not 1<=terms["capacity"]<=len(members):
        raise ValueError("collective motion capacity must be within its electorate")
    if type(terms["resource_budget"]) is not int or not 0<=terms["resource_budget"]<=MAX_RESOURCE_UNITS:
        raise ValueError("collective motion requires bounded nonnegative allocation")
    if (type(terms["resource_per_attendee"]) is not int or
            not 1<=terms["resource_per_attendee"]<=MAX_RESOURCE_UNITS):
        raise ValueError("collective motion requires bounded positive resource cost")


def _vote_terms(vote,motion):
    if type(vote) is not dict or set(vote)!={"approve","resource_units"}:
        raise ValueError("collective vote requires approval and explicit pledged units")
    units=vote["resource_units"]
    if (type(vote["approve"]) is not bool or type(units) is not int or
            not 0<=units<=MAX_MEMBER_UNITS or (not vote["approve"] and units!=0)):
        raise ValueError("invalid collective approval or resource pledge")
    if motion["kind"]!="activity" and units!=0:
        raise ValueError("constitution votes cannot pledge resources" if motion["kind"]=="constitution"
            else "membership votes cannot pledge resources" if motion["kind"] in membership.KINDS
            else "negotiation mandate votes cannot pledge resources" if motion["kind"] in organization_negotiation.KINDS
            else "mandate votes cannot pledge resources" if motion["kind"] in organization_delegation.KINDS
            else "strategy votes cannot pledge resources" if motion["kind"]==organization_strategy.KIND
            else "organization relation votes cannot pledge resources" if motion["kind"] in organization_relations.KINDS
            else "joint activity votes cannot pledge resources" if motion["kind"] in joint_activities.KINDS
            else "agreement votes cannot pledge resources")


def _approval_rule(group,motion):
    return group["activity_rule"] if motion["kind"]=="activity" else "unanimous"


def _available(treasury):
    return (treasury["contributed"]+treasury["transferred_in"]-treasury["transferred_out"]
        -treasury["spent"]-treasury["reserved"])


def _offers(groups):
    return {m["motion_record_id"]:(g,m) for g in groups.values() for m in g["motions"]
        if m["kind"]=="agreement_offer"}


def agreement_options(groups,group_id):
    """Public formed counterpart identities and exact actionable bilateral offers."""
    peers=[{"proposal_record_id":key,"name":g["name"],"charter":g["charter"]}
        for key,g in sorted(groups.items()) if key!=group_id and g["status"]=="formed"]
    accept=[]
    end=[]
    for key,(g,m) in sorted(_offers(groups).items()):
        source=g["proposal_record_id"]
        target=m["terms"]["counterparty"]
        item={"offer_record_id":key,"source":source,"target":target,
            "purpose":m["terms"]["purpose"],"resource_units":m["terms"]["resource_units"]}
        if m["status"]=="offered" and target==group_id:
            accept.append(item)
        if (m["status"]=="offered" and source==group_id or
                m["status"]=="active" and group_id in (source,target)):
            end.append(item)
    return {"counterparties":peers,"accept":accept,"end":end}


def _external_relation_reference(motion,groups):
    kind=motion["kind"]
    if kind in membership.KINDS:
        membership.validate_reference(motion,groups[motion["proposal_record_id"]])
        return
    if kind in organization_negotiation.KINDS:
        organization_negotiation.validate_reference(motion,groups)
        return
    if kind in organization_delegation.KINDS:
        organization_delegation.validate_reference(motion,groups[motion["proposal_record_id"]])
        return
    if kind==organization_strategy.KIND:
        organization_strategy.validate_reference(motion,groups[motion["proposal_record_id"]])
        return
    if kind in joint_activities.KINDS:
        joint_activities.validate_reference(motion,groups)
        return
    if kind in organization_relations.KINDS:
        organization_relations.validate_reference(motion,groups)
        return
    if kind not in AGREEMENT_KINDS:
        return
    key=motion["proposal_record_id"]
    options=agreement_options(groups,key)
    if kind=="agreement_offer":
        if motion["terms"]["counterparty"] not in {g["proposal_record_id"] for g in options["counterparties"]}:
            raise ValueError("agreement requires a distinct formed counterparty")
    else:
        action="accept" if kind=="agreement_accept" else "end"
        if motion["terms"]["offer_record_id"] not in {m["offer_record_id"] for m in options[action]}:
            raise ValueError("agreement motion is not authorized for the prior offer")


def organization_network(groups):
    """Typed organization and affiliation graph; evidence is the original motion/vote journal."""
    by_id={g["proposal_record_id"]:g for g in groups}
    nodes=[{"id":key,"name":g["name"],"status":g["status"],"strategy":organization_strategy.public_state(g),
        "mandate":organization_delegation.public_state(g),
        "negotiation_mandate":organization_negotiation.public_state(g)}
        for key,g in sorted(by_id.items()) if g["formed_tick"] is not None]
    memberships=[{"person":a,"organization":g["proposal_record_id"]}
        for g in groups if g["status"]=="formed" for a in g["members"]]
    agreements=[]
    for key,(g,m) in sorted(_offers(by_id).items(),key=lambda entry:(entry[1][1]["proposed_tick"],entry[0])):
        agreements.append({"offer_record_id":key,"source":g["proposal_record_id"],
            "target":m["terms"]["counterparty"],"purpose":m["terms"]["purpose"],
            "resource_units":m["terms"]["resource_units"],"status":m["status"],
            "authority":m["authority"],
            "offered_tick":m["approved_tick"],"activated_tick":m.get("activated_tick"),
            "acceptance_record_id":m.get("acceptance_record_id"),"ended_tick":m.get("ended_tick"),
            "termination_record_ids":m.get("termination_record_ids",[]),
            "resource_transferred":m.get("resource_transferred",0)})
    return {"nodes":nodes,"memberships":memberships,"agreements":agreements,
        "edges":[{"source":a["source"],"target":a["target"],"offer_record_id":a["offer_record_id"],
            "acceptance_record_id":a["acceptance_record_id"]} for a in agreements if a["status"]=="active"],
        **organization_relations.network(by_id,agreements),
        "joint_activities":joint_activities.network(by_id)}


def _resolve_agreements(groups,at):
    offers=_offers(groups)
    # Pending external commitments are invalidated if the authorizing constitution
    # or electorate changes. Executed transfers are never undone on dissolution.
    for key,(source,offer) in offers.items():
        target=groups[offer["terms"]["counterparty"]]
        if offer["status"]=="offered":
            if (source["status"]!="formed" or target["status"]!="formed" or
                    source["members"]!=offer["electorate"]):
                offer.update(status="cancelled_membership",ended_tick=at)
            elif source["constitution_record_id"]!=offer["constitution_record_id"]:
                offer.update(status="cancelled_constitution",ended_tick=at)
            elif not organization_negotiation.authority_valid(source,offer["authority"]):
                offer.update(status="cancelled_authority",ended_tick=at)
        elif offer["status"]=="active" and (source["status"]!="formed" or target["status"]!="formed"):
            offer.update(status="terminated_dissolution",ended_tick=at)
    # End authorizations win over simultaneous acceptances; all are recorded.
    ratified=[(g,m) for g in groups.values() for m in g["motions"] if m["status"]=="ratified"]
    endings={}
    for group,m in ratified:
        if m["kind"]=="agreement_end":
            endings.setdefault(m["terms"]["offer_record_id"],[]).append(m)
    for key,ends in sorted(endings.items()):
        _,offer=offers[key]
        if offer["status"] in {"offered","active"}:
            status="terminated" if offer["status"]=="active" else "cancelled_authorization"
            offer.update(status=status,ended_tick=at,
                termination_record_ids=sorted(m["motion_record_id"] for m in ends))
            for m in ends:
                m.update(status="executed",executed_tick=at)
        else:
            for m in ends:
                m["status"]="cancelled_agreement"
    # Each source's simultaneous outgoing batch either fits the pre-transfer
    # available balance or does not execute. Incoming units cannot fund that batch.
    outgoing={}
    for group,m in ratified:
        if m["kind"]!="agreement_accept":
            continue
        source,offer=offers[m["terms"]["offer_record_id"]]
        if offer["status"]!="offered":
            m["status"]="cancelled_agreement"
            continue
        outgoing.setdefault(source["proposal_record_id"],[]).append((group,m,offer))
    funded={key:sum(offer["terms"]["resource_units"] for _,_,offer in batch)
        <=_available(groups[key]["treasury"]) for key,batch in outgoing.items()}
    for key,batch in sorted(outgoing.items()):
        for group,m,offer in batch:
            if not funded[key]:
                m["status"]="unfunded"
                offer.update(status="unfunded",ended_tick=at)
                continue
            units=offer["terms"]["resource_units"]
            groups[key]["treasury"]["transferred_out"]+=units
            group["treasury"]["transferred_in"]+=units
            offer.update(status="active",activated_tick=at,acceptance_record_id=m["motion_record_id"],
                resource_transferred=units)
            m.update(status="executed",executed_tick=at,resource_used=units)


def approved_activities(groups):
    """Already ratified individual or joint institutional opportunities for the next tick."""
    result=[]
    for group in groups:
        for motion in group["motions"]:
            if motion["status"]=="approved":
                joint=motion["kind"]=="joint_activity_offer"
                result.append({"organizer":ORGANIZER_PREFIX+("joint:"+motion["motion_record_id"] if joint
                        else group["proposal_record_id"]),
                    "motion_record_id":motion["motion_record_id"],
                    "opportunity":joint_activities.opportunity(motion) if joint else
                        {**motion["terms"],"invited":list(motion["electorate"])}})
    return sorted(result,key=lambda item:item["organizer"])


def delegated_activities(groups,advice,tick):
    return organization_delegation.activities(groups,advice,tick,_available,ORGANIZER_PREFIX)


def _execute_approved(groups,rows,at,advice):
    # The motion must generate precisely one offer in the next committed tick.
    # No separate activity engine or independently writable collective balance.
    expected={item["motion_record_id"]:item for item in [*approved_activities(groups.values()),
        *delegated_activities(groups.values(),advice.values(),at)]}
    executions={}
    for row in rows:
        if row["kind"]!=EXECUTION:
            continue
        p=row["payload"]
        key=p["motion_record_id"]
        if key in executions:
            raise ValueError("collective motion cannot execute twice")
        executions[key]=row
    if set(executions)!=set(expected):
        raise ValueError("collective executions must match previously approved motions")
    offers=[r["payload"] for r in rows if r["kind"]=="activity.opportunity.observed"
        and r["payload"]["organizer"].startswith(ORGANIZER_PREFIX)]
    decisions=[r["payload"] for r in rows if r["kind"]=="institution.decision.observed"
        and r["payload"]["organizer"].startswith(ORGANIZER_PREFIX)]
    expected_offers=[]
    expected_decisions=[]
    for key,item in expected.items():
        row=executions[key]
        activity=row["payload"]["activity"]
        expected_offers.append({"organizer":item["organizer"],"activity":activity,
            **{k:v for k,v in item["opportunity"].items() if k!="activity_type"}})
        expected_decisions.append({"organizer":item["organizer"],"activity":activity,"action":"offer"})
        actual=[r["payload"] for r in rows if r["kind"]=="activity.observed"
            and r["payload"]["activity"]==activity]
        if len(actual)!=1 or actual[0]["activity_type"]!=item["opportunity"]["activity_type"]:
            raise ValueError("collective execution must bind its approved activity type")
        group,motion=next((g,m) for g in groups.values() for m in g["motions"] if m["motion_record_id"]==key)
        attendance=[r["payload"] for r in rows if r["kind"]=="participation.observed"
            and r["payload"]["activity"]==activity]
        if sorted(p["actor"] for p in attendance)!=item["opportunity"]["invited"]:
            raise ValueError("collective activity requires one attendance outcome per authorized member")
        attendees=[p["actor"] for p in attendance if p["status"]=="attended"]
        terms=item["opportunity"]
        used=len(attendees)*terms["resource_per_attendee"]
        if (len(attendees)>terms["capacity"] or used>terms["resource_budget"] or
                actual[0]["status"]!=("held" if attendees else "cancelled")):
            raise ValueError("collective attendance exceeds its ratified terms")
        if motion["kind"]=="mandate_grant":
            organization_delegation.settle(group,motion,row,at,used,attendees,terms)
            continue
        if motion["approved_tick"]+1!=at:
            raise ValueError("collective activity must execute in the next tick")
        if motion["kind"]=="joint_activity_offer":
            joint_activities.settle(groups,motion,used,attendees)
        else:
            treasury=group["treasury"]
            treasury["spent"]+=used
            treasury["reserved"]-=terms["resource_budget"]
        motion.update(status="executed",executed_tick=at,activity=activity,
            execution_record_id=row["record_id"],resource_used=used)
    if (sorted(offers,key=lambda p:p["organizer"])!=sorted(expected_offers,key=lambda p:p["organizer"])
            or sorted(decisions,key=lambda p:p["organizer"])!=sorted(expected_decisions,key=lambda p:p["organizer"])):
        raise ValueError("collective offer differs from the exact ratified motion")


def _negotiation_intents(groups,advice,member_proposals,at):
    expected={}
    for key,item in advice.items():
        choice=item["delegated_negotiation"]
        if choice is None:
            continue
        group=groups[key]
        motion={"proposal_record_id":key,"kind":choice["kind"],"terms":choice["terms"]}
        _motion_terms(motion,group["members"])
        allowed=organization_negotiation.options(groups,group,at,_available(group["treasury"]))
        units=organization_negotiation.commitment(choice,allowed)
        _external_relation_reference(motion,groups)
        if key in member_proposals:
            continue
        expected[key]=({**motion,"proposer":None,"electorate":list(group["members"]),
            "constitution_record_id":group["constitution_record_id"],"approval_rule":"unanimous",
            "authority":{"mandate_record_id":choice["mandate_record_id"],"decision_record_id":item["record_id"]}},units)
    return expected


def delegated_negotiations(groups,rows,member_motions,at):
    by_id={g["proposal_record_id"]:g for g in groups}
    advice=organization_strategy.advice_intents(by_id,rows)
    return [payload for payload,_ in _negotiation_intents(by_id,advice,
        {m["proposal_record_id"] for m in member_motions},at).values()]


def _governance_intents(groups,rows,advice,at):
    motions={m["motion_record_id"]:(g,m) for g in groups.values() for m in g["motions"]}
    votes={}
    proposals={}
    delegated={}
    for row in rows:
        p=row["payload"]
        if row["kind"]==VOTE:
            key,actor=p["motion_record_id"],p["actor"]
            if key not in motions or not can_vote(motions[key][1],actor):
                raise ValueError("collective vote is not eligible at the prior committed tick")
            vote={k:p[k] for k in ("approve","resource_units")}
            _vote_terms(vote,motions[key][1])
            by_actor=votes.setdefault(key,{})
            if actor in by_actor:
                raise ValueError("one vote per member per motion required")
            by_actor[actor]={**vote,"vote_record_id":row["record_id"]}
        elif row["kind"]==MOTION:
            group_id=p["proposal_record_id"]
            if p["authority"] is not None:
                if group_id in delegated:
                    raise ValueError("one delegated negotiation per organization per tick")
                delegated[group_id]=row
                continue
            if group_id not in groups or not can_propose_motion(groups[group_id],p["proposer"]):
                raise ValueError("collective motion is not eligible at the prior committed tick")
            if group_id in proposals:
                raise ValueError("only one motion may be admitted per collective per tick")
            if p["electorate"]!=groups[group_id]["members"]:
                raise ValueError("collective motion electorate must match prior membership")
            group=groups[group_id]
            _motion_terms(p,group["members"])
            _external_relation_reference(p,groups)
            if (p["constitution_record_id"]!=group["constitution_record_id"] or
                    p["approval_rule"]!=_approval_rule(group,p)):
                raise ValueError("collective motion must bind the governing constitution and approval rule")
            proposals[group_id]=row
    expected=_negotiation_intents(groups,advice,proposals,at)
    if set(expected)!=set(delegated) or any(delegated[key]["payload"]!=payload for key,(payload,_) in expected.items()):
        raise ValueError("delegated negotiations must match exact prior authority and organization decisions")
    return motions,votes,proposals,[(delegated[key],units) for key,(_,units) in expected.items()]


def _resolve_governance(groups,motions,votes,proposals,at):
    for key,(group,motion) in motions.items():
        if motion["status"]!="pending":
            continue
        motion["votes"].update(votes.get(key,{}))
        if group["status"]!="formed" or group["members"]!=motion["electorate"]:
            motion["status"]="cancelled_membership"
        elif motion["approval_rule"]=="unanimous" and any(not v["approve"] for v in motion["votes"].values()):
            motion["status"]="rejected"
        elif set(motion["votes"])==set(motion["electorate"]):
            # Majority motions wait for the entire frozen electorate to vote.
            # This gives every member a chance to approve and pledge resources.
            approvals=sum(v["approve"] for v in motion["votes"].values())
            if approvals<=len(motion["electorate"])//2:
                motion["status"]="rejected"
            elif motion["kind"] in membership.KINDS:
                membership.resolve_motion(group,motion,at)
            elif motion["kind"]==organization_strategy.KIND:
                organization_strategy.adopt(group,motion,at)
            elif motion["kind"]=="constitution":
                terms=motion["terms"]
                group.update(charter=terms["charter"],activity_rule=terms["activity_rule"],
                    constitution_record_id=key,last_change_tick=at)
                group["constitution_history"].append({"record_id":key,"effective_tick":at,
                    "charter":terms["charter"],"activity_rule":terms["activity_rule"]})
                motion.update(status="adopted",approved_tick=at)
            elif motion["kind"]=="agreement_offer":
                motion.update(status="offered",approved_tick=at)
            elif motion["kind"] in (*AGREEMENT_KINDS,*organization_relations.KINDS,*joint_activities.KINDS,*organization_delegation.KINDS,*organization_negotiation.KINDS):
                motion.update(status="ratified",approved_tick=at)
            else:
                pledged=sum(v["resource_units"] for v in motion["votes"].values())
                treasury=group["treasury"]
                available=_available(treasury)
                budget=motion["terms"]["resource_budget"]
                if budget>available+pledged:
                    motion["status"]="unfunded"
                else:
                    treasury["contributed"]+=pledged
                    treasury["reserved"]+=budget
                    motion.update(status="approved",approved_tick=at,credited_units=pledged)
    for group_id,row in proposals.items():
        group=groups[group_id]
        p=row["payload"]
        # The recorded electorate was eligible at the start of this tick.
        electorate=p["electorate"]
        group["motions"].append({**p,"motion_record_id":row["record_id"],
            "status":"pending" if group["status"]=="formed" and group["members"]==electorate
                else "cancelled_membership",
            "votes":{},"proposed_tick":at,"approved_tick":None,"credited_units":0,
            "executed_tick":None,"execution_record_id":None,"activity":None,"resource_used":None})


def _apply_round(groups,at,rows,response_history):
    """The single organization resolver for one committed event batch."""
    # Validate new decisions against the prior state, even if an approved
    # motion will be executed and membership changes in this same tick.
    advice=organization_strategy.advice_intents(groups,rows)
    motions,votes,proposals,delegated=_governance_intents(groups,rows,advice,at)
    _execute_approved(groups,rows,at,advice)
    responses={}
    for record in rows:
        if record["kind"]!=RESPONSE:
            continue
        p=record["payload"]
        key,actor,action=p["proposal_record_id"],p["actor"],p["response"]
        if key not in groups or action not in allowed_responses(groups[key],actor):
            raise ValueError("collective response is not eligible at the prior committed tick")
        if p["reference_record_id"]!=membership.reference(groups[key],actor,action):
            raise ValueError("collective response must bind exact prior membership evidence")
        by_actor=responses.setdefault(key,{})
        if actor in by_actor:
            raise ValueError("one collective response per actor per tick required")
        by_actor[actor]=(action,record["record_id"])
    for key,by_actor in responses.items():
        group=groups[key]
        for actor,(action,record_id) in sorted(by_actor.items()):
            if action not in ("accept","reject","withdraw"):
                continue
            group["consents"][actor]={"accept":"accepted","reject":"rejected","withdraw":"withdrawn"}[action]
            group["response_records"].append(record_id)
            group["last_change_tick"]=at
            if action=="withdraw":
                group["member_admissions"].pop(actor,None)
        if group["status"]=="pending":
            if any(v in {"rejected","withdrawn"} for v in group["consents"].values()):
                group["status"]="cancelled"
                group["closed_tick"]=at
            elif all(v=="accepted" for v in group["consents"].values()):
                group["status"]="formed"
                group["formed_tick"]=at
        if group["status"]=="formed":
            group["members"]=sorted(a for a,v in group["consents"].items() if v=="accepted")
            if len(group["members"])<2:
                group["status"]="dissolved"
                group["closed_tick"]=at
                group["members"]=[]
        membership.apply_responses(group,by_actor,at)
    departures={r["payload"]["actor"]:r["record_id"] for r in rows
        if r["kind"]=="membership.changed" and r["payload"]["population"]=="society"
        and r["payload"]["status"]=="absent"}
    for group in groups.values():
        membership.depart_population(group,departures,at)
    _resolve_governance(groups,motions,votes,proposals,at)
    for group in groups.values():
        membership.invalidate(group,at)
    organization_negotiation.resolve_authorities(groups,at)
    for row,units in delegated:
        p=row["payload"]
        group=groups[p["proposal_record_id"]]
        motion={**p,"motion_record_id":row["record_id"],"status":"cancelled_authority",
            "votes":{},"proposed_tick":at,"approved_tick":None,"credited_units":0,
            "executed_tick":None,"execution_record_id":None,"activity":None,"resource_used":None}
        group["motions"].append(motion)
        organization_negotiation.admit(group,motion,at,units)
    _resolve_agreements(groups,at)
    organization_relations.resolve(groups,at,response_history)
    joint_activities.resolve(groups,at,_available)
    organization_delegation.resolve(groups,at)
    organization_negotiation.finish_tick(groups,at)
    admitted={row["payload"]["proposal_record_id"]:row["record_id"] for row,_ in delegated}
    for key,item in advice.items():
        item["negotiation_motion_record_id"]=admitted.get(key)
    organization_strategy.commit_advice(groups,advice)
    for record in rows:
        if record["kind"]!=PROPOSAL:
            continue
        p=record["payload"]
        key=record["record_id"]
        groups[key]={"proposal_record_id":key,"proposer":p["proposer"],"name":p["name"],
            "charter":p["charter"],"activity_rule":"unanimous",
            "constitution_record_id":key,
            "constitution_history":[{"record_id":key,"effective_tick":at,
                "charter":p["charter"],"activity_rule":"unanimous"}],
            "strategy_history":[],"strategy_advice":None,
            "admission_requests":[],"member_admissions":{},
            "invitees":list(p["invitees"]),
            "consents":{p["proposer"]:"accepted",**{a:"pending" for a in p["invitees"]}},
            "members":[],"status":"pending","proposed_tick":at,"formed_tick":None,
            "closed_tick":None,"last_change_tick":at,"response_records":[],"motions":[],
            "treasury":{"contributed":0,"spent":0,"reserved":0,"transferred_in":0,"transferred_out":0}}


# Only terminal states are eligible for archival. A pending vote may
# still need its now-terminal external offer to resolve a cancellation.
_TERMINAL_MOTIONS={"adopted","executed","rejected","unfunded","cancelled_membership",
    "cancelled_request","cancelled_capacity","cancelled_constitution","cancelled_authority",
    "cancelled_authorization","cancelled_agreement","cancelled_relation","cancelled_mandate",
    "terminated","terminated_dissolution","declined","withdrawn","revoked","exhausted","expired"}
_PENDING_REFERENCE_FIELDS={"offer_record_id","declaration_record_id","relation_record_id",
    "mandate_record_id"}
RECENT_MOTIONS=6
RECENT_GOVERNANCE=4
RECENT_RESPONSES=8


def _admission_order(request):
    # Applications are appended in actor order during responses, before
    # the single possible ratified invitation in the same organization/tick.
    # Closure order can differ from this original creation order.
    return (request["proposed_tick"],request["kind"]=="invitation",request["candidate"])


def _archive_closed(groups,at):
    """Archive terminal evidence only after all live references are settled."""
    protected={value for group in groups.values() for motion in group["motions"]
        if motion["status"] not in _TERMINAL_MOTIONS
        for field,value in motion["terms"].items() if field in _PENDING_REFERENCE_FIELDS}
    entries=[]
    for key,group in groups.items():
        keep=[]
        for motion in group["motions"]:
            if motion["status"] in _TERMINAL_MOTIONS and motion["motion_record_id"] not in protected:
                entries.append((key,"motions",motion["proposed_tick"],motion))
            else:
                keep.append(motion)
        group["motions"]=keep
        # A terminal request is never eligible for a new response or
        # admission. A pending motion referencing a closed application
        # resolves as cancelled_request whether the request is terminal
        # or no longer resident. Current admission evidence remains in
        # member_admissions independently of its historical request.
        pending=[]
        for request in group["admission_requests"]:
            if request["status"]=="pending":
                pending.append(request)
            else:
                entries.append((key,"admission_requests",request["proposed_tick"],request))
        group["admission_requests"]=pending
        # Response order is resolver order, not lexical record-ID order:
        # member responses, outside responses, then population departures.
        entries.extend((key,"response_records",at,record_id)
            for record_id in group["response_records"])
        group["response_records"]=[]
        for field in ("constitution_history","strategy_history"):
            history=group[field]
            entries.extend((key,field,item["effective_tick"],item) for item in history[:-RECENT_GOVERNANCE])
            group[field]=history[-RECENT_GOVERNANCE:]
    return entries


def _materialize(groups,archive=None,version=None,*,compact=False):
    # Derived account fields belong to the returned observation, not the
    # carried resolver state. Never alias an earlier published frame.
    groups=deepcopy(groups)
    for key,group in groups.items():
        if archive is not None and version is not None:
            archived=archive.items(version,key,"motions",RECENT_MOTIONS if compact else None)
            # There is at most one admitted motion per organization per
            # tick (member or delegated), so proposed_tick is its order.
            group["motions"]=sorted([*archived,*group["motions"]],
                key=lambda m:(m["proposed_tick"],m["motion_record_id"]))
            responses=archive.items(version,key,"response_records",
                RECENT_RESPONSES if compact else None)
            group["response_records"]=[*responses,*group["response_records"]]
            if not compact:
                group["admission_requests"]=sorted([
                    *archive.items(version,key,"admission_requests"),*group["admission_requests"]],
                    key=_admission_order)
                for field in ("constitution_history","strategy_history"):
                    group[field]=[*archive.items(version,key,field),*group[field]]
        treasury=group["treasury"]
        balance=_available(treasury)+treasury["reserved"]
        treasury.update(balance=balance,available=balance-treasury["reserved"] if group["status"]=="formed" else 0,
            frozen=group["status"]=="dissolved")
    return list(groups.values())



def collective_state(records,tick):
    """Rebuild organization state through the same per-round resolver."""
    groups={}
    source=(r for r in records if r["occurred_at"]<=tick)
    for at,batch in groupby(source,key=lambda r:r["occurred_at"]):
        _apply_round(groups,at,list(batch),lambda key:list(groups[key]["response_records"]))
    return _materialize(groups)


class CollectiveReplay:
    """Private derived state for the exact append-only receipt prefix.

    A caller may stage a new replay instance for an atomic multi-round
    observation. State snapshots never expose the carried mutable groups.
    """
    def __init__(self):
        self._journal=None
        self._cutoff=0
        self._groups={}
        self._tick=-1
        self._archive=None
        self._version=None

    def fork(self):
        other=CollectiveReplay()
        other._journal=self._journal
        other._cutoff=self._cutoff
        # refresh uses copy-on-write; no resolver mutates this retained state.
        other._groups=self._groups
        other._tick=self._tick
        other._archive=self._archive
        other._version=self._version
        return other

    def materialize(self,*,compact=False):
        return _materialize(self._groups,self._archive,self._version,compact=compact)

    def network(self,groups,*,compact=False):
        """Exact public policy context without reloading archived offer history."""
        if not compact:
            return organization_network(groups)
        # Use the resolver state, not the recent archive items mixed into
        # the personal group view. This avoids counting a transfer twice.
        current=[{**g,"motions":list(g["motions"])} for g in self._groups.values()]
        if self._archive is not None and self._version is not None:
            by_id={g["proposal_record_id"]:g for g in current}
            for key,motion in self._archive.recent_joint_executions(self._version):
                by_id[key]["motions"].append(motion)
        network=organization_network(current)
        totals={(f["source"],f["target"]):f["units"] for f in network["resource_flows"]}
        if self._archive is not None and self._version is not None:
            for source,target,units in self._archive.transfer_totals(self._version):
                key=(source,target)
                totals[key]=totals.get(key,0)+units
        # The compact network is private to policy evaluation. Full public
        # observation retains every original offer and acceptance ID.
        network["resource_flows"]=[{"source":a,"target":b,"units":totals[a,b]}
            for a,b in sorted(totals)]
        return network

    def refresh(self,dataset,tick,cutoff,*,compact=False):
        if (self._journal is not None and not dataset._extends(self._journal) or
                cutoff<self._cutoff or tick<self._tick):
            raise ValueError("collective replay requires the exact append-only receipt prefix")
        if not cutoff or dataset._receipt_at(cutoff)["occurred_at"]!=tick:
            raise ValueError("collective replay requires a closed current tick")
        if cutoff==self._cutoff:
            return self.materialize(compact=compact)
        tail=dataset._iter_receipt_range(self._cutoff,cutoff)
        groups=deepcopy(self._groups)
        expected=self._tick+1
        archive=self._archive if self._archive is not None else GovernanceArchive()
        version=self._version
        with archive.transaction():
            for at,batch in groupby(tail,key=lambda r:r["occurred_at"]):
                rows=list(batch)
                if at!=expected or any(r["operation"]!="assert" or r["supersedes"] is not None for r in rows):
                    raise ValueError("collective replay requires consecutive append-only rounds")
                def response_history(key):
                    # Only an actual alliance dissolution requests this full
                    # evidence chain; current-round responses are not archived yet.
                    return [*archive.items(version,key,"response_records"),
                        *groups[key]["response_records"]]
                _apply_round(groups,at,deepcopy(rows),response_history)
                version=archive.append(version,_archive_closed(groups,at))
                expected+=1
            if expected!=tick+1:
                raise ValueError("collective replay tick does not match its event suffix")
            observed=_materialize(groups,archive,version,compact=compact)
        self._groups=groups
        self._archive=archive
        self._version=version
        self._journal=dataset
        self._cutoff=cutoff
        self._tick=tick
        return observed

def personal_collectives(groups,actor,actors):
    """Expose only actionable groups and the actor's own allowed responses."""
    return [{**group,"allowed_responses":allowed_responses(group,actor),
        "can_propose_motion":can_propose_motion(group,actor),
        "admission_options":membership.governance_options(group,actors),
        "strategy_advice_eligible":organization_strategy.eligible_advice(group),
        "delegation_options":organization_delegation.governance_options(group),
        "negotiation_options":organization_negotiation.governance_options(
            {g["proposal_record_id"]:g for g in groups},group),
        "agreement_options":agreement_options({g["proposal_record_id"]:g for g in groups},group["proposal_record_id"]),
        "organization_relation_options":organization_relations.options(
            {g["proposal_record_id"]:g for g in groups},group["proposal_record_id"]),
        "joint_activity_options":joint_activities.options(
            {g["proposal_record_id"]:g for g in groups},group["proposal_record_id"]),
        "allowed_motion_votes":[m["motion_record_id"] for m in group["motions"] if can_vote(m,actor)]}
        for group in groups
        if (group["status"]=="pending" and actor in group["consents"] or
            group["status"]=="formed" and actor in group["members"])]


def validate_decision(proposal,responses,actor,reachable,groups):
    if proposal is not None:
        if type(proposal) is not dict or set(proposal)!={"name","charter","invitees"}:
            raise ValueError("collective proposal requires name, charter and invitees")
        for key,limit in (("name",128),("charter",1024)):
            value=proposal[key]
            if type(value) is not str or not value or value.strip()!=value or len(value.encode("utf-8"))>limit:
                raise ValueError("collective proposal requires bounded trimmed "+key)
        invited=proposal["invitees"]
        if (type(invited) is not list or not 1<=len(invited)<=MAX_INVITEES or
                any(type(a) is not str or a==actor or a not in reachable for a in invited) or
                len(set(invited))!=len(invited)):
            raise ValueError("collective proposal requires distinct eligible invitees")
    if type(responses) is not dict or len(responses)>MAX_RESPONSES:
        raise ValueError("collective response budget exceeded")
    eligible={g["proposal_record_id"]:allowed_responses(g,actor) for g in groups}
    for key,action in responses.items():
        if key not in eligible or action not in eligible[key]:
            raise ValueError("collective response is not eligible at the prior committed tick")


def validate_governance_decision(motion,votes,actor,groups):
    by_id={g["proposal_record_id"]:g for g in groups}
    if motion is not None:
        if type(motion) is not dict or set(motion)!={"proposal_record_id","kind","terms"}:
            raise ValueError("collective motion requires an exact group and typed terms")
        key=motion["proposal_record_id"]
        if type(key) is not str or key not in by_id or not can_propose_motion(by_id[key],actor):
            raise ValueError("collective motion is not eligible at the prior committed tick")
        _motion_terms(motion,by_id[key]["members"])
        _external_relation_reference(motion,by_id)
    if type(votes) is not dict or len(votes)>MAX_RESPONSES:
        raise ValueError("collective vote budget exceeded")
    allowed={m["motion_record_id"]:m for g in groups for m in g["motions"] if can_vote(m,actor)}
    for key,vote in votes.items():
        if key not in allowed:
            raise ValueError("collective vote is not eligible at the prior committed tick")
        _vote_terms(vote,allowed[key])


def resolve_motion_intents(decisions,groups):
    """Admit at most one uncontested motion per collective in this tick."""
    by_id={g["proposal_record_id"]:g for g in groups}
    candidates={}
    votes=[]
    for actor,d in decisions.items():
        motion=d["collective_motion"]
        if motion is not None:
            key=motion["proposal_record_id"]
            group=by_id[key]
            candidates.setdefault(key,[]).append({**motion,"proposer":actor,
                "electorate":list(group["members"]),"constitution_record_id":group["constitution_record_id"],
                "approval_rule":_approval_rule(group,motion),"authority":None})
        for key,vote in sorted(d["collective_votes"].items()):
            votes.append({"motion_record_id":key,"actor":actor,**vote})
    admitted=[]
    blocked=[]
    for key,rows in sorted(candidates.items()):
        if len(rows)==1:
            admitted.append(rows[0])
        else:
            blocked.extend({**row,"reason":"CONCURRENT_MOTIONS"} for row in rows)
    return admitted,blocked,votes
