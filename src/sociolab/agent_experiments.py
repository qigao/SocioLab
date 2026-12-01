"""Researcher-selected observations and independent fictional experiments.

The observer describes an actual trace. A case selects a reported transition;
the investigator, not a fitted model, chooses alternative agent policies.
"""
from copy import deepcopy
from itertools import combinations

from . import agent_society as society
from .agent_observer import MAX_TICKS,SocietyObserver
from .events import EventDataset
from .snapshots import content_hash

CASE="sociolab.society-phenomenon-case.v29"
FORK="sociolab.society-experiment-fork.v11"
KINDS=("component_splits","component_merges","articulation_gained",
    "articulation_lost","isolated_gained","isolated_lost","behavior_changes",
    "simultaneous_behavior_degree_changes","behavior_dispersion_direction",
    "organization_changes","organization_membership_changes",
    "simultaneous_membership_behavior_changes","environment_changes","population_changes",
    "goal_changes","relationship_changes","actor_coevolution","information_relays",
    "information_restatements","information_stance_changes","information_group_changes",
    "cooperation_circle_changes","organization_formations","organization_activity_feedback",
    "organization_pair_changes","organization_structure_changes","norm_conduct_feedback","norm_alternative_changes","norm_institutionalization_changes","norm_organization_diffusion_changes","cross_layer_evolution")


def _values(frame,kind):
    transitions=frame["phenomena"]["transitions"]
    if kind=="actor_coevolution":
        return [step for step in transitions["actor_evolution"] if len(step["dimensions"])>=2]
    value=transitions[kind]
    return ([] if value=="UNCHANGED" else [value]) if kind=="behavior_dispersion_direction" else value


def discover_phenomena(dataset):
    """Enumerate actual observed changes across the trace, without ranking."""
    report=SocietyObserver().refresh(dataset)
    candidates=[]
    for frame in report["frames"][1:]:
        for kind in KINDS:
            for index,value in enumerate(_values(frame,kind)):
                candidates.append({"tick":frame["tick"],"kind":kind,"index":index,
                    "anchor":frame["journal_hash"],"observation":deepcopy(value)})
    result={"schema":"sociolab.society-phenomena-catalog.v1",
        "dataset_id":report["dataset_id"],"journal_hash":report["journal_hash"],
        "observer_report_hash":report["report_hash"],"candidates":candidates,
        "meaning":"OBSERVED_TRANSITIONS_NOT_RANKED_OR_CAUSALLY_ATTRIBUTED"}
    result["catalog_hash"]=content_hash(result)
    return result


def _sequence(frames,start,tick,index):
    """Researcher-selected ordered observations of one continuing actor."""
    first=frames[0]["tick"]
    baseline=frames[start-first]["personal"]
    if index>=len(baseline):
        raise ValueError("sequence actor index must identify a baseline participant")
    actor=baseline[index]["actor"]
    steps=[]
    for frame in frames[start-first+1:tick-first+1]:
        if actor not in {p["actor"] for p in frame["personal"]}:
            raise ValueError("sequence requires a continuously observed actor")
        for step in frame["phenomena"]["transitions"]["actor_evolution"]:
            if step["actor"]==actor:
                steps.append({"tick":frame["tick"],"anchor":frame["journal_hash"],**step})
    dimensions=[name for name in ("behavior","relationships","organization")
        if any(name in s["dimensions"] for s in steps)]
    if len(steps)<2 or len(dimensions)<2:
        raise ValueError("sequence requires changes across two dimensions and distinct ticks")
    return {"actor":actor,"start_tick":start,"end_tick":tick,"dimensions":dimensions,
        "steps":steps,"meaning":"ORDERED_OBSERVED_CHANGES_NOT_CAUSAL_PATH"}


def _pair_connection_changes(previous,frame,pair_change):
    """Link changed pair context to actual individual ties at both instants."""
    if pair_change is None or "personal_connections" not in pair_change["changed_layers"]:
        return []
    def key(row):
        return row["layer"],row["source"],row["target"]
    before={key(r):r for r in pair_change["before"]["personal_connections"]}
    after={key(r):r for r in pair_change["after"]["personal_connections"]}
    def edges(observation):
        result={}
        for layer,graph in (("cooperation","relation"),("trust","trust")):
            for row in observation["graphs"][graph]["edges"]:
                a,b=row["source"],row["target"]
                if layer=="cooperation":
                    a,b=sorted((a,b))
                result[layer,a,b]=row
        return result
    old_edges,new_edges=edges(previous),edges(frame)
    changes={key(r):r for r in pair_change["relationship_changes"]}
    result=[]
    for identity in sorted(before.keys()|after.keys()):
        old,new=before.get(identity),after.get(identity)
        if old==new:
            continue
        layer,a,b=identity
        result.append({"layer":layer,"source":a,"target":b,
            "before_context":old,"after_context":new,
            "before_edge":old_edges.get(identity),"after_edge":new_edges.get(identity),
            "relationship_change":changes.get(identity),
            "membership_changes":[r for r in pair_change["membership_changes"] if r["person"] in (a,b)],
            "population_arrivals":[p for p in pair_change["population_arrivals"] if p in (a,b)],
            "population_departures":[p for p in pair_change["population_departures"] if p in (a,b)]})
    return result


def _pair_norm_changes(transitions,pair):
    """Project canonical norm diffusion onto the selected organizations."""
    if transitions is None:
        return []
    result=[]
    for i,row in enumerate(transitions["norm_organization_diffusion_changes"]):
        before,after=row["before"],row["after"]
        old={} if before is None else {r["organization"]:r for r in before["organizations"]}
        new={r["organization"]:r for r in after["organizations"]}
        organizations=[{"organization":key,"before":old.get(key),"after":new.get(key)}
            for key in pair]
        deliveries=[r for r in row["deliveries"]
            if any(sorted(p)==pair for p in r["cross_organization_pairs"])]
        exposures=[r for r in row["membership_exposure"] if r["organization"] in pair]
        if not (deliveries or exposures or any(r["before"]!=r["after"] for r in organizations)):
            continue
        result.append({"transition_index":i,"norm":row["norm"],"organizations":organizations,
            "deliveries":deliveries,"membership_exposure":exposures})
    return result


def _organization_sequence(frames,start,tick,index):
    """Study a baseline pair through every committed observation, even dissolution."""
    first=frames[0]["tick"]
    baseline=frames[start-first]
    pairs=list(combinations(sorted(n["id"] for n in baseline["organization_network"]["nodes"]
        if n["status"]=="formed"),2))
    if index>=len(pairs):
        raise ValueError("organization sequence index must identify a formed baseline pair")
    pair=list(pairs[index])
    steps=[]
    historical_members=set()
    previous_people=set()
    previous_agreements={}
    previous_formal={}
    previous_connectivity={}
    party_members={key:set() for key in pair}
    for frame in frames[start-first:tick-first+1]:
        network=frame["organization_network"]
        nodes={n["id"]:n for n in network["nodes"]}
        collectives={g["proposal_record_id"]:g for g in frame["collectives"]}
        people={p["actor"] for p in frame["personal"]}
        groups=[]
        for key in pair:
            group=collectives[key]
            current={m["person"] for m in network["memberships"] if m["organization"]==key}
            # Cohort observed since the selected baseline, independently
            # per organization. Remaining in the other group does not
            # erase departure from this one.
            party_members[key].update(current)
            groups.append({"id":key,"name":nodes[key]["name"],"status":nodes[key]["status"],
                "proposer":group["proposer"],"proposed_tick":group["proposed_tick"],
                "formed_tick":group["formed_tick"],"closed_tick":group["closed_tick"],
                "consents":group["consents"],"response_records":group["response_records"],
                "members":sorted(current),"historical_members":sorted(party_members[key]),
                "former_members":sorted((party_members[key]-current)&people),
                "charter":group["charter"],"activity_rule":group["activity_rule"],
                "constitution_record_id":group["constitution_record_id"],
                "constitution_history":group["constitution_history"],"treasury":group["treasury"],
                "norm_authorities":[r for r in frame["phenomena"]["state"]["norm_institutionalizations"]
                    if r["organization"]==key]})
        members={a for group in groups for a in group["members"]}
        historical_members.update(members)
        scope=historical_members
        change=frame["phenomena"]["transitions"] if frame["tick"]>start else None
        context=next((row["context"] for row in frame["phenomena"]["state"]["organization_pair_contexts"]
            if row["organizations"]==pair),None)
        # Pending, rejected and ended agreements remain visible even when
        # the active pair projection is empty or a party has dissolved.
        agreements=[row for row in network["agreements"] if {row["source"],row["target"]}==set(pair)]
        agreement_changes=[]
        if change is not None:
            for row in agreements:
                key=row["offer_record_id"]
                old=previous_agreements.get(key)
                if old!=row:
                    agreement_changes.append({"offer_record_id":key,
                        "before_status":None if old is None else old["status"],"after_status":row["status"],
                        "resource_transferred_delta":row["resource_transferred"]-
                            (0 if old is None else old["resource_transferred"])})
        # Keep complete committed formal records, including offers that
        # never became active and former multilateral parties. Do not
        # reduce a multilateral authorization or its charges to a pair.
        formal={
            "stances":[r for r in network["stances"] if {r["source"],r["target"]}==set(pair)],
            "alliances":[r for r in network["alliances"] if set(pair)<=set(r["parties"])],
            "joint_activities":[r for r in network["joint_activities"] if set(pair)<=r["allocations"].keys()],
            "resource_flows":[r for r in network["resource_flows"] if {r["source"],r["target"]}==set(pair)]}
        identity_fields={"stances":"declaration_record_id","alliances":"offer_record_id",
            "joint_activities":"offer_record_id"}
        formal_changes=[]
        current_formal={}
        for kind,rows in formal.items():
            for row in rows:
                identity=[row[identity_fields[kind]]] if kind in identity_fields else [row["source"],row["target"]]
                key=(kind,*identity)
                current_formal[key]=row
                old=previous_formal.get(key)
                if change is not None and old!=row:
                    formal_changes.append({"kind":kind,"identity":identity,"before":old,"after":row})
        previous_formal=current_formal
        # These are independent observed projections, not evidence of
        # alliance membership inferred from personal cooperation.
        structures=frame["phenomena"]["state"]["organization_structure"]
        network_context={}
        for layer,structure in structures.items():
            components=[r for r in structure["components"] if set(pair).intersection(r["members"])]
            if any(nodes[key]["status"]!="formed" for key in pair):
                connectivity="inactive"
            elif any(pair in r["ties"] for r in components):
                connectivity="direct"
            elif any(set(pair)<=set(r["members"]) for r in components):
                connectivity="indirect"
            else:
                connectivity="disconnected"
            previous=previous_connectivity.get(layer)
            network_context[layer]={"components":components,
                "isolated_organizations":[r for r in structure["isolated_organizations"] if r in pair],
                "connectivity":connectivity,
                "connectivity_change":None if change is None or previous==connectivity else
                    {"before":previous,"after":connectivity},
                "structure_transition_indices":[] if change is None else [
                    i for i,r in enumerate(change["organization_structure_changes"])
                    if r["layer"]==layer and any(set(pair).intersection(c["members"])
                        for c in r["before"]+r["after"])]}
            previous_connectivity[layer]=connectivity
        # Retain actual incident ties of historical members independently
        # of present affiliations. The relation is not an organization edge.
        member_relationships={layer:[r for r in frame["graphs"][graph]["edges"]
            if scope.intersection((r["source"],r["target"]))]
            for layer,graph in (("cooperation","relation"),("trust","trust"))}
        # Follow actual affiliations of the observed cohort beyond the
        # selected pair. Do not enlarge it with every new co-member, and
        # do not infer an organizational successor from a shared person.
        other_affiliations=[m for m in network["memberships"]
            if m["person"] in scope and m["organization"] not in pair]
        other_membership_changes=[] if change is None else [
            m for m in change["organization_membership_changes"]
            if m["person"] in scope and m["organization"] not in pair]
        other_formation_refs=[] if change is None else [
            {"transition_index":i,"organization":f["organization"],"founders":f["founders"],
                "proposal_record_id":f["proposal_record_id"]}
            for i,f in enumerate(change["organization_formations"])
            if f["organization"] not in pair and scope.intersection(f["founders"])]
        # The canonical diffusion transition records a prior receipt
        # carried into an actual membership. It is not evidence that the
        # new group received, endorsed or authorized that norm.
        other_norm_exposures=[] if change is None else [
            {"transition_index":i,"norm_record_id":row["norm"]["record_id"],**exposure}
            for i,row in enumerate(change["norm_organization_diffusion_changes"])
            for exposure in row["membership_exposure"]
            if exposure["person"] in scope and exposure["organization"] not in pair]
        governance=[]
        if change is not None:
            prior={g["proposal_record_id"]:g for g in frames[frame["tick"]-first-1]["collectives"]}
            for key in pair:
                before,after=prior[key],collectives[key]
                old_motions={m["motion_record_id"]:m for m in before["motions"]}
                motions=[]
                for motion in after["motions"]:
                    mid=motion["motion_record_id"]
                    old=old_motions.get(mid)
                    if old==motion:
                        continue
                    previous_credit=0 if old is None else old["credited_units"]
                    credit=motion["credited_units"]-previous_credit
                    new_votes=[{"record_id":event["record_id"],**event["payload"]}
                        for event in frame["events"] if event["kind"]=="collective.vote.observed"
                        and event["payload"]["motion_record_id"]==mid]
                    # A pledge is an intention. Only the resolver's actual
                    # credited units on funded approval establish contributions.
                    contributions=[{"actor":actor,"vote_record_id":v["vote_record_id"],
                        "resource_units":v["resource_units"]} for actor,v in sorted(motion["votes"].items())
                        if credit>0 and v["resource_units"]>0]
                    motions.append({"motion_record_id":mid,"kind":motion["kind"],"proposer":motion["proposer"],
                        "terms":motion["terms"],
                        "before_status":None if old is None else old["status"],"after_status":motion["status"],
                        "new_votes":new_votes,"credited_units_delta":credit,
                        "credited_contributions":contributions,
                        "execution_record_id":motion["execution_record_id"]})
                treasury_changes={name:{"before":before["treasury"][name],"after":value}
                    for name,value in after["treasury"].items() if before["treasury"][name]!=value}
                if motions or treasury_changes:
                    governance.append({"organization":key,"motions":motions,"treasury_changes":treasury_changes})
        # Attribute recorded ballots and newly credited pledges to their
        # exact organization. Attendance is a distinct society-wide event;
        # a joint activity is one opportunity, not one per affiliation.
        offers={a["activity"]:a for a in frame["institutional"]}
        executions={} if change is None else {
            r["execution"]["activity"]:r["execution"]
            for r in change["organization_activity_feedback"] if r["phase"]=="execution"}
        prior_affiliations=[] if change is None else frames[frame["tick"]-first-1]["organization_network"]["memberships"]
        ballots={}
        credits={}
        for entry in governance:
            for motion in entry["motions"]:
                for vote in motion["new_votes"]:
                    ballots.setdefault(vote["actor"],[]).append({"organization":entry["organization"],**vote})
                for contribution in motion["credited_contributions"]:
                    credits.setdefault(contribution["actor"],[]).append({"organization":entry["organization"],
                        "motion_record_id":motion["motion_record_id"],**contribution})
        participation={}
        if change is not None:
            for event in frame["events"]:
                if event["kind"]!="participation.observed":
                    continue
                record=event["payload"]
                actor=record["actor"]
                if actor not in scope:
                    continue
                activity=offers[record["activity"]]
                execution=executions.get(activity["activity"])
                participation.setdefault(actor,[]).append({"activity":activity["activity"],
                    "organizer":activity["organizer"],"activity_type":activity["activity_type"],
                    "opportunity_record_id":activity["evidence_record_id"],"attendance_record_id":event["record_id"],
                    "status":record["status"],"resource_used_for_attendance":activity["resource_per_attendee"]
                        if record["status"]=="attended" else 0,
                    "organizations":[] if execution is None else execution["organizations"],
                    "authority_record_id":None if execution is None else execution["authority_record_id"],
                    "execution_record_id":None if execution is None else execution["execution_record_id"]})
        member_commitments=[{"actor":a,"active":a in people,
            "prior_affiliations":None if change is None else sorted(m["organization"] for m in prior_affiliations if m["person"]==a),
            "affiliations":sorted(m["organization"] for m in network["memberships"] if m["person"]==a),
            "pair_ballots":ballots.get(a,[]),"pair_credited_contributions":credits.get(a,[]),
            "participation":participation.get(a,[])} for a in sorted(scope)]
        pair_change=None if change is None else next((row for row in change["organization_pair_changes"]
            if row["organizations"]==pair),None)
        connection_changes=[] if change is None else _pair_connection_changes(
            frames[frame["tick"]-first-1],frame,pair_change)
        left,right=(set(g["members"]) for g in groups)
        steps.append({"tick":frame["tick"],"anchor":frame["journal_hash"],"organizations":groups,
            "member_commitments":member_commitments,
            "roster_overlap":{"shared":sorted(left&right),"left_only":sorted(left-right),
                "right_only":sorted(right-left),"identical_nonempty":bool(left) and left==right},
            "governance":governance,"pair_context":context,
            "agreements":agreements,"agreement_changes":agreement_changes,
            "formal_cooperation":formal,"formal_cooperation_changes":formal_changes,
            "organization_network_context":network_context,
            "historical_members":sorted(scope),"former_members":sorted((scope-members)&people),
            "personal":[p for p in frame["personal"] if p["actor"] in scope],
            "member_relationships":member_relationships,
            "other_member_affiliations":other_affiliations,
            "other_member_membership_changes":other_membership_changes,
            "other_member_formation_refs":other_formation_refs,
            "other_member_norm_exposures":other_norm_exposures,
            "pair_change":pair_change,"pair_connection_changes":connection_changes,
            "pair_norm_changes":_pair_norm_changes(change,pair),
            "member_evolution":[] if change is None else [s for s in change["actor_evolution"]
                if s["actor"] in scope],
            "membership_changes":[] if change is None else [m for m in change["organization_membership_changes"]
                if m["organization"] in pair],
            "activity_feedback":[] if change is None else [a for a in change["organization_activity_feedback"]
                if set(pair).intersection(a["execution"]["organizations"])],
            "population_arrivals":[] if change is None else sorted(scope&(people-previous_people)),
            "population_departures":[] if change is None else sorted(scope&(previous_people-people))})
        previous_agreements={row["offer_record_id"]:row for row in agreements}
        previous_people=people
    return {"organizations":pair,"start_tick":start,"end_tick":tick,"steps":steps,
        "meaning":"OBSERVED_ORGANIZATION_AND_MEMBER_TRAJECTORY_NOT_CAUSAL_EFFECT"}


def _norm_sequence(frames,start,tick,index):
    """Observe communication, expressed positions and authority independently."""
    first=frames[0]["tick"]
    def profiles(frame):
        return {p["information_record_id"]:p for p in frame["phenomena"]["state"]["information_profiles"]
            if p["root_act"] in society.NORM_PROPOSAL_ACTS}
    end_profiles=profiles(frames[tick-first])
    keys=sorted(end_profiles)
    if index>=len(keys):
        raise ValueError("norm sequence index must identify an observed end-frame norm")
    key=keys[index]
    root=end_profiles[key]
    steps=[]
    authority_intervals=[]
    active={}
    for frame in frames[start-first:tick-first+1]:
        at=frame["tick"]
        state=frame["phenomena"]["state"]
        observed_profiles=profiles(frame)
        profile=observed_profiles.get(key)
        change=frame["phenomena"]["transitions"] if at>start else None
        institutions={r["motion_record_id"]:r for r in state["norm_institutionalizations"]
            if r["norm"]["record_id"]==key}
        governing={k:r for k,r in institutions.items() if r["governing"]}
        for motion in sorted(active.keys()-governing.keys()):
            ended=institutions[motion]
            active.pop(motion).update(end_tick_exclusive=at,end_anchor=frame["journal_hash"],
                end_reason="organization_dissolved" if ended["organization_status"]=="dissolved"
                    else "constitution_replaced",
                replacement_constitution_record_id=None if ended["organization_status"]=="dissolved"
                    else ended["current_constitution_record_id"])
        for motion in sorted(governing.keys()-active.keys()):
            row={"organization":governing[motion]["organization"],"motion_record_id":motion,
                "adopted_tick":governing[motion]["approved_tick"],"start_tick":at,
                "start_anchor":frame["journal_hash"],"already_governing_at_baseline":at==start,
                "end_tick_exclusive":None,"end_anchor":None,"end_reason":None,
                "replacement_constitution_record_id":None}
            active[motion]=row
            authority_intervals.append(row)
        delivered=[]
        expressions=[]
        reformulations=[]
        alternatives=[]
        conduct=[]
        institutional_changes=[]
        group_changes=[]
        diffusion_changes=[]
        if change is not None:
            delivered=[m["speech_act_record_id"] for m in frame["speech_acts"]
                if m["speech_act_record_id"]==key]
            delivered.extend(r["path"][-1]["speech_act_record_id"] for r in change["information_relays"]
                if r["root_speech_act_record_id"]==key)
            # Current-tick expressions include repeated endorsement or
            # disagreement even if the latest stance bucket is unchanged.
            expressions=[r for r in state["expressed_information_stances"]
                if r["information_record_id"]==key and r["tick"]==at]
            reformulations=[r for r in change["information_restatements"]
                if r["source_information_record_id"]==key]
            alternatives=[p["information_record_id"] for p in observed_profiles.values()
                if p["alternative_to"]==key and p["root_tick"]==at]
            conduct=[r for r in change["norm_conduct_feedback"] if r["report"]["norm"]["record_id"]==key]
            institutional_changes=[r for r in change["norm_institutionalization_changes"]
                if r["norm"]["record_id"]==key]
            group_changes=[r for r in change["information_group_changes"] if r["information_record_id"]==key]
            diffusion_changes=[r for r in change["norm_organization_diffusion_changes"]
                if r["norm"]["record_id"]==key]
        # A direct alternative is an explicitly linked proposal, not
        # inferred semantic opposition. Keep both roots' positions and
        # actual constitutional authorities distinct through dissolution.
        linked_pairs=[]
        for offset,pair in enumerate(state["norm_alternatives"]):
            original,alternative=pair["original"]["record_id"],pair["alternative"]["record_id"]
            roots={original,alternative}
            if key not in roots:
                continue
            linked_pairs.append({"original_record_id":original,"alternative_record_id":alternative,
                "state_index":offset,"positions":pair["positions"],"support_groups":pair["support_groups"],
                "authorities":[{k:r[k] for k in ("organization","organization_status",
                    "motion_record_id","status","governing","approved_tick","current_constitution_record_id")}
                    | {"norm_record_id":r["norm"]["record_id"]}
                    for r in state["norm_institutionalizations"] if r["norm"]["record_id"] in roots],
                "alternative_change_indices":[] if change is None else [
                    i for i,r in enumerate(change["norm_alternative_changes"])
                    if r["alternative"]["record_id"]==alternative],
                "institutional_change_indices":[] if change is None else [
                    i for i,r in enumerate(change["norm_institutionalization_changes"])
                    if r["norm"]["record_id"] in roots]})
        # Current institutional exposure and actual authority are not
        # inferred from the network of personal receipts. Preserve the
        # canonical diffusion row even when all its organizations dissolve.
        organization_diffusion=next((r for r in state["norm_organization_diffusion"]
            if r["norm"]["record_id"]==key),None)
        recipients=set() if profile is None else {r["actor"] for r in profile["receptions"]}
        recipient_context={"personal":[p for p in frame["personal"] if p["actor"] in recipients],
            "affiliations":[m for m in frame["organization_network"]["memberships"]
                if m["person"] in recipients],
            "cooperation":[r for r in frame["graphs"]["relation"]["edges"]
                if recipients.intersection((r["source"],r["target"]))],
            "trust":[r for r in frame["graphs"]["trust"]["edges"]
                if recipients.intersection((r["source"],r["target"]))]}
        communication_quiet=None if change is None or profile is None else not (
            delivered or expressions or reformulations or alternatives or
            any(r["phase"] in ("report","feedback") for r in conduct))
        steps.append({"tick":at,"anchor":frame["journal_hash"],"profile":profile,
            "delivered_norm_record_ids":delivered,"expressions":expressions,
            "restatements":reformulations,"alternative_record_ids":alternatives,
            "conduct_feedback":conduct,"group_changes":group_changes,
            "diffusion_changes":diffusion_changes,"institutional_changes":institutional_changes,
            "organization_diffusion":organization_diffusion,"recipient_context":recipient_context,
            "governing_motion_record_ids":sorted(governing),
            "linked_norm_pairs":linked_pairs,
            "communication_quiet":communication_quiet})
    return {"norm":{"record_id":key,"tick":root["root_tick"],"sender":root["root_sender"],
            "act":root["root_act"],"alternative_to":root["alternative_to"]},
        "start_tick":start,"end_tick":tick,"steps":steps,"authority_intervals":authority_intervals,
        "meaning":"OBSERVED_NORM_COMMUNICATION_EXPRESSIONS_AND_AUTHORITY_NOT_EXPIRATION_OR_CAUSAL_EFFECT"}


def _cross_layer_sequence(frames,start,tick,index):
    """Follow one observed cross-layer seed, not an inferred causal loop."""
    first=frames[0]["tick"]
    seeds=[(frame,offset,seed) for frame in frames[start-first+1:tick-first]
        for offset,seed in enumerate(frame["phenomena"]["transitions"]["cross_layer_evolution"])]
    if index>=len(seeds):
        raise ValueError("cross-layer sequence index must identify a seed before the end tick")
    seed_frame,seed_index,seed=seeds[index]
    endpoints=set(seed["actors"])
    organizations=set(seed["organizations"])
    norm_ids=set(seed["norm_record_ids"])
    focus=seed["relationship"]
    seed_transitions=seed_frame["phenomena"]["transitions"]
    execution_ids={seed_transitions["organization_activity_feedback"][i]["execution"]["execution_record_id"]
        for i in seed["transition_indices"]["organization_activity_feedback"]}

    def same_tie(row,layer):
        if layer!=focus["layer"]:
            return False
        if layer=="cooperation":
            return {row["source"],row["target"]}==endpoints
        return (row["source"],row["target"])==(focus["source"],focus["target"])

    steps=[]
    old_people=set()
    for frame in frames[start-first:tick-first+1]:
        at=frame["tick"]
        state=frame["phenomena"]["state"]
        personal=[p for p in frame["personal"] if p["actor"] in endpoints]
        people={p["actor"] for p in personal}
        graph=frame["graphs"]["relation" if focus["layer"]=="cooperation" else "trust"]
        tie=next((r for r in graph["edges"] if same_tie(r,focus["layer"])),None)
        groups={g["proposal_record_id"]:g for g in frame["collectives"]}
        context=[{"organization":org,"name":groups[org]["name"],"status":groups[org]["status"],
            "members":groups[org]["members"],"constitution_record_id":groups[org]["constitution_record_id"]}
            for org in sorted(organizations) if org in groups]
        affiliations=[m for m in frame["organization_network"]["memberships"] if m["person"] in endpoints]
        components=[row for row in state["organization_structure"]["member_cooperation"]["components"]
            if organizations.intersection(row["members"])]
        authority=[{"organization":row["organization"],"norm_record_id":row["norm"]["record_id"],
            "motion_record_id":row["motion_record_id"],"status":row["status"],"governing":row["governing"]}
            for row in state["norm_institutionalizations"]
            if row["organization"] in organizations and row["norm"]["record_id"] in norm_ids]
        change=frame["phenomena"]["transitions"] if at>start else None
        references={}
        incident=[]
        if change is not None:
            def matching_pairs(row):
                return any(same_tie(r,r["layer"]) for r in row["relationship_changes"])
            def matching_activity(row):
                return row["execution"]["execution_record_id"] in execution_ids
            predicates={
                "actor_evolution":lambda r:r["actor"] in endpoints,
                "relationship_changes":lambda r:same_tie(r,r["layer"]),
                "organization_membership_changes":lambda r:r["person"] in endpoints,
                "organization_pair_changes":matching_pairs,
                "organization_structure_changes":lambda r:r["layer"]=="member_cooperation"
                    and focus["layer"]=="cooperation" and any(matching_pairs(p) for p in r["pair_changes"]),
                "organization_activity_feedback":matching_activity,
                "norm_institutionalization_changes":lambda r:r["after"]["organization"] in organizations
                    and r["norm"]["record_id"] in norm_ids,
                "cross_layer_evolution":lambda r:same_tie(r["relationship"],r["relationship"]["layer"])}
            references={kind:[i for i,r in enumerate(change[kind]) if match(r)]
                for kind,match in predicates.items()}
            incident=[i for i,r in enumerate(change["relationship_changes"])
                if endpoints.intersection((r["source"],r["target"])) and not same_tie(r,r["layer"])]
        steps.append({"tick":at,"anchor":frame["journal_hash"],
            "phase":"baseline" if at==start else "before_seed" if at<seed["tick"] else
                "seed" if at==seed["tick"] else "follow_up",
            "personal":personal,"absent_actors":sorted(endpoints-people),
            "relationship_status":"endpoint_absent" if people!=endpoints else
                "no_positive_tie" if tie is None else "positive_tie",
            "relationship":tie,"affiliations":affiliations,
            "organizations":context,"organization_components":components,
            "norm_authority_context":authority,"transition_indices":references,
            "other_incident_relationship_indices":incident,
            "population_arrivals":[] if at==start else sorted(people-old_people),
            "population_departures":[] if at==start else sorted(old_people-people)})
        old_people=people
    return {"start_tick":start,"end_tick":tick,"seed":{"tick":seed["tick"],
        "anchor":seed["anchor"],"index":seed_index,"relationship":focus,
        "actors":seed["actors"],"organizations":seed["organizations"],"norm_record_ids":seed["norm_record_ids"]},
        "steps":steps,"meaning":"OBSERVED_ORDERED_CROSS_LAYER_CONTEXT_NOT_CAUSAL_FEEDBACK_IDENTIFICATION"}


def _structure_sequence(frames,start,tick,index):
    """Follow observed structural overlap, never infer a persistent group identity."""
    first=frames[0]["tick"]
    kinds=("cooperation_circle_changes","organization_structure_changes")
    seeds=[(frame,kind,i,row) for frame in frames[start-first+1:tick-first] for kind in kinds
        for i,row in enumerate(frame["phenomena"]["transitions"][kind]) if row["after"]]
    if index>=len(seeds):
        raise ValueError("structure sequence index must identify a nonempty structural seed before the end tick")
    seed_frame,kind,seed_index,seed=seeds[index]
    origin=seed_frame["tick"]
    layer=None if kind=="cooperation_circle_changes" else seed["layer"]
    def roster(row):
        return tuple(row["members"])
    def members(rows):
        return {member for row in rows for member in row["members"]}
    def ties(rows):
        return {tuple(tie) for row in rows for tie in row["ties"]}
    seed_vertices=members(seed["before"]+seed["after"])
    tracked=set()
    seen_vertices=set()
    seen_people=set()
    ended=None
    steps=[]
    for frame in frames[start-first:tick-first+1]:
        at=frame["tick"]
        state=frame["phenomena"]["state"]
        canonical=state["cooperation_circles"] if layer is None else state["organization_structure"][layer]["components"]
        current={roster(row):row for row in canonical}
        change=frame["phenomena"]["transitions"] if at>start else None
        selected=[]
        prior_tracked=tracked.copy()
        if at==origin:
            selected=[seed_index]
            tracked={roster(row) for row in seed["after"]}
        elif at>origin and tracked:
            # Each canonical transition partitions its adjacent blocks.
            # Unchanged tracked blocks carry over without a synthetic event.
            for i,row in enumerate(change[kind]):
                if layer is not None and row["layer"]!=layer:
                    continue
                before={roster(b) for b in row["before"]}
                if prior_tracked.intersection(before):
                    selected.append(i)
                    tracked.difference_update(before)
                    tracked.update(roster(b) for b in row["after"])
            if not tracked:
                ended={"tick":at,"anchor":frame["journal_hash"]}
        blocks=[current[key] for key in sorted(tracked)]
        selected_rows=[] if change is None else [change[kind][i] for i in selected]
        if at>=origin:
            seen_vertices.update(members(blocks))
            seen_vertices.update(v for row in selected_rows for v in members(row["before"]+row["after"]))
        scope=seed_vertices if at<origin else seen_vertices
        group_rows=[g for g in frame["collectives"] if layer is not None and g["proposal_record_id"] in scope]
        affiliations=frame["organization_network"]["memberships"]
        current_people=scope.copy() if layer is None else {a for g in group_rows for a in g["members"]}
        if at>=origin and (ended is None or at==ended["tick"]):
            seen_people.update(current_people)
        people_scope=current_people if at<origin else seen_people
        active={p["actor"] for p in frame["personal"]}
        previous_active=set() if at==start else {p["actor"] for p in frames[at-first-1]["personal"]}
        # Structural evidence and wider actor context are deliberately separate.
        before_ties=ties([b for r in selected_rows for b in r["before"]])
        after_ties=ties([b for r in selected_rows for b in r["after"]])
        changed_ties=before_ties^after_ties
        structural_edges=[]
        if change is not None:
            if layer is None:
                structural_edges=[i for i,r in enumerate(change["relationship_changes"])
                    if r["layer"]=="cooperation" and tuple(sorted((r["source"],r["target"]))) in changed_ties]
            elif layer=="member_cooperation":
                evidence=[r for row in selected_rows for p in row["pair_changes"] for r in p["relationship_changes"]
                    if r["layer"]=="cooperation"]
                structural_edges=[i for i,r in enumerate(change["relationship_changes"]) if r in evidence]
        refs={} if change is None else {
            kind:selected,
            "relationship_changes":structural_edges,
            "actor_evolution":[i for i,r in enumerate(change["actor_evolution"]) if r["actor"] in people_scope],
            "organization_membership_changes":[i for i,r in enumerate(change["organization_membership_changes"])
                if (layer is None and r["person"] in people_scope) or
                    (layer is not None and r["organization"] in scope)],
            "cross_layer_evolution":[i for i,r in enumerate(change["cross_layer_evolution"])
                if set(r["transition_indices"]["relationship_changes"]).intersection(structural_edges)]}
        steps.append({"tick":at,"anchor":frame["journal_hash"],
            "phase":"baseline" if at==start else "before_seed" if at<origin else
                "seed" if at==origin else "disappeared" if ended and ended["tick"]==at else
                "after_disappearance" if ended else "changed" if selected else "unchanged",
            "structures":blocks,"structural_change_kinds":[row["kind"] for row in selected_rows],
            "tracked_members":sorted(members(blocks)),"historical_members":sorted(scope),
            "changed_structural_ties":[list(t) for t in sorted(changed_ties)],
            "personal":[p for p in frame["personal"] if p["actor"] in people_scope],
            "affiliations":[r for r in affiliations if r["person"] in people_scope],
            "organizations":[{"id":g["proposal_record_id"],"name":g["name"],"status":g["status"],
                "members":g["members"],"constitution_record_id":g["constitution_record_id"]} for g in group_rows],
            "population_arrivals":[] if at==start else sorted(people_scope&(active-previous_active)),
            "population_departures":[] if at==start else sorted(people_scope&(previous_active-active)),
            "transition_indices":refs})
    return {"start_tick":start,"end_tick":tick,"seed":{"tick":origin,"anchor":seed_frame["journal_hash"],
        "kind":kind,"index":seed_index,"layer":layer,"change":seed["kind"]},
        "disappearance":ended,"steps":steps,
        "meaning":"OBSERVED_STRUCTURAL_OVERLAP_AND_MEMBER_CONTEXT_NOT_PERSISTENT_IDENTITY_OR_CAUSAL_EFFECT"}


def _constraint_episodes(frames,steps):
    """Observe contractions relative to a fixed pre-contraction cohort.

    Only explicit environmental observations start or restore an episode.
    Restoration of limits is independent of the subsequent social state.
    """
    first=frames[0]["tick"]
    by_tick={row["tick"]:row for row in steps}
    episodes=[]
    episode=None
    fields=("resource_limit","capacity_limit")

    def ties(frame,cohort):
        result={}
        for layer,graph in (("cooperation","relation"),("trust","trust")):
            for row in frame["graphs"][graph]["edges"]:
                a,b=row["source"],row["target"]
                if not {a,b}<=cohort:
                    continue
                if layer=="cooperation":
                    a,b=sorted((a,b))
                result[(layer,a,b)]=row["strength"]
        return result

    def tie_row(key,strength):
        return dict(zip(("layer","source","target"),key))|{"strength":strength}

    def groups(frame,cohort):
        return {g["proposal_record_id"]:g for g in frame["collectives"]
            if g["status"]=="formed" and cohort.intersection(g["members"])}

    for step in steps:
        at=step["tick"]
        frame=frames[at-first]
        condition=step["condition"]
        previous=None if condition is None else condition["previous_observation"]
        now=None if condition is None else condition["observation"]
        reduced=[] if previous is None else [k for k in fields if now["limits"][k]<previous["limits"][k]]
        if reduced and (episode is None or episode["first_limits_restoration"] is not None):
            before=frames[previous["tick"]-first]
            cohort=set(by_tick[previous["tick"]]["historical_invitees"])&{p["actor"] for p in before["personal"]}
            original=ties(before,cohort)
            original_groups=groups(before,cohort)
            previous_missing=set()
            episode={"baseline":previous,"baseline_anchor":before["journal_hash"],
                "contraction":now,"contraction_anchor":step["anchor"],"reduced_fields":reduced,
                "cohort":sorted(cohort),"baseline_ties":[tie_row(k,v) for k,v in sorted(original.items())],
                "baseline_organizations":[{"organization":key,"members":g["members"]}
                    for key,g in sorted(original_groups.items())],
                "first_limits_restoration":None,"steps":[]}
            episodes.append(episode)
        if episode is None:
            continue
        if now is None:
            condition_status="not_observed"
        elif all(now["limits"][k]>=episode["baseline"]["limits"][k] for k in fields):
            condition_status="at_or_above_baseline"
            if episode["first_limits_restoration"] is None:
                episode["first_limits_restoration"]={**now,"anchor":step["anchor"]}
        else:
            condition_status="below_baseline"
        active={p["actor"] for p in frame["personal"]}
        current=ties(frame,cohort)
        comparable={key for key in original if set(key[1:])<=active}
        present=comparable&current.keys()
        missing=comparable-current.keys()
        unobservable=original.keys()-comparable
        current_groups=groups(frame,cohort)
        all_groups={g["proposal_record_id"]:g for g in frame["collectives"]}
        changes=frame["phenomena"]["transitions"]
        episode["steps"].append({"tick":at,"anchor":step["anchor"],"limits_status":condition_status,
            "additional_reduced_fields":reduced if at!=episode["contraction"]["tick"] else [],
            "absent_baseline_actors":sorted(cohort-active),
            "present_baseline_ties":[{**tie_row(k,current[k]),"baseline_strength":original[k]} for k in sorted(present)],
            "missing_baseline_ties":[tie_row(k,original[k]) for k in sorted(missing)],
            "unobservable_baseline_ties":[tie_row(k,original[k]) for k in sorted(unobservable)],
            "returned_baseline_ties":[tie_row(k,current[k]) for k in sorted(present&previous_missing)],
            "new_ties":[tie_row(k,current[k]) for k in sorted(current.keys()-original.keys())],
            "baseline_organizations":[{"organization":key,"status":all_groups[key]["status"],
                "members":all_groups[key]["members"]} for key in sorted(original_groups)],
            "new_formed_organizations":[{"organization":key,"members":current_groups[key]["members"]}
                for key in sorted(current_groups.keys()-original_groups.keys())],
            "relationship_change_indices":[i for i,row in enumerate(changes["relationship_changes"])
                if {row["source"],row["target"]}<=cohort],
            "cooperation_components":[row for row in frame["phenomena"]["state"]["components"]
                if cohort.intersection(row)]})
        previous_missing=missing
    return episodes


def _environment_sequence(frames,start,tick,index):
    """Compare observed external constraints, realized opportunities and social context."""
    first=frames[0]["tick"]
    interval=frames[start-first:tick-first+1]
    organizers=sorted({name for frame in interval if frame["environment"] is not None
        for name in frame["environment"]["institution_limits"]})
    if index>=len(organizers):
        raise ValueError("environment sequence index must identify an observed external institution")
    organizer=organizers[index]
    prior_condition=None
    cohort=set()
    organization_ids=set()
    old_active=set()
    steps=[]
    for frame in interval:
        at=frame["tick"]
        state=frame["phenomena"]["state"]
        change=frame["phenomena"]["transitions"] if at>start else None
        env=frame["environment"]
        limits=None if env is None else env["institution_limits"].get(organizer)
        condition=None
        if limits is not None:
            observation={"tick":at,"record_id":env["evidence_record_id"],"limits":limits}
            condition={"observation":observation,"previous_observation":prior_condition,
                "limits_changed":None if prior_condition is None else prior_condition["limits"]!=limits}
            prior_condition=observation
        decision=next((d for d in frame["institution_decisions"] if d["organizer"]==organizer),None)
        offer=next((a for a in frame["institutional"] if a["organizer"]==organizer),None)
        if offer is not None:
            cohort.update(offer["invited"])
        attendance=[] if offer is None else [e for e in frame["events"]
            if e["kind"]=="participation.observed" and e["payload"]["activity"]==offer["activity"]]
        realized=[] if offer is None else [e for e in frame["events"]
            if e["kind"]=="interaction.observed" and e["payload"]["action"]=="cooperation"
            and e["payload"]["topic"]==offer["activity_type"]
            and {e["payload"]["actor"],e["payload"]["target"]}<=set(offer["attended"])]
        affiliations=[m for m in frame["organization_network"]["memberships"] if m["person"] in cohort]
        organization_ids.update(m["organization"] for m in affiliations)
        groups=[{"id":g["proposal_record_id"],"name":g["name"],"status":g["status"],
            "members":g["members"],"constitution_record_id":g["constitution_record_id"],"treasury":g["treasury"]}
            for g in frame["collectives"] if g["proposal_record_id"] in organization_ids]
        # Other opportunities are independent observations, not automatically
        # substitutes for the selected external institution.
        other_offers=[a for a in frame["institutional"] if a["organizer"]!=organizer
            and cohort.intersection(a["invited"])]
        active={p["actor"] for p in frame["personal"]}
        refs={}
        if change is not None:
            predicates={
                "actor_evolution":lambda r:r["actor"] in cohort,
                "relationship_changes":lambda r:cohort.intersection((r["source"],r["target"])),
                "organization_membership_changes":lambda r:r["person"] in cohort,
                "cooperation_circle_changes":lambda r:any(cohort.intersection(b["members"]) for b in r["before"]+r["after"]),
                "organization_structure_changes":lambda r:any(organization_ids.intersection(b["members"]) for b in r["before"]+r["after"]),
                "organization_activity_feedback":lambda r:cohort.intersection(m["actor"] for m in r["execution"]["members"]),
                "norm_institutionalization_changes":lambda r:r["after"]["organization"] in organization_ids}
            refs={kind:[i for i,row in enumerate(change[kind]) if match(row)]
                for kind,match in predicates.items()}
        steps.append({"tick":at,"anchor":frame["journal_hash"],"condition":condition,
            "public_context":frame["public_context"],"decision":decision,"offer":offer,
            "participation_events":attendance,"realized_cooperation_events":realized,
            "other_opportunities":other_offers,"historical_invitees":sorted(cohort),
            "personal":[p for p in frame["personal"] if p["actor"] in cohort],
            "affiliations":affiliations,"organizations":groups,
            "cooperation_components":[g for g in state["components"] if cohort.intersection(g)],
            "organization_components":{layer:[g for g in row["components"]
                if organization_ids.intersection(g["members"])] for layer,row in state["organization_structure"].items()},
            "population_departures":[] if at==start else sorted(cohort&(old_active-active)),
            "population_arrivals":[] if at==start else sorted(cohort&(active-old_active)),
            "transition_indices":refs})
        old_active=active
    return {"organizer":organizer,"start_tick":start,"end_tick":tick,"steps":steps,
        "constraint_episodes":_constraint_episodes(frames,steps),
        "meaning":"OBSERVED_ENVIRONMENT_LIMITS_OPPORTUNITIES_AND_SOCIAL_CONTEXT_NOT_CAUSAL_ADAPTATION"}


SEQUENCES={"actor_sequence":_sequence,"organization_sequence":_organization_sequence,
    "norm_sequence":_norm_sequence,"cross_layer_sequence":_cross_layer_sequence,
    "structure_sequence":_structure_sequence,"environment_sequence":_environment_sequence}


def _case(report,tick,kind,index,anchor,*,start_tick=None):
    frames=report["frames"]
    first=frames[0]["tick"]
    if type(tick) is not int or not max(1,first+1)<=tick<first+len(frames):
        raise ValueError("phenomenon case requires an observed noninitial tick")
    if kind not in (*KINDS,*SEQUENCES) or type(index) is not int or index<0:
        raise ValueError("unknown phenomenon selection")
    after=frames[tick-first]
    if anchor!=after["journal_hash"]:
        raise ValueError("phenomenon anchor does not identify its committed tick")
    if kind in SEQUENCES:
        if type(start_tick) is not int or not first<=start_tick<tick-1:
            raise ValueError("sequence requires an explicit earlier baseline and at least two rounds")
        start=start_tick
        observation=SEQUENCES[kind](frames,start,tick,index)
    else:
        if start_tick is not None:
            raise ValueError("single-tick case does not accept a sequence baseline")
        start=tick-1
        values=_values(after,kind)
        if index>=len(values):
            raise ValueError("phenomenon selection does not identify an observed change")
        observation=values[index]
        if kind=="organization_formations":
            # Formation experiments include the independent proposal and every
            # later consent, not only the final accepting round.
            start=observation["proposal_tick"]-1
        elif kind=="organization_activity_feedback":
            start=observation["execution"]["tick"]-1
        elif kind=="information_group_changes" and observation["root_act"] in society.NORM_PROPOSAL_ACTS:
            # Include the actual proposal, not just a later response.
            start=observation["root_tick"]-1
        elif kind=="norm_conduct_feedback":
            start=observation["report"]["norm"]["tick"]-1
        elif kind=="norm_alternative_changes":
            start=observation["original"]["tick"]-1
        elif kind in ("norm_institutionalization_changes","norm_organization_diffusion_changes"):
            start=observation["norm"]["tick"]-1
        elif kind=="cross_layer_evolution":
            start=observation["context_start_tick"]
    if start<first:
        raise ValueError("phenomenon case requires its complete observed baseline")
    # One case contract retains the entire selected interval, including
    # quiet ticks and other actors. No future frames or private body bytes.
    result={"schema":CASE,"profile":"PRIVATE_FICTIONAL_PHENOMENON_CASE",
        "dataset_id":report["dataset_id"],"tick":tick,"kind":kind,"index":index,
        "anchor":anchor,"observation":deepcopy(observation),
        "before":deepcopy(frames[start-first]),"after":deepcopy(after),
        "intermediate_frames":deepcopy(frames[start-first+1:tick-first]),
        "context_meaning":"COMPLETE_OBSERVED_INTERVAL_NOT_CAUSAL_EXPLANATION",
        "future_frames_included":False,"message_bodies_exported":False,
        "causal_effect_identified":False}
    result["case_hash"]=content_hash(result)
    return result


def select_phenomenon(dataset,*,tick,kind,index,anchor,start_tick=None):
    """Select a committed transition or an explicitly bounded evolution sequence."""
    return _case(SocietyObserver().refresh(dataset),tick,kind,index,anchor,start_tick=start_tick)


def _case_prefix(dataset,case):
    report=SocietyObserver().refresh(dataset)
    start=case["before"]["tick"] if case["kind"] in SEQUENCES else None
    if case!=_case(report,case["tick"],case["kind"],case["index"],case["anchor"],start_tick=start):
        raise ValueError("phenomenon case does not replay exactly")
    cutoff=case["before"]["receipt_cutoff"]
    value=dataset.to_dict()
    value["records"]=value["records"][:cutoff]
    prior=EventDataset.from_mapping(value)
    if prior.content_hash!=case["before"]["journal_hash"]:
        raise ValueError("experiment source prefix does not replay exactly")
    return prior


def _fork_prefix(prior,case,run_id):
    if type(run_id) is not str or not run_id or run_id.strip()!=run_id or run_id==prior.dataset_id:
        raise ValueError("experiment requires a distinct nonempty run identity")
    hashes=sorted({r["payload"]["content_hash"] for r in prior.as_known()
        if r["kind"]=="content.observed"})
    value=prior.to_dict()
    value["dataset_id"]=run_id
    value["clock"]={"kind":"ticks","run_id":run_id}
    fork=EventDataset.from_mapping(value)
    manifest={"schema":FORK,"profile":"PRIVATE_FICTIONAL_EXPERIMENT",
        "parent_dataset_id":prior.dataset_id,"source_case_hash":case["case_hash"],
        "source_prefix_hash":prior.content_hash,"source_receipt_cutoff":len(prior.records),
        "start_tick":case["before"]["tick"],"experiment_dataset_id":run_id,
        "experiment_initial_journal_hash":fork.content_hash,
        "inherited_content_hashes":hashes,
        "policy_reexecution_required":True,"future_source_records_inherited":False,
        "model_evaluation_required":False,"causal_effect_identified":False}
    manifest["fork_hash"]=content_hash(manifest)
    return fork,manifest


def _inherited_bodies(prior,lineage,bodies):
    hashes=lineage["inherited_content_hashes"]
    # Only content bound to the pre-case prefix is inherited. The caller may
    # supply the full parent body mapping or exactly the earlier bodies.
    if type(bodies) is not dict or not set(hashes)<=set(bodies):
        raise ValueError("experiment requires committed pre-case message bodies")
    inherited={key:bodies[key] for key in hashes}
    actors=sorted(a for a,k in prior.entities_at().items() if k=="person")
    society._message_memory(prior,inherited,actors)
    return inherited


def fork_phenomenon_experiment(dataset,case,*,run_id,bodies):
    """Start a separate fictional execution immediately before a selected case."""
    prior=_case_prefix(dataset,case)
    fork,lineage=_fork_prefix(prior,case,run_id)
    return fork,_inherited_bodies(prior,lineage,bodies),lineage


SCENARIOS="sociolab.society-scenario-observation.v13"
MAX_SCENARIOS=8
MAX_EXPERIMENT_ROUNDS=32


def _scenario_request(dataset,case,scenarios,rounds,fields):
    if type(rounds) is not int or not 1<=rounds<=MAX_EXPERIMENT_ROUNDS:
        raise ValueError("scenario rounds must be between one and thirty-two")
    if case["before"]["tick"]+rounds>=MAX_TICKS:
        raise ValueError("scenario exceeds the society observation tick budget")
    if type(scenarios) is not list or not 2<=len(scenarios)<=MAX_SCENARIOS:
        raise ValueError("two to eight independently named scenarios required")
    ids=set()
    for scenario in scenarios:
        if type(scenario) is not dict or set(scenario)!=fields:
            raise ValueError("scenario requires exactly its declared fields")
        run_id=scenario["run_id"]
        if (type(run_id) is not str or not run_id or run_id.strip()!=run_id or
                run_id in ids or run_id==dataset.dataset_id):
            raise ValueError("scenario run identities must be distinct")
        society._text(scenario["description"],"scenario description",1024)
        ids.add(run_id)
    return _case_prefix(dataset,case)


def _scenario_observation(description,lineage,report,rounds):
    start=lineage["start_tick"]
    if len(report["frames"])!=start+rounds+1:
        raise ValueError("scenario does not contain exactly the aligned completed rounds")
    return {"run_id":lineage["experiment_dataset_id"],"description":description,
        "lineage":lineage,"journal_hash":report["journal_hash"],"report_hash":report["report_hash"],
        "frames":report["frames"][start:]}


def _scenario_divergence(baseline,observed,rounds):
    """Compare shared-prefix identities and retain branch-local observations.

    Record IDs after a fork belong to that fork. Equal names, content or
    generated IDs do not establish a cross-branch identity.
    """
    actors={p["actor"] for p in baseline["personal"]}
    organizations={g["proposal_record_id"] for g in baseline["collectives"]}
    norms={p["information_record_id"] for p in baseline["phenomena"]["state"]["information_profiles"]
        if p["root_act"] in society.NORM_PROPOSAL_ACTS}

    def project(frame,run):
        state=frame["phenomena"]["state"]
        personal={p["actor"]:{k:p[k] for k in ("behavior","goal","cooperation_degree")}
            for p in frame["personal"] if p["actor"] in actors}
        def person(actor):
            return {"actor":actor,"run_id":None if actor in actors else run}
        def roster(members):
            return [person(a) for a in sorted(members)]
        relationships={}
        for layer,graph in (("cooperation","relation"),("trust","trust")):
            for row in frame["graphs"][graph]["edges"]:
                a,b=row["source"],row["target"]
                if {a,b}<=actors:
                    if layer=="cooperation":
                        a,b=sorted((a,b))
                    relationships[(layer,a,b)]=row["strength"]
        groups={g["proposal_record_id"]:{
            "status":g["status"],"members":roster(g["members"]),
            "charter":g["charter"],"activity_rule":g["activity_rule"],"treasury":g["treasury"]}
            for g in frame["collectives"] if g["proposal_record_id"] in organizations}
        # Distinguish three actual organizational network projections.
        # An unformed or dissolved inherited endpoint is not an isolated
        # formed organization. Do not infer inter-organization relations.
        structures={}
        formed={key for key,g in groups.items() if g["status"]=="formed"}
        for layer,row in state["organization_structure"].items():
            components=[sorted(formed.intersection(c["members"])) for c in row["components"]
                if formed.intersection(c["members"])]
            components.extend([key] for key in row["isolated_organizations"] if key in formed)
            structures[layer]={"formed_organizations":sorted(formed),
                "components":sorted(components),
                "ties":sorted(tie for c in row["components"] for tie in c["ties"] if set(tie)<=formed)}
        # Compare realized execution observations by inherited organization,
        # not by newly generated motion or activity IDs. Keep those exact
        # identities in the original branch frame and separate local refs.
        activities={}
        execution_refs=[]
        change=frame["phenomena"]["transitions"]
        if change is not None:
            for i,row in enumerate(change["organization_activity_feedback"]):
                if row["phase"]!="execution":
                    continue
                execution=row["execution"]
                parties=[{"record_id":key,"run_id":None if key in organizations else run}
                    for key in sorted(execution["organizations"])]
                outcome={k:execution[k] for k in ("authority_kind","activity_type","status",
                    "resource_budget","resource_used")}
                outcome.update(organizations=parties,invited=roster(execution["invited"]),
                    attended=roster(execution["attended"]))
                for key in sorted(organizations.intersection(execution["organizations"])):
                    activities.setdefault(key,[]).append(outcome)
                execution_refs.append({"transition_index":i,
                    "execution_record_id":execution["execution_record_id"],
                    "authority_record_id":execution["authority_record_id"]})
        for rows in activities.values():
            rows.sort(key=content_hash)
        positions={}
        for p in state["information_profiles"]:
            key=p["information_record_id"]
            if key not in norms:
                continue
            scope=next(s for s in p["scopes"] if s["scope"]=="society")
            positions.update({(key,a):bucket for bucket,members in scope["groups"].items()
                for a in members if a in actors})
        external={}
        conditions={} if frame["environment"] is None else frame["environment"]["institution_limits"]
        decisions={d["organizer"]:d["action"] for d in frame["institution_decisions"]
            if not d["organizer"].startswith(society.collectives.ORGANIZER_PREFIX)}
        offers={a["organizer"]:a for a in frame["institutional"]
            if not a["organizer"].startswith(society.collectives.ORGANIZER_PREFIX)}
        for name in sorted(conditions.keys()|decisions.keys()|offers.keys()):
            offer=offers.get(name)
            external[name]={"limits":conditions.get(name),"action":decisions.get(name),
                "offer":None if offer is None else {
                    **{k:offer[k] for k in ("activity_type","status","capacity","resource_budget",
                        "resource_per_attendee","resource_used")},
                    "invited":roster(offer["invited"]),"attended":roster(offer["attended"])}}
        local={"run_id":run,"anchor":frame["journal_hash"],
            "actors":sorted(p["actor"] for p in frame["personal"] if p["actor"] not in actors),
            "organizations":[{"record_id":g["proposal_record_id"],"status":g["status"]}
                for g in frame["collectives"] if g["proposal_record_id"] not in organizations],
            "norms":[{"record_id":p["information_record_id"],"root_act":p["root_act"]}
                for p in state["information_profiles"] if p["root_act"] in society.NORM_PROPOSAL_ACTS
                and p["information_record_id"] not in norms],
            "organization_execution_refs":execution_refs}
        return {"personal":personal,"relationships":relationships,"organizations":groups,
            "organization_structures":structures,"organization_activities":activities,
            "norm_positions":positions,"external_institutions":external,
            "components":state["components"],"local":local,"anchor":frame["journal_hash"]}

    def differences(left,right,identity):
        result=[]
        for key in sorted(left.keys()|right.keys()):
            a,b=left.get(key),right.get(key)
            if a!=b:
                result.append({**identity(key),"left":a,"right":b})
        return result

    pairs=list(combinations(range(len(observed)),2))
    first={pair:{} for pair in pairs}
    aligned=[]
    for elapsed in range(rounds+1):
        projected=[project(s["frames"][elapsed],s["run_id"]) for s in observed]
        comparisons=[]
        for i,j in pairs:
            a,b=projected[i],projected[j]
            common=a["personal"].keys()&b["personal"].keys()
            # Do not call the disappearance of an endpoint a withdrawn tie.
            left={key:v for key,v in a["relationships"].items() if set(key[1:])<=common}
            right={key:v for key,v in b["relationships"].items() if set(key[1:])<=common}
            components=lambda p:sorted(sorted(common.intersection(g)) for g in p["components"]
                if common.intersection(g))
            ac,bc=components(a),components(b)
            domains={
                "personal":differences(a["personal"],b["personal"],lambda k:{"actor":k}),
                "relationships":differences(left,right,lambda k:dict(zip(("layer","source","target"),k))),
                "organizations":differences(a["organizations"],b["organizations"],lambda k:{"record_id":k}),
                "organization_structures":differences(a["organization_structures"],b["organization_structures"],
                    lambda k:{"layer":k}),
                "organization_activities":differences(a["organization_activities"],b["organization_activities"],
                    lambda k:{"record_id":k}),
                "norm_positions":differences(
                    {k:v for k,v in a["norm_positions"].items() if k[1] in common},
                    {k:v for k,v in b["norm_positions"].items() if k[1] in common},
                    lambda k:{"record_id":k[0],"actor":k[1]}),
                "external_institutions":differences(a["external_institutions"],b["external_institutions"],
                    lambda k:{"organizer":k}),
                "cooperation_components":None if ac==bc else {"left":ac,"right":bc}}
            for name,value in domains.items():
                if value:
                    first[(i,j)].setdefault(name,elapsed)
            comparisons.append({"runs":[observed[i]["run_id"],observed[j]["run_id"]],
                "anchors":[a["anchor"],b["anchor"]],"comparable_actors":sorted(common),
                "differences":domains})
        aligned.append({"elapsed":elapsed,"tick":baseline["tick"]+elapsed,
            "pairs":comparisons,"branch_local_observations":[p["local"] for p in projected]})
    return {"shared_prefix":{"actors":sorted(actors),"organizations":sorted(organizations),
            "norms":sorted(norms)},
        "first_observed_differences":[{"runs":[observed[i]["run_id"],observed[j]["run_id"]],
            "elapsed_by_domain":first[(i,j)]} for i,j in pairs],
        "aligned":aligned,
        "meaning":"SHARED_PREFIX_STATE_DIFFERENCES_AND_BRANCH_LOCAL_IDENTITIES_NOT_CAUSAL_EFFECT_OR_RANKING"}


def _comparison(dataset,case,rounds,observed):
    # Align elapsed time from the same committed starting state. Retain all
    # branches and their evidence, never choose an optimal one.
    result={"schema":SCENARIOS,"profile":"PRIVATE_FICTIONAL_SCENARIO_OBSERVATION",
        "source_case_hash":case["case_hash"],"source_prefix_hash":case["before"]["journal_hash"],
        "source_dataset_id":dataset.dataset_id,"start_tick":case["before"]["tick"],"rounds":rounds,
        "elapsed_ticks":list(range(rounds+1)),"scenarios":observed,
        "divergence":_scenario_divergence(case["before"],observed,rounds),
        "message_bodies_exported":False,"model_evaluation_required":False,
        "causal_effect_identified":False,"future_source_records_inherited":False,
        "comparison_meaning":"REALIZED_FICTIONAL_TRAJECTORIES_NOT_EMPIRICAL_EFFECT_ESTIMATES"}
    result["comparison_hash"]=content_hash(result)
    return result


def run_phenomenon_scenarios(dataset,case,*,bodies,scenarios,rounds,received_at=None):
    """Execute separate caller-defined fictional policies from one observed prefix.

    Return private branch artifacts and an aligned observation report.
    Callbacks must be stateless or have separate branch-local state.
    """
    prior=_scenario_request(dataset,case,scenarios,rounds,
        {"run_id","description","social_policies","personal_policies","organization_policy"})
    artifacts=[]
    observed=[]
    for scenario in scenarios:
        run_id=scenario["run_id"]
        journal,lineage=_fork_prefix(prior,case,run_id)
        inherited=_inherited_bodies(prior,lineage,bodies)
        # No intermediate observation is published by this offline API.
        # The decision resolver advances its own replay; materialize the
        # complete read-only report once after the final committed round.
        replay=society.SocietyReplay()
        audits=[]
        for _ in range(rounds):
            journal,audit,inherited=society.advance_society(journal,scenario["social_policies"],
                scenario["personal_policies"],bodies=inherited,received_at=received_at,
                organization_policy=scenario["organization_policy"],_replay=replay)
            audits.append(audit)
        report=SocietyObserver().refresh(journal)
        observed.append(_scenario_observation(scenario["description"],lineage,report,rounds))
        artifacts.append({"run_id":run_id,"description":scenario["description"],
            "journal":journal,"bodies":inherited,"lineage":lineage,"audits":audits})
    return artifacts,_comparison(dataset,case,rounds,observed)


def compare_phenomenon_scenarios(dataset,case,*,scenarios,rounds):
    """Rebuild aligned observations from independently retained branch journals.

    No policies are called and no message body bytes are read. Reconstruct
    each exact fork and verify the complete journal prefix and lineage.
    """
    prior=_scenario_request(dataset,case,scenarios,rounds,
        {"run_id","description","journal","lineage"})
    observed=[]
    for scenario in scenarios:
        fork,lineage=_fork_prefix(prior,case,scenario["run_id"])
        journal=scenario["journal"]
        if not isinstance(journal,EventDataset):
            raise ValueError("scenario requires an admitted journal")
        expected=fork.to_dict()
        actual=journal.to_dict()
        records=expected.pop("records")
        retained=actual.pop("records")
        if scenario["lineage"]!=lineage or actual!=expected or retained[:len(records)]!=records:
            raise ValueError("scenario lineage or committed fork prefix does not replay exactly")
        report=SocietyObserver().refresh(journal)
        observed.append(_scenario_observation(scenario["description"],lineage,report,rounds))
    return _comparison(dataset,case,rounds,observed)
