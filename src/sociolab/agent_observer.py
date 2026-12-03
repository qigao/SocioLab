"""Synchronized, read-only replay of committed fictional society rounds.

A consumer caches only derived observation frames. The EventDataset is the
single source of truth; no policies, model fitting or forecast scores run.
"""
from copy import deepcopy
from itertools import combinations,groupby

import networkx as nx

from . import agent_society as society
from .changes import _edge_changes
from .events import EventDataset
from .snapshots import content_hash

SCHEMA="sociolab.agent-society-observation.v35"
MAX_TICKS=256
LAYERS=("relation","trust","communication","conflict","interactions","participation")


def _graph(snapshot,actors):
    if snapshot is None:
        return {"persons":actors,"activities":[],"edges":[],"directed":False,
            "snapshot_hash":None,"coverage_complete":None,"status":"NO_WINDOW"}
    data=snapshot.to_dict()
    return {"persons":data["persons"],"activities":data["activities"],
        "edges":data["edges"],"directed":data["directed"],"snapshot_hash":snapshot.content_hash,
        "coverage_complete":snapshot.coverage_complete,"status":"OBSERVED"}


def _organization_transitions(current,previous,personal,behavior_changes):
    before=previous["organization_network"]
    after=current["organization_network"]
    changes=[]
    # Compare public committed states rather than infer ties from a
    # proposed action, textual similarity, or model output.
    def diff(kind,old,new):
        for key in sorted(set(old)|set(new)):
            if old.get(key)!=new.get(key):
                changes.append({"kind":kind,"identity":key,
                    "before":old.get(key),"after":new.get(key)})
    diff("organization_status",{n["id"]:n["status"] for n in before["nodes"]},
        {n["id"]:n["status"] for n in after["nodes"]})
    diff("organization_strategy",{n["id"]:n["strategy"] for n in before["nodes"] if n["strategy"] is not None},
        {n["id"]:n["strategy"] for n in after["nodes"] if n["strategy"] is not None})
    for kind,key,id_field,fields in (
        ("agreement","agreements","offer_record_id",("status","source","target","resource_transferred")),
        ("stance","stances","declaration_record_id",("status","source","target","relation")),
        ("alliance","alliances","offer_record_id",("status","members")),
        ("joint_activity","joint_activities","offer_record_id",("status","attended","resource_used"))):
        diff(kind,{a[id_field]:{k:a[k] for k in fields} for a in before[key]},
            {a[id_field]:{k:a[k] for k in fields} for a in after[key]})
    def admissions(frame):
        return {r["record_id"]:{"organization":g["proposal_record_id"],
            "candidate":r["candidate"],"kind":r["kind"],"status":r["status"],
            "decision_record_id":r["decision_record_id"]}
            for g in frame["collectives"] for r in g["admission_requests"]}
    diff("membership_request",admissions(previous),admissions(current))
    memberships=lambda n:{(v["person"],v["organization"]) for v in n["memberships"]}
    old_members,new_members=memberships(before),memberships(after)
    member_changes=[{"person":p,"organization":g,"change":"joined"} for p,g in sorted(new_members-old_members)]
    member_changes.extend({"person":p,"organization":g,"change":"left"} for p,g in sorted(old_members-new_members))
    # Co-occurrence of behavior changes and actual affiliation changes is
    # a research candidate, not an attributed effect.
    by_person={p["actor"]:p for p in behavior_changes}
    joint=[{"actor":m["person"],"organization":m["organization"],"membership_change":m["change"],
        "behavior":by_person[m["person"]]} for m in member_changes if m["person"] in by_person]
    old_limits=previous["environment"]
    new_limits=current["environment"]
    a=old_limits["institution_limits"] if old_limits is not None else {}
    b=new_limits["institution_limits"] if new_limits is not None else {}
    environment_changes=[{"organizer":key,"before":a.get(key),"after":b.get(key)}
        for key in sorted(set(a)|set(b)) if a.get(key)!=b.get(key)]
    return {"organization_changes":changes,"organization_membership_changes":member_changes,
        "simultaneous_membership_behavior_changes":joint,"environment_changes":environment_changes}


def _actor_evolution(personal,previous,records,cooperation,trust,member_changes,stance_changes):
    """Describe committed cross-dimensional changes, never an inferred effect."""
    old={p["actor"]:p for p in previous["personal"]}
    new={p["actor"]:p for p in personal}
    common=set(old)&set(new)
    # Only compare actors present at both instants. A disappearing endpoint
    # is population turnover, not an observed decision to withdraw a tie.
    def attrs(rows):
        return {(r["payload"]["actor"],r["payload"]["name"]):r["record_id"]
            for r in rows if r["kind"]=="actor.attribute.observed"}
    before_attrs,after_attrs=attrs(previous["events"]),attrs(records)
    relation_evidence={}
    for row in records:
        if row["kind"]=="relation.changed":
            p=row["payload"]
            a,b=p["source"],p["target"]
            if not p["directed"]:
                a,b=sorted((a,b))
            relation_evidence.setdefault((p["layer"],a,b),[]).append(row["record_id"])
    relationships=[]
    for layer,delta in (("cooperation",cooperation),("trust",trust)):
        # Evidence-only changes are not changes in social relationships.
        entries=[(None,e) for e in delta["added"]]
        entries.extend((e,None) for e in delta["removed"])
        entries.extend((e["before"],e["after"]) for e in delta["reweighted"])
        for before,after in entries:
            edge=after if after is not None else before
            a,b=edge["source"],edge["target"]
            if not {a,b}<=common:
                continue
            if layer=="cooperation":
                a,b=sorted((a,b))
            relationships.append({"layer":layer,"source":a,"target":b,
                "before":None if before is None else before["strength"],
                "after":None if after is None else after["strength"],
                "evidence_record_ids":relation_evidence[(layer,a,b)]})
    relationships.sort(key=lambda e:(e["layer"],e["source"],e["target"]))
    goals=[]
    steps=[]
    for actor in sorted(common):
        changed={}
        for field,name in (("behavior",society.BEHAVIOR),("goal",society.GOAL)):
            if old[actor][field]!=new[actor][field]:
                change={"before":old[actor][field],"after":new[actor][field],
                    "evidence_record_ids":[before_attrs[(actor,name)],after_attrs[(actor,name)]]}
                changed[field]=change
                if field=="goal":
                    goals.append({"actor":actor,**change})
        ties=[e for e in relationships if actor in (e["source"],e["target"])]
        affiliations=[m for m in member_changes if m["person"]==actor]
        expressions=[c for c in stance_changes if c["actor"]==actor]
        dimensions=[name for name,present in (("behavior",changed or expressions),
            ("relationships",ties),("organization",affiliations)) if present]
        if dimensions:
            steps.append({"actor":actor,"dimensions":dimensions,"personal_changes":changed,
                "stance_changes":expressions,"relationship_changes":ties,"membership_changes":affiliations,
                "cooperation_degree":{"before":old[actor]["cooperation_degree"],
                    "after":new[actor]["cooperation_degree"]}})
    # Store each actor's observed change once. Same-tick coevolution is
    # a selection of these steps, not a second independently built trace.
    return {"goal_changes":goals,"relationship_changes":relationships,"actor_evolution":steps}


def _structural_rows(graph,blocks,tick,old):
    prior={tuple(row["members"]):row for row in old}
    rows=[]
    for members in sorted(sorted(block) for block in blocks):
        key=tuple(members)
        rows.append({"members":members,
            "ties":sorted(sorted(edge) for edge in graph.subgraph(members).edges),
            "same_roster_since_tick":prior[key]["same_roster_since_tick"] if key in prior else tick})
    return rows


def _structural_changes(old,current,minimum_shared):
    """Associate adjacent structures by observed overlap, not persistent identity."""
    association=nx.Graph()
    association.add_nodes_from((0,i) for i in range(len(old)))
    association.add_nodes_from((1,j) for j in range(len(current)))
    for i,before in enumerate(old):
        for j,after in enumerate(current):
            shared=sorted(set(before["members"])&set(after["members"]))
            if len(shared)>=minimum_shared:
                association.add_edge((0,i),(1,j),shared=shared)
    changes=[]
    for component in sorted(nx.connected_components(association),key=lambda c:sorted(c)):
        left=sorted(i for side,i in component if side==0)
        right=sorted(j for side,j in component if side==1)
        before=[old[i] for i in left]
        after=[current[j] for j in right]
        if not before:
            kind="formed"
        elif not after:
            kind="disappeared"
        elif len(before)>1 and len(after)>1:
            kind="reorganized"
        elif len(before)>1:
            kind="merged"
        elif len(after)>1:
            kind="split"
        elif before[0]["members"]!=after[0]["members"]:
            kind="membership_changed"
        elif before[0]["ties"]!=after[0]["ties"]:
            kind="rewired"
        else:
            continue
        changes.append({"kind":kind,"before":before,"after":after,
            "overlaps":[{"before_members":old[i]["members"],"after_members":current[j]["members"],
                "shared_members":association.edges[(0,i),(1,j)]["shared"]}
                for i in left for j in right if association.has_edge((0,i),(1,j))]})
    return changes


def _cooperation_circles(graph,tick,previous):
    """Maximal vertex-biconnected cooperation blocks of at least three people.

    One shared articulation actor alone does not associate two circles.
    """
    old=[] if previous is None else previous["phenomena"]["state"]["cooperation_circles"]
    current=_structural_rows(graph,(block for block in nx.biconnected_components(graph)
        if len(block)>=3),tick,old)
    if previous is None:
        return current,[]
    entered=set(graph.nodes)-{p["actor"] for p in previous["personal"]}
    departed={p["actor"] for p in previous["personal"]}-set(graph.nodes)
    changes=_structural_changes(old,current,2)
    for change in changes:
        members={actor for circle in change["before"]+change["after"] for actor in circle["members"]}
        change.update(population_arrivals=sorted(entered&members),population_departures=sorted(departed&members),
            meaning="STRUCTURAL_COOPERATION_OVERLAP_NOT_SOCIAL_IDENTITY")
    return current,changes


def _phenomena(graph,personal,previous,observed,records,changes,trust_changes,information):
    """Describe observable changes; no ranking, causal attribution or forecast."""
    components=sorted(sorted(group) for group in nx.connected_components(graph))
    bridges=sorted(sorted(edge) for edge in nx.bridges(graph))
    articulation=sorted(nx.articulation_points(graph))
    isolates=sorted(nx.isolates(graph))
    values=[p["behavior"] for p in personal]
    distance=sum(abs(a-b) for a,b in combinations(values,2))
    pairs=len(values)*(len(values)-1)//2
    circles,circle_changes=_cooperation_circles(graph,observed["tick"],previous)
    state={"components":components,"bridges":bridges,"articulation_points":articulation,
        "cooperation_circles":circles,
        "isolated_actors":isolates,
        "behavior_distribution":[{"level":level,"count":values.count(level)} for level in range(5)],
        "behavior_pairwise_absolute_distance":{"sum":distance,"pair_count":pairs},
        "expressed_information_stances":information["state"],
        "information_profiles":information["profiles"]}
    transitions=None
    if previous is not None:
        old=previous["phenomena"]["state"]
        before=[set(group) for group in old["components"]]
        after=[set(group) for group in components]
        splits=[{"before":sorted(group),"after":[sorted(g) for g in after if group&g]}
            for group in before if sum(bool(group&g) for g in after)>1]
        merges=[{"before":[sorted(g) for g in before if group&g],"after":sorted(group)}
            for group in after if sum(bool(group&g) for g in before)>1]
        old_by_actor={p["actor"]:p for p in previous["personal"]}
        joint=[]
        behavior_changes=[]
        for p in personal:
            if p["actor"] not in old_by_actor:
                continue
            prior=old_by_actor[p["actor"]]
            db=p["behavior"]-prior["behavior"]
            dd=p["cooperation_degree"]-prior["cooperation_degree"]
            if db:
                behavior_changes.append({"actor":p["actor"],"before":prior["behavior"],"after":p["behavior"]})
            if db and dd:
                joint.append({"actor":p["actor"],"behavior_delta":db,"degree_delta":dd})
        old_measure=old["behavior_pairwise_absolute_distance"]
        # Compare mean absolute differences rather than raw sums when the
        # number of observed pairs changes.
        old_distance=old_measure["sum"]*pairs
        current_distance=distance*old_measure["pair_count"]
        transitions={"component_splits":splits,"component_merges":merges,
            "cooperation_circle_changes":circle_changes,
            "articulation_gained":sorted(set(articulation)-set(old["articulation_points"])),
            "articulation_lost":sorted(set(old["articulation_points"])-set(articulation)),
            "isolated_gained":sorted(set(isolates)-set(old["isolated_actors"])),
            "isolated_lost":sorted(set(old["isolated_actors"])-set(isolates)),
            "behavior_changes":behavior_changes,"simultaneous_behavior_degree_changes":joint,
            "behavior_dispersion_direction":"DECREASED" if current_distance<old_distance else
                "INCREASED" if current_distance>old_distance else "UNCHANGED",
            "population_changes":([observed["population_transition"]]
                if observed["population_transition"] is not None else [])}
        transitions.update(_organization_transitions(observed,previous,personal,behavior_changes))
        transitions.update(information["transitions"])
        transitions.update(_actor_evolution(personal,previous,records,changes,trust_changes,
            transitions["organization_membership_changes"],transitions["information_stance_changes"]))
    return {"state":state,"transitions":transitions,
        "component_meaning":"CONNECTED_COMPONENT_NOT_INFERRED_SOCIAL_COMMUNITY",
        "cooperation_circle_meaning":"MAXIMAL_VERTEX_BICONNECTED_COOPERATION_BLOCK_AT_LEAST_THREE_PEOPLE",
        "joint_change_meaning":"SAME_TICK_COOCCURRENCE_NOT_CAUSAL_ATTRIBUTION"}


def _relay_path(by_id,key):
    """Follow only exact retransmissions; new wording starts a new root."""
    path=[]
    while True:
        record=by_id[key]
        payload=record["payload"]
        content=by_id[payload["content_record_id"]]["payload"]
        interaction=by_id[content["interaction_record_id"]]["payload"]
        path.append({"tick":record["occurred_at"],"speech_act_record_id":key,
            "sender":interaction["actor"],"target":interaction["target"],"act":payload["act"]})
        if payload["act"]!="forward":
            break
        key=payload["reference_record_id"]
    path.reverse()
    return path


def _information_scope(members,receptions,stances):
    """Partition the actual roster; silence is not agreement or rejection."""
    groups={name:[] for name in ("endorse","disagree","uncertain","mixed",
        "received_without_expression","no_observed_receipt")}
    for actor in sorted(members):
        if actor in stances:
            acts=stances[actor]["stances"]
            bucket=acts[0] if len(acts)==1 else "mixed"
        elif actor in receptions:
            bucket="received_without_expression"
        else:
            bucket="no_observed_receipt"
        groups[bucket].append(actor)
    expressed=sum(len(groups[k]) for k in ("endorse","disagree","uncertain","mixed"))
    shared=next((k for k in ("endorse","disagree")
        if expressed>=2 and len(groups[k])==expressed),None)
    return {"members":sorted(members),"groups":groups,"shared_expressed_stance":shared,
        "unanimous_expressed_stance":shared if expressed==len(members) else None}


def _information_group_changes(before,after):
    """Compare definite opinions of the same people, separately from roster changes."""
    def index(profiles):
        return {(p["information_record_id"],s["scope"],s["organization"] or ""):s
            for p in profiles for s in p["scopes"]}
    old,new=index(before),index(after)
    old_profiles={p["information_record_id"]:p for p in before}
    new_profiles={p["information_record_id"]:p for p in after}
    def definite(scope):
        if scope is None:
            return {}
        return {actor:k for k in ("endorse","disagree") for actor in scope["groups"][k]}
    result=[]
    for key in sorted(old.keys()|new.keys()):
        prior,current=old.get(key),new.get(key)
        if prior==current:
            continue
        a,b=definite(prior),definite(current)
        converged,diverged=[],[]
        for first,second in combinations(sorted(a.keys()&b.keys()),2):
            was_same=a[first]==a[second]
            is_same=b[first]==b[second]
            if was_same!=is_same:
                (converged if is_same else diverged).append([first,second])
        old_members=set(prior["members"]) if prior else set()
        new_members=set(current["members"]) if current else set()
        profile=(new_profiles if current is not None else old_profiles)[key[0]]
        result.append({"information_record_id":key[0],"root_act":profile["root_act"],
            "root_tick":profile["root_tick"],"root_sender":profile["root_sender"],"scope":key[1],
            "organization":key[2] or None,"before":prior,"after":current,
            "members_added":sorted(new_members-old_members),
            "members_removed":sorted(old_members-new_members),
            "converged_pairs":converged,"diverged_pairs":diverged,
            "meaning":"OBSERVED_EXPRESSIONS_NOT_COLLECTIVE_AUTHORIZATION_OR_PRIVATE_CONSENSUS"})
    return result


def _information_profiles(roots,latest,actors,network):
    by_organization={}
    for member in network["memberships"]:
        by_organization.setdefault(member["organization"],set()).add(member["person"])
    profiles=[]
    for key,root in sorted(roots.items()):
        receptions={r["actor"]:r for r in root["receptions"]}
        stances={actor:row for (actor,info),row in latest.items() if info==key}
        scopes=[{"scope":"society","organization":None,
            **_information_scope(actors,receptions,stances)}]
        # An organization becomes relevant when at least one member has
        # actually received this exact information. Use its actual roster,
        # never a group inferred from similar words or matching opinions.
        for organization,members in sorted(by_organization.items()):
            if members&receptions.keys():
                scopes.append({"scope":"organization","organization":organization,
                    **_information_scope(members,receptions,stances)})
        profiles.append({**root,"scopes":scopes})
    return profiles


def _information_observations(dataset,speech,previous,actors,network):
    """Derive delivered expressions, not private beliefs or semantic equivalence."""
    active=set(actors)
    latest={} if previous is None else {
        (row["actor"],row["information_record_id"]):row
        for row in previous["phenomena"]["state"]["expressed_information_stances"]
        if row["actor"] in active}
    prior_profiles=[] if previous is None else previous["phenomena"]["state"]["information_profiles"]
    roots={p["information_record_id"]:{"information_record_id":p["information_record_id"],
        "content_hash":p["content_hash"],"topic":p["topic"],
        "root_act":p["root_act"],"root_tick":p["root_tick"],"root_sender":p["root_sender"],
        "alternative_to":p["alternative_to"],"receptions":[r for r in p["receptions"] if r["actor"] in active]}
        for p in prior_profiles}
    relays=[]
    restatements=[]
    changes=[]
    grouped={}
    def received(path):
        # An explicitly referenced root is relevant from this observation
        # onward; the earlier actual delivery is evidence, not hindsight.
        key=path[0]["speech_act_record_id"]
        record=by_id[key]
        content=by_id[record["payload"]["content_record_id"]]["payload"]
        interaction=by_id[content["interaction_record_id"]]["payload"]
        root=roots.setdefault(key,{"information_record_id":key,
            "content_hash":content["content_hash"],"topic":interaction["topic"],
            "root_act":path[0]["act"],"root_tick":path[0]["tick"],"root_sender":path[0]["sender"],
            "alternative_to":None,"receptions":[]})
        first={r["actor"]:r for r in root["receptions"]}
        for hop in path:
            actor=hop["target"]
            if actor not in active:
                continue
            candidate={"actor":actor,"tick":hop["tick"],"speech_act_record_id":hop["speech_act_record_id"]}
            prior=first.get(actor)
            if prior is None or candidate["tick"]<prior["tick"]:
                first[actor]=candidate
        root["receptions"]=[first[a] for a in sorted(first)]
        return key,content
    # A delivered explicit norm proposal is immediately observable, even
    # without a subsequent response. Other roots keep their existing rule.
    relevant=[m for m in speech if m["act"] in society.INFORMATION_ACTS|society.NORM_PROPOSAL_ACTS]
    if relevant:
        by_id={r["record_id"]:r for r in dataset.records}
        for message in relevant:
            act=message["act"]
            if act in society.NORM_PROPOSAL_ACTS:
                key,_=received(_relay_path(by_id,message["speech_act_record_id"]))
                if act=="norm_alternative":
                    path=_relay_path(by_id,message["reference_record_id"])
                    parent,_=received(path)
                    roots[key]["alternative_to"]=parent
                continue
            if act=="forward":
                path=_relay_path(by_id,message["speech_act_record_id"])
                received(path)
                relays.append({"root_speech_act_record_id":path[0]["speech_act_record_id"],
                    "content_hash":message["content_hash"],"topic":message["topic"],
                    "language":message["language"],"forward_count":len(path)-1,
                    "path":path,"meaning":"EXPLICIT_DELIVERED_RETRANSMISSION_NOT_BELIEF_ADOPTION"})
                continue
            path=_relay_path(by_id,message["reference_record_id"])
            root,original=received(path)
            if act=="restate":
                received(_relay_path(by_id,message["speech_act_record_id"]))
                restatements.append({"actor":message["sender"],"target":message["target"],
                    "speech_act_record_id":message["speech_act_record_id"],
                    "reference_record_id":message["reference_record_id"],
                    "source_information_record_id":root,"source_content_hash":original["content_hash"],
                    "content_hash":message["content_hash"],"topic":message["topic"],
                    "language":message["language"],
                    "meaning":"EXPLICIT_RESTATEMENT_NOT_ASSERTED_SEMANTIC_EQUIVALENCE"})
                continue
            key=(message["sender"],root)
            row=grouped.setdefault(key,{"actor":key[0],"information_record_id":root,
                "content_hash":original["content_hash"],"topic":message["topic"],
                "tick":message["tick"],"expressions":[]})
            row["expressions"].append({"act":act,"target":message["target"],
                "speech_act_record_id":message["speech_act_record_id"],
                "reference_record_id":message["reference_record_id"]})
    for key,row in sorted(grouped.items()):
        # Same-tick competing expressions remain explicit, not last-write-wins.
        row["stances"]=sorted({item["act"] for item in row["expressions"]})
        before=latest.get(key)
        if before is None or before["stances"]!=row["stances"]:
            changes.append({"actor":key[0],"information_record_id":key[1],
                "before":before,"after":row,
                "meaning":"DELIVERED_STANCE_EXPRESSIONS_NOT_PRIVATE_BELIEF"})
        latest[key]=row
    profiles=_information_profiles(roots,latest,active,network)
    return {"state":[latest[key] for key in sorted(latest)],"profiles":profiles,"transitions":{
        "information_relays":relays,"information_restatements":restatements,
        "information_stance_changes":changes,
        "information_group_changes":_information_group_changes(prior_profiles,profiles)}}


def _formation_contexts(history,frame):
    """Relate newly formed voluntary organizations to earlier realized observations.

    No circle is a membership decision, a prerequisite, or a causal explanation.
    All historical evidence comes from the same committed observation prefix.
    """
    tick=frame["tick"]
    result=[]
    for group in sorted(frame["collectives"],key=lambda g:g["proposal_record_id"]):
        if group["formed_tick"]!=tick:
            continue
        key=group["proposal_record_id"]
        proposed=group["proposed_tick"]
        founders=set(group["members"])

        def context(observation):
            circles=[]
            for circle in observation["phenomena"]["state"]["cooperation_circles"]:
                shared=founders&set(circle["members"])
                if len(shared)>=2:
                    circles.append({"circle":circle,"shared_members":sorted(shared),
                        "founders_outside_circle":sorted(founders-shared),
                        "circle_members_outside_founders":sorted(set(circle["members"])-founders)})
            return {"tick":observation["tick"],"anchor":observation["journal_hash"],
                "founder_ties":[e for e in observation["graphs"]["relation"]["edges"]
                    if {e["source"],e["target"]}<=founders],"circles":circles}

        activities=[]
        goals=[]
        acceptances=[]
        for observation in (*history[1:],frame):
            at=observation["tick"]
            phase=("before_proposal" if at<proposed else "proposal_round" if at==proposed
                else "formation_round" if at==tick else "pending_commitment")
            attendance={}
            for event in observation["events"]:
                payload=event["payload"]
                if event["kind"]=="participation.observed" and payload["status"]=="attended":
                    if payload["actor"] in founders:
                        attendance.setdefault(payload["activity"],{})[payload["actor"]]=event["record_id"]
                elif event["kind"]=="collective.response.observed" and payload["proposal_record_id"]==key and payload["response"]=="accept":
                    acceptances.append({"tick":at,"actor":payload["actor"],"record_id":event["record_id"]})
            for activity in observation["institutional"]:
                attended=attendance.get(activity["activity"],{})
                if len(attended)>=2:
                    activities.append({"tick":at,"phase":phase,"anchor":observation["journal_hash"],
                        "activity":activity["activity"],"activity_type":activity["activity_type"],
                        "organizer":activity["organizer"],"opportunity_record_id":activity["evidence_record_id"],
                        "founders_attending":sorted(attended),
                        "attendance_record_ids":[attended[a] for a in sorted(attended)]})
            for change in observation["phenomena"]["transitions"]["goal_changes"]:
                if change["actor"] in founders:
                    goals.append({"tick":at,"phase":phase,"anchor":observation["journal_hash"],**change})
        result.append({"organization":key,"name":group["name"],"proposer":group["proposer"],
            "founders":sorted(founders),"proposal_tick":proposed,"formation_tick":tick,
            "proposal_record_id":key,"acceptances":acceptances,
            "before_proposal":context(history[proposed-1]),
            "before_formation":context(history[-1]),"at_formation":context(frame),
            "coattendance":activities,"founder_goal_changes":goals,
            "meaning":"OBSERVED_FORMATION_CONTEXT_NOT_INFERRED_CAUSE_OR_AUTOMATIC_MEMBERSHIP"})
    return result


def _activity_feedback(previous,frame):
    """Observe actual collective execution and its next closed round.

    Authorization, attendance, delivered cooperation and subsequent changes
    are different observations. Scope is the prior committed party roster.
    """
    tick=frame["tick"]
    old_groups={g["proposal_record_id"]:g for g in previous["collectives"]}
    new_groups={g["proposal_record_id"]:g for g in frame["collectives"]}
    transitions=frame["phenomena"]["transitions"]
    old_people={p["actor"] for p in previous["personal"]}
    new_people={p["actor"] for p in frame["personal"]}
    result=[]

    def observe(execution,phase):
        members={m["actor"]:m for m in execution["members"]}
        attended=set(execution["attended"])
        member_changes=[]
        for step in transitions["actor_evolution"]:
            actor=step["actor"]
            if actor in members and (step["personal_changes"] or step["stance_changes"] or step["membership_changes"]):
                member_changes.append({"actor":actor,"attendance":members[actor]["attendance"],
                    "personal_changes":step["personal_changes"],"stance_changes":step["stance_changes"],
                    "membership_changes":step["membership_changes"]})
        relationships=[]
        for change in transitions["relationship_changes"]:
            a,b=change["source"],change["target"]
            if a not in members or b not in members:
                continue
            shared=sorted(set(members[a]["organizations"])&set(members[b]["organizations"]))
            participation=len({a,b}&attended)
            relationships.append({**change,"shared_organizations":shared,
                "attendance_context":("both_attended","one_attended","neither_attended")[2-participation]})
        parties=[]
        for organization in execution["organizations"]:
            cohort={m["actor"] for m in members.values() if organization in m["organizations"]}
            common=cohort&old_people&new_people

            def structure(observation):
                return {"cooperation_ties":[e for e in observation["graphs"]["relation"]["edges"]
                    if {e["source"],e["target"]}<=common],
                    "circle_overlaps":[{"members":c["members"],"shared_members":sorted(common&set(c["members"]))}
                        for c in observation["phenomena"]["state"]["cooperation_circles"]
                        if len(common&set(c["members"]))>=2]}

            parties.append({"organization":organization,"execution_roster":sorted(cohort),
                "members_before":old_groups[organization]["members"],
                "members_after":new_groups[organization]["members"],"comparable_people":sorted(common),
                "before":structure(previous),"after":structure(frame)})
        return {"phase":phase,"observed_tick":tick,"execution":execution,
            "member_changes":member_changes,"relationship_changes":relationships,
            "departed_since_previous_tick":sorted(set(members)&(old_people-new_people)),
            "party_structure":parties,
            "meaning":"OBSERVED_ACTIVITY_CONTEXT_AND_TEMPORAL_CHANGES_NOT_CAUSAL_EFFECT"}

    # Follow-up is published only after its actual next round is committed.
    if previous["phenomena"]["transitions"] is not None:
        for item in previous["phenomena"]["transitions"]["organization_activity_feedback"]:
            if item["phase"]=="execution":
                result.append(observe(item["execution"],"next_round"))

    executions=[e for e in frame["events"] if e["kind"]=="collective.motion.executed"]
    if not executions:
        return result
    motions={m["motion_record_id"]:(g,m) for g in old_groups.values() for m in g["motions"]}
    offers={a["activity"]:a for a in frame["institutional"]}
    for record in executions:
        payload=record["payload"]
        group,motion=motions[payload["motion_record_id"]]
        organizations=(sorted(motion["terms"]["allocations"]) if motion["kind"]=="joint_activity_offer"
            else [group["proposal_record_id"]])
        activity=offers[payload["activity"]]
        attendees=set(activity["attended"])
        attendance={e["payload"]["actor"]:e for e in frame["events"]
            if e["kind"]=="participation.observed" and e["payload"]["activity"]==activity["activity"]}
        roster={}
        for organization in organizations:
            for actor in old_groups[organization]["members"]:
                roster.setdefault(actor,[]).append(organization)
        members=[]
        for actor,affiliations in sorted(roster.items()):
            evidence=attendance.get(actor)
            members.append({"actor":actor,"organizations":affiliations,
                "attendance":("not_invited" if evidence is None else
                    "attended" if evidence["payload"]["status"]=="attended" else "not_attended"),
                "attendance_record_id":None if evidence is None else evidence["record_id"]})
        # Each person can actually attend at most one activity in a round.
        # Retain directed realized action records, not inferred mutual ties.
        actions=[{"source":e["payload"]["actor"],"target":e["payload"]["target"],
            "record_id":e["record_id"]} for e in frame["events"]
            if e["kind"]=="interaction.observed" and e["payload"]["action"]=="cooperation"
            and e["payload"]["topic"]==activity["activity_type"]
            and {e["payload"]["actor"],e["payload"]["target"]}<=attendees]
        execution={"tick":tick,"anchor":frame["journal_hash"],
            "execution_record_id":record["record_id"],"authority_record_id":motion["motion_record_id"],
            "authority_kind":motion["kind"],"organizations":organizations,
            "activity":activity["activity"],"activity_type":activity["activity_type"],
            "opportunity_record_id":activity["evidence_record_id"],"status":activity["status"],
            "resource_budget":activity["resource_budget"],"resource_used":activity["resource_used"],
            "invited":activity["invited"],"attended":activity["attended"],
            "members":members,"cooperation_actions":actions}
        result.append(observe(execution,"execution"))
    return result


def _organization_pair_context(frame):
    """Project committed layers without creating formal or personal ties."""
    network=frame["organization_network"]
    affiliations={}
    for row in network["memberships"]:
        affiliations.setdefault(row["person"],set()).add(row["organization"])
    pairs={}

    def context(a,b):
        key=tuple(sorted((a,b)))
        return pairs.setdefault(key,{"shared_members":[],"agreements":[],
            "stances":[],"alliances":[],"resource_flows":[],"personal_connections":[]})

    for person,groups in sorted(affiliations.items()):
        for a,b in combinations(sorted(groups),2):
            context(a,b)["shared_members"].append(person)
    for agreement in network["edges"]:
        context(agreement["source"],agreement["target"])["agreements"].append(agreement)
    for stance in network["stance_edges"]:
        context(stance["source"],stance["target"])["stances"].append({
            k:stance[k] for k in ("source","target","relation","declaration_record_id")})
    for alliance in network["alliances"]:
        if alliance["status"]=="active":
            for a,b in combinations(sorted(alliance["members"]),2):
                context(a,b)["alliances"].append(alliance["offer_record_id"])
    # Realized cumulative transfers are not current commitments.
    for flow in network["resource_flows"]:
        context(flow["source"],flow["target"])["resource_flows"].append(flow)
    for layer,graph in (("cooperation","relation"),("trust","trust")):
        for edge in frame["graphs"][graph]["edges"]:
            source,target=edge["source"],edge["target"]
            if layer=="cooperation":
                source,target=sorted((source,target))
            left,right=affiliations.get(source,set()),affiliations.get(target,set())
            # Retain eligible assignments, but only one edge per pair.
            keys={tuple(sorted((a,b))) for a in left for b in right if a!=b}
            for a,b in sorted(keys):
                context(a,b)["personal_connections"].append({
                    "layer":layer,"source":source,"target":target,"strength":edge["strength"],
                    "source_organizations":sorted(left&{a,b}),
                    "target_organizations":sorted(right&{a,b})})
    for value in pairs.values():
        value["personal_connections"].sort(key=lambda e:(e["layer"],e["source"],e["target"]))
    return [{"organizations":list(pair),"context":pairs[pair]} for pair in sorted(pairs)]


def _organization_pair_changes(previous,frame):
    """Separate changing pair context from actual individual relationships."""
    before={tuple(row["organizations"]):row["context"]
        for row in previous["phenomena"]["state"]["organization_pair_contexts"]}
    after={tuple(row["organizations"]):row["context"]
        for row in frame["phenomena"]["state"]["organization_pair_contexts"]}
    transitions=frame["phenomena"]["transitions"]
    empty={"shared_members":[],"agreements":[],"stances":[],"alliances":[],
        "resource_flows":[],"personal_connections":[]}
    old_people={p["actor"] for p in previous["personal"]}
    new_people={p["actor"] for p in frame["personal"]}
    result=[]
    for pair in sorted(set(before)|set(after)):
        old,new=before.get(pair,empty),after.get(pair,empty)
        if old==new:
            continue
        connections=old["personal_connections"]+new["personal_connections"]
        edge_keys={(e["layer"],e["source"],e["target"]) for e in connections}
        people=set(old["shared_members"])|set(new["shared_members"])
        people.update(a for e in connections for a in (e["source"],e["target"]))
        result.append({"organizations":list(pair),"before":old,"after":new,
            "changed_layers":[key for key in empty if old[key]!=new[key]],
            "relationship_changes":[e for e in transitions["relationship_changes"]
                if (e["layer"],e["source"],e["target"]) in edge_keys],
            "membership_changes":[m for m in transitions["organization_membership_changes"]
                if m["person"] in people and m["organization"] in pair],
            "population_arrivals":sorted(people&(new_people-old_people)),
            "population_departures":sorted(people&(old_people-new_people)),
            "meaning":"OBSERVED_MULTILAYER_CONNECTION_NOT_INFERRED_ORGANIZATION_RELATION_OR_CAUSAL_EFFECT"})
    return result


def _organization_structure(frame,previous):
    """Independent connected-component projections of formed organizations."""
    active={n["id"] for n in frame["organization_network"]["nodes"] if n["status"]=="formed"}
    old_active=set() if previous is None else {n["id"] for n in previous["organization_network"]["nodes"]
        if n["status"]=="formed"}
    graphs={layer:nx.Graph() for layer in ("formal_cooperation","member_cooperation","shared_membership")}
    for graph in graphs.values():
        graph.add_nodes_from(sorted(active))
    for row in frame["phenomena"]["state"]["organization_pair_contexts"]:
        a,b=row["organizations"]
        if not {a,b}<=active:
            continue
        context=row["context"]
        if context["agreements"] or context["alliances"]:
            graphs["formal_cooperation"].add_edge(a,b)
        if any(edge["layer"]=="cooperation" for edge in context["personal_connections"]):
            graphs["member_cooperation"].add_edge(a,b)
        if context["shared_members"]:
            graphs["shared_membership"].add_edge(a,b)
    state={}
    changes=[]
    for layer,graph in graphs.items():
        old=[] if previous is None else previous["phenomena"]["state"]["organization_structure"][layer]["components"]
        current=_structural_rows(graph,(block for block in nx.connected_components(graph)
            if len(block)>=2),frame["tick"],old)
        state[layer]={"components":current,"isolated_organizations":sorted(nx.isolates(graph)),
            "bridge_pairs":sorted(sorted(edge) for edge in nx.bridges(graph)),
            "articulation_organizations":sorted(nx.articulation_points(graph))}
        if previous is None:
            continue
        # Nontrivial connected components are disjoint: even one shared
        # organization associates adjacent groups. Singletons are retained
        # separately, not counted as a connected group.
        for change in _structural_changes(old,current,1):
            before_ties={tuple(edge) for row in change["before"] for edge in row["ties"]}
            after_ties={tuple(edge) for row in change["after"] for edge in row["ties"]}
            touched=before_ties^after_ties
            members={org for row in change["before"]+change["after"] for org in row["members"]}
            change.update(layer=layer,
                organizations_formed=sorted(members&(active-old_active)),
                organizations_dissolved=sorted(members&(old_active-active)),
                pair_changes=[row for row in frame["phenomena"]["transitions"]["organization_pair_changes"]
                    if tuple(row["organizations"]) in touched],
                meaning="OBSERVED_ORGANIZATION_CONNECTIVITY_NOT_NEW_ALLIANCE_OR_CAUSAL_EFFECT")
            changes.append(change)
    return state,changes


def _norm_alternatives(frame,previous):
    """Compare explicitly linked proposals; never infer semantic incompatibility."""
    state=frame["phenomena"]["state"]
    profiles={p["information_record_id"]:p for p in state["information_profiles"]}
    before={} if previous is None else {p["alternative"]["record_id"]:p
        for p in previous["phenomena"]["state"]["norm_alternatives"]}
    transitions=frame["phenomena"]["transitions"]
    current=[]
    changes=[]

    def identity(profile):
        return {"record_id":profile["information_record_id"],"sender":profile["root_sender"],
            "tick":profile["root_tick"],"content_hash":profile["content_hash"]}

    def positions(profile):
        scope=next(s for s in profile["scopes"] if s["scope"]=="society")
        return {actor:bucket for bucket,actors in scope["groups"].items() for actor in actors}

    for key,alternative in sorted(profiles.items()):
        if alternative["root_act"]!="norm_alternative":
            continue
        original=profiles[alternative["alternative_to"]]
        a,b=positions(original),positions(alternative)
        groups={k:[] for k in ("original_only","alternative_only","both","no_definite_endorsement")}
        rows=[]
        for actor in sorted(a):
            group=("both" if a[actor]==b[actor]=="endorse" else
                "original_only" if a[actor]=="endorse" else
                "alternative_only" if b[actor]=="endorse" else "no_definite_endorsement")
            groups[group].append(actor)
            rows.append({"actor":actor,"original":a[actor],"alternative":b[actor],"support_group":group})
        supporters={r["actor"]:r["support_group"] for r in rows
            if r["support_group"]!="no_definite_endorsement"}
        connections=[]
        for layer,graph in (("cooperation","relation"),("trust","trust")):
            for edge in frame["graphs"][graph]["edges"]:
                source,target=edge["source"],edge["target"]
                if source not in supporters or target not in supporters:
                    continue
                if layer=="cooperation":
                    source,target=sorted((source,target))
                connections.append({"layer":layer,"source":source,"target":target,
                    "strength":edge["strength"],"source_group":supporters[source],
                    "target_group":supporters[target]})
        connections.sort(key=lambda e:(e["layer"],e["source"],e["target"]))
        affiliations=[m for m in frame["organization_network"]["memberships"]
            if m["person"] in supporters]
        affiliations.sort(key=lambda m:(m["person"],m["organization"]))
        value={"original":identity(original),"alternative":identity(alternative),
            "positions":rows,"support_groups":groups,"connections":connections,
            "supporter_affiliations":affiliations,
            "meaning":"EXPRESSED_SUPPORT_AND_OBSERVED_RELATIONSHIPS_NOT_NORM_COMPATIBILITY"}
        current.append(value)
        prior=before.get(key)
        if prior==value:
            continue
        old={} if prior is None else {r["actor"]:r for r in prior["positions"]}
        new={r["actor"]:r for r in rows}
        union=set(supporters)
        if prior is not None:
            union.update(r["actor"] for r in prior["positions"]
                if r["support_group"]!="no_definite_endorsement")
        changes.append({"original":value["original"],"alternative":value["alternative"],
            "before":prior,"after":value,
            "position_changes":[{"actor":actor,"before":old[actor],"after":new[actor]}
                for actor in sorted(old.keys()&new.keys()) if old[actor]!=new[actor]],
            "population_arrivals":sorted(new.keys()-old.keys()) if prior is not None else [],
            "population_departures":sorted(old.keys()-new.keys()),
            "relationship_changes":[r for r in transitions["relationship_changes"]
                if {r["source"],r["target"]}<=union],
            "stance_changes":[r for r in transitions["information_stance_changes"]
                if r["information_record_id"] in {original["information_record_id"],key}],
            "actor_evolution":[r for r in transitions["actor_evolution"] if r["actor"] in union],
            "meaning":"OBSERVED_NORM_SUPPORT_AND_SOCIAL_CHANGE_NOT_ATTRIBUTED_EXCLUSION"})
    return current,changes


def _norm_conduct_feedback(dataset,history,frame):
    """Contextualize self-reported conduct and delivered social feedback.

    Natural-language norms are not executable constraints. Actual committed
    events and the actor's interpretation are kept distinct.
    """
    previous=history[-1]
    tick=frame["tick"]
    transitions=frame["phenomena"]["transitions"]
    result=[]

    def observe(report,feedback,phase):
        actors={report["message"]["sender"],
            (report["message"] if feedback is None else feedback)["target"]}
        if feedback is not None:
            actors.add(feedback["sender"])
        return {"phase":phase,"observed_tick":tick,"report":report,"feedback":feedback,
            "actor_evolution":[s for s in transitions["actor_evolution"] if s["actor"] in actors],
            "meaning":"SELF_REPORTED_CONDUCT_AND_TEMPORAL_CONTEXT_NOT_VERIFIED_COMPLIANCE_OR_CAUSAL_EFFECT"}

    for item in previous["phenomena"]["transitions"]["norm_conduct_feedback"] if previous["tick"] else []:
        if item["phase"]=="feedback":
            result.append(observe(item["report"],item["feedback"],"feedback_next_round"))

    relevant=[m for m in frame["speech_acts"] if m["act"] in society.NORM_CONDUCT_ACTS|society.STANCE_ACTS]
    if not relevant:
        return result
    by_id={r["record_id"]:r for r in dataset.records}
    for message in relevant:
        path=_relay_path(by_id,message["reference_record_id"])
        root=path[0]
        if message["act"] in society.NORM_CONDUCT_ACTS:
            actor=message["sender"]
            evidence=[e for e in previous["events"] if
                (e["kind"] in {"actor.attribute.observed","participation.observed"} and
                    e["payload"]["actor"]==actor) or
                (e["kind"]=="interaction.observed" and e["payload"]["actor"]==actor and
                    e["payload"]["action"] not in {"utterance","reply"}) or
                (e["kind"]=="relation.changed" and (e["payload"]["source"]==actor or
                    (not e["payload"]["directed"] and e["payload"]["target"]==actor)))]
            report={"message":message,"norm":{"record_id":root["speech_act_record_id"],
                "tick":root["tick"],"sender":root["sender"],
                "receipt_path":path,"known_before_conduct_round":path[-1]["tick"]<previous["tick"]},
                "conduct":{"tick":previous["tick"],"anchor":previous["journal_hash"],
                    "personal_state":next(p for p in previous["personal"] if p["actor"]==actor),
                    "events":evidence},
                "meaning":"SELF_REPORT_NOT_AN_OBJECTIVE_NORM_JUDGMENT"}
            result.append(observe(report,None,"report"))
        elif root["act"] in society.NORM_CONDUCT_ACTS:
            # Endorsement/disagreement/uncertainty about an actual received
            # report is feedback about that report, not a verified verdict.
            report=next(item["report"] for item in history[root["tick"]]["phenomena"]["transitions"]["norm_conduct_feedback"]
                if item["phase"]=="report" and item["report"]["message"]["speech_act_record_id"]==root["speech_act_record_id"])
            result.append(observe(report,message,"feedback"))
    return result


def _norm_institutionalizations(dataset,frame,previous):
    """Observe norm-linked constitutional decisions using their existing authority."""
    if previous is None:
        return [],[]
    tick=frame["tick"]
    transitions=frame["phenomena"]["transitions"]
    old={r["motion_record_id"]:r for r in previous["phenomena"]["state"]["norm_institutionalizations"]}
    current=[]
    changes=[]
    by_id=None

    def observe(value,prior,phase,activity=None):
        scope=set(value["members"])|set(value["electorate"])
        if prior is not None:
            scope.update(prior["members"])
        return {"phase":phase,"observed_tick":tick,"norm":value["norm"],
            "before":prior,"after":value,"activity_feedback":activity,
            "member_evolution":[s for s in transitions["actor_evolution"] if s["actor"] in scope],
            "relationship_changes":[r for r in transitions["relationship_changes"]
                if {r["source"],r["target"]}<=scope],
            "meaning":"OBSERVED_NORM_PROVENANCE_AND_FORMAL_AUTHORITY_NOT_CAUSAL_EFFECT"}

    motions={m["motion_record_id"]:m for g in frame["collectives"] for m in g["motions"]}
    for group in frame["collectives"]:
        for motion in group["motions"]:
            if motion["kind"]!="constitution":
                continue
            reference=motion["terms"]["norm_reference_record_id"]
            if reference is None:
                continue
            key=motion["motion_record_id"]
            prior=old.get(key)
            if prior is None:
                if by_id is None:
                    by_id={r["record_id"]:r for r in dataset.records}
                path=_relay_path(by_id,reference)
                norm={"record_id":path[0]["speech_act_record_id"],"tick":path[0]["tick"],
                    "sender":path[0]["sender"],"root_act":path[0]["act"],
                    "received_record_id":reference,"receipt_path":path}
            else:
                norm=prior["norm"]
            value={"organization":group["proposal_record_id"],"motion_record_id":key,
                "norm":norm,"proposer":motion["proposer"],"electorate":motion["electorate"],
                "proposed_tick":motion["proposed_tick"],"approved_tick":motion["approved_tick"],
                "status":motion["status"],"votes":motion["votes"],"terms":motion["terms"],
                "prior_constitution_record_id":motion["constitution_record_id"],
                "current_constitution_record_id":group["constitution_record_id"],
                "organization_status":group["status"],"members":group["members"],
                "governing":group["status"]=="formed" and group["constitution_record_id"]==key}
            current.append(value)
            if prior!=value:
                changes.append(observe(value,prior,"institutional_state"))
            if prior is not None and prior["approved_tick"]==tick-1:
                changes.append(observe(value,prior,"adoption_next_round"))
            # Match the actual execution authority, not merely the current
            # constitution or a coincidentally shared topic.
            for activity in transitions["organization_activity_feedback"]:
                authority=motions[activity["execution"]["authority_record_id"]]
                if authority["constitution_record_id"]==key:
                    changes.append(observe(value,prior,"activity_"+activity["phase"],activity))
    return current,changes


def _norm_organization_diffusion(frame,previous):
    """Observe cross-organization exposure and independent constitutional decisions."""
    if previous is None:
        return [],[]
    state=frame["phenomena"]["state"]
    transitions=frame["phenomena"]["transitions"]
    old_state=previous["phenomena"]["state"]
    profiles={p["information_record_id"]:p for p in state["information_profiles"]
        if p["root_act"] in society.NORM_PROPOSAL_ACTS}
    old_profiles={p["information_record_id"]:p for p in old_state["information_profiles"]}
    old={row["norm"]["record_id"]:row for row in old_state["norm_organization_diffusion"]}
    affiliations={}
    for row in previous["organization_network"]["memberships"]:
        affiliations.setdefault(row["person"],set()).add(row["organization"])
    nodes={n["id"]:n for n in frame["organization_network"]["nodes"]}
    relays={r["path"][-1]["speech_act_record_id"]:r["root_speech_act_record_id"]
        for r in transitions["information_relays"]}
    deliveries={}
    first={}
    for message in frame["speech_acts"]:
        act=message["act"]
        if act in society.NORM_PROPOSAL_ACTS:
            key=message["speech_act_record_id"]
        elif act=="forward" and message["root_act"] in society.NORM_PROPOSAL_ACTS:
            key=relays[message["speech_act_record_id"]]
        else:
            continue
        source,target=message["sender"],message["target"]
        left,right=affiliations.get(source,set()),affiliations.get(target,set())
        if not (left or right):
            continue
        delivery={"tick":frame["tick"],"anchor":frame["journal_hash"],
            "speech_act_record_id":message["speech_act_record_id"],"act":act,
            "reference_record_id":message["reference_record_id"],"sender":source,"target":target,
            "affiliation_tick":previous["tick"],"source_organizations":sorted(left),
            "target_organizations":sorted(right),"shared_organizations":sorted(left&right),
            "cross_organization_pairs":[[a,b] for a in sorted(left) for b in sorted(right) if a!=b]}
        deliveries.setdefault(key,[]).append(delivery)
        for organization in sorted(right):
            first.setdefault((key,organization),delivery)
    motions={}
    governing={}
    for row in state["norm_institutionalizations"]:
        key,organization=row["norm"]["record_id"],row["organization"]
        motions.setdefault(key,{}).setdefault(organization,[]).append({
            "motion_record_id":row["motion_record_id"],"proposed_tick":row["proposed_tick"],
            "approved_tick":row["approved_tick"],"status":row["status"],"governing":row["governing"]})
        if row["governing"]:
            governing.setdefault(key,[]).append({"organization":organization,
                "motion_record_id":row["motion_record_id"]})
    for rows in governing.values():
        rows.sort(key=lambda r:r["organization"])
    related={}
    for key,profile in profiles.items():
        parent=profile["alternative_to"]
        if parent is not None:
            related.setdefault(parent,set()).add(key)
            related.setdefault(key,set()).add(parent)
    current=[]
    changes=[]
    for key,profile in sorted(profiles.items()):
        prior=old.get(key)
        prior_rows={} if prior is None else {r["organization"]:r for r in prior["organizations"]}
        receptions={r["actor"]:r for r in profile["receptions"]}
        scopes={s["organization"]:s for s in profile["scopes"] if s["scope"]=="organization"}
        by_org=motions.get(key,{})
        organizations=set(prior_rows)|set(scopes)|set(by_org)|{org for root,org in first if root==key}
        if prior is None and not organizations and key not in deliveries:
            continue
        rows=[]
        for org in sorted(organizations):
            earlier=prior_rows.get(org)
            receipt=None if earlier is None else earlier["first_affiliated_delivery"]
            if receipt is None:
                receipt=first.get((key,org))
            scope=scopes.get(org)
            rows.append({"organization":org,"organization_status":nodes[org]["status"],
                "first_affiliated_delivery":receipt,
                "current_received_members":[] if scope is None else sorted(set(scope["members"])&receptions.keys()),
                "current_expression_groups":None if scope is None else scope["groups"],
                "motions":sorted(by_org.get(org,[]),key=lambda m:(m["proposed_tick"],m["motion_record_id"]))})
        value={"norm":{"record_id":key,"tick":profile["root_tick"],"sender":profile["root_sender"],
            "act":profile["root_act"],"alternative_to":profile["alternative_to"]},
            "organizations":rows,"governing_organizations":governing.get(key,[]),
            "linked_alternative_authorities":[{"norm_record_id":other,"governing_organizations":governing[other]}
                for other in sorted(related.get(key,set())) if other in governing],
            "meaning":"OBSERVED_MEMBER_EXPOSURE_AND_INDEPENDENT_AUTHORITY_NOT_AUTOMATIC_DIFFUSION"}
        current.append(value)
        new_deliveries=deliveries.get(key,[])
        if prior==value and not new_deliveries:
            continue
        prior_receipts={r["actor"]:r for r in old_profiles[key]["receptions"]} if key in old_profiles else {}
        membership_exposure=[{**m,"receipt":prior_receipts[m["person"]]}
            for m in transitions["organization_membership_changes"]
            if m["organization"] in organizations and m["change"]=="joined" and m["person"] in prior_receipts]
        changes.append({"norm":value["norm"],"before":prior,"after":value,
            "deliveries":new_deliveries,"membership_exposure":membership_exposure,
            "meaning":"OBSERVED_TRANSMISSION_MEMBERSHIP_AND_AUTHORIZATION_NOT_CAUSAL_INSTITUTIONAL_TRANSFER"})
    return current,changes


def _cross_layer_evolution(frame):
    """Join actual changes by exact changed ties and endpoint identities.

    Return references to this frame's canonical transitions rather than
    a second copy of the observed social history.
    """
    transitions=frame["phenomena"]["transitions"]
    result=[]
    for index,edge in enumerate(transitions["relationship_changes"]):
        endpoints={edge["source"],edge["target"]}
        actors=[i for i,row in enumerate(transitions["actor_evolution"])
            if row["actor"] in endpoints and (row["personal_changes"] or row["stance_changes"])]
        if not actors:
            continue
        membership=[i for i,row in enumerate(transitions["organization_membership_changes"])
            if row["person"] in endpoints]
        pairs=[i for i,row in enumerate(transitions["organization_pair_changes"])
            if edge in row["relationship_changes"]]
        # Match the particular observed edge, not any pair involving the
        # same organizations. Only the member-cooperation projection
        # can be connected to a changed individual cooperation tie.
        structures=[i for i,row in enumerate(transitions["organization_structure_changes"])
            if row["layer"]=="member_cooperation" and edge["layer"]=="cooperation"
            and any(edge in p["relationship_changes"] for p in row["pair_changes"])]
        activities=[i for i,row in enumerate(transitions["organization_activity_feedback"])
            if row["execution"]["status"]=="held" and any(
                all(r[k]==edge[k] for k in ("layer","source","target","before","after","evidence_record_ids"))
                for r in row["relationship_changes"])]
        if not (membership or pairs or structures or activities):
            continue
        activity_rows=[transitions["organization_activity_feedback"][i] for i in activities]
        institutions=[i for i,row in enumerate(transitions["norm_institutionalization_changes"])
            if row["activity_feedback"] is not None and row["activity_feedback"] in activity_rows]
        # Personal circle evidence is related only when its observed
        # edge set changes at the exact cooperation tie.
        circles=[]
        if edge["layer"]=="cooperation":
            tie=tuple(sorted(endpoints))
            for i,row in enumerate(transitions["cooperation_circle_changes"]):
                before={tuple(t) for c in row["before"] for t in c["ties"]}
                after={tuple(t) for c in row["after"] for t in c["ties"]}
                if tie in before^after:
                    circles.append(i)
        references={"relationship_changes":[index],"actor_evolution":actors,
            "organization_membership_changes":membership,"organization_pair_changes":pairs,
            "organization_structure_changes":structures,"cooperation_circle_changes":circles,
            "organization_activity_feedback":activities,"norm_institutionalization_changes":institutions}
        organizations={transitions["organization_membership_changes"][i]["organization"] for i in membership}
        for i in pairs:
            organizations.update(transitions["organization_pair_changes"][i]["organizations"])
        for row in activity_rows:
            organizations.update(row["execution"]["organizations"])
        norm_ids={c["information_record_id"]
            for i in actors for c in transitions["actor_evolution"][i]["stance_changes"]}
        norms=[p["information_record_id"] for p in frame["phenomena"]["state"]["information_profiles"]
            if p["root_act"] in society.NORM_PROPOSAL_ACTS and p["information_record_id"] in norm_ids]
        norms=sorted(set(norms)|{transitions["norm_institutionalization_changes"][i]["norm"]["record_id"]
            for i in institutions})
        start=min([frame["tick"]-1,*(r["execution"]["tick"]-1 for r in activity_rows),
            *(transitions["norm_institutionalization_changes"][i]["norm"]["tick"]-1 for i in institutions)])
        result.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
            "relationship":{"layer":edge["layer"],"source":edge["source"],"target":edge["target"],
                "evidence_record_ids":edge["evidence_record_ids"]},
            "dimensions":["behavior","relationships","organization"],
            "actors":sorted(endpoints),"organizations":sorted(organizations),
            "norm_record_ids":norms,"transition_indices":references,"context_start_tick":start,
            "meaning":"OBSERVED_CROSS_LAYER_CHANGES_WITH_SHARED_EVIDENCE_NOT_CAUSAL_ATTRIBUTION"})
    return result


def _frame(dataset,tick,records,history,replay):
    previous=history[-1] if history else None
    observed=replay.observe(dataset,tick)
    actors=list(observed["relation"].persons)
    if previous is not None and observed["population_transition"] is None and actors!=[p["actor"] for p in previous["personal"]]:
        raise ValueError("population changed without an explicit closed boundary")
    # Source rounds are atomic in the society owner. A partial imported
    # tail is not a closed observation of every personal agent.
    states={key:[] for key in (society.BEHAVIOR,society.GOAL)}
    for r in records:
        if r["kind"]=="actor.attribute.observed" and r["payload"]["name"] in states:
            states[r["payload"]["name"]].append(r["payload"]["actor"])
    if any(sorted(values)!=actors for values in states.values()):
        raise ValueError("society observer requires a complete committed personal state at every tick")
    decisions=observed["institution_decisions"]
    offers=observed["institutional"]
    if tick and (len({d["organizer"] for d in decisions})!=len(decisions) or
            sorted((d["organizer"],d["activity"]) for d in decisions if d["action"]=="offer")!=
            sorted((o["organizer"],o["activity"]) for o in offers)):
        raise ValueError("society observer requires one decision per participating institution and exact offered activities")
    graphs={key:_graph(observed[key],actors) for key in LAYERS}
    current=graphs["relation"]
    if not current["coverage_complete"] or not graphs["trust"]["coverage_complete"]:
        raise ValueError("fictional society relationship observation is incomplete")
    changes=None if previous is None else _edge_changes(
        previous["graphs"]["relation"]["edges"],current["edges"],directed=False)
    trust_changes=None if previous is None else _edge_changes(
        previous["graphs"]["trust"]["edges"],graphs["trust"]["edges"],directed=True)
    degree={actor:0 for actor in actors}
    for edge in current["edges"]:
        degree[edge["source"]]+=1
        degree[edge["target"]]+=1
    personal=[{"actor":a,"behavior":observed["behavior"][a],"goal":observed["goals"][a],
        "cooperation_degree":degree[a]} for a in actors]
    information=_information_observations(dataset,observed["speech_acts"],previous,actors,
        observed["organization_network"])
    phenomena=_phenomena(observed["relation"].to_graph(),personal,previous,observed,
        records,changes,trust_changes,information)
    frame={"tick":tick,"journal_hash":dataset.content_hash,"receipt_cutoff":len(dataset.records),
        "graphs":graphs,"relation_changes":changes,"trust_changes":trust_changes,"personal":personal,
        "speech_acts":observed["speech_acts"],"collectives":observed["collectives"],
        "organization_network":observed["organization_network"],
        "phenomena":phenomena,
        "institutional":offers,"institution_decisions":decisions,"public_context":observed["public_context"],
        "environment":observed["environment"],"population_transition":observed["population_transition"],
        "events":[{"record_id":r["record_id"],"kind":r["kind"],"receipt":r["ingest_seq"],
            "evidence_ref":r["source"]["evidence_ref"],"payload":r["payload"]}
            for r in records]}
    phenomena["state"]["organization_pair_contexts"]=_organization_pair_context(frame)
    if previous is not None:
        phenomena["transitions"]["organization_formations"]=_formation_contexts(history,frame)
        phenomena["transitions"]["organization_activity_feedback"]=_activity_feedback(previous,frame)
        phenomena["transitions"]["organization_pair_changes"]=_organization_pair_changes(previous,frame)
        phenomena["transitions"]["norm_conduct_feedback"]=_norm_conduct_feedback(dataset,history,frame)
    alternatives,alternative_changes=_norm_alternatives(frame,previous)
    phenomena["state"]["norm_alternatives"]=alternatives
    if previous is not None:
        phenomena["transitions"]["norm_alternative_changes"]=alternative_changes
    institutions,institution_changes=_norm_institutionalizations(dataset,frame,previous)
    phenomena["state"]["norm_institutionalizations"]=institutions
    if previous is not None:
        phenomena["transitions"]["norm_institutionalization_changes"]=institution_changes
    diffusion,diffusion_changes=_norm_organization_diffusion(frame,previous)
    phenomena["state"]["norm_organization_diffusion"]=diffusion
    if previous is not None:
        phenomena["transitions"]["norm_organization_diffusion_changes"]=diffusion_changes
    structures,structure_changes=_organization_structure(frame,previous)
    phenomena["state"]["organization_structure"]=structures
    if previous is not None:
        phenomena["transitions"]["organization_structure_changes"]=structure_changes
        phenomena["transitions"]["cross_layer_evolution"]=_cross_layer_evolution(frame)
    return frame


def _validate_round_evidence(round_,frame,previous):
    if (type(round_) is not dict or set(round_)!={"tick","journal_hash","decision_audit",
            "inference_traces","population_decision","round_evidence_hash"} or
            round_["tick"]!=frame["tick"] or round_["journal_hash"]!=frame["journal_hash"] or
            round_["round_evidence_hash"]!=content_hash({k:v for k,v in round_.items() if k!="round_evidence_hash"})):
        raise ValueError("checkpoint round evidence does not match its journal anchor")
    audit=round_["decision_audit"]
    if (type(audit) is not dict or audit.get("tick")!=frame["tick"] or
            audit.get("previous_journal_hash")!=previous or audit.get("journal_hash")!=frame["journal_hash"] or
            audit.get("decision_hash")!=content_hash({k:v for k,v in audit.items()
                if k not in {"decision_hash","journal_hash"}}) or
            any(e["evidence_ref"]!=audit["decision_hash"] for e in frame["events"])):
        raise ValueError("checkpoint decision audit does not bind committed events")


class SocietyObserver:
    """Caller-driven append-only observation; catch up only newly closed ticks."""
    def __init__(self):
        self._dataset=None
        self._frames=[]
        self._replay=society.SocietyReplay()

    def refresh(self,dataset):
        if (not isinstance(dataset,EventDataset) or dataset.origin!="simulation_export" or
                dataset.source_revision!=society.REVISION or dataset.clock["kind"]!="ticks"):
            raise ValueError("society observer requires an admitted current fictional society journal")
        records=dataset.records
        if not records:
            raise ValueError("society observer requires initialized actors")
        prior_count=0
        if self._dataset is not None:
            prior_count=self._dataset._receipt_count
            if not dataset._extends(self._dataset):
                raise ValueError("previously observed journal prefix cannot change")
        # A future tick cannot retroactively change the already exposed frame.
        expected=len(self._frames)
        additions=[]
        replay=self._replay.fork()
        cutoff=prior_count
        prefix=self._dataset
        if prefix is None and records[-1]["occurred_at"]!=0:
            prefix=EventDataset.from_mapping({**dataset._header(),"records":[]})
        for tick,items in groupby(records[prior_count:],key=lambda r:r["occurred_at"]):
            batch=list(items)
            if tick!=expected or tick>=MAX_TICKS:
                raise ValueError("society observer requires consecutive closed ticks within the replay budget")
            if any(r["operation"]!="assert" or r["supersedes"] is not None for r in batch):
                raise ValueError("fictional society rounds require append-only realized assertions")
            cutoff+=len(batch)
            # Catch-up builds each intermediate prefix from the preceding
            # admitted prefix, rather than revalidating every historical receipt.
            prefix=dataset if cutoff==len(records) else prefix._extend_receipts(batch)
            additions.append(_frame(prefix,tick,batch,self._frames+additions,replay))
            expected+=1
        # Publish only after all newly supplied rounds have materialized.
        self._frames.extend(additions)
        self._dataset=dataset
        self._replay=replay
        result={"schema":SCHEMA,"profile":"PRIVATE_FICTIONAL_SOCIETY_OBSERVATION",
            "dataset_id":dataset.dataset_id,"journal_hash":dataset.content_hash,
            "frames":self._frames,"message_bodies_exported":False,
            "future_prediction":False,"causal_effect_identified":False}
        result["report_hash"]=content_hash(result)
        return deepcopy(result)

    def personal_decision(self,dataset,round_evidence,*,actor):
        """Inspect one private decision against its committed public receipts."""
        tick=round_evidence.get("tick") if type(round_evidence) is dict else None
        if type(tick) is not int or not 0<tick<MAX_TICKS:
            raise ValueError("personal decision requires a committed positive tick")
        if self._dataset is not dataset:
            self.refresh(dataset)
        if tick>=len(self._frames):
            raise ValueError("personal decision tick is outside the committed journal")
        frame=self._frames[tick]
        _validate_round_evidence(round_evidence,frame,self._frames[tick-1]["journal_hash"])
        audit=round_evidence["decision_audit"]
        if audit["kind"]!="decisions" or actor not in audit["decisions"]:
            raise ValueError("actor has no personal decision at the specified tick")
        proposal=audit["decisions"][actor]
        trace=next((t for t in round_evidence["inference_traces"] if
            t.get("role")=="personal" and t.get("subject")==actor and t.get("tick")==tick),None)
        activity=next((a for a in audit["activities"] if a["activity"]==proposal["activity"]),None)
        attendance=None
        if activity is not None:
            receipt=next(e for e in frame["events"] if e["kind"]=="participation.observed"
                and e["payload"]["actor"]==actor and e["payload"]["activity"]==activity["activity"])
            attendance={"activity":activity["activity"],"activity_type":activity["activity_type"],
                "status":receipt["payload"]["status"],"record_id":receipt["record_id"],
                "denial_reason":next((d["reason"] for d in activity["denied"] if d["actor"]==actor),None)}
        return deepcopy({"schema":"sociolab.personal-decision-observation.v1",
            "dataset_id":dataset.dataset_id,"tick":tick,"actor":actor,
            "journal_hash":frame["journal_hash"],"round_evidence_hash":round_evidence["round_evidence_hash"],
            "inference":trace,"proposal":proposal,"attendance":attendance,
            "realized_collaborations":[pair for pair in audit["realized_collaborations"] if actor in pair],
            "blocked_messages":[m for m in audit["blocked_messages"] if m["sender"]==actor],
            "events":[e for e in frame["events"] if any(e["payload"].get(key)==actor
                for key in ("actor","source","target","proposer"))]})
