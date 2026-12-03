"""Limited member-authorized execution through the existing activity resolver.

The mandate and all actual execution state are derived from ordinary
governance motions and the committed journal. There is no separate treasury.
"""
KINDS=("mandate_grant","mandate_revoke")
MAX_UNITS=1000000
MAX_ACTIONS=32
MAX_DURATION=32
GRANT_FIELDS={"strategy_record_id","activity_type","max_capacity","max_activity_budget",
    "total_budget","max_actions","duration_ticks"}
OPPORTUNITY_FIELDS={"activity_type","invited","capacity","resource_budget","resource_per_attendee"}


def _id(value):
    return type(value) is str and bool(value) and value.strip()==value


def _bounded(value,minimum,maximum):
    return type(value) is int and minimum<=value<=maximum


def validate_terms(kind,terms):
    if type(terms) is not dict:
        raise ValueError("mandate requires typed terms")
    if kind=="mandate_revoke":
        if set(terms)!={"mandate_record_id"} or not _id(terms["mandate_record_id"]):
            raise ValueError("revocation requires an exact mandate")
        return
    if (set(terms)!=GRANT_FIELDS or not _id(terms["strategy_record_id"]) or
            not _id(terms["activity_type"]) or len(terms["activity_type"].encode("utf-8"))>256 or
            not _bounded(terms["max_capacity"],1,8) or
            not _bounded(terms["total_budget"],0,MAX_UNITS) or
            not _bounded(terms["max_activity_budget"],0,terms["total_budget"]) or
            not _bounded(terms["max_actions"],1,MAX_ACTIONS) or
            not _bounded(terms["duration_ticks"],1,MAX_DURATION)):
        raise ValueError("invalid bounded organizational mandate")


def validate_choice(choice):
    if choice is None:
        return
    if type(choice) is not dict or set(choice)!={"mandate_record_id","opportunity"} or not _id(choice["mandate_record_id"]):
        raise ValueError("delegated activity requires exact mandate and opportunity")
    p=choice["opportunity"]
    if type(p) is not dict or set(p)!=OPPORTUNITY_FIELDS:
        raise ValueError("delegated activity requires typed opportunity")
    people=p["invited"]
    if (not _id(p["activity_type"]) or type(people) is not list or not 1<=len(people)<=8 or
            any(not _id(a) for a in people) or len(set(people))!=len(people) or
            not _bounded(p["capacity"],1,len(people)) or
            not _bounded(p["resource_budget"],0,MAX_UNITS) or
            not _bounded(p["resource_per_attendee"],1,MAX_UNITS)):
        raise ValueError("invalid delegated activity opportunity")


def strategy_id(group):
    return group["strategy_history"][-1]["record_id"] if group["strategy_history"] else None


def active(group):
    return next((m for m in group["motions"] if m["kind"]=="mandate_grant" and m["status"]=="active"),None)


def governance_options(group):
    mandate=active(group)
    return {"grant_strategy_record_id":strategy_id(group) if group["status"]=="formed" and mandate is None else None,
        "revoke_mandate_record_id":mandate["motion_record_id"] if mandate is not None else None}


def validate_reference(motion,group):
    terms=motion["terms"]
    options=governance_options(group)
    if motion["kind"]=="mandate_grant":
        if (terms["strategy_record_id"]!=options["grant_strategy_record_id"] or
                terms["max_capacity"]>len(group["members"])):
            raise ValueError("mandate requires a current strategy, no active mandate and eligible capacity")
    elif terms["mandate_record_id"]!=options["revoke_mandate_record_id"]:
        raise ValueError("revocation requires the organization's active mandate")


def _valid_authority(group,mandate):
    return (group["status"]=="formed" and group["members"]==mandate["electorate"] and
        group["constitution_record_id"]==mandate["constitution_record_id"] and
        strategy_id(group)==mandate["terms"]["strategy_record_id"])


def execution_options(group,tick,available):
    mandate=active(group)
    if mandate is None or not _valid_authority(group,mandate):
        return None
    if not mandate["approved_tick"]<tick<=mandate["expires_tick"]:
        return None
    terms=mandate["terms"]
    if len(mandate["delegated_executions"])>=terms["max_actions"]:
        return None
    remaining=terms["total_budget"]-mandate["spent_units"]
    return {"mandate_record_id":mandate["motion_record_id"],"strategy_record_id":terms["strategy_record_id"],
        "activity_type":terms["activity_type"],"members":list(group["members"]),
        "max_capacity":terms["max_capacity"],"max_resource_budget":min(terms["max_activity_budget"],remaining,available),
        "remaining_budget":remaining,"remaining_actions":terms["max_actions"]-len(mandate["delegated_executions"]),
        "expires_tick":mandate["expires_tick"]}


def public_state(group):
    mandate=active(group)
    if mandate is None:
        return None
    return {"mandate_record_id":mandate["motion_record_id"],"strategy_record_id":mandate["terms"]["strategy_record_id"],
        "activity_type":mandate["terms"]["activity_type"],"expires_tick":mandate["expires_tick"],
        "remaining_budget":mandate["terms"]["total_budget"]-mandate["spent_units"],
        "remaining_actions":mandate["terms"]["max_actions"]-len(mandate["delegated_executions"])}


def activities(groups,advice,tick,available,organizer_prefix):
    by_id={g["proposal_record_id"]:g for g in groups}
    result=[]
    for row in advice:
        choice=row["delegated_activity"]
        if choice is None:
            continue
        group=by_id[row["proposal_record_id"]]
        allowed=execution_options(group,tick,available(group["treasury"]))
        p=choice["opportunity"]
        if (allowed is None or choice["mandate_record_id"]!=allowed["mandate_record_id"] or
                p["activity_type"]!=allowed["activity_type"] or not set(p["invited"])<=set(allowed["members"]) or
                p["capacity"]>allowed["max_capacity"] or p["resource_budget"]>allowed["max_resource_budget"]):
            raise ValueError("delegated activity exceeds the prior committed mandate")
        key=choice["mandate_record_id"]
        result.append({"organizer":organizer_prefix+"delegated:"+key,"motion_record_id":key,
            "opportunity":{**p,"invited":sorted(p["invited"])}})
    return sorted(result,key=lambda item:item["organizer"])


def settle(group,mandate,row,at,used,attendees,terms):
    group["treasury"]["spent"]+=used
    mandate["spent_units"]+=used
    mandate["delegated_executions"].append({"tick":at,"activity":row["payload"]["activity"],
        "execution_record_id":row["record_id"],"resource_budget":terms["resource_budget"],
        "resource_used":used,"attended":sorted(attendees),"invited":list(terms["invited"])})


def resolve(groups,at):
    for group in groups.values():
        for m in group["motions"]:
            if m["kind"]=="mandate_grant" and m["status"]=="ratified":
                m.update(status="active",approved_tick=at,expires_tick=at+m["terms"]["duration_ticks"],
                    spent_units=0,delegated_executions=[],ended_tick=None,revocation_record_id=None)
            elif m["kind"]=="mandate_revoke" and m["status"]=="ratified":
                mandate=active(group)
                if mandate is not None and mandate["motion_record_id"]==m["terms"]["mandate_record_id"]:
                    mandate.update(status="revoked",ended_tick=at,revocation_record_id=m["motion_record_id"])
                    m.update(status="executed",executed_tick=at)
                else:
                    m["status"]="cancelled_mandate"
        mandate=active(group)
        if mandate is None:
            continue
        if not _valid_authority(group,mandate):
            mandate.update(status="cancelled_authority",ended_tick=at)
        elif len(mandate["delegated_executions"])>=mandate["terms"]["max_actions"]:
            mandate.update(status="exhausted",ended_tick=at)
        elif at>=mandate["expires_tick"]:
            mandate.update(status="expired",ended_tick=at)
