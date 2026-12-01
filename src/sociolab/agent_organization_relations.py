"""Explicit inter-organization stances and alliances.

The existing collective motion/vote journal is the sole source of authority.
These derived relationship states never assign personal behavior or move resources.
"""
from . import agent_organization_negotiation as negotiation

KINDS=("stance_declare","stance_end","alliance_offer","alliance_accept",
    "alliance_decline","alliance_exit")
STANCES=("competition","conflict")
MAX_ALLIANCE_PEERS=7


def _id(value):
    return type(value) is str and bool(value) and value.strip()==value


def _purpose(value):
    return _id(value) and len(value.encode("utf-8"))<=256


def validate_terms(kind,terms):
    if type(terms) is not dict:
        raise ValueError("organization relation requires typed terms")
    if kind=="stance_declare":
        if (set(terms)!={"counterparty","relation","purpose"} or
                not _id(terms["counterparty"]) or terms["relation"] not in STANCES or
                not _purpose(terms["purpose"])):
            raise ValueError("invalid organization stance declaration")
    elif kind=="alliance_offer":
        if set(terms)!={"counterparties","purpose"} or not _purpose(terms["purpose"]):
            raise ValueError("invalid alliance offer terms")
        peers=terms["counterparties"]
        if (type(peers) is not list or not 2<=len(peers)<=MAX_ALLIANCE_PEERS or
                any(not _id(p) for p in peers) or len(set(peers))!=len(peers)):
            raise ValueError("alliance requires two to seven distinct counterparties")
    else:
        field="declaration_record_id" if kind=="stance_end" else "offer_record_id"
        if set(terms)!={field} or not _id(terms[field]):
            raise ValueError("organization relation requires an exact prior motion record")


def _motions(groups,kind):
    return {m["motion_record_id"]:(g,m) for g in groups.values()
        for m in g["motions"] if m["kind"]==kind}


def _parties(group,motion):
    return sorted([group["proposal_record_id"],*motion["terms"]["counterparties"]])


def options(groups,group_id):
    peers=[g["proposal_record_id"] for g in groups.values()
        if g["status"]=="formed" and g["proposal_record_id"]!=group_id]
    active_stances=[m for g,m in _motions(groups,"stance_declare").values()
        if g["proposal_record_id"]==group_id and m["status"]=="active"]
    stances={relation:sorted(p for p in peers if not any(
        m["terms"]["relation"]==relation and m["terms"]["counterparty"]==p
        for m in active_stances)) for relation in STANCES}
    accept=[]
    decline=[]
    exit_options=[]
    for key,(source,offer) in sorted(_motions(groups,"alliance_offer").items()):
        parties=_parties(source,offer)
        item={"offer_record_id":key,"parties":parties,"purpose":offer["terms"]["purpose"],
            "authorized":sorted(offer.get("authorizations",{})),
            "members":list(offer.get("members",[]))}
        if offer["status"]=="offered" and group_id in parties:
            if group_id not in offer["authorizations"]:
                accept.append(item)
                decline.append(item)
            else:
                exit_options.append(item)
        elif offer["status"]=="active" and group_id in offer["members"]:
            exit_options.append(item)
    return {"stance_targets":stances,
        "stance_end":[{"declaration_record_id":m["motion_record_id"],**m["terms"]}
            for m in active_stances],
        "alliance_counterparties":sorted(peers),
        "alliance_accept":accept,"alliance_decline":decline,"alliance_exit":exit_options}


def validate_reference(motion,groups):
    kind=motion["kind"]
    terms=motion["terms"]
    allowed=options(groups,motion["proposal_record_id"])
    if kind=="stance_declare":
        ok=terms["counterparty"] in allowed["stance_targets"][terms["relation"]]
    elif kind=="alliance_offer":
        ok=set(terms["counterparties"])<=set(allowed["alliance_counterparties"])
    else:
        field="declaration_record_id" if kind=="stance_end" else "offer_record_id"
        ok=terms[field] in {m[field] for m in allowed[kind]}
    if not ok:
        raise ValueError("organization relation motion is not eligible at the prior committed tick")


def authorization(group,motion):
    return {"motion_record_id":motion["motion_record_id"],
        "electorate":list(motion["electorate"]),
        "constitution_record_id":motion["constitution_record_id"],"authority":motion["authority"]}


def authorized(group,authorization):
    return (group["status"]=="formed" and group["members"]==authorization["electorate"]
        and group["constitution_record_id"]==authorization["constitution_record_id"]
        and negotiation.authority_valid(group,authorization["authority"]))


def _finish(motion,at):
    motion.update(status="executed",executed_tick=at)


def resolve(groups,at,response_history):
    stances=_motions(groups,"stance_declare")
    alliances=_motions(groups,"alliance_offer")
    ratified=[(g,m) for g in groups.values() for m in g["motions"]
        if m["kind"] in KINDS and m["status"]=="ratified"]
    for key,(source,stance) in stances.items():
        target=groups[stance["terms"]["counterparty"]]
        if stance["status"]=="ratified":
            if source["status"]==target["status"]=="formed":
                stance.update(status="active",activated_tick=at)
            else:
                stance.update(status="cancelled_membership",ended_tick=at)
        elif stance["status"]=="active" and (source["status"]!="formed" or target["status"]!="formed"):
            stance.update(status="terminated_dissolution",ended_tick=at)
    for group,motion in ratified:
        if motion["kind"]!="stance_end":
            continue
        _,stance=stances[motion["terms"]["declaration_record_id"]]
        if stance["status"]=="active":
            stance.update(status="terminated",ended_tick=at,
                termination_record_id=motion["motion_record_id"])
            _finish(motion,at)
        else:
            motion["status"]="cancelled_relation"
    actions={}
    for group,motion in ratified:
        if motion["kind"] in ("alliance_accept","alliance_decline","alliance_exit"):
            actions.setdefault(motion["terms"]["offer_record_id"],[]).append((group,motion))
    for key,(source,offer) in alliances.items():
        parties=_parties(source,offer)
        if offer["status"]=="ratified":
            offer.update(status="offered",authorizations={source["proposal_record_id"]:authorization(source,offer)},
                members=[],departures=[],decision_record_ids=[])
        if offer["status"]=="offered":
            if (any(groups[p]["status"]!="formed" for p in parties) or
                    any(not authorized(groups[p],auth) for p,auth in offer["authorizations"].items())):
                offer.update(status="cancelled_authority",ended_tick=at)
        decisions=sorted(actions.get(key,[]),key=lambda item:item[0]["proposal_record_id"])
        if offer["status"]=="offered":
            stops=[(g,m) for g,m in decisions if m["kind"] in ("alliance_decline","alliance_exit")]
            if stops:
                offer.update(status="declined" if any(m["kind"]=="alliance_decline" for _,m in stops)
                    else "withdrawn",ended_tick=at,
                    decision_record_ids=[m["motion_record_id"] for _,m in stops])
                for _,m in stops:
                    _finish(m,at)
                for _,m in decisions:
                    if m["kind"]=="alliance_accept":
                        m["status"]="cancelled_relation"
            else:
                for g,m in decisions:
                    offer["authorizations"][g["proposal_record_id"]]=authorization(g,m)
                    _finish(m,at)
                if set(offer["authorizations"])==set(parties):
                    offer.update(status="active",members=parties,activated_tick=at)
        elif offer["status"]=="active":
            departures={}
            for p in offer["members"]:
                if groups[p]["status"]!="formed":
                    departures[p]={"organization":p,"tick":at,"reason":"dissolution",
                        "motion_record_id":None,"evidence_record_ids":response_history(p)}
            for g,m in decisions:
                p=g["proposal_record_id"]
                if m["kind"]=="alliance_exit" and p in offer["members"]:
                    departures[p]={"organization":p,"tick":at,"reason":"authorized_exit",
                        "motion_record_id":m["motion_record_id"],
                        "evidence_record_ids":([m["authority"]["mandate_record_id"],m["authority"]["decision_record_id"]]
                            if m["authority"] is not None else [v["vote_record_id"] for v in m["votes"].values()])}
                    _finish(m,at)
                else:
                    m["status"]="cancelled_relation"
            offer["departures"].extend(departures[p] for p in sorted(departures))
            offer["members"]=[p for p in offer["members"] if p not in departures]
            if len(offer["members"])<2:
                offer.update(status="terminated",ended_tick=at,members=[])
        else:
            for _,m in decisions:
                m["status"]="cancelled_relation"


def network(groups,agreements):
    stances=[]
    alliances=[]
    def chronological(entry):
        return entry[1][1]["proposed_tick"],entry[0]
    for key,(g,m) in sorted(_motions(groups,"stance_declare").items(),key=chronological):
        stances.append({"declaration_record_id":key,"source":g["proposal_record_id"],
            "target":m["terms"]["counterparty"],"relation":m["terms"]["relation"],
            "purpose":m["terms"]["purpose"],"status":m["status"],"authority":m["authority"],
            "activated_tick":m.get("activated_tick"),"ended_tick":m.get("ended_tick"),
            "termination_record_id":m.get("termination_record_id")})
    for key,(g,m) in sorted(_motions(groups,"alliance_offer").items(),key=chronological):
        alliances.append({"offer_record_id":key,"parties":_parties(g,m),
            "purpose":m["terms"]["purpose"],"status":m["status"],
            "authorizations":m.get("authorizations",{}),"members":m.get("members",[]),
            "departures":m.get("departures",[]),"decision_record_ids":m.get("decision_record_ids",[]),
            "activated_tick":m.get("activated_tick"),"ended_tick":m.get("ended_tick")})
    flows={}
    for a in agreements:
        if a["resource_transferred"]:
            key=(a["source"],a["target"])
            flow=flows.setdefault(key,{"source":key[0],"target":key[1],
                "units":0,"offer_record_ids":[],"acceptance_record_ids":[]})
            flow["units"]+=a["resource_transferred"]
            flow["offer_record_ids"].append(a["offer_record_id"])
            flow["acceptance_record_ids"].append(a["acceptance_record_id"])
    return {"stances":stances,"stance_edges":[s for s in stances if s["status"]=="active"],
        "alliances":alliances,"alliance_memberships":[{"alliance":a["offer_record_id"],"organization":p}
            for a in alliances if a["status"]=="active" for p in a["members"]],
        "resource_flows":[flows[key] for key in sorted(flows)]}


def public_context(network):
    """Compact committed public state; no ballots, private histories or inferred obligations."""
    return {"organizations":network["nodes"],
        "cooperation":[{"source":a["source"],"target":a["target"],"purpose":a["purpose"]}
            for a in network["agreements"] if a["status"]=="active"],
        "stances":[{k:s[k] for k in ("source","target","relation","purpose")}
            for s in network["stance_edges"]],
        "alliances":[{"alliance":a["offer_record_id"],"members":a["members"],"purpose":a["purpose"]}
            for a in network["alliances"] if a["status"]=="active"],
        "resource_flows":[{k:f[k] for k in ("source","target","units")} for f in network["resource_flows"]],
        "joint_activities":[{k:a[k] for k in ("offer_record_id","activity_type","relation_record_id",
            "status","allocations","invited","attended","activity","resource_used","charges","executed_tick")}
            for a in network["joint_activities"] if a["status"] in ("approved","executed")][-8:]}
