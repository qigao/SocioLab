"""Bilateral negotiation authority derived from the collective motion journal.

A grant authorizes only the organization's own commitments to one named
counterparty. Authorization ceilings are not treasury spending. The existing
agreement and joint activity resolvers settle outcomes.
"""
from . import agent_organization_delegation as delegation

KINDS=("negotiation_grant","negotiation_revoke")
ACTIONS=("agreement_offer","agreement_accept","agreement_end",
    "joint_activity_offer","joint_activity_accept","joint_activity_decline","joint_activity_withdraw")
MAX_UNITS=1000000
GRANT_FIELDS={"strategy_record_id","counterparty","allowed_kinds","joint_activity_type",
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
    if (not _id(terms["strategy_record_id"]) or not _id(terms["counterparty"]) or
            type(kinds) is not list or not 1<=len(kinds)<=len(ACTIONS) or
            any(type(k) is not str or k not in ACTIONS for k in kinds) or len(set(kinds))!=len(kinds) or
            (any(k.startswith("joint_activity_") for k in kinds) and
                (not _id(activity) or len(activity.encode("utf-8"))>256)) or
            (not any(k.startswith("joint_activity_") for k in kinds) and activity is not None) or
            not _bounded(terms["max_capacity"],1,16) or
            not _bounded(terms["total_commitment"],0,MAX_UNITS) or
            not _bounded(terms["max_commitment"],0,terms["total_commitment"]) or
            not _bounded(terms["max_actions"],1,32) or not _bounded(terms["duration_ticks"],1,32)):
        raise ValueError("invalid bounded bilateral negotiation mandate")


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
                terms["counterparty"] not in options["counterparties"]):
            raise ValueError("negotiation grant requires current strategy and a distinct formed counterparty")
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
    m=active(group)
    if (m is None or not _binding_valid(group,m) or not m["approved_tick"]<tick<=m["expires_tick"] or
            any(x["status"] in {"pending","approved"} for x in group["motions"])):
        return None
    state=public_state(group)
    gid=group["proposal_record_id"]
    peer=state["counterparty"]
    if state["remaining_actions"]==0 or groups[peer]["status"]!="formed":
        return None
    limit=min(state["max_commitment"],state["remaining_commitment"],available)
    choices={kind:[] for kind in ACTIONS}
    agreements={}
    for g in groups.values():
        for motion in g["motions"]:
            if motion["kind"]!="agreement_offer":
                continue
            source=g["proposal_record_id"]
            target=motion["terms"]["counterparty"]
            if {source,target}!={gid,peer}:
                continue
            mid=motion["motion_record_id"]
            item={"offer_record_id":mid,"source":source,"target":target,**motion["terms"]}
            if motion["status"]=="offered" and target==gid:
                choices["agreement_accept"].append(item)
            if (motion["status"]=="offered" and source==gid or motion["status"]=="active"):
                choices["agreement_end"].append(item)
            if motion["status"]=="active":
                agreements[mid]=motion
    choices["agreement_offer"]=[{"counterparty":peer,"max_resource_units":limit}]
    choices["joint_activity_offer"]=[{"relation_record_id":key,
        "capacity":min(state["max_capacity"],len(set(group["members"])|set(groups[peer]["members"])))}
        for key in sorted(agreements)]
    for g in groups.values():
        for motion in g["motions"]:
            if motion["kind"]!="joint_activity_offer" or motion["status"]!="offered":
                continue
            terms=motion["terms"]
            if (terms["relation_record_id"] not in agreements or set(terms["allocations"])!={gid,peer}
                    or terms["activity_type"]!=state["joint_activity_type"] or terms["capacity"]>state["max_capacity"]):
                continue
            item={"offer_record_id":motion["motion_record_id"],"terms":terms}
            if gid in motion["authorizations"]:
                choices["joint_activity_withdraw"].append(item)
            else:
                choices["joint_activity_decline"].append(item)
                if terms["allocations"][gid]<=limit:
                    choices["joint_activity_accept"].append(item)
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
        ok=bool(choices) and terms["counterparty"]==allowed["counterparty"]
        units=terms["resource_units"]
    elif kind=="joint_activity_offer":
        ok=(any(c["relation_record_id"]==terms["relation_record_id"] and
                terms["capacity"]<=c["capacity"] for c in choices) and
            set(terms["allocations"])=={allowed["organization"],allowed["counterparty"]} and
            terms["activity_type"]==allowed["joint_activity_type"])
        if ok:
            units=terms["allocations"][allowed["organization"]]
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
            if not _binding_valid(group,mandate) or groups[mandate["terms"]["counterparty"]]["status"]!="formed":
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
            elif m["kind"]=="joint_activity_offer" and any(
                    not authority_valid(groups[p],auth["authority"]) for p,auth in m["authorizations"].items()):
                m.update(status="cancelled_authority",ended_tick=at)
