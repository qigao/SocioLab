"""Joint institutional activities derived from the same member motion journal.

The relationship grants eligibility, not attendance or spending authority.
Each party ratifies the identical bounded terms; reservations and actual
costs are settled in the original collective treasury and activity resolver.
"""
from collections import defaultdict
from .agent_organization_relations import authorization, authorized

KINDS=("joint_activity_offer","joint_activity_accept","joint_activity_decline","joint_activity_withdraw")
MAX_RESOURCE_UNITS=1000000
MAX_PARTIES=8
MAX_ACTORS=64


def _id(value):
    return type(value) is str and bool(value) and value.strip()==value


def validate_terms(kind,terms):
    if type(terms) is not dict:
        raise ValueError("joint activity requires typed terms")
    if kind!="joint_activity_offer":
        if set(terms)!={"offer_record_id"} or not _id(terms["offer_record_id"]):
            raise ValueError("joint activity requires exact prior offer record")
        return
    if set(terms)!={"relation_record_id","activity_type","capacity","resource_per_attendee","allocations"}:
        raise ValueError("joint activity requires relation, activity and exact treasury allocations")
    if (not _id(terms["relation_record_id"]) or not _id(terms["activity_type"]) or
            len(terms["activity_type"].encode("utf-8"))>256 or
            type(terms["capacity"]) is not int or not 1<=terms["capacity"]<=MAX_ACTORS or
            type(terms["resource_per_attendee"]) is not int or
            not 1<=terms["resource_per_attendee"]<=MAX_RESOURCE_UNITS):
        raise ValueError("invalid joint activity terms")
    allocations=terms["allocations"]
    if (type(allocations) is not dict or not 2<=len(allocations)<=MAX_PARTIES or
            any(not _id(k) or type(v) is not int or not 0<=v<=MAX_RESOURCE_UNITS
                for k,v in allocations.items()) or sum(allocations.values())>MAX_RESOURCE_UNITS):
        raise ValueError("joint activity requires bounded nonnegative allocations for every party")


def _offers(groups):
    return {m["motion_record_id"]:(g,m) for g in groups.values() for m in g["motions"]
        if m["kind"]=="joint_activity_offer"}


def _relations(groups):
    result={}
    for g in groups.values():
        for m in g["motions"]:
            if m["status"]!="active":
                continue
            if m["kind"]=="agreement_offer":
                parties=sorted((g["proposal_record_id"],m["terms"]["counterparty"]))
            elif m["kind"]=="alliance_offer":
                parties=list(m["members"])
            else:
                continue
            result[m["motion_record_id"]]=parties
    return result


def _invitees(groups,parties):
    return sorted({person for p in parties for person in groups[p]["members"]})


def options(groups,group_id):
    relations=_relations(groups)
    sponsors=[{"relation_record_id":key,"parties":parties,
        "invitee_count":len(_invitees(groups,parties))}
        for key,parties in sorted(relations.items()) if group_id in parties]
    accept=[]
    decline=[]
    withdraw=[]
    for key,(_,m) in sorted(_offers(groups).items()):
        if m["status"]!="offered" or group_id not in m["terms"]["allocations"]:
            continue
        item={"offer_record_id":key,"terms":m["terms"],
            "authorized":sorted(m["authorizations"])}
        if group_id in m["authorizations"]:
            withdraw.append(item)
        else:
            accept.append(item)
            decline.append(item)
    return {"relations":sponsors,"joint_activity_accept":accept,
        "joint_activity_decline":decline,"joint_activity_withdraw":withdraw}


def validate_reference(motion,groups):
    kind=motion["kind"]
    terms=motion["terms"]
    allowed=options(groups,motion["proposal_record_id"])
    if kind=="joint_activity_offer":
        choices={r["relation_record_id"]:r for r in allowed["relations"]}
        relation=choices.get(terms["relation_record_id"])
        if (relation is None or set(terms["allocations"])!=set(relation["parties"]) or
                terms["capacity"]>relation["invitee_count"]):
            raise ValueError("joint activity requires the exact active relation and all its parties")
    elif terms["offer_record_id"] not in {m["offer_record_id"] for m in allowed[kind]}:
        raise ValueError("joint activity motion is not eligible at the prior committed tick")


def resolve(groups,at,available):
    offers=_offers(groups)
    relations=_relations(groups)
    decisions=defaultdict(list)
    for g in groups.values():
        for m in g["motions"]:
            if m["kind"] in KINDS[1:] and m["status"]=="ratified":
                decisions[m["terms"]["offer_record_id"]].append((g,m))
    candidates=[]
    for key,(source,offer) in sorted(offers.items()):
        terms=offer["terms"]
        parties=sorted(terms["allocations"])
        if offer["status"]=="ratified":
            offer.update(status="offered",offered_tick=at,
                authorizations={source["proposal_record_id"]:authorization(source,offer)},
                decision_record_ids=[])
        if offer["status"]=="offered":
            if relations.get(terms["relation_record_id"])!=parties:
                offer.update(status="cancelled_relation",ended_tick=at)
            elif (any(not authorized(groups[p],auth) for p,auth in offer["authorizations"].items()) or
                    terms["capacity"]>len(_invitees(groups,parties))):
                offer.update(status="cancelled_authority",ended_tick=at)
        actions=sorted(decisions.get(key,[]),key=lambda item:item[0]["proposal_record_id"])
        if offer["status"]!="offered":
            for _,m in actions:
                m["status"]="cancelled_relation"
            continue
        stops=[(g,m) for g,m in actions if m["kind"]!="joint_activity_accept"]
        if stops:
            offer.update(status="declined" if any(m["kind"]=="joint_activity_decline" for _,m in stops)
                else "withdrawn",ended_tick=at,
                decision_record_ids=[m["motion_record_id"] for _,m in stops])
            for _,m in actions:
                if m["kind"]=="joint_activity_accept":
                    m["status"]="cancelled_relation"
                else:
                    m.update(status="executed",executed_tick=at)
            continue
        for g,m in actions:
            offer["authorizations"][g["proposal_record_id"]]=authorization(g,m)
            m.update(status="executed",executed_tick=at)
        if set(offer["authorizations"])==set(parties):
            candidates.append(offer)
    # Joint offers are evaluated as a batch after ordinary allocations and
    # bilateral transfers. Oversubscribed sponsors reject every candidate
    # drawing from that account; no order-based winner or partial debit.
    requested=defaultdict(int)
    for offer in candidates:
        for p,units in offer["terms"]["allocations"].items():
            requested[p]+=units
    short={p for p,units in requested.items() if units>available(groups[p]["treasury"])}
    for offer in candidates:
        allocations=offer["terms"]["allocations"]
        if any(p in short and units>0 for p,units in allocations.items()):
            offer.update(status="unfunded",ended_tick=at)
            continue
        for p,units in allocations.items():
            groups[p]["treasury"]["reserved"]+=units
        offer.update(status="approved",approved_tick=at,
            invited=_invitees(groups,allocations))


def opportunity(motion):
    terms=motion["terms"]
    return {"activity_type":terms["activity_type"],"capacity":terms["capacity"],
        "resource_per_attendee":terms["resource_per_attendee"],
        "resource_budget":sum(terms["allocations"].values()),"invited":list(motion["invited"])}


def settle(groups,motion,used,attendees):
    allocations=motion["terms"]["allocations"]
    total=sum(allocations.values())
    # Proportional actual expense with integer largest-remainder allocation.
    # Stable organization ID breaks equal fractional remainders. Each charge
    # stays within the previously reserved ceiling, and the sum is exact.
    charges={p:used*units//total if total else 0 for p,units in allocations.items()}
    if total:
        order=sorted(allocations,key=lambda p:(-(used*allocations[p]%total),p))
        for p in order[:used-sum(charges.values())]:
            charges[p]+=1
    for p,units in allocations.items():
        treasury=groups[p]["treasury"]
        treasury["spent"]+=charges[p]
        treasury["reserved"]-=units
    motion.update(charges=charges,attended=sorted(attendees))


def network(groups):
    items=[]
    for key,(g,m) in sorted(_offers(groups).items(),key=lambda entry:(entry[1][1]["proposed_tick"],entry[0])):
        terms=m["terms"]
        items.append({"offer_record_id":key,"source":g["proposal_record_id"],**terms,
            "status":m["status"],"authorizations":m.get("authorizations",{}),
            "decision_record_ids":m.get("decision_record_ids",[]),
            "offered_tick":m.get("offered_tick"),"approved_tick":m["approved_tick"] if m["status"] in ("approved","executed") else None,
            "ended_tick":m.get("ended_tick"),"executed_tick":m["executed_tick"],
            "invited":m.get("invited",[]),"attended":m.get("attended",[]),
            "activity":m["activity"],"charges":m.get("charges",{}),
            "execution_record_id":m["execution_record_id"],"resource_used":m["resource_used"]})
    return items
