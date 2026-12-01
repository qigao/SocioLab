"""Population boundaries for a bounded fictional society.

A population transition is a closed tick with no concurrent agent actions.
The existing entity, population-membership and coverage journal facts are
the only authority for the live roster. An identity cannot enter twice.
"""
POPULATION="society"
MAX_PERSONS=64
MIN_PERSONS=2


def apply_roster(known,active,records):
    """Apply population facts to a caller-owned prior roster."""
    for r in records:
        p=r["payload"]
        if r["kind"]=="entity.observed" and p["entity_type"]=="person":
            known.add(p["entity_id"])
        elif r["kind"]=="membership.changed" and p["population"]==POPULATION:
            if p["status"]=="present":
                active.add(p["actor"])
            else:
                active.discard(p["actor"])


def roster(records):
    known,active=set(),set()
    apply_roster(known,active,records)
    return known,active


def validate_transition(known,active,arrivals,departures):
    if (type(arrivals) is not dict or type(departures) is not list or
            any(type(a) is not str or not a or a.strip()!=a or a.startswith("@activity:") for a in arrivals) or
            any(type(a) is not str for a in departures) or len(set(departures))!=len(departures) or
            (not arrivals and not departures)):
        raise ValueError("population transition requires a nonempty exact arrival/departure batch")
    if set(arrivals)&known or not set(departures)<=active:
        raise ValueError("population transition requires fresh identities and active departures")
    following=(active-set(departures))|set(arrivals)
    if len(known|set(arrivals))>MAX_PERSONS or len(following)<MIN_PERSONS:
        raise ValueError("population transition exceeds the lifetime roster or minimum active population")
    return sorted(following)


def boundary(known,active,rows,tick,layers):
    """Validate a closed population boundary against the prior roster."""
    if tick==0:
        return None
    changes=[r for r in rows if r["kind"]=="membership.changed" and r["payload"]["population"]==POPULATION]
    declared=[r["payload"]["entity_id"] for r in rows if r["kind"]=="entity.observed"
        and r["payload"]["entity_type"]=="person"]
    if not changes:
        if declared:
            raise ValueError("new person must enter in a committed population boundary")
        return None
    if any(r["kind"] not in {"membership.changed","entity.observed","actor.attribute.observed","coverage.observed"}
            or r["kind"]=="membership.changed" and r["payload"]["population"]!=POPULATION
            or r["kind"]=="entity.observed" and r["payload"]["entity_type"]!="person" for r in rows):
        raise ValueError("population boundary cannot contain concurrent social actions")
    arrivals={r["payload"]["actor"]:None for r in changes if r["payload"]["status"]=="present"}
    departures=[r["payload"]["actor"] for r in changes if r["payload"]["status"]=="absent"]
    if len(changes)!=len(arrivals)+len(departures) or sorted(declared)!=sorted(arrivals):
        raise ValueError("population boundary must declare each arrival exactly once")
    following=validate_transition(known,active,arrivals,departures)
    coverage=[r for r in rows if r["kind"]=="coverage.observed"]
    if (sorted(r["payload"]["layer"] for r in coverage)!=(sorted(layers) if arrivals else []) or
            any(r["payload"]["population"]!=POPULATION or r["payload"]["status"]!="complete" or
                r["payload"]["actors"]!=sorted(arrivals) or r["valid_interval"]!=[tick,None] for r in coverage)):
        raise ValueError("population arrival requires exact complete coverage from its entry tick")
    return {"arrivals":sorted(arrivals),"departures":sorted(departures),"active":following,
        "evidence_record_ids":[r["record_id"] for r in changes]}


def require_active_actions(rows,active):
    """Known identities alone do not authorize action after departure."""
    for r in rows:
        k,p=r["kind"],r["payload"]
        people=[]
        if k in ("actor.attribute.observed","collective.response.observed","collective.vote.observed","participation.observed"):
            people=[p["actor"]]
        elif k=="interaction.observed":
            people=[p["actor"],p["target"]]
        elif k=="relation.changed":
            people=[p["source"],p["target"]]
        elif k=="activity.opportunity.observed":
            people=p["invited"]
        elif k=="collective.proposal.observed":
            people=[p["proposer"],*p["invitees"]]
        elif k in ("collective.motion.observed","collective.strategy.advised"):
            people=list(p["electorate"])
            if k=="collective.motion.observed" and p["kind"]=="membership_invite":
                people.append(p["terms"]["candidate"])
        if not set(people)<=active:
            raise ValueError("social action references an inactive population member")
