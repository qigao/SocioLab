"""Voluntary fictional collectives derived only from committed proposal/response facts.

A proposal commits its author. Others decide independently in later rounds.
No collective state creates a cooperation edge, confers authority over a
person, or registers a new institutional policy.
"""
from itertools import groupby

MAX_INVITEES=7
MAX_RESPONSES=8
PROPOSAL="collective.proposal.observed"
RESPONSE="collective.response.observed"


def allowed_responses(group,actor):
    consent=group["consents"].get(actor)
    if group["status"]=="pending":
        if consent=="pending":
            return ["accept","reject"]
        if consent=="accepted":
            return ["withdraw"]
    elif group["status"]=="formed" and consent=="accepted":
        return ["withdraw"]
    return []


def collective_state(records,tick):
    """Replay simultaneous responses against the prior tick's group state."""
    groups={}
    source=(r for r in records if r["kind"] in {PROPOSAL,RESPONSE}
        and r["occurred_at"]<=tick)
    for at,batch in groupby(source,key=lambda r:r["occurred_at"]):
        rows=list(batch)
        responses={}
        for record in rows:
            if record["kind"]!=RESPONSE:
                continue
            p=record["payload"]
            key,actor,action=p["proposal_record_id"],p["actor"],p["response"]
            if key not in groups or action not in allowed_responses(groups[key],actor):
                raise ValueError("collective response is not eligible at the prior committed tick")
            by_actor=responses.setdefault(key,{})
            if actor in by_actor:
                raise ValueError("one collective response per actor per tick required")
            by_actor[actor]=(action,record["record_id"])
        for key,by_actor in responses.items():
            group=groups[key]
            for actor,(action,record_id) in sorted(by_actor.items()):
                group["consents"][actor]={"accept":"accepted","reject":"rejected","withdraw":"withdrawn"}[action]
                group["response_records"].append(record_id)
            group["last_change_tick"]=at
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
        for record in rows:
            if record["kind"]!=PROPOSAL:
                continue
            p=record["payload"]
            key=record["record_id"]
            groups[key]={"proposal_record_id":key,"proposer":p["proposer"],"name":p["name"],
                "charter":p["charter"],"invitees":list(p["invitees"]),
                "consents":{p["proposer"]:"accepted",**{a:"pending" for a in p["invitees"]}},
                "members":[],"status":"pending","proposed_tick":at,"formed_tick":None,
                "closed_tick":None,"last_change_tick":at,"response_records":[]}
    return list(groups.values())


def personal_collectives(groups,actor):
    """Expose only actionable groups and the actor's own allowed responses."""
    return [{**group,"allowed_responses":allowed_responses(group,actor)} for group in groups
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
