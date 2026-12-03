"""Direct-horizon synthetic directed endpoint forecasts over exact R5 receipts.

The target is a later observed endpoint of the same relation instrument, not
an event count, an independently collected empirical source or a simulation.
Reuse the canonical bitset endpoint transition arithmetic; no graph completion.
"""
from copy import deepcopy
from itertools import product
from math import fsum

from . import observation_protocol as op
from . import observation_store as receipts
from . import observation_timeline as timeline
from .observation_alignment import _capture_point,_selected_sequences,_LiveObservationReader
from .observation_changes import _cursor
from .partial_changes import _period_report,_EndpointWave
from .semantic_llm import _digest
from .tracking_store import _locked_store

PLAN="sociolab.network-horizon-forecast-plan.v2"
FORECAST="sociolab.network-horizon-forecast.v2"
SCORE="sociolab.network-horizon-forecast-score.v2"
EVALUATION="sociolab.network-horizon-forecast-evaluation.v2"
LIVE_REPORT="sociolab.network-horizon-live-report.v3"
MONITOR_PLAN="sociolab.network-horizon-monitor-plan.v1"
MONITOR_REPORT="sociolab.network-horizon-monitor-report.v1"
STATES=("absent","present")
ALL_STATES=(*STATES,"unknown")
MODEL_FEATURES={
    "persistence":("current",),
    "direct_transition_frequency":("current",),
    "direct_history_frequency":("current","previous"),
    "direct_reciprocal_frequency":("current","previous","reverse"),
    "direct_shared_neighbor_frequency":("current","previous","reverse","shared_out_neighbor"),
}
MODELS=tuple(MODEL_FEATURES)
COMPARISONS=tuple(zip(MODELS[1:],MODELS[:-1]))


def _strata(features):
    return tuple("|".join(values) for values in product(STATES,*[ALL_STATES for _ in features[1:]]))


STRATA={name:_strata(features) for name,features in MODEL_FEATURES.items()}


def freeze_network_forecast_plan(frozen,*,initial_history_waves,horizons,origin_count=None):
    """Freeze an exact contiguous issuance window with all of its targets.

    The origin count defaults to the remaining common-origin schedule.
    Targets may mature after the last issuance in this window.
    """
    protocol,_=op._replay(frozen)
    if protocol["origin"]!="synthetic":
        raise ValueError("network forecast requires a synthetic protocol")
    if (type(horizons) is not list or not 1<=len(horizons)<=3 or
            any(type(h) is not int or not 1<=h<=3 for h in horizons) or
            horizons!=sorted(set(horizons))):
        raise ValueError("explicit sorted distinct direct horizons from 1 to 3 required")
    waves=protocol["waves"]
    if (type(initial_history_waves) is not int or
            not max(horizons)+1<=initial_history_waves<=len(waves)-max(horizons)-1):
        raise ValueError("at least one historical transition per horizon and two common origins required")
    available=len(waves)-max(horizons)-initial_history_waves+1
    if origin_count is None:
        origin_count=available
    if type(origin_count) is not int or not 2<=origin_count<=available:
        raise ValueError("issuance window requires at least two origins within the frozen schedule")
    folds=[]
    for i in range(initial_history_waves-1,initial_history_waves-1+origin_count):
        folds.append({"origin_wave_id":waves[i]["wave_id"],"history_wave_count":i+1,
            "issue_as_of":waves[i]["receipt_deadline"],
            "targets":[{"horizon":h,"wave_id":waves[i+h]["wave_id"],
                "observed_at":waves[i+h]["observed_at"],"score_as_of":waves[i+h]["receipt_deadline"]}
                for h in horizons]})
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY","frozen":deepcopy(frozen),
        "initial_history_waves":initial_history_waves,"horizons":horizons[:],"folds":folds,
        "models":list(MODELS),"model_features":{name:list(features) for name,features in MODEL_FEATURES.items()},
        "target":"DIRECTED_RELATION_ENDPOINT_PRESENT",
        "receipt_policy":"EXACT_REGISTERED_WAVE_DEADLINE_CHECKPOINT",
        "training_policy":"PAST_KNOWN_ENDPOINT_PAIRS_DIRECT_PER_HORIZON",
        "missing_feature_policy":"NO_PROBABILITY_WITH_UNKNOWN_REQUIRED_FEATURE_OR_UNSUPPORTED_STRATUM",
        "shared_neighbor_definition":"AT_LEAST_ONE_COMMON_OBSERVED_OUT_NEIGHBOR_EXCLUDING_FOCAL_ACTORS",
        "primary_metric":"BRIER_ON_COMPLETE_ORIGIN_KNOWN_RISK_SET",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def freeze_network_forecast_windows(frozen,*,initial_history_waves,horizons,origin_counts):
    """Partition one registered schedule into consecutive, disjoint origins.

    Each returned plan has its own identity and owns all horizons of its
    origins, even when the target falls inside a subsequent issuance window.
    No protocol extension, cross-cohort transfer or pooled metric is implied.
    """
    full=freeze_network_forecast_plan(frozen,initial_history_waves=initial_history_waves,
        horizons=horizons)
    if (type(origin_counts) is not list or len(origin_counts)<2 or
            any(type(count) is not int or count<2 for count in origin_counts) or
            sum(origin_counts)!=len(full["folds"])):
        raise ValueError("window origin counts must partition the complete common-origin schedule")
    windows=[]
    start=initial_history_waves
    for count in origin_counts:
        windows.append(freeze_network_forecast_plan(frozen,initial_history_waves=start,
            horizons=horizons,origin_count=count))
        start+=count
    return windows


def _verify_plan(plan):
    if type(plan) is not dict or plan.get("schema")!=PLAN:
        raise ValueError("invalid network horizon plan")
    if plan!=freeze_network_forecast_plan(plan["frozen"],
            initial_history_waves=plan["initial_history_waves"],horizons=plan["horizons"],
            origin_count=len(plan["folds"])):
        raise ValueError("network horizon plan does not replay exactly")
    return plan["frozen"]["protocol"]


def _fold(plan,origin):
    matches=[f for f in plan["folds"] if f["origin_wave_id"]==origin]
    if len(matches)!=1:
        raise ValueError("origin must be in frozen network forecast schedule")
    return matches[0]


def _network_point(state,protocol,index,cursor):
    wave=protocol["waves"][index]
    # Closure plus the registered deadline excludes early and late versions.
    relation,_,metadata=_capture_point(state,protocol,wave,wave["receipt_deadline"],cursor)
    if metadata["actor_status_disagreement_count"]:
        relation=_EndpointWave(relation.time_index,relation.source_revision,
            ((0,0),)*len(protocol["actors"]))
    return relation,None,metadata


def _replay(path,plan,fold,history_cursors,target_cursors=None):
    protocol=plan["frozen"]["protocol"]
    n=fold["history_wave_count"]
    scoring=target_cursors is not None
    history=_selected_sequences(history_cursors,n,n)
    targets={} if not scoring else _selected_sequences(target_cursors,len(fold["targets"]),len(fold["targets"]))
    if scoring and min(targets)<=max(history):
        raise ValueError("target cursors must follow original issuance")
    selected={}
    def capture(state):
        if state["frozen"]!=plan["frozen"]:
            raise ValueError("store protocol differs from frozen network forecast plan")
        seq=state["head"]["sequence"]
        if seq in history:
            index=history[seq]
            expected=history_cursors[index]
        elif seq in targets:
            index=n-1+fold["targets"][targets[seq]]["horizon"]
            expected=target_cursors[targets[seq]]
        else:
            return
        relation,_,metadata=_network_point(state,protocol,index,expected)
        selected[index]=(relation,metadata)
    with _locked_store(path) as root:
        state,_=receipts._load(root,visitor=capture,cache=timeline._TimelineCache())
    if state["withdrawal"]:
        raise ValueError("R5 withdrawal requires governance review before network forecast or scoring")
    if len(selected)!=len(history)+len(targets):
        raise ValueError("selected network forecast cursor not found")
    if not scoring and _cursor(state["head"],state["frozen"]["protocol_hash"])!=history_cursors[-1]:
        raise ValueError("network forecast must issue from the actual origin head")
    return selected


def _counts(before,after,universe):
    return _period_report(before,after,universe)["transition_counts"]


def _state_masks(known,positive,universe):
    return (known^positive,positive,universe&~known)


def _feature_partitions(wave,previous):
    """Compact disjoint origin-risk masks, never export dyad identifiers.

    A common outgoing neighbor is present with an observed positive witness;
    absent only if no witness is possible under the two known/unknown rows.
    """
    n=len(wave.masks)
    full=(1<<n)-1
    possible=[(full^(1<<i)) & ~(known^positive)
        for i,(known,positive) in enumerate(wave.masks)]
    prior=((0,0),)*n if previous is None else previous.masks
    partitions={name:[] for name in MODELS}
    for i,(known,positive) in enumerate(wave.masks):
        universe=full^(1<<i)
        reverse_known=reverse_positive=shared_known=shared_positive=0
        focal=known
        while focal:
            bit=focal & -focal
            j=bit.bit_length()-1
            rk,rp=wave.masks[j]
            if rk&(1<<i):
                reverse_known|=bit
                if rp&(1<<i):
                    reverse_positive|=bit
            if positive&rp:
                shared_known|=bit
                shared_positive|=bit
            elif not possible[i]&possible[j]:
                shared_known|=bit
            focal^=bit
        groups={state:mask for state,mask in zip(STATES,(known^positive,positive)) if mask}
        partitions["persistence"].append(groups)
        partitions["direct_transition_frequency"].append(groups)
        for name,(fk,fp) in zip(MODELS[2:],(prior[i],(reverse_known,reverse_positive),
                (shared_known,shared_positive))):
            feature_masks=_state_masks(fk,fp,universe)
            groups={key+"|"+state:mask&candidate
                for key,mask in groups.items()
                for state,candidate in zip(ALL_STATES,feature_masks) if mask&candidate}
            partitions[name].append(groups)
    return partitions


def _stratified_counts(partition,target,keys):
    counts={key:{state:0 for state in ALL_STATES} for key in keys}
    for groups,(known,positive) in zip(partition,target.masks):
        for key,mask in groups.items():
            row=counts[key]
            row["absent"]+=(mask&(known^positive)).bit_count()
            row["present"]+=(mask&positive).bit_count()
            row["unknown"]+=(mask&~known).bit_count()
    return counts


def _partition_risk(partition,keys):
    risk=dict.fromkeys(keys,0)
    for groups in partition:
        for key,mask in groups.items():
            risk[key]+=mask.bit_count()
    return risk


def _direct_transition_counts(selected,start,stop,h):
    origin=selected[start][0]
    universe=len(origin.masks)*(len(origin.masks)-1)
    counts={a:{b:0 for b in ALL_STATES} for a in ALL_STATES}
    for i in range(start,stop-h):
        table=_counts(selected[i][0],selected[i+h][0],universe)
        for a in ALL_STATES:
            for b in ALL_STATES:
                counts[a][b]+=table[a][b]
    return counts


def _frequency_probabilities(rows,keys):
    result={}
    for key in keys:
        row=rows[key]
        total=row["absent"]+row["present"]
        result[key]=(row["present"]/total
            if total and "unknown" not in key.split("|") else None)
    return result


def _fit_horizons(fold,selected):
    """Direct frequency estimates on frozen nested feature strata."""
    n=fold["history_wave_count"]
    origin=selected[n-1][0]
    universe=len(origin.masks)*(len(origin.masks)-1)
    partitions=[_feature_partitions(selected[i][0],None if not i else selected[i-1][0])
        for i in range(n)]
    risks={name:_partition_risk(partitions[-1][name],STRATA[name]) for name in MODELS}
    risk=risks["persistence"]
    result=[]
    for target in fold["targets"]:
        h=target["horizon"]
        counts=_direct_transition_counts(selected,0,n,h)
        stratified={name:{key:{state:0 for state in ALL_STATES} for key in STRATA[name]}
            for name in MODELS[2:]}
        for i in range(n-h):
            for name,rows in stratified.items():
                table=_stratified_counts(partitions[i][name],selected[i+h][0],STRATA[name])
                for key,row in rows.items():
                    for state in ALL_STATES:
                        row[state]+=table[key][state]
        probabilities={"persistence":{"absent":0.0,"present":1.0}}
        for name,rows in (("direct_transition_frequency",counts),*stratified.items()):
            probabilities[name]=_frequency_probabilities(rows,STRATA[name])
        result.append({"horizon":h,"target":deepcopy(target),"training_endpoint_pairs":n-h,
            "training_transition_counts":counts,
            "origin_unknown_dyads":universe-sum(risk.values()),
            "feature_training_counts":stratified,
            "model_origin_risk_counts":deepcopy(risks),
            "probability_present":probabilities})
    return result


def _artifact(plan,fold,cursors,selected):
    result={"schema":FORECAST,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "plan_hash":plan["plan_hash"],"fold":deepcopy(fold),
        "history_cursors":deepcopy(cursors),"issuance_head":deepcopy(cursors[-1]),
        "history_metadata_hash":_digest([selected[i][1] for i in range(len(cursors))]),
        "horizon_forecasts":_fit_horizons(fold,selected),
        "external_issuance_attested":False,"empirical_accuracy_established":False}
    result["forecast_hash"]=_digest(result)
    return result


def issue_network_forecast(path,plan,*,origin_wave_id,history_cursors):
    _verify_plan(plan)
    fold=_fold(plan,origin_wave_id)
    selected=_replay(path,plan,fold,history_cursors)
    return _artifact(plan,fold,history_cursors,selected)


def _score_model(probabilities,table,risk):
    strata={}
    for state,planned in risk.items():
        counts=table[state]
        known=counts["absent"]+counts["present"]
        probability=probabilities[state]
        scored=known if probability is not None else 0
        loss=None if not scored else (
            counts["absent"]*probability**2+counts["present"]*(1-probability)**2)
        strata[state]={"n_planned":planned,"n_target_known":known,"n_scored":scored,
            "n_missing_target":planned-known,
            "n_missing_prediction":known-scored,
            "brier_sum_observed":loss,
            "brier_observed":None if loss is None else loss/scored,
            "brier_complete":None if not planned or scored!=planned else loss/planned}
    planned=sum(row["n_planned"] for row in strata.values())
    scored=sum(row["n_scored"] for row in strata.values())
    unknown_features=sum(risk[key] for key in risk if "unknown" in key.split("|"))
    unsupported=sum(risk[key] for key in risk if probabilities[key] is None and
        "unknown" not in key.split("|"))
    loss=fsum(row["brier_sum_observed"] for row in strata.values() if row["brier_sum_observed"] is not None)
    return {"status":"OK" if planned and scored==planned else "NOT_ESTIMABLE",
        "n_planned":planned,"n_scored":scored,
        "n_unknown_required_feature":unknown_features,"n_unsupported_stratum":unsupported,
        "brier_observed":loss/scored if scored else None,
        "brier_complete":loss/planned if planned and scored==planned else None,
        "strata":strata}


def _score_horizon(origin,partitions,estimate,cursor,relation,meta):
    universe=len(origin.masks)*(len(origin.masks)-1)
    table=_counts(origin,relation,universe)
    return {"horizon":estimate["horizon"],"target_cursor":deepcopy(cursor),
        "target_metadata_hash":_digest(meta),"transition_counts":table,
        "observed_formations":table["absent"]["present"],
        "observed_dissolutions":table["present"]["absent"],
        "models":{name:_score_model(probabilities,
            table if name in MODELS[:2] else _stratified_counts(partitions[name],relation,STRATA[name]),
            estimate["model_origin_risk_counts"][name])
            for name,probabilities in estimate["probability_present"].items()}}


def score_network_forecast(path,plan,forecast,*,target_cursors):
    _verify_plan(plan)
    if type(target_cursors) is not list:
        raise ValueError("explicit target cursor list required")
    if type(forecast) is not dict or forecast.get("schema")!=FORECAST:
        raise ValueError("invalid network horizon forecast")
    fold=_fold(plan,forecast["fold"]["origin_wave_id"])
    selected=_replay(path,plan,fold,forecast["history_cursors"],target_cursors)
    # Verify the saved closed-form estimates against their exact historical
    # counts; no fitted estimator or future measurements enter prediction.
    if forecast!=_artifact(plan,fold,forecast["history_cursors"],selected):
        raise ValueError("network horizon forecast does not replay exactly")
    n=fold["history_wave_count"]
    origin=selected[n-1][0]
    partitions=_feature_partitions(origin,selected[n-2][0])
    results=[]
    for estimate,cursor in zip(forecast["horizon_forecasts"],target_cursors):
        relation,meta=selected[n-1+estimate["horizon"]]
        results.append(_score_horizon(origin,partitions,estimate,cursor,relation,meta))
    result={"schema":SCORE,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "forecast_hash":forecast["forecast_hash"],"origin_wave_id":fold["origin_wave_id"],
        "horizons":results,"qualification_status":"NOT_ESTABLISHED",
        "probability_calibration_established":False,"causal_effect_identified":False}
    result["score_hash"]=_digest(result)
    return result


def _summarize_horizon(h,origin_rows):
    models={}
    for name in MODELS:
        results=[(origin,row["models"][name]) for origin,row in origin_rows]
        planned=sum(row["n_planned"] for _,row in results)
        scored=sum(row["n_scored"] for _,row in results)
        complete=bool(results) and all(row["brier_complete"] is not None for _,row in results)
        value=(fsum(row["brier_complete"]*row["n_planned"] for _,row in results)/planned
            if complete else None)
        models[name]={"n_planned":planned,"n_scored":scored,
            "brier_complete":value,"unavailable_origins":[origin
                for origin,row in results if row["brier_complete"] is None]}
    differences={}
    for candidate,baseline in COMPARISONS:
        a,b=(models[name]["brier_complete"] for name in (candidate,baseline))
        differences[candidate+"_minus_"+baseline]=None if a is None or b is None else a-b
    return {"horizon":h,"models":models,"paired_brier_differences":differences}


def evaluate_network_forecasts(path,plan,folds):
    _verify_plan(plan)
    if type(folds) is not list or len(folds)!=len(plan["folds"]):
        raise ValueError("all planned network forecast folds required")
    scores=[]
    previous=[]
    pinned={}
    for expected,item in zip(plan["folds"],folds):
        op._fields(item,"forecast target_cursors","network fold manifest")
        forecast=item["forecast"]
        if forecast["fold"]!=expected:
            raise ValueError("network fold manifest must follow frozen order")
        cursors=forecast["history_cursors"]
        if cursors[:len(previous)]!=previous:
            raise ValueError("previously issued network cursor history cannot change")
        for index,cursor in enumerate(cursors):
            if index in pinned and pinned[index]!=cursor:
                raise ValueError("network evaluation requires one selected version per wave")
            pinned[index]=cursor
        for target,cursor in zip(expected["targets"],item["target_cursors"]):
            index=expected["history_wave_count"]-1+target["horizon"]
            if index in pinned and pinned[index]!=cursor:
                raise ValueError("network evaluation requires one selected version per wave")
            pinned[index]=cursor
        scores.append(score_network_forecast(path,plan,forecast,target_cursors=item["target_cursors"]))
        previous=cursors
    summary=[_summarize_horizon(h,[(score["origin_wave_id"],score["horizons"][i])
        for score in scores]) for i,h in enumerate(plan["horizons"])]
    result={"schema":EVALUATION,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "fold_count":len(scores),"scores":scores,"horizons":summary,
        "qualification_status":"NOT_ESTABLISHED","empirical_accuracy_established":False,
        "probability_calibration_established":False,"causal_effect_identified":False}
    result["result_hash"]=_digest(result)
    return result



def freeze_network_monitor_plan(plan,*,reference_origins,rolling_origins,
        brier_increase,coverage_drop,transition_rate_change):
    """Register chronological windows and descriptive effect-size gates."""
    _verify_plan(plan)
    if (type(reference_origins) is not int or type(rolling_origins) is not int or
            min(reference_origins,rolling_origins)<2 or
            reference_origins+rolling_origins>len(plan["folds"])):
        raise ValueError("at least two origins per nonoverlapping reference and rolling window required")
    thresholds={"brier_increase":brier_increase,"coverage_drop":coverage_drop,
        "transition_rate_change":transition_rate_change}
    if any(type(value) not in (int,float) or not 0<value<=1 for value in thresholds.values()):
        raise ValueError("explicit monitoring thresholds in (0,1] required")
    result={"schema":MONITOR_PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "forecast_plan_hash":plan["plan_hash"],"reference_origins":reference_origins,
        "rolling_origins":rolling_origins,"thresholds":thresholds,
        "window_policy":"FIXED_FIRST_ORIGINS_VS_LATER_CONTIGUOUS_ROLLING_ORIGINS",
        "risk_policy":"FULL_ORIGIN_COVERAGE_AND_COMPLETE_MATCHED_BRIER_FOR_ERROR_SIGNAL",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify_monitor_plan(plan,monitor_plan):
    if type(monitor_plan) is not dict or monitor_plan.get("schema")!=MONITOR_PLAN:
        raise ValueError("invalid network monitor plan")
    if monitor_plan!=freeze_network_monitor_plan(plan,
            reference_origins=monitor_plan["reference_origins"],
            rolling_origins=monitor_plan["rolling_origins"],**monitor_plan["thresholds"]):
        raise ValueError("network monitor plan does not replay exactly")


def _ratio(n,d):
    return n/d if d else None


def _monitor_window(plan,selected,scores,h,start,end):
    """Summarize exactly the matured scheduled origin interval.

    Observation counts are independent of issuance: an absent forecast
    cannot remove a real closed endpoint pair from the coverage denominator.
    """
    counts={a:{b:0 for b in ALL_STATES} for a in ALL_STATES}
    rows=[]
    evidence=[]
    for fold in plan["folds"][start:end]:
        origin=fold["origin_wave_id"]
        i=fold["history_wave_count"]-1
        before,source_meta=selected[i][0],selected[i][2]
        after,target_meta=selected[i+h][0],selected[i+h][2]
        score=scores.get((origin,h))
        table=(_counts(before,after,len(before.masks)*(len(before.masks)-1))
            if score is None else score["transition_counts"])
        for a in ALL_STATES:
            for b in ALL_STATES:
                counts[a][b]+=table[a][b]
        evidence.append({"origin_wave_id":origin,"origin_cursor":source_meta["cursor"],
            "target_cursor":target_meta["cursor"],
            "score_hash":None if score is None else _digest(score)})
        if score is not None:
            rows.append((origin,score))
    n=end-start
    universe=sum(sum(row.values()) for row in counts.values())
    known=sum(sum(counts[a].values()) for a in STATES)
    target_known=sum(counts[a][b] for a in STATES for b in STATES)
    all_issued=len(rows)==n
    # Preserve conditional origin-known Brier, but gate drift on a fully
    # observed origin universe and complete risk in both windows.
    summary=_summarize_horizon(h,rows) if all_issued else None
    models={}
    for name in MODELS:
        model_rows=[row["models"][name] for _,row in rows]
        planned=sum(row["n_planned"] for row in model_rows)
        scored=sum(row["n_scored"] for row in model_rows)
        models[name]={"n_issued_origin_known_dyads":planned,"n_scored_dyads":scored,
            "n_unknown_required_feature":sum(row["n_unknown_required_feature"] for row in model_rows),
            "n_unsupported_stratum":sum(row["n_unsupported_stratum"] for row in model_rows),
            "issued_risk_score_coverage":_ratio(scored,planned),
            "brier_complete_origin_known":None if summary is None else summary["models"][name]["brier_complete"]}
    return {"origin_count":n,"issued_origin_count":len(rows),
        "missed_origin_count":n-len(rows),"issuance_coverage":len(rows)/n,
        "evidence":evidence,"n_universe_dyads":universe,"n_origin_known_dyads":known,
        "n_target_known_on_origin_risk":target_known,
        "origin_coverage":_ratio(known,universe),
        "target_coverage_on_origin_risk":_ratio(target_known,known),
        "transition_counts":counts,
        "observed_formations":counts["absent"]["present"],
        "observed_dissolutions":counts["present"]["absent"],
        "formation_rate_complete":(_ratio(counts["absent"]["present"],sum(counts["absent"].values()))
            if known==universe and not counts["absent"]["unknown"] else None),
        "dissolution_rate_complete":(_ratio(counts["present"]["absent"],sum(counts["present"].values()))
            if known==universe and not counts["present"]["unknown"] else None),
        "models":models,"paired_brier_differences":None if summary is None else summary["paired_brier_differences"]}


def _monitor_signal(a,b,threshold,direction):
    if a is None or b is None:
        return {"reference":a,"rolling":b,"delta":None,"status":"NOT_ESTIMABLE"}
    delta=b-a
    change={"increase":delta,"decrease":-delta,"absolute":abs(delta)}[direction]
    return {"reference":a,"rolling":b,"delta":delta,
        "status":"THRESHOLD_CROSSED" if change>=threshold else "WITHIN_THRESHOLD"}


def _compare_monitor_windows(reference,rolling,thresholds):
    a,b=reference,rolling
    coverage={name:_monitor_signal(a[name],b[name],thresholds["coverage_drop"],"decrease")
        for name in ("issuance_coverage","origin_coverage","target_coverage_on_origin_risk")}
    structural={name:_monitor_signal(a[name],b[name],thresholds["transition_rate_change"],"absolute")
        for name in ("formation_rate_complete","dissolution_rate_complete")}
    models={}
    pairs={}
    for name in MODELS:
        # Do not compare errors over a changing observed origin risk set,
        # or favorable issued-only coverage when a planned origin was missed.
        error_values=[w["models"][name]["brier_complete_origin_known"]
            if w["origin_coverage"]==1 else None for w in (a,b)]
        score_coverage=[w["models"][name]["issued_risk_score_coverage"]
            if not w["missed_origin_count"] else None for w in (a,b)]
        models[name]={"brier_increase":_monitor_signal(*error_values,thresholds["brier_increase"],"increase"),
            "score_coverage_drop":_monitor_signal(*score_coverage,thresholds["coverage_drop"],"decrease")}
    for candidate,baseline in COMPARISONS:
        key=candidate+"_minus_"+baseline
        values=[w["paired_brier_differences"][key]
            if w["origin_coverage"]==1 and w["paired_brier_differences"] is not None else None
            for w in (a,b)]
        pairs[key]=_monitor_signal(*values,thresholds["brier_increase"],"increase")
    return {"coverage":coverage,"observed_structure":structural,"models":models,
        "paired_relative_error_increase":pairs}


def _monitor_report(plan,monitor,selected,scores,pin_count,cache):
    """Only newly matured windows perform arithmetic; old pins never change."""
    horizons=[]
    reference_n=monitor["reference_origins"]
    rolling_n=monitor["rolling_origins"]
    for h in plan["horizons"]:
        mature=sum(fold["history_wave_count"]-1+h<pin_count for fold in plan["folds"])
        def window(start,end):
            key=(h,start,end)
            if key not in cache:
                cache[key]=_monitor_window(plan,selected,scores,h,start,end)
            return cache[key]
        reference=window(0,reference_n) if mature>=reference_n else None
        comparisons=[]
        for end in range(reference_n+rolling_n,mature+1):
            rolling=window(end-rolling_n,end)
            comparisons.append({"rolling":rolling,
                "signals":_compare_monitor_windows(reference,rolling,monitor["thresholds"])})
        horizons.append({"horizon":h,"matured_origin_count":mature,
            "status":"READY" if comparisons else "WARMUP",
            "reference":reference,"comparisons":comparisons})
    result={"schema":MONITOR_REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "monitor_plan_hash":monitor["plan_hash"],"forecast_plan_hash":plan["plan_hash"],
        "thresholds":monitor["thresholds"],"horizons":horizons,
        "thresholds_are_statistical_tests":False,"automatic_model_update":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result


def _advance_network_forecasts(plan,cursors,selected,forecasts,scores,current):
    """Issue at a committed origin and score matured horizons exactly once."""
    forecasts=dict(forecasts)
    scores=dict(scores)
    for fold in plan["folds"]:
        n=fold["history_wave_count"]
        origin=fold["origin_wave_id"]
        if n==len(cursors) and cursors[-1]==current and origin not in forecasts:
            forecasts[origin]=_artifact(plan,fold,cursors,selected)
        forecast=forecasts.get(origin)
        if forecast is None:
            continue
        due=[estimate for estimate in forecast["horizon_forecasts"]
            if n-1+estimate["horizon"]<len(cursors) and (origin,estimate["horizon"]) not in scores]
        if due:
            wave=selected[n-1][0]
            partitions=_feature_partitions(wave,selected[n-2][0])
            for estimate in due:
                h=estimate["horizon"]
                i=n-1+h
                relation,meta=selected[i]
                scores[origin,h]=_score_horizon(wave,partitions,estimate,cursors[i],relation,meta)
    return forecasts,scores


def _read_network_points(reader,plan,cursors,*,sample=None):
    protocol=plan["frozen"]["protocol"]
    wanted=_selected_sequences(cursors,len(protocol["waves"]),0)
    def bind(current):
        if current["frozen"]!=plan["frozen"]:
            raise ValueError("store protocol differs from frozen network forecast plan")
        return protocol
    _,current=reader._read_points(wanted,cursors,bind,_network_point,sample=sample)
    return current


class NetworkForecastConsumer(_LiveObservationReader):
    """Caller-driven online issuance and per-horizon scoring over R5 receipts.

    Pin consecutive registered deadline checkpoints, even during warm-up.
    A forecast is issued only at its actual sampled origin head. A missed
    origin cannot be reconstructed as an online issuance. All state is local,
    bounded by the frozen schedule. An explicit persistent session may retain
    issued artifacts; there is no new worker or source journal.
    """
    def __init__(self,path,address,plan,*,monitor_plan=None,lifecycle_plan=None,tls_config=None):
        _verify_plan(plan)
        if monitor_plan is not None:
            _verify_monitor_plan(plan,monitor_plan)
        self._lifecycle=None
        if lifecycle_plan is not None:
            if monitor_plan is None:
                raise ValueError("live model lifecycle requires an explicit monitor plan")
            from .network_model_lifecycle import _LiveModelLifecycle
            self._lifecycle=_LiveModelLifecycle(plan,monitor_plan,lifecycle_plan)
        super().__init__(path,address,tls_config=tls_config)
        self._plan=deepcopy(plan)
        self._forecasts={}
        self._scores={}
        self._monitor_plan=deepcopy(monitor_plan)
        self._monitor_cache={}
        self._checkpoint=None

    def _clear_models(self):
        self._forecasts.clear()
        self._scores.clear()
        self._monitor_cache.clear()
        if self._lifecycle is not None:
            self._lifecycle.clear()

    @property
    def window_phase(self):
        """Phase of the admitted pin prefix, not wall-clock progress."""
        if self._checkpoint is not None and self._checkpoint.closed:
            return "CLOSED"
        if self._state is not None and self._state["withdrawal"]:
            return "WITHDRAWN"
        if self._checkpoint is not None and self._checkpoint.failed:
            return "FAILED"
        count=len(self._cursors)
        first=self._plan["folds"][0]["history_wave_count"]
        last=self._plan["folds"][-1]["history_wave_count"]
        if count<first:
            return "WARMUP"
        if count<last:
            return "ISSUING"
        if count<last+max(self._plan["horizons"]):
            return "DRAINING"
        return "COMPLETE"

    def refresh(self,*,cursors):
        if self._checkpoint is not None:
            return self._checkpoint.refresh(self,cursors)
        return self._refresh(cursors)

    def _refresh(self,cursors,*,sample=None):
        plan=self._plan
        if self._checkpoint is not None:
            self._checkpoint.validate_pins(cursors)
        if sample is None:
            current=_read_network_points(self,plan,cursors)
        else:
            # The owning window supervisor already admitted this exact
            # source sample and complete pin prefix using the same reader.
            reader,current=sample
            self._state=reader._state
            self._commits=dict(reader._commits)
            self._selected=dict(reader._selected)
            self._cursors=deepcopy(cursors)
        if self._state["withdrawal"]:
            self._clear_models()
            if self._checkpoint is not None:
                self._checkpoint.admit(self,current)
            raise ValueError("R5 withdrawal requires governance review before network forecast or scoring")
        if self._checkpoint is not None:
            self._checkpoint.admit(self,current)
        selected={i:(point[0],point[2]) for i,point in self._selected.items()}
        forecasts,scores=_advance_network_forecasts(plan,cursors,selected,
            self._forecasts,self._scores,current)
        self._forecasts=forecasts
        self._scores=scores
        return self._report(current,cursors,selected)

    def _report(self,current,cursors,selected):
        pin_count=len(cursors)
        plan=self._plan
        as_of=self._commits[current["sequence"]][1]
        folds=[]
        for fold in plan["folds"]:
            origin=fold["origin_wave_id"]
            forecast=self._forecasts.get(origin)
            n=fold["history_wave_count"]
            missed=(n<=pin_count or op._time(as_of)>op._time(fold["issue_as_of"]))
            status="ISSUED" if forecast is not None else "MISSED_ISSUANCE" if missed else "PENDING_ORIGIN"
            targets=[]
            for target in fold["targets"]:
                h=target["horizon"]
                score=self._scores.get((origin,h))
                mature=n-1+h<pin_count
                target_status=("SCORED" if score is not None else "MISSED_ISSUANCE"
                    if status=="MISSED_ISSUANCE" else "PENDING_ORIGIN"
                    if status=="PENDING_ORIGIN" else "PENDING_TARGET")
                targets.append({"horizon":h,"status":target_status,"target_pinned":mature,
                    "score":score})
            folds.append({"origin_wave_id":origin,"status":status,"forecast":forecast,"targets":targets})
        horizons=[]
        for i,h in enumerate(plan["horizons"]):
            matured=[(fold["origin_wave_id"],fold["targets"][i]) for fold in folds
                if fold["targets"][i]["target_pinned"]]
            rows=[(origin,target["score"]) for origin,target in matured if target["score"] is not None]
            summary=_summarize_horizon(h,rows) if rows and len(rows)==len(matured) else None
            horizons.append({"horizon":h,"planned_origin_count":len(folds),
                "matured_origin_count":len(matured),"scored_origin_count":len(rows),
                "missed_issuance_count":sum(f["status"]=="MISSED_ISSUANCE" for f in folds),
                "matured_summary":summary,
                "complete_schedule_summary":summary if len(matured)==len(folds) else None})
        monitoring=None if self._monitor_plan is None else _monitor_report(plan,self._monitor_plan,
            self._selected,self._scores,pin_count,self._monitor_cache)
        lifecycle=None
        if self._lifecycle is not None:
            self._lifecycle.advance(plan,cursors,selected,self._forecasts,self._scores,monitoring,current)
            lifecycle=self._lifecycle.report(plan,folds,current,pin_count)
        result={"schema":LIVE_REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
            "plan_hash":plan["plan_hash"],"sampled_head":current,"sampled_as_of":as_of,
            "pinned_wave_count":pin_count,"folds":folds,"horizons":horizons,"monitoring":monitoring,
            "lifecycle":lifecycle,
            "qualification_status":"NOT_ESTABLISHED","empirical_accuracy_established":False,
            "probability_calibration_established":False,"causal_effect_identified":False}
        result["result_hash"]=_digest(result)
        return deepcopy(result)
