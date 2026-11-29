"""Frozen, receipt-bound longitudinal panel for synthetic semantic research."""
from copy import deepcopy
from math import isfinite

import networkx as nx

from .changes import _project_graph
from .communities import community_report
from .events import parse_time
from .semantic_actions import ACTIONS
from .semantic_llm import _digest
from .semantic_multilayer import build_multilayer_frame, _check_availability
from .semantic_multilayer_structure import (_ids, _cohort, _expression_graph,
    _topic_profile, _centrality)
from .semantic_observations import _dataset_binding, _check_prefixes
from .snapshots import materialize_snapshot

PLAN_SCHEMA = "sociolab.semantic-panel-plan.v1"
PANEL_SCHEMA = "sociolab.semantic-longitudinal-panel.v1"
UTC = {"kind": "utc"}


def _exact_fields(value, fields, what):
    if type(value) is not dict or set(value) != set(fields.split()):
        raise ValueError("invalid " + what + " fields")


def _settings(value):
    _exact_fields(value, "actors actions population roles affiliation_projection max_pairs seed resolution max_nodes max_edges",
        "panel settings")
    settings = deepcopy(value)
    settings["actors"] = _ids(value["actors"], "fixed cohort")
    settings["actions"] = _ids(value["actions"], "expression actions")
    settings["roles"] = _ids(value["roles"], "attendance roles", nonempty=False)
    _ids([value["population"]], "population")
    if not set(settings["actions"]) <= set(ACTIONS):
        raise ValueError("unknown panel action")
    if value["affiliation_projection"] not in ("none", "count", "newman"):
        raise ValueError("unknown affiliation projection")
    for field in ("seed", "max_pairs", "max_edges"):
        if type(value[field]) is not int or value[field] < 0:
            raise ValueError("invalid nonnegative " + field)
    if type(value["max_nodes"]) is not int or value["max_nodes"] < 1:
        raise ValueError("invalid node budget")
    if (type(value["resolution"]) not in (int, float) or
            not isfinite(value["resolution"]) or value["resolution"] <= 0):
        raise ValueError("invalid resolution")
    return settings


def _schedule(dataset, schedule, registered_at):
    if type(schedule) is not list or not 2 <= len(schedule) <= 32:
        raise ValueError("panel needs 2 to 32 scheduled waves")
    registration = parse_time(registered_at, UTC)
    previous_end, previous_receipt, duration = None, None, None
    ids = []
    for wave in schedule:
        _exact_fields(wave, "wave_id start end as_of", "wave")
        ids.append(wave["wave_id"])
        start, end = (parse_time(wave[k], dataset.clock) for k in ("start", "end"))
        receipt = parse_time(wave["as_of"], UTC)
        if end <= start or (previous_end is not None and start < previous_end):
            raise ValueError("panel requires ordered nonoverlapping positive windows")
        if duration is not None and end - start != duration:
            raise ValueError("panel requires equal-duration windows")
        if receipt < registration or (previous_receipt is not None and receipt <= previous_receipt):
            raise ValueError("wave availability must follow registration and strictly increase")
        if dataset.clock["kind"] == "utc" and end > receipt:
            raise ValueError("UTC window must end no later than its availability")
        previous_end, previous_receipt, duration = end, receipt, end - start
    _ids(ids, "scheduled wave IDs")
    return deepcopy(schedule)


def _registration(dataset, store, journal_cutoff, observation_cutoff, registered_at):
    _check_availability(dataset, store, journal_cutoff, observation_cutoff, registered_at)
    records, journal_hash = _check_prefixes(dataset, store, journal_cutoff, observation_cutoff)
    prefix = store.to_dict()
    prefix["records"] = list(records)
    prefix.pop("store_hash")
    return {"registered_at": registered_at, "journal_cutoff": journal_cutoff,
        "observation_cutoff": observation_cutoff, "journal_prefix_hash": journal_hash,
        "observation_prefix_hash": _digest(prefix)}


def _make_plan(dataset, store, *, registered_at, journal_cutoff, observation_cutoff, schedule, settings):
    binding = _dataset_binding(dataset)
    settings = _settings(settings)
    schedule = _schedule(dataset, schedule, registered_at)
    registration = _registration(dataset, store, journal_cutoff, observation_cutoff, registered_at)
    _cohort(dataset, journal_cutoff, settings["actors"])
    plan = {"schema": PLAN_SCHEMA, "profile": "SYNTHETIC_RESEARCH_ONLY",
        "dataset": binding, "registration": registration, "schedule": schedule,
        "settings": settings, "qualification_status": "NOT_ESTABLISHED",
        "registration_authority": "CALLER_DECLARED_NOT_EXTERNALLY_ATTESTED"}
    plan["plan_hash"] = _digest(plan)
    return plan


def freeze_semantic_panel(dataset, store, *, registered_at, schedule, settings):
    """Freeze a schedule against the exact supplied registration prefixes."""
    return _make_plan(dataset, store, registered_at=registered_at,
        journal_cutoff=len(dataset.records), observation_cutoff=len(store.records),
        schedule=schedule, settings=settings)


def _verify_plan(dataset, store, plan):
    if type(plan) is not dict or plan.get("schema") != PLAN_SCHEMA:
        raise ValueError("unsupported panel plan")
    if plan.get("plan_hash") != _digest({k: v for k, v in plan.items() if k != "plan_hash"}):
        raise ValueError("panel plan digest mismatch")
    reg = plan["registration"]
    rebuilt = _make_plan(dataset, store, registered_at=reg["registered_at"],
        journal_cutoff=reg["journal_cutoff"], observation_cutoff=reg["observation_cutoff"],
        schedule=plan["schedule"], settings=plan["settings"])
    if rebuilt != plan:
        raise ValueError("panel registration does not replay exactly")


def _within_budget(graph, settings):
    return len(graph) <= settings["max_nodes"] and graph.number_of_edges() <= settings["max_edges"]


def _degree_counts(graph, actors):
    return {a: {"in_neighbors": graph.in_degree(a), "out_neighbors": graph.out_degree(a),
        "in_expression_count": graph.in_degree(a, weight="strength"),
        "out_expression_count": graph.out_degree(a, weight="strength"),
        "unweighted_betweenness": None} for a in actors}


def _features(frame, settings):
    actors = settings["actors"]
    rows = {a: {"actor_id": a, "expression_actions": {}} for a in actors}
    expression, attendance = {}, frame["participation"]
    for action in settings["actions"]:
        graph, selected, excluded = _expression_graph(frame, actors, action)
        topic = _topic_profile(frame, actors, action)
        if _within_budget(graph, settings):
            counts = _centrality(graph)
            communities = community_report(graph, algorithm="louvain", seed=settings["seed"],
                resolution=settings["resolution"], weight="strength")
            status = "OK"
        else:
            counts, communities = _degree_counts(graph, actors), None
            status = "NOT_RUN_STRUCTURE_BUDGET_EXCEEDED"
        expression[action] = {"structure_status": status, "communities": communities,
            "person_person_event_ids": selected, "outside_cohort_event_ids": excluded,
            "person_topic": topic, "coverage": "SELECTED_CANDIDATES_NOT_POPULATION_COMPLETE"}
        for actor in actors:
            rows[actor]["expression_actions"][action] = {
                "person_person": counts[actor], "person_topic": topic["person_counts"][actor]}

    native = set(attendance["persons"])
    complete = attendance["coverage"]["complete"]
    incidences = {a: [] for a in actors}
    for edge in attendance["edges"]:
        if edge["source"] in incidences:
            incidences[edge["source"]].append(edge)
    projected, centrality, communities = None, None, None
    if not complete:
        status = "NOT_RUN_INCOMPLETE_PARTICIPATION_COVERAGE"
    elif settings["affiliation_projection"] == "none":
        status = "NOT_RUN_PROJECTION_NOT_REQUESTED"
    else:
        graph = _project_graph(frame["affiliation"])
        if _within_budget(graph, settings):
            projected = graph
            centrality = nx.betweenness_centrality(graph, normalized=True, weight=None)
            communities = community_report(graph, algorithm="louvain", seed=settings["seed"],
                resolution=settings["resolution"], weight="strength")
            status = "OK"
        else:
            status = "NOT_RUN_STRUCTURE_BUDGET_EXCEEDED"
    for actor in actors:
        eligible = actor in native
        evidence = sorted({e for edge in incidences[actor] for e in edge["evidence"]})
        rows[actor]["attendance"] = {
            "scope": "OUTSIDE_NATIVE_ELIGIBLE_SCOPE" if not eligible else
                "COMPLETE_DECLARED_VIEW" if complete else "INCOMPLETE_DECLARED_COVERAGE",
            "selected_incidence_count": len(incidences[actor]) if eligible else None,
            "complete_view_incidence_count": len(incidences[actor]) if eligible and complete else None,
            "evidence": evidence,
            "coattendance_neighbors": projected.degree(actor) if projected is not None and actor in projected else None,
            "coattendance_weight": projected.degree(actor, weight="strength")
                if projected is not None and actor in projected else None,
            "coattendance_unweighted_betweenness": centrality[actor]
                if centrality is not None and actor in centrality else None}
    return {"rows": [rows[a] for a in actors], "expression": expression,
        "attendance": {"native_persons": sorted(native), "coverage": attendance["coverage"],
            "projection": settings["affiliation_projection"], "structure_status": status,
            "communities": communities}}


def _materialize(dataset, store, plan, receipts, *, cache=None):
    _verify_plan(dataset, store, plan)
    if type(receipts) is not list or len(receipts) > len(plan["schedule"]):
        raise ValueError("invalid issued wave sequence")
    settings, reg = plan["settings"], plan["registration"]
    previous = (reg["journal_cutoff"], reg["observation_cutoff"])
    waves = []
    journal,sidecar=dataset.to_dict(),store.to_dict()
    for slot, receipt in zip(plan["schedule"], receipts):
        _exact_fields(receipt, "wave_id journal_cutoff observation_cutoff activity_links", "wave receipt")
        k, s = receipt["journal_cutoff"], receipt["observation_cutoff"]
        if receipt["wave_id"] != slot["wave_id"]:
            raise ValueError("waves must be issued in frozen order without gaps")
        if (type(k) is not int or type(s) is not int or not previous[0]<=k<=len(journal["records"]) or
                not previous[1]<=s<=len(sidecar["records"])):
            raise ValueError("wave receipt prefixes must be nondecreasing")
        def compute_wave():
            frame = build_multilayer_frame(dataset, store, journal_cutoff=k, observation_cutoff=s,
                as_of=slot["as_of"], start=slot["start"], end=slot["end"],
                population=settings["population"], roles=settings["roles"],
                activity_links=receipt["activity_links"], affiliation_projection=settings["affiliation_projection"],
                max_pairs=settings["max_pairs"])
            _cohort(dataset, k, settings["actors"])
            wave = {"wave_id": slot["wave_id"], "window": frame["window"], "as_of": slot["as_of"],
                "journal_cutoff": k, "observation_cutoff": s, "frame_hash": frame["frame_hash"],
                "journal_prefix_hash": frame["expression"]["journal_prefix_hash"],
                "observation_prefix_hash": frame["expression"]["observation_prefix_hash"],
                "activity_link_plan_hash": frame["activity_link_plan_hash"],
                "activity_context_links": frame["activity_context_links"],
                "withheld_activity_links": frame["withheld_activity_links"],
                "features": _features(frame, settings)}
            wave["wave_hash"] = _digest(wave)
            return wave
        if cache is None:
            wave=compute_wave()
        else:
            # Hash the actual supplied prefixes, not caller-supplied wave hashes.
            signature=(plan["plan_hash"],receipt,
                _digest({**journal,"records":journal["records"][:k]}),
                _digest({**{a:v for a,v in sidecar.items() if a!="store_hash"},
                    "records":sidecar["records"][:s]}))
            wave=cache.remember(("semantic_panel_wave",slot["wave_id"]),signature,compute_wave)
        waves.append(wave)
        previous = (k, s)
    result = {"schema": PANEL_SCHEMA, "profile": "SYNTHETIC_RESEARCH_ONLY",
        "plan_hash": plan["plan_hash"], "receipts": deepcopy(receipts), "waves": waves,
        "pending_wave_ids": [w["wave_id"] for w in plan["schedule"][len(waves):]],
        "qualification_status": "NOT_ESTABLISHED", "external_availability_attested": False,
        "future_prediction": False, "causal_effect_identified": False}
    result["panel_hash"] = _digest(result)
    return result


def start_semantic_panel(dataset, store, plan):
    return _materialize(dataset, store, plan, [])


def verify_semantic_panel(dataset, store, plan, panel, *, _cache=None):
    """Rebuild saved waves at their original cutoffs, even on extended journals."""
    if type(panel) is not dict or panel.get("schema") != PANEL_SCHEMA:
        raise ValueError("unsupported semantic panel")
    if panel.get("panel_hash") != _digest({k: v for k, v in panel.items() if k != "panel_hash"}):
        raise ValueError("semantic panel digest mismatch")
    rebuilt = _materialize(dataset, store, plan, panel["receipts"],cache=_cache)
    if rebuilt != panel:
        raise ValueError("semantic panel does not replay exactly")
    return rebuilt


def append_semantic_wave(dataset, store, plan, panel, *, wave_id, activity_links):
    """Append a wave using the entire supplied journal/store at its declared origin.

    Caller owns issuance and durable storage. An actual historical issuance is
    not proven by a supplied timestamp. Later receipts cannot revise an issued wave.
    """
    saved = verify_semantic_panel(dataset, store, plan, panel)
    if not saved["pending_wave_ids"] or wave_id != saved["pending_wave_ids"][0]:
        raise ValueError("next scheduled wave required")
    receipt = {"wave_id": wave_id, "journal_cutoff": len(dataset.records),
        "observation_cutoff": len(store.records), "activity_links": deepcopy(activity_links)}
    result = _materialize(dataset, store, plan, saved["receipts"] + [receipt])
    if result["waves"][:-1] != saved["waves"]:
        raise ValueError("issued wave revision is forbidden")
    return result


_DIRECTIONS=("decreased","same","increased")


def _change_directions(before,after):
    return [None if a is None or b is None else _DIRECTIONS[1+(b>a)-(b<a)]
        for a,b in zip(before,after)]


def _paired_direction_table(left,right,left_values,right_values):
    counts={x:{y:0 for y in _DIRECTIONS} for x in _DIRECTIONS}
    left_missing=right_missing=both_missing=0
    for a,b in zip(left_values,right_values):
        if a is None and b is None:
            both_missing+=1
        elif a is None:
            left_missing+=1
        elif b is None:
            right_missing+=1
        else:
            counts[a][b]+=1
    comparable=len(left_values)-left_missing-right_missing-both_missing
    return {"left":left,"right":right,
        "status":"COMPARABLE" if comparable else "NO_KNOWN_OVERLAP",
        "comparable_actors":comparable,"left_missing_only":left_missing,
        "right_missing_only":right_missing,"both_missing":both_missing,
        "direction_counts":counts}


def _aligned_source_layer_series(dataset,plan,saved,*,state_directions,cache=None):
    """Compute the public aggregate report and private fixed-cohort series once."""
    if (type(state_directions) is not dict or set(state_directions)!={"cooperation","trust"} or
            any(type(v) is not bool for v in state_directions.values())):
        raise ValueError("explicit cooperation and trust direction required")
    settings=plan["settings"]
    actors=settings["actors"]
    if len(actors)>1000:
        raise ValueError("aligned source cohort exceeds 1000 actors")
    population=settings["population"]
    network_layers=("cooperation","trust","communication","conflict")
    measures={layer:("observed_outgoing_positive_neighbors" if state_directions[layer]
        else "observed_undirected_positive_neighbors") for layer in ("cooperation","trust")}
    measures.update(communication="recorded_outgoing_utterance_reply_count",
        conflict="recorded_outgoing_source_coded_conflict_count",
        attendance="complete_declared_activity_incidence_count")
    for action in settings["actions"]:
        measures["expression_person:"+action]="selected_outgoing_person_expression_count"
        measures["expression_topic:"+action]="selected_outgoing_topic_expression_count"
    waves,periods,series=[],[],[]
    prior=None
    for wave in saved["waves"]:
        def compute_source_wave():
            start,end=wave["window"]["start"],wave["window"]["end"]
            duration=parse_time(end,dataset.clock)-parse_time(start,dataset.clock)
            k=wave["journal_cutoff"]
            values,source={},{}
            full_window=False
            for layer in network_layers:
                state=layer in state_directions
                view={"schema":"sociolab.view.v1","population":population,"layer":layer,
                    "mode":"state" if state else "events",
                    "directed":state_directions[layer] if state else True}
                if state:
                    view["at"]=start
                else:
                    view.update(start=start,end=end,actions=["utterance","reply"] if
                        layer=="communication" else ["conflict"])
                snapshot=materialize_snapshot(dataset,view,k).to_dict()
                roster=snapshot["persons"]==actors
                full=roster and (state or all(snapshot["population"]["exposure"][a]==duration for a in actors))
                if layer=="communication":
                    full_window=full
                status=("COHORT_OR_EXPOSURE_MISMATCH" if not full else
                    "INCOMPLETE_DECLARED_COVERAGE" if not snapshot["coverage"]["complete"] else
                    "COMPLETE_DECLARED_VIEW")
                counts={a:0 for a in actors}
                if status=="COMPLETE_DECLARED_VIEW":
                    for edge in snapshot["edges"]:
                        counts[edge["source"]]+=1 if state else edge["strength"]
                        if state and not state_directions[layer]:
                            counts[edge["target"]]+=1
                    values[layer]=[counts[a] for a in actors]
                else:
                    values[layer]=[None]*len(actors)
                source[layer]={"status":status,"snapshot_hash":snapshot["content_hash"],
                    "policy_hash":snapshot["policy_hash"],"native_eligible_count":len(snapshot["persons"]),
                    "declared_coverage_complete":snapshot["coverage"]["complete"]}
            features=wave["features"]
            rows=features["rows"]
            attendance=features["attendance"]
            attendance_ready=(full_window and attendance["native_persons"]==actors and
                attendance["coverage"]["complete"])
            values["attendance"]=[row["attendance"]["complete_view_incidence_count"]
                if attendance_ready else None for row in rows]
            source["attendance"]={"status":"COMPLETE_DECLARED_VIEW" if attendance_ready else
                "COHORT_EXPOSURE_OR_COVERAGE_UNAVAILABLE","frame_hash":wave["frame_hash"],
                "native_eligible_count":len(attendance["native_persons"]),
                "declared_coverage_complete":attendance["coverage"]["complete"]}
            for action in settings["actions"]:
                for target,field,key in (("person","person_person","out_expression_count"),
                        ("topic","person_topic","selected_expression_count")):
                    name="expression_"+target+":"+action
                    values[name]=[row["expression_actions"][action][field][key]
                        if full_window else None for row in rows]
                    source[name]={"status":"SELECTED_CANDIDATES_ONLY" if full_window else
                        "COHORT_OR_EXPOSURE_MISMATCH","frame_hash":wave["frame_hash"],
                        "population_measurement_complete":False}
            summary={"wave_id":wave["wave_id"],"window":deepcopy(wave["window"]),
                "as_of":wave["as_of"],"wave_hash":wave["wave_hash"],"journal_cutoff":k,
                "observation_cutoff":wave["observation_cutoff"],
                "measurements":{name:{**source[name],"unit":unit,
                    "known_actors":sum(x is not None for x in values[name]),
                    "selected_total":sum(x for x in values[name] if x is not None)
                        if any(x is not None for x in values[name]) else None}
                    for name,unit in measures.items()}}
            return summary,values
        signature=(plan["plan_hash"],wave["wave_hash"],state_directions)
        summary,values=compute_source_wave() if cache is None else cache.remember(
            ("aligned_source_wave",wave["wave_id"]),signature,compute_source_wave)
        waves.append(summary)
        start=wave["window"]["start"]
        if prior is not None:
            previous_wave,old=prior
            def compute_period():
                changes={name:_change_directions(old[name],values[name]) for name in measures}
                tables=[]
                names=list(measures)
                # Compare each source-network measurement with other distinct
                # layers; do not combine their strengths or units into one score.
                for i,left in enumerate(network_layers):
                    for right in names[i+1:]:
                        tables.append(_paired_direction_table(left,right,changes[left],changes[right]))
                return {"from_wave_id":previous_wave["wave_id"],
                    "to_wave_id":wave["wave_id"],
                    "contiguous_windows":previous_wave["window"]["end"]==start,
                    "tables":tables}
            signature=(plan["plan_hash"],previous_wave["wave_hash"],wave["wave_hash"],state_directions)
            periods.append(compute_period() if cache is None else cache.remember(
                ("aligned_source_period",previous_wave["wave_id"],wave["wave_id"]),signature,compute_period))
        series.append(values)
        prior=(wave,values)
    result={"schema":"sociolab.aligned-source-layer-analysis.v1","profile":"SYNTHETIC_RESEARCH_ONLY",
        "plan_hash":plan["plan_hash"],"panel_hash":saved["panel_hash"],
        "state_directions":dict(state_directions),"state_point":"WINDOW_START",
        "actor_count":len(actors),"waves":waves,"adjacent_changes":periods,
        "pending_wave_ids":saved["pending_wave_ids"],
        "expression_scope":"SELECTED_CANDIDATES_NOT_POPULATION_COMPLETE",
        "meaning":"PAIRED_SELECTED_ENDPOINT_AND_WINDOW_COUNT_DIRECTIONS_NOT_CAUSAL_OR_PREDICTIVE",
        "observations_admitted":False,"future_prediction":False,
        "causal_effect_identified":False,"public_release_safe":False}
    result["result_hash"]=_digest(result)
    return result,series


def analyze_aligned_source_layers(dataset,store,plan,panel,*,state_directions):
    """Describe distinct source measurements at verified saved wave prefixes."""
    saved=verify_semantic_panel(dataset,store,plan,panel)
    result,_=_aligned_source_layer_series(dataset,plan,saved,state_directions=state_directions)
    return result
