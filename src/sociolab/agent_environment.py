"""Exogenous, bounded institutional opportunity conditions.

Environmental decisions observe committed social state. They can change
public context and external institutions' resource/seat ceilings, not
personal decisions, collective treasuries or authoritative social ties.
"""
KIND="society.environment.observed"
FIELDS={"institution_limits"}
MAX_INSTITUTIONS=16
MAX_UNITS=1000000
MAX_ACTORS=64


def validate_limits(limits):
    if type(limits) is not dict or len(limits)>MAX_INSTITUTIONS:
        raise ValueError("environment requires a bounded institution limit map")
    for key,value in limits.items():
        if (type(key) is not str or not key or key.strip()!=key or key.startswith("@collective:") or
                type(value) is not dict or set(value)!={"resource_limit","capacity_limit"} or
                type(value["resource_limit"]) is not int or not 0<=value["resource_limit"]<=MAX_UNITS or
                type(value["capacity_limit"]) is not int or not 0<=value["capacity_limit"]<=MAX_ACTORS):
            raise ValueError("invalid external institution environment limit")


def validate_roster(limits,organizers,actor_count):
    validate_limits(limits)
    if set(limits)!=set(organizers) or any(v["capacity_limit"]>actor_count for v in limits.values()):
        raise ValueError("environment limits must cover exact external institution roster and actor capacity")


def validate_offer(offer,limits):
    if (offer["resource_budget"]>limits["resource_limit"] or
            offer["capacity"]>limits["capacity_limit"]):
        raise ValueError("institution exceeded committed environmental limits")


def validate_decision(value,ceilings):
    if type(value) is not dict or set(value)!={"public_context","institution_limits"}:
        raise ValueError("environment decision requires context and institution limits")
    context=value["public_context"]
    if context is not None and (type(context) is not str or not context or
            context.strip()!=context or len(context.encode("utf-8"))>2048):
        raise ValueError("environment context requires bounded trimmed text or null")
    limits=value["institution_limits"]
    validate_limits(limits)
    if set(limits)!=set(ceilings) or any(
            v[k]>ceilings[name][k] for name,v in limits.items() for k in v):
        raise ValueError("environment exceeded configured institution ceilings")


def perception(observed,ceilings,charter,tick):
    network=observed["organization_network"]
    return {"tick":tick,"charter":charter,"institution_ceilings":ceilings,
        "prior_environment":observed["environment"],
        "prior_public_context":observed["public_context"],
        "actor_count":len(observed["behavior"]),
        "behavior_counts":[{"level":v,"count":list(observed["behavior"].values()).count(v)}
            for v in range(5)],
        "personal_cooperation_count":observed["relation"].to_graph().number_of_edges(),
        "formed_organizations":sum(g["status"]=="formed" for g in observed["collectives"]),
        "active_agreements":len(network["edges"]),
        "active_stances":len(network["stance_edges"]),
        "active_alliances":sum(a["status"]=="active" for a in network["alliances"]),
        "prior_external_activities":[{k:a[k] for k in ("organizer","activity_type","status",
            "capacity","resource_budget","resource_used")}|{"attendee_count":len(a["attended"])}
            for a in observed["institutional"] if a["organizer"] in ceilings],
        "prior_external_decisions":[{"organizer":d["organizer"],"action":d["action"]}
            for d in observed["institution_decisions"] if d["organizer"] in ceilings]}
