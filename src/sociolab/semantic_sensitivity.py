"""Retrospective synthetic sensitivity to two declared full-review alternatives.

Reuse exact independent-study replay and existing layer-specific NetworkX
analysis. Alternatives are hypothetical selected-expression views, never
admitted observations, inferred relationships, probabilities or causal effects.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from math import isfinite

import networkx as nx

from . import semantic_study as ss
from . import semantic_admission as ad
from .changes import _structure
from .communities import community_report, compare_communities
from .events import parse_time
from .semantic_actions import ACTIONS
from .semantic_llm import _digest
from .semantic_multilayer_structure import _ids, _cohort, _expression_graph, _topic_profile, _centrality
from .semantic_observations import _dataset_binding, _interaction_key

PLAN = "sociolab.review-sensitivity-plan.v1"
RESULT = "sociolab.review-network-sensitivity.v1"
UTC = {"kind":"utc"}
SCENARIOS = ("review_a","review_b")
LAYERS = ("PERSON_PERSON","PERSON_TOPIC")


def _settings(value):
    ss._fields(value,"actors actions seed resolution max_nodes max_edges","sensitivity settings")
    settings=deepcopy(value)
    settings["actors"]=_ids(value["actors"],"fixed actors")
    settings["actions"]=_ids(value["actions"],"selected actions")
    if not 2<=len(settings["actors"])<=200:
        raise ValueError("sensitivity cohort requires 2 to 200 people")
    if not set(settings["actions"])<=set(ACTIONS):
        raise ValueError("unknown sensitivity action")
    if type(value["seed"]) is not int or value["seed"]<0:
        raise ValueError("nonnegative integer seed required")
    if type(value["resolution"]) not in (int,float) or not isfinite(value["resolution"]) or value["resolution"]<=0:
        raise ValueError("positive finite resolution required")
    if type(value["max_nodes"]) is not int or not 1<=value["max_nodes"]<=200:
        raise ValueError("invalid sensitivity node budget")
    if type(value["max_edges"]) is not int or not 0<=value["max_edges"]<=10000:
        raise ValueError("invalid sensitivity edge budget")
    return settings


def _windows(dataset,windows,as_of):
    if type(windows) is not list or not 2<=len(windows)<=32:
        raise ValueError("two to 32 source windows required")
    instant=parse_time(as_of,UTC)
    previous,duration=None,None
    ids=[]
    for slot in windows:
        ss._fields(slot,"wave_id start end","sensitivity window")
        ids.append(slot["wave_id"])
        start,end=(parse_time(slot[k],dataset.clock) for k in ("start","end"))
        if end<=start or (previous is not None and start!=previous):
            raise ValueError("contiguous positive sensitivity windows required")
        if duration is not None and end-start!=duration:
            raise ValueError("equal-duration sensitivity windows required")
        if dataset.clock["kind"]=="utc" and end>instant:
            raise ValueError("UTC sensitivity window exceeds analysis cutoff time")
        previous,duration=end,end-start
    _ids(ids,"sensitivity wave IDs")
    return deepcopy(windows)


def _prepare(dataset,cases,study_plan,review_bundles,*,as_of,windows,settings):
    binding=_dataset_binding(dataset)
    cutoff=len(dataset.records)
    instant=parse_time(as_of,UTC)
    if cutoff and parse_time(dataset.records[-1]["recorded_at"],UTC)>instant:
        raise ValueError("source journal unavailable at declared analysis time")
    settings=_settings(settings)
    windows=_windows(dataset,windows,as_of)
    _cohort(dataset,cutoff,settings["actors"])
    items=ss._replay(cases,study_plan)
    if type(review_bundles) is not list or len(review_bundles)!=2:
        raise ValueError("two complete review bundles required")
    ordered=sorted(review_bundles,key=lambda b:b["method"]["id"])
    if [b["method"] for b in ordered]!=study_plan["reviewers"]:
        raise ValueError("distinct frozen review bundles required")
    references=[ss._read_reviews(cases,study_plan,items,b) for b in ordered]
    journal_records={r["record_id"]:r for r in dataset.records}
    assigned,seen,topic_catalog,person_catalog={},set(),{},{}
    for cid,(spec,case,_,_) in items.items():
        if case["dataset"].content_hash!=dataset.content_hash:
            raise ValueError("all test cases must use the same exact synthetic journal")
        context=case["context"]
        current=ad._rebind(dataset,context,case["original_bytes"],cutoff)
        if current["entries"]!=context["entries"] or current["conversation"]!=context["conversation"]:
            raise ValueError("stale context at sensitivity analysis prefix")
        _cohort(dataset,cutoff,list(case["people"]))
        for key,description in case["people"].items():
            if person_catalog.setdefault(key,description)!=description:
                raise ValueError("inconsistent person catalog across sensitivity cases")
        for key,description in case["topics"].items():
            value=(description,case["topic_families"][key])
            if topic_catalog.setdefault(key,value)!=value:
                raise ValueError("inconsistent topic catalog across sensitivity cases")
        target=context["entries"][-1]
        source_key=tuple(_interaction_key(journal_records[target["interaction_record_id"]]))
        if source_key in seen:
            raise ValueError("duplicate source interaction fact in sensitivity study")
        seen.add(source_key)
        at=parse_time(target["occurred_at"],dataset.clock)
        slots=[slot["wave_id"] for slot in windows
            if parse_time(slot["start"],dataset.clock)<=at<parse_time(slot["end"],dataset.clock)]
        if len(slots)!=1:
            raise ValueError("every test target must belong to exactly one planned window")
        assigned[cid]=slots[0]
    plan={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "study_plan_hash":study_plan["plan_hash"],"review_bundle_hashes":[b["bundle_hash"] for b in ordered],
        "scenario_order":list(SCENARIOS),"dataset":binding,
        "journal_cutoff":cutoff,"journal_prefix_hash":dataset.content_hash,"as_of":as_of,
        "windows":windows,"settings":settings,"test_case_assignment_hash":_digest(assigned),
        "case_count":len(items),
        "scope_policy":"BOTH_REVIEWERS_RESOLVED_COMMON_CASES_ONLY",
        "event_policy":"DIRECT_AFFIRMED_ASSERTED_RESOLVED_NON_SELF_SELECTED_ACTIONS",
        "time_policy":"RETROSPECTIVE_COMMON_SOURCE_PREFIX_NOT_HISTORICAL_ISSUANCE",
        "scenario_policy":"TWO_INTACT_REVIEW_BUNDLES_NO_CARTESIAN_COMBINATIONS_OR_PROBABILITIES",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan,items,references,assigned


def freeze_review_sensitivity(dataset,cases,study_plan,review_bundles,*,as_of,windows,settings):
    """Freeze a retrospective alternative-analysis plan after reference review."""
    plan,_,_,_=_prepare(dataset,cases,study_plan,review_bundles,
        as_of=as_of,windows=windows,settings=settings)
    return plan


def _project(items,refs,scope,settings):
    events,excluded,grouped=[],Counter(),defaultdict(list)
    actors=set(settings["actors"])
    for cid in scope:
        case=items[cid][1]
        target=case["context"]["entries"][-1]
        for action in refs[cid]["actions"]:
            disposition=ad._eligibility(action,target["actor"])
            if disposition!="REVIEWED_DIRECT_EXPRESSION_CANDIDATE":
                excluded[disposition]+=1
                continue
            if action["action"] not in settings["actions"]:
                excluded["ACTION_OUTSIDE_SELECTED_SCOPE"]+=1
                continue
            subject=action["subject"]
            if action["actor_id"] not in actors or (subject["kind"]=="person" and subject["id"] not in actors):
                excluded["OUTSIDE_FIXED_COHORT"]+=1
                continue
            layer="PERSON_PERSON" if subject["kind"]=="person" else "PERSON_TOPIC"
            event_id=_digest([cid,action])
            events.append({"event_id":event_id,"case_id":cid,"occurred_at":target["occurred_at"],
                "layer":layer,"actor_id":action["actor_id"],"action":action["action"],
                "subject":subject,"topic_id":action["topic_id"],"evidence":action["evidence"]})
            grouped[(layer,action["actor_id"],subject["id"],action["action"])].append(event_id)
    edges=[{"layer":layer,"source":{"kind":"person","id":actor},
        "target":{"kind":"person" if layer=="PERSON_PERSON" else "topic","id":target},
        "action":action,"event_count":len(ids),"event_ids":sorted(ids)}
        for (layer,actor,target,action),ids in sorted(grouped.items())]
    return {"expression":{"events":sorted(events,key=lambda e:e["event_id"]),"edges":edges},
        "excluded_candidate_counts":dict(sorted(excluded.items()))}


def _top(values):
    maximum=max(values.values())
    # An edgeless graph does not designate every actor a key person.
    return sorted(a for a,value in values.items() if value==maximum) if maximum>0 else []


def _features(frame,settings,has_scope):
    actors=settings["actors"]
    result={}
    for action in settings["actions"]:
        graph,ids,_=_expression_graph(frame,actors,action)
        topic=_topic_profile(frame,actors,action)
        if not has_scope:
            result[action]={"status":"NO_COMPARABLE_CASES","person_person":None,"person_topic":None}
            continue
        base={"edge_count":graph.number_of_edges(),"expression_count":len(ids)}
        if len(graph)>settings["max_nodes"] or graph.number_of_edges()>settings["max_edges"]:
            base.update(status="NOT_RUN_STRUCTURE_BUDGET_EXCEEDED",structure=None,
                communities=None,centrality=None,key_persons=None)
        else:
            centrality=_centrality(graph)
            base.update(status="OK",structure=_structure(graph),
                communities=community_report(graph,algorithm="louvain",seed=settings["seed"],
                    resolution=settings["resolution"],weight="strength"),
                centrality=centrality,
                key_persons={metric:_top({a:r[metric] for a,r in centrality.items()})
                    for metric in ("in_expression_count","out_expression_count","unweighted_betweenness")})
        result[action]={"status":"OK","person_person":base,"person_topic":topic}
    return result


def _weights(frame):
    return {(e["layer"],e["action"],e["source"]["id"],e["target"]["id"]):e["event_count"]
        for e in frame["expression"]["edges"]}


def _range(values):
    return {"minimum":min(values),"maximum":max(values)}


def _edge_comparison(a,b):
    left,right=_weights(a),_weights(b)
    rows=[]
    for key in sorted(set(left)|set(right)):
        first,second=left.get(key,0),right.get(key,0)
        layer,action,actor,target=key
        rows.append({"layer":layer,"action":action,"actor":actor,"target":target,
            "review_a_count":first,"review_b_count":second,"count_range":_range([first,second]),
            "presence":"BOTH_SCENARIOS" if first and second else "ONE_SCENARIO_ONLY"})
    return rows


def _community_pairs(groups):
    from itertools import combinations
    return {tuple(pair) for group in groups for pair in combinations(sorted(group),2)}


def _compare_features(a,b,settings):
    result={}
    for action in settings["actions"]:
        x,y=a[action],b[action]
        if x["status"]!="OK" or y["status"]!="OK":
            result[action]={"status":"NO_COMPARABLE_CASES","person_person":None,"person_topic":None}
            continue
        p,q=x["person_person"],y["person_person"]
        counts={"edge_count_range":_range([p["edge_count"],q["edge_count"]]),
            "expression_count_range":_range([p["expression_count"],q["expression_count"]])}
        topic={actor:{metric:_range([x["person_topic"]["person_counts"][actor][metric],
            y["person_topic"]["person_counts"][actor][metric]])
            for metric in ("distinct_selected_topics","selected_expression_count")}
            for actor in settings["actors"]}
        if p["status"]==q["status"]=="OK":
            c,d=p["communities"],q["communities"]
            pairs1,pairs2=(_community_pairs(r["communities"]) for r in (c,d))
            counts.update(status="OK",
                same_partition={frozenset(g) for g in c["communities"]}=={frozenset(g) for g in d["communities"]},
                community_count_range=_range([c["community_count"],d["community_count"]]),
                changed_comembership_pair_count=len(pairs1^pairs2),
                centrality_ranges={actor:{k:_range([p["centrality"][actor][k],q["centrality"][actor][k]])
                    for k in p["centrality"][actor]} for actor in settings["actors"]},
                key_person_stability={k:{"review_a":p["key_persons"][k],"review_b":q["key_persons"][k],
                    "same_top_set":p["key_persons"][k]==q["key_persons"][k]} for k in p["key_persons"]})
        else:
            counts.update(status="NOT_RUN_STRUCTURE_BUDGET_EXCEEDED",same_partition=None,
                community_count_range=None,changed_comembership_pair_count=None,
                centrality_ranges=None,key_person_stability=None)
        result[action]={"status":"OK","person_person":counts,"person_topic_count_ranges":topic,
            "person_topic_projection":"NOT_REQUESTED"}
    return result


def _direction(value):
    return "INCREASE" if value>0 else "DECREASE" if value<0 else "UNCHANGED"


def _delta(a,b):
    return b-a


def _change(left,right,settings):
    if left["common_case_count"]==0 or right["common_case_count"]==0:
        return {"from":left["wave_id"],"to":right["wave_id"],"status":"NOT_RUN_NO_COMPARABLE_CASES",
            "actions":None,"typed_edge_changes":None}
    results={}
    before=[left["scenarios"][s]["features"] for s in SCENARIOS]
    after=[right["scenarios"][s]["features"] for s in SCENARIOS]
    for action in settings["actions"]:
        p=[f[action]["person_person"] for f in before]
        q=[f[action]["person_person"] for f in after]
        # Compare direction across coherent scenarios, not independent extrema.
        row={}
        for metric in ("edge_count","expression_count"):
            deltas=[_delta(a[metric],b[metric]) for a,b in zip(p,q)]
            row[metric]={"scenario_deltas":dict(zip(SCENARIOS,deltas)),"delta_range":_range(deltas),
                "same_direction":_direction(deltas[0])==_direction(deltas[1])}
        topic_deltas={}
        for actor in settings["actors"]:
            vals=[after[i][action]["person_topic"]["person_counts"][actor]["selected_expression_count"]-
                before[i][action]["person_topic"]["person_counts"][actor]["selected_expression_count"]
                for i in range(2)]
            topic_deltas[actor]={"scenario_deltas":dict(zip(SCENARIOS,vals)),
                "delta_range":_range(vals),"same_direction":_direction(vals[0])==_direction(vals[1])}
        row["person_topic_expression_count_changes"]=topic_deltas
        if all(v["status"]=="OK" for v in p+q):
            row["community_lineage"]={s:compare_communities(p[i]["communities"]["communities"],
                q[i]["communities"]["communities"],observable=settings["actors"]) for i,s in enumerate(SCENARIOS)}
            row["centrality_delta_ranges"]={actor:{metric:_range([
                q[i]["centrality"][actor][metric]-p[i]["centrality"][actor][metric] for i in range(2)])
                for metric in p[0]["centrality"][actor]} for actor in settings["actors"]}
            row["structure_status"]="OK"
        else:
            row.update(community_lineage=None,centrality_delta_ranges=None,
                structure_status="NOT_RUN_STRUCTURE_BUDGET_EXCEEDED")
        results[action]=row
    weight_pairs=[(_weights(left["scenarios"][s]),_weights(right["scenarios"][s])) for s in SCENARIOS]
    keys=set().union(*(set(x)|set(y) for x,y in weight_pairs))
    changes=[]
    for layer,action,actor,target in sorted(keys):
        key=(layer,action,actor,target)
        ds=[y.get(key,0)-x.get(key,0) for x,y in weight_pairs]
        changes.append({"layer":layer,"action":action,"actor":actor,"target":target,
            "scenario_deltas":dict(zip(SCENARIOS,ds)),"delta_range":_range(ds),
            "same_direction":_direction(ds[0])==_direction(ds[1])})
    return {"from":left["wave_id"],"to":right["wave_id"],"status":"OK",
        "actions":results,"typed_edge_changes":changes}


def evaluate_review_sensitivity(dataset,cases,study_plan,review_bundles,plan):
    """Replay exact plan, keep alternatives separate, and compare their changes."""
    ad._checked_digest(plan,"plan_hash")
    rebuilt,items,refs,assigned=_prepare(dataset,cases,study_plan,review_bundles,
        as_of=plan["as_of"],windows=plan["windows"],settings=plan["settings"])
    if rebuilt!=plan:
        raise ValueError("sensitivity plan does not replay exactly")
    settings=plan["settings"]
    waves=[]
    for slot in plan["windows"]:
        selected=[cid for cid,wid in assigned.items() if wid==slot["wave_id"]]
        common,withheld=[],[]
        for cid in selected:
            if any(reference[cid]["status"]=="UNRESOLVED" for reference in refs):
                withheld.append(cid)
            else:
                common.append(cid)
        scenarios={}
        for name,reference in zip(SCENARIOS,refs):
            frame=_project(items,reference,common,settings)
            frame["features"]=_features(frame,settings,bool(common))
            scenarios[name]=frame
        a,b=(scenarios[name] for name in SCENARIOS)
        waves.append({"wave_id":slot["wave_id"],"window":deepcopy(slot),
            "planned_case_count":len(selected),"common_case_count":len(common),
            "withheld_unresolved_case_count":len(withheld),"common_case_ids":common,
            "withheld_case_ids":withheld,"status":"OK" if common else "NO_COMPARABLE_CASES",
            "scenarios":scenarios,"typed_edge_comparison":_edge_comparison(a,b) if common else None,
            "sensitivity":_compare_features(a["features"],b["features"],settings)})
    result={"schema":RESULT,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "study_plan_hash":study_plan["plan_hash"],"journal_prefix_hash":plan["journal_prefix_hash"],
        "review_bundle_hashes":plan["review_bundle_hashes"],"fixed_cohort":settings["actors"],
        "waves":waves,"adjacent_wave_changes":[_change(a,b,settings) for a,b in zip(waves,waves[1:])],
        "interpretation":"DESCRIPTIVE_ALTERNATIVE_SELECTED_EXPRESSION_SCENARIOS",
        "range_meaning":"MIN_MAX_OVER_TWO_DECLARED_ALTERNATIVES_NOT_STATISTICAL_BOUNDS",
        "population_coverage_established":False,"probabilities_assigned":False,
        "review_independence_attested":False,"contains_private_identifiers":True,
        "raw_records_exported":False,"qualification_status":"NOT_ESTABLISHED",
        "observation_status":"NOT_ADMITTED","semantic_annotation_created":False,
        "network_mutated":False,"causal_effect_identified":False,"future_prediction":False}
    result["result_hash"]=_digest(result)
    return result
