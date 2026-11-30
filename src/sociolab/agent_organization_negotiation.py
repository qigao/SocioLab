"""Scoped negotiation authority derived from the collective motion journal.

A grant authorizes only the organization's own commitments to named
counterparties. Existing relation and activity resolvers own outcomes.
Authorization ceilings are not treasury spending.
"""
from . import agent_organization_delegation as delegation

KINDS=("negotiation_grant","negotiation_revoke")
ACTIONS=("agreement_offer","agreement_accept","agreement_end",
    "joint_activity_offer","joint_activity_accept","joint_activity_decline","joint_activity_withdraw",
    "stance_declare","stance_end","alliance_offer","alliance_accept","alliance_decline","alliance_exit")
MAX_UNITS=1000000
MAX_COUNTERPARTIES=7
MAX_CAPACITY=64
GRANT_FIELDS={"strategy_record_id","counterparties","allowed_kinds","joint_activity_type",
    "max_capacity","max_commitment","total_commitment","max_actions","duration_ticks"}


def _id(value):
    return type(value) is str and bool(value) and value.strip()==value


def _bounded(value,minimum,maximum):
    return type(value) is int and minimum<=value<=maximum


def validate_terms(kind,terms):
    if type(terms) is not dict:
        raise ValueError("negotiation mandate requires typed terms")
    if kind=="negotiation_revoke":
        if set(terms)!={"mandate_record_id"} or not _id(terms["mandate_record_id"]):
            raise ValueError("negotiation revocation requires exact mandate")
        return
    if set(terms)!=GRANT_FIELDS:
        raise ValueError("negotiation grant requires exact scope")
    kinds=terms["allowed_kinds"]
    activity=terms["joint_activity_type"]
    peers=terms["counterparties"]
    if (not _id(terms["strategy_record_id"]) or type(peers) is not list or
            not 1<=len(peers)<=MAX_COUNTERPARTIES or any(not _id(p) for p in peers) or
            len(set(peers))!=len(peers) or
            type(kinds) is not list or not 1<=len(kinds)<=len(ACTIONS) or
            any(type(k) is not str or k not in ACTIONS for k in kinds) or len(set(kinds))!=len(kinds) or
            (any(k.startswith("joint_activity_") for k in kinds) and
                (not _id(activity) or len(activity.encode("utf-8"))>256)) or
            (not any(k.startswith("joint_activity_") for k in kinds) and activity is not None) or
            not _bounded(terms["max_capacity"],1,MAX_CAPACITY) or
            not _bounded(terms["total_commitment"],0,MAX_UNITS) or
            not _bounded(terms["max_commitment"],0,terms["total_commitment"]) or
            not _bounded(terms["max_actions"],1,32) or not _bounded(terms["duration_ticks"],1,32)):
        raise ValueError("invalid bounded organization negotiation mandate")


def validate_choice(choice):
    if choice is None:
        return
    if (type(choice) is not dict or set(choice)!={"mandate_record_id","kind","terms"} or
            not _id(choice["mandate_record_id"]) or choice["kind"] not in ACTIONS or
            type(choice["terms"]) is not dict):
        raise ValueError("delegated negotiation requires exact mandate and typed action")


def active(group):
    return next((m for m in group["motions"] if m["kind"]=="negotiation_grant" and m["status"]=="active"),None)


def _binding_valid(group,mandate):
    return (group["status"]=="formed" and group["members"]==mandate["electorate"] and
        group["constitution_record_id"]==mandate["constitution_record_id"] and
        delegation.strategy_id(group)==mandate["terms"]["strategy_record_id"])


def authority_valid(group,authority):
    if authority is None:
        return True
    mandate=active(group)
    return (mandate is not None and mandate["motion_record_id"]==authority["mandate_record_id"]
        and _binding_valid(group,mandate))


def governance_options(groups,group):
    mandate=active(group)
    gid=group["proposal_record_id"]
    return {"grant_strategy_record_id":delegation.strategy_id(group)
        if group["status"]=="formed" and mandate is None else None,
        "counterparties":sorted(k for k,g in groups.items() if k!=gid and g["status"]=="formed"),
        "revoke_mandate_record_id":mandate["motion_record_id"] if mandate is not None else None}


def validate_reference(motion,groups):
    group=groups[motion["proposal_record_id"]]
    terms=motion["terms"]
    options=governance_options(groups,group)
    if motion["kind"]=="negotiation_grant":
        if (terms["strategy_record_id"]!=options["grant_strategy_record_id"] or
                not set(terms["counterparties"])<=set(options["counterparties"])):
            raise ValueError("negotiation grant requires current strategy and distinct formed counterparties")
    elif terms["mandate_record_id"]!=options["revoke_mandate_record_id"]:
        raise ValueError("negotiation revocation requires the organization's active mandate")


def public_state(group):
    m=active(group)
    if m is None:
        return None
    terms=m["terms"]
    return {"mandate_record_id":m["motion_record_id"],**terms,"expires_tick":m["expires_tick"],
        "remaining_actions":terms["max_actions"]-len(m["negotiation_actions"]),
        "remaining_commitment":terms["total_commitment"]-m["committed_units"]}


def options(groups,group,tick,available):
    # Filter the single canonical eligibility contract, rather than
    # maintaining a second relation/offer resolver for delegated agents.
    from .agent_collectives import agreement_options
    from . import agent_organization_relations as relations
    from . import agent_joint_activities as joint

    m=active(group)
    if (m is None or not _binding_valid(group,m) or not m["approved_tick"]<tick<=m["expires_tick"] or
            any(x["status"] in {"pending","approved"} for x in group["motions"])):
        return None
    state=public_state(group)
    gid=group["proposal_record_id"]
    peers=set(state["counterparties"])
    scope=peers|{gid}
    if state["remaining_actions"]==0 or any(groups[p]["status"]!="formed" for p in peers):
        return None
    limit=min(state["max_commitment"],state["remaining_commitment"],available)
    choices={kind:[] for kind in ACTIONS}

    agreements=agreement_options(groups,gid)
    choices["agreement_offer"]=[{"counterparty":p["proposal_record_id"],"max_resource_units":limit}
        for p in agreements["counterparties"] if p["proposal_record_id"] in peers]
    for action in ("accept","end"):
        choices["agreement_"+action]=[a for a in agreements[action] if {a["source"],a["target"]}<=scope]

    relation_options=relations.options(groups,gid)
    choices["stance_declare"]=[{"counterparty":p,"relation":kind}
        for kind,targets in relation_options["stance_targets"].items() for p in targets if p in peers]
    choices["stance_end"]=[a for a in relation_options["stance_end"] if a["counterparty"] in peers]
    alliance_peers=sorted(peers&set(relation_options["alliance_counterparties"]))
    if len(alliance_peers)>=2:
        choices["alliance_offer"]=[{"counterparties":alliance_peers}]
    for kind in ("alliance_accept","alliance_decline","alliance_exit"):
        # An active alliance exit refers to its current membership, not
        # former members; a pending commitment refers to all named parties.
        choices[kind]=[a for a in relation_options[kind] if set(a["members"] or a["parties"])<=scope]

    joint_options=joint.options(groups,gid)
    choices["joint_activity_offer"]=[{"relation_record_id":a["relation_record_id"],
        "parties":a["parties"],"capacity":min(state["max_capacity"],a["invitee_count"])}
        for a in joint_options["relations"] if set(a["parties"])<=scope]
    for kind in ("joint_activity_accept","joint_activity_decline","joint_activity_withdraw"):
        choices[kind]=[a for a in joint_options[kind]
            if set(a["terms"]["allocations"])<=scope and
            a["terms"]["activity_type"]==state["joint_activity_type"] and
            a["terms"]["capacity"]<=state["max_capacity"] and
            (kind!="joint_activity_accept" or a["terms"]["allocations"][gid]<=limit)]
    return {**state,"max_action_commitment":limit,"organization":gid,
        "choices":{k:v for k,v in choices.items() if k in state["allowed_kinds"] and v}}


def commitment(choice,allowed):
    if allowed is None or choice["mandate_record_id"]!=allowed["mandate_record_id"]:
        raise ValueError("delegated negotiation exceeds the prior committed mandate")
    kind=choice["kind"]
    terms=choice["terms"]
    choices=allowed["choices"].get(kind,[])
    units=0
    if kind=="agreement_offer":
        ok=any(c["counterparty"]==terms["counterparty"] for c in choices)
        units=terms["resource_units"]
    elif kind=="joint_activity_offer":
        ok=(any(c["relation_record_id"]==terms["relation_record_id"] and
                terms["capacity"]<=c["capacity"] and set(terms["allocations"])==set(c["parties"])
                for c in choices) and terms["activity_type"]==allowed["joint_activity_type"])
        if ok:
            units=terms["allocations"][allowed["organization"]]
    elif kind=="stance_declare":
        ok=any(c["counterparty"]==terms["counterparty"] and c["relation"]==terms["relation"] for c in choices)
    elif kind=="stance_end":
        ok=any(c["declaration_record_id"]==terms["declaration_record_id"] for c in choices)
    elif kind=="alliance_offer":
        ok=any(set(terms["counterparties"])<=set(c["counterparties"]) for c in choices)
    else:
        item=next((c for c in choices if c["offer_record_id"]==terms["offer_record_id"]),None)
        ok=item is not None
        if ok and kind=="joint_activity_accept":
            units=item["terms"]["allocations"][allowed["organization"]]
    if not ok or units>allowed["max_action_commitment"]:
        raise ValueError("delegated negotiation exceeds the prior committed mandate")
    return units


def resolve_authorities(groups,at):
    for group in groups.values():
        for m in group["motions"]:
            if m["kind"]=="negotiation_grant" and m["status"]=="ratified":
                m.update(status="active",approved_tick=at,expires_tick=at+m["terms"]["duration_ticks"],
                    committed_units=0,negotiation_actions=[],ended_tick=None,revocation_record_id=None)
            elif m["kind"]=="negotiation_revoke" and m["status"]=="ratified":
                mandate=active(group)
                if mandate is not None and mandate["motion_record_id"]==m["terms"]["mandate_record_id"]:
                    mandate.update(status="revoked",ended_tick=at,revocation_record_id=m["motion_record_id"])
                    m.update(status="executed",executed_tick=at)
                else:
                    m["status"]="cancelled_mandate"
        mandate=active(group)
        if mandate is not None:
            if not _binding_valid(group,mandate) or any(groups[p]["status"]!="formed" for p in mandate["terms"]["counterparties"]):
                mandate.update(status="cancelled_authority",ended_tick=at)
            elif at>mandate["expires_tick"]:
                mandate.update(status="expired",ended_tick=at)


def admit(group,motion,at,units):
    if not authority_valid(group,motion["authority"]):
        motion.update(status="cancelled_authority",ended_tick=at)
        return
    mandate=active(group)
    mandate["committed_units"]+=units
    mandate["negotiation_actions"].append({"tick":at,"motion_record_id":motion["motion_record_id"],
        "kind":motion["kind"],"committed_units":units})
    motion.update(status="offered" if motion["kind"]=="agreement_offer" else "ratified",approved_tick=at)


def finish_tick(groups,at):
    # Use the final valid tick for resolution, then close outstanding
    # commitments. Consumed commitment allowance is not refunded; it is
    # an authorization ceiling, not treasury spending.
    for group in groups.values():
        mandate=active(group)
        if mandate is not None and at>=mandate["expires_tick"]:
            mandate.update(status="expired",ended_tick=at)
    for group in groups.values():
        for m in group["motions"]:
            if m["status"]!="offered":
                continue
            if m["kind"]=="agreement_offer" and not authority_valid(group,m["authority"]):
                m.update(status="cancelled_authority",ended_tick=at)
            elif m["kind"] in ("joint_activity_offer","alliance_offer") and any(
                    not authority_valid(groups[p],auth["authority"]) for p,auth in m["authorizations"].items()):
                m.update(status="cancelled_authority",ended_tick=at)
