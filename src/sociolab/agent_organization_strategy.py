"""Member-authorized strategic state and advisory organizational decisions.

The advisor observes the committed prefix. Its recommendation is a fact
about that fictional advisor's decision, never an authorized strategy or
world action. The existing governance resolver alone adopts strategies.
"""
from copy import deepcopy
from . import agent_organization_delegation as delegation
from . import agent_organization_negotiation as negotiation

ADVICE="collective.strategy.advised"
KIND="strategy"
CONTENT_FIELDS={"goal","strategy","rationale"}
TERMS_FIELDS=CONTENT_FIELDS|{"prior_strategy_record_id","advice_record_id"}
ADVICE_FIELDS={"proposal_record_id","constitution_record_id","electorate",
    "prior_strategy_record_id","recommendation","delegated_activity","delegated_negotiation"}
MAX_ADVISORS=16


def _id(value):
    return type(value) is str and bool(value) and value.strip()==value


def validate_content(value):
    if type(value) is not dict or set(value)!=CONTENT_FIELDS:
        raise ValueError("organizational strategy requires goal, strategy and rationale")
    for key in CONTENT_FIELDS:
        text=value[key]
        if not _id(text) or len(text.encode("utf-8"))>1024:
            raise ValueError("organizational strategy requires bounded trimmed "+key)


def validate_terms(terms):
    if type(terms) is not dict or set(terms)!=TERMS_FIELDS:
        raise ValueError("strategy motion requires exact prior strategy and advice references")
    validate_content({k:terms[k] for k in CONTENT_FIELDS})
    for key in ("prior_strategy_record_id","advice_record_id"):
        if terms[key] is not None and not _id(terms[key]):
            raise ValueError("invalid strategy reference")


def validate_advice(payload):
    if type(payload) is not dict or set(payload)!=ADVICE_FIELDS:
        raise ValueError("organization advice requires exact authority and recommendation")
    if not all(_id(payload[k]) for k in ("proposal_record_id","constitution_record_id")):
        raise ValueError("invalid organization advice identity")
    prior=payload["prior_strategy_record_id"]
    if prior is not None and not _id(prior):
        raise ValueError("invalid prior strategy reference")
    electorate=payload["electorate"]
    if (type(electorate) is not list or not 2<=len(electorate)<=8 or
            any(not _id(p) for p in electorate) or electorate!=sorted(set(electorate))):
        raise ValueError("organization advice requires a bounded electorate")
    if payload["recommendation"] is not None:
        validate_content(payload["recommendation"])
    delegation.validate_choice(payload["delegated_activity"])
    negotiation.validate_choice(payload["delegated_negotiation"])


def current(group):
    return group["strategy_history"][-1] if group["strategy_history"] else None


def current_id(group):
    state=current(group)
    return state["record_id"] if state is not None else None


def binding(group):
    return {"proposal_record_id":group["proposal_record_id"],
        "constitution_record_id":group["constitution_record_id"],
        "electorate":list(group["members"]),"prior_strategy_record_id":current_id(group)}


def eligible_advice(group):
    advice=group["strategy_advice"]
    return (group["status"]=="formed" and advice is not None and
        advice["recommendation"] is not None and
        all(advice[k]==v for k,v in binding(group).items()))


def validate_reference(motion,group):
    terms=motion["terms"]
    if terms["prior_strategy_record_id"]!=current_id(group):
        raise ValueError("strategy motion requires the current committed strategy")
    if terms["advice_record_id"] is not None:
        advice=group["strategy_advice"]
        if (not eligible_advice(group) or advice["record_id"]!=terms["advice_record_id"] or
                {k:terms[k] for k in CONTENT_FIELDS}!=advice["recommendation"]):
            raise ValueError("strategy motion must adopt exact current eligible advice")


def adopt(group,motion,at):
    group["strategy_history"].append({**motion["terms"],"record_id":motion["motion_record_id"],
        "effective_tick":at,"constitution_record_id":motion["constitution_record_id"],
        "vote_record_ids":[motion["votes"][actor]["vote_record_id"] for actor in motion["electorate"]]})
    group["last_change_tick"]=at
    motion.update(status="adopted",approved_tick=at)


def advice_intents(groups,rows):
    """Validate observations against immutable start-of-tick authority."""
    result={}
    for row in rows:
        if row["kind"]!=ADVICE:
            continue
        p=row["payload"]
        key=p["proposal_record_id"]
        if (key in result or key not in groups or groups[key]["status"]!="formed" or
                any(p[k]!=v for k,v in binding(groups[key]).items())):
            raise ValueError("organization advice must bind one prior formed organization and exact authority")
        result[key]={**p,"record_id":row["record_id"],"tick":row["occurred_at"]}
    return result


def commit_advice(groups,advice):
    for key,value in advice.items():
        groups[key]["strategy_advice"]=value


def public_state(group):
    state=current(group)
    if state is None:
        return None
    return {k:state[k] for k in ("record_id","effective_tick","goal","strategy","rationale")}


def perception(group,observed,tick,public_context,organization_context):
    members=set(group["members"])
    behavior=observed["behavior"]
    graph=observed["relation"].to_graph()
    return {"tick":tick,"organization":group["proposal_record_id"],"name":group["name"],
        "charter":group["charter"],"constitution_record_id":group["constitution_record_id"],
        "activity_rule":group["activity_rule"],"members":list(group["members"]),
        "pending_admissions":[{k:r[k] for k in ("record_id","candidate","kind","proposed_tick")}
            for r in group["admission_requests"] if r["status"]=="pending"],
        "current_strategy":current(group),"recent_strategies":group["strategy_history"][-4:],
        "previous_advice":group["strategy_advice"],"treasury":group["treasury"],
        "delegation":delegation.execution_options(group,tick,group["treasury"]["available"]),
        "negotiation":negotiation.options({g["proposal_record_id"]:g for g in observed["collectives"]},
            group,tick,group["treasury"]["available"]),
        "recent_motions":[{k:m[k] for k in ("motion_record_id","kind","terms","status",
            "proposed_tick","approved_tick","executed_tick","activity","resource_used")}
            for m in group["motions"][-6:]],
        "member_behavior_counts":[{"level":level,"count":sum(behavior[p]==level for p in members)}
            for level in range(5)],
        "internal_cooperation_count":sum(a in members and b in members for a,b in graph.edges),
        "external_cooperation_count":sum((a in members)!=(b in members) for a,b in graph.edges),
        "organization_context":organization_context,"public_context":public_context}


def recommend(policy,groups,observed,tick,public_context,organization_context):
    if policy is None:
        return []
    if not callable(policy):
        raise ValueError("organization policy must be callable or None")
    formed=sorted((g for g in groups if g["status"]=="formed"),key=lambda g:g["proposal_record_id"])
    if len(formed)>MAX_ADVISORS:
        raise ValueError("organization advisor count exceeds the round budget")
    result=[]
    for group in formed:
        view=perception(group,observed,tick,public_context,organization_context)
        choice=policy(deepcopy(view))
        if type(choice) is not dict or set(choice)!={"recommendation","delegated_activity","delegated_negotiation"}:
            raise ValueError("organization policy requires recommendation, delegated_activity and delegated_negotiation choices")
        payload={**binding(group),**deepcopy(choice)}
        validate_advice(payload)
        result.append(payload)
    return result
