"""Dynamic membership under the original collective response/motion journal.

Applicants and invitees consent independently of existing members. The
collective replay owner is the only writer of the derived member roster.
"""
KINDS=("membership_invite","membership_admit","membership_reject")
MAX_MEMBERS=8
RESPONSE_ACTIONS=("accept","reject","withdraw","apply","cancel_application",
    "accept_invitation","reject_invitation")


def _id(value):
    return type(value) is str and bool(value) and value.strip()==value


def validate_terms(kind,terms):
    field="candidate" if kind=="membership_invite" else "application_record_id"
    if type(terms) is not dict or set(terms)!={field} or not _id(terms[field]):
        raise ValueError("membership motion requires an exact candidate or application")


def pending(group,actor):
    return next((r for r in group["admission_requests"] if r["candidate"]==actor
        and r["status"]=="pending"),None)


def responses(group,actor):
    if group["status"]!="formed":
        return []
    if actor in group["members"]:
        return ["withdraw"]
    request=pending(group,actor)
    if request is not None:
        return ["cancel_application"] if request["kind"]=="application" else ["accept_invitation","reject_invitation"]
    return ["apply"] if len(group["members"])<MAX_MEMBERS else []


def reference(group,actor,action):
    if action in ("cancel_application","accept_invitation","reject_invitation"):
        return pending(group,actor)["record_id"]
    if action=="withdraw":
        return group["member_admissions"].get(actor)
    return None


def public_options(groups,actor):
    return [{"proposal_record_id":g["proposal_record_id"],"name":g["name"],
        "charter":g["charter"],"member_count":len(g["members"]),
        "allowed_responses":responses(g,actor),
        "own_request":pending(g,actor)}
        for g in groups if g["status"]=="formed" and actor not in g["members"]
        and responses(g,actor)]


def governance_options(group,actors):
    if group["status"]!="formed":
        return {"invitees":[],"applications":[]}
    space=len(group["members"])<MAX_MEMBERS
    return {"invitees":[a for a in sorted(actors) if space and a not in group["members"]
        and pending(group,a) is None],
        "applications":[{"record_id":r["record_id"],"candidate":r["candidate"],
            "can_admit":space} for r in group["admission_requests"]
            if r["kind"]=="application" and r["status"]=="pending"]}


def validate_reference(motion,group):
    kind=motion["kind"]
    terms=motion["terms"]
    if kind=="membership_invite":
        candidate=terms["candidate"]
        if (candidate in group["members"] or pending(group,candidate) is not None or
                len(group["members"])>=MAX_MEMBERS):
            raise ValueError("membership invitation requires an eligible nonmember and available capacity")
    else:
        request=next((r for r in group["admission_requests"]
            if r["record_id"]==terms["application_record_id"] and
            r["kind"]=="application" and r["status"]=="pending"),None)
        if request is None or (kind=="membership_admit" and len(group["members"])>=MAX_MEMBERS):
            raise ValueError("membership motion requires an eligible prior application")


def close(request,status,at,decision=None):
    request.update(status=status,resolved_tick=at,decision_record_id=decision)


def _join(group,request,at,decision):
    person=request["candidate"]
    group["consents"][person]="accepted"
    group["member_admissions"][person]=decision
    group["members"]=sorted([*group["members"],person])
    group["last_change_tick"]=at
    close(request,"admitted",at,decision)


def _valid(group,request):
    if group["status"]!="formed" or request["constitution_record_id"]!=group["constitution_record_id"]:
        return False
    return request["kind"]=="application" or request["electorate"]==group["members"]


def invalidate(group,at):
    for request in group["admission_requests"]:
        if request["status"]=="pending" and not _valid(group,request):
            close(request,"cancelled_authority",at)


def depart_population(group,departures,at):
    """Remove departed people without inventing an organizational response."""
    if group["status"] not in ("pending","formed"):
        return
    removed=[]
    for actor,key in sorted(departures.items()):
        if group["consents"].get(actor) in ("pending","accepted"):
            group["consents"][actor]="departed"
            group["member_admissions"].pop(actor,None)
            group["response_records"].append(key)
            removed.append(actor)
        request=pending(group,actor)
        if request is not None:
            close(request,"cancelled_population",at,key)
    if removed:
        group["last_change_tick"]=at
        if group["status"]=="pending":
            group.update(status="cancelled",closed_tick=at)
        else:
            group["members"]=[a for a in group["members"] if a not in departures]
            if len(group["members"])<2:
                group.update(status="dissolved",closed_tick=at,members=[])
    invalidate(group,at)


def apply_responses(group,entries,at):
    """Process external membership responses after personal exits.

    Prior-eligible invitation accepts share a simultaneous capacity batch.
    All fail if they oversubscribe the remaining places. No ID-based winner.
    An intervening withdrawal/dissolution cancels a stale invitation first.
    """
    invalidate(group,at)
    accept=[]
    for actor,(action,record_id) in sorted(entries.items()):
        if action not in ("apply","cancel_application","accept_invitation","reject_invitation"):
            continue
        group["response_records"].append(record_id)
        if action=="apply":
            request={"record_id":record_id,"candidate":actor,"kind":"application",
                "constitution_record_id":group["constitution_record_id"],"electorate":None,
                "status":"pending","proposed_tick":at,"resolved_tick":None,"decision_record_id":None}
            if group["status"]!="formed":
                close(request,"cancelled_authority",at)
            group["admission_requests"].append(request)
        else:
            request=pending(group,actor)
            if request is None:
                # An independently authorized personal exit already closed
                # the request; the response still remains in the journal.
                continue
            if action=="cancel_application":
                close(request,"withdrawn",at,record_id)
            elif action=="reject_invitation":
                close(request,"rejected",at,record_id)
            else:
                accept.append((request,record_id))
    if len(group["members"])+len(accept)>MAX_MEMBERS:
        for request,record_id in accept:
            close(request,"capacity_conflict",at,record_id)
    else:
        for request,record_id in accept:
            _join(group,request,at,record_id)
    invalidate(group,at)


def resolve_motion(group,motion,at):
    kind=motion["kind"]
    terms=motion["terms"]
    key=motion["motion_record_id"]
    if kind=="membership_invite":
        candidate=terms["candidate"]
        if (candidate in group["members"] or pending(group,candidate) is not None or
                len(group["members"])>=MAX_MEMBERS):
            motion["status"]="cancelled_request"
            return
        group["admission_requests"].append({"record_id":key,"candidate":candidate,"kind":"invitation",
            "constitution_record_id":motion["constitution_record_id"],"electorate":list(motion["electorate"]),
            "status":"pending","proposed_tick":at,"resolved_tick":None,"decision_record_id":None})
    else:
        request=next((r for r in group["admission_requests"] if r["record_id"]==terms["application_record_id"]
            and r["kind"]=="application" and r["status"]=="pending"),None)
        if request is None or not _valid(group,request):
            motion["status"]="cancelled_request"
            return
        if kind=="membership_admit":
            if len(group["members"])>=MAX_MEMBERS:
                motion["status"]="cancelled_capacity"
                return
            _join(group,request,at,key)
        else:
            close(request,"rejected",at,key)
    motion.update(status="executed",approved_tick=at,executed_tick=at)
