"""Retrospective conditional forecast sensitivity across intact review alternatives.

Review bundles are retrospective, not issued historical measurements. Use only
origin-and-earlier feature windows in each fit and exact matched outcome prefixes.
Never write a hypothetical expression to the observation store.
"""
from copy import deepcopy
from math import fsum, sqrt

import numpy as np

from . import semantic_sensitivity as sn
from . import semantic_forecast as sf
from .behavior_forecast import _errors, _runtime
from .events import parse_time
from .journal_forecast import _behavior_at
from .journal_evaluation import _future_stream_gate, _target_ancestry_gate
from .semantic_llm import _digest
from .semantic_multilayer_structure import _expression_graph

PLAN = "sociolab.review-forecast-sensitivity-plan.v1"
RESULT = "sociolab.review-forecast-sensitivity.v1"
MODELS = {
    "persistence": ("own_lag",),
    "own_lag_ols": ("intercept","own_lag"),
    "language_ols": ("intercept","own_lag","selected_topic_expression_count"),
    "language_expression_network_ols": ("intercept","own_lag","selected_topic_expression_count",
                                        "selected_person_out_neighbors"),
}
BASELINES = ("persistence","own_lag_ols")
TOLERANCE = 1e-9


def _schedule(dataset,sensitivity,slots,initial):
    waves=sensitivity["waves"]
    if type(initial) is not int or not 3<=initial<=len(waves)-2:
        raise ValueError("at least three history windows and two target folds required")
    if type(slots) is not list or len(slots)!=len(waves):
        raise ValueError("one outcome receipt slot per sensitivity window required")
    previous_time,previous_cutoff=None,None
    for slot,wave in zip(slots,waves):
        sf._fields(slot,"wave_id as_of outcome_cutoff","outcome schedule slot")
        if slot["wave_id"]!=wave["wave_id"]:
            raise ValueError("outcome schedule must follow sensitivity window order")
        instant=parse_time(slot["as_of"],sf.UTC)
        cutoff=slot["outcome_cutoff"]
        if (type(cutoff) is not int or cutoff<1 or
                (previous_cutoff is not None and cutoff<=previous_cutoff)):
            raise ValueError("outcome cutoffs must strictly increase")
        if previous_time is not None and instant<=previous_time:
            raise ValueError("outcome availability instants must strictly increase")
        if dataset.clock["kind"]=="utc" and parse_time(wave["window"]["end"],dataset.clock)>instant:
            raise ValueError("UTC measurement must occur by its receipt deadline")
        previous_time,previous_cutoff=instant,cutoff
    folds=[]
    for i in range(initial,len(waves)):
        origin,target=slots[i-1],slots[i]
        end=waves[i]["window"]["end"]
        if dataset.clock["kind"]=="utc" and parse_time(end,dataset.clock)<=parse_time(origin["as_of"],sf.UTC):
            raise ValueError("UTC target must occur after its origin deadline")
        folds.append({"fold_id":target["wave_id"],"history_wave_count":i,
            "origin_wave_id":origin["wave_id"],"origin_as_of":origin["as_of"],
            "history_cutoff":origin["outcome_cutoff"],"target_at":end,
            "score_as_of":target["as_of"],"target_cutoff":target["outcome_cutoff"]})
    return folds


def _make_plan(dataset,sensitivity,sensitivity_plan,outcomes,*,source,action,initial_history_waves,
               outcome_schedule,initial_outcome_cutoff):
    source=sf._source(source)
    if action not in sensitivity_plan["settings"]["actions"]:
        raise ValueError("forecast action must be selected by sensitivity plan")
    actors=sensitivity["fixed_cohort"]
    folds=_schedule(dataset,sensitivity,outcome_schedule,initial_history_waves)
    if type(initial_outcome_cutoff) is not int or initial_outcome_cutoff!=folds[0]["history_cutoff"]:
        raise ValueError("plan requires exact first-origin outcome prefix")
    # Earlier schedule slots are availability declarations; validate each
    # prefix now, even though history labels are selected as known at the
    # first origin, not at the earlier slot's original revision.
    for slot in outcome_schedule[:initial_history_waves]:
        context=sf._outcome_context(dataset,outcomes,actors,source,slot["outcome_cutoff"],
            slot["as_of"],sensitivity_plan["journal_cutoff"])
    _future_stream_gate(outcomes,sf._behavior_spec(actors,source,initial_outcome_cutoff,folds[0]["target_at"]))
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "sensitivity_plan_hash":sensitivity_plan["plan_hash"],"sensitivity_result_hash":sensitivity["result_hash"],
        "actors":actors,"outcome_source":source,"outcome_dataset":context["prefix_envelope"],
        "initial_outcome_cutoff":initial_outcome_cutoff,"initial_outcome_prefix_hash":context["prefix_content_hash"],
        "initial_history_waves":initial_history_waves,"outcome_schedule":deepcopy(outcome_schedule),
        "folds":folds,"action":action,"scenario_order":list(sn.SCENARIOS),
        "model_features":{k:list(v) for k,v in MODELS.items()},
        "comparison_tolerance":TOLERANCE,"primary_metric":"clipped_pooled_mae_all_planned_folds",
        "feature_time_policy":"RETROSPECTIVE_REVIEW_ALTERNATIVES_NOT_ORIGIN_AVAILABLE_MEASUREMENTS",
        "outcome_independence":"SEPARATE_DECLARED_SOURCE_NOT_EXTERNALLY_VERIFIED",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def freeze_review_forecast(dataset,cases,study_plan,review_bundles,sensitivity_plan,outcomes,*,
                           outcome_source,action,initial_history_waves,outcome_schedule):
    """Freeze matched outcome cutoffs against the exact first-origin prefix.

    This is an arithmetic retrospective plan, not externally attested
    prospective registration, and its feature alternatives can be hindsight.
    """
    sensitivity=sn.evaluate_review_sensitivity(dataset,cases,study_plan,review_bundles,sensitivity_plan)
    return _make_plan(dataset,sensitivity,sensitivity_plan,outcomes,source=outcome_source,
        action=action,initial_history_waves=initial_history_waves,outcome_schedule=outcome_schedule,
        initial_outcome_cutoff=len(outcomes.records))


def _rows(wave,scenario,actors,action,values):
    # Do not use a later window or infer zero from an unresolved whole window.
    if wave["common_case_count"]==0:
        return [[1.0,float(values[a]),None,None] for a in actors]
    frame=wave["scenarios"][scenario]
    topic=frame["features"][action]["person_topic"]["person_counts"]
    graph,_,_=_expression_graph(frame,actors,action)
    # Degree counts do not require community/betweenness computation.
    return [[1.0,float(values[a]),topic[a]["selected_expression_count"],graph.out_degree(a)]
            for a in actors]


def _matrix(rows,model):
    columns=("intercept","own_lag","selected_topic_expression_count","selected_person_out_neighbors")
    return [[row[columns.index(name)] for name in MODELS[model]] for row in rows]


def _fit_scenarios(waves,actors,action,labels,source):
    # Outcome labels are computed once and reused exactly in both scenarios.
    y=np.asarray([float(values[a]) for values in labels[1:] for a in actors],dtype=np.float64)
    models,bindings={},{}
    for scenario in sn.SCENARIOS:
        series=[_rows(wave,scenario,actors,action,values) for wave,values in zip(waves,labels)]
        flat=[row for previous in series[:-1] for row in previous]
        train={name:_matrix(flat,name) for name in MODELS if name!="persistence"}
        last={name:_matrix(series[-1],name) for name in MODELS}
        bindings[scenario]={"training_feature_hashes":{k:_digest(v) for k,v in train.items()},
            "forecast_feature_hashes":{k:_digest(v) for k,v in last.items()}}
        if scenario==sn.SCENARIOS[0]:
            models[scenario]={name:sf._fit(train,last,y,source,name) for name in MODELS}
        else:
            first=sn.SCENARIOS[0]
            # A fixed common baseline cannot change between review alternatives.
            if any(bindings[scenario]["forecast_feature_hashes"][name]!=
                   bindings[first]["forecast_feature_hashes"][name] for name in BASELINES):
                raise RuntimeError("common baseline origin features differ")
            if bindings[scenario]["training_feature_hashes"]["own_lag_ols"]!=bindings[first]["training_feature_hashes"]["own_lag_ols"]:
                raise RuntimeError("common baseline training features differ")
            models[scenario]={name:deepcopy(models[first][name]) if name in BASELINES
                else sf._fit(train,last,y,source,name) for name in MODELS}
    return models,bindings,_digest(y.tolist()),len(y)


def _target(dataset,outcomes,plan,fold,history_context,journal_cutoff):
    actors,source=plan["actors"],plan["outcome_source"]
    k,l=fold["history_cutoff"],fold["target_cutoff"]
    context=sf._outcome_context(dataset,outcomes,actors,source,l,fold["score_as_of"],journal_cutoff)
    spec=sf._behavior_spec(actors,source,l,fold["target_at"])
    actual,evidence=_behavior_at(outcomes,spec,fold["target_at"],context,issuance=history_context)
    _target_ancestry_gate(outcomes,{"provenance":{"behavior_evidence":evidence}},k,l)
    earliest={}
    for record in context["receipt_records"]:
        key=(record["source"]["system"],record["fact_id"])
        earliest.setdefault(key,record["recorded_at"])
    origin=parse_time(fold["origin_as_of"],sf.UTC)
    for item in evidence:
        record=item["record"]
        key=(record["source"]["system"],record["fact_id"])
        if parse_time(earliest[key],sf.UTC)<=origin:
            raise ValueError("target fact receipt timestamp must follow the forecast origin")
    return np.asarray([actual[a] for a in actors],dtype=np.float64),{
        "target_prefix_hash":context["prefix_content_hash"],"target_evidence_hash":_digest(evidence)}


def _score(model,target):
    ok=model["status"]=="OK"
    return {"status":model["status"],"reason":model["reason"],
        "n_evaluated":len(target) if ok else 0,
        "coefficients":model["coefficients"],"rank":model["rank"],
        "singular_values":model["singular_values"],"condition_number":model["condition_number"],
        "clipping_count":model["clipping_count"],
        "raw":_errors(model["raw_predictions"],target) if ok else None,
        "clipped":_errors(model["clipped_predictions"],target) if ok else None}


def _direction(x):
    return "WORSE_THAN_OWN" if x>TOLERANCE else "BETTER_THAN_OWN" if x< -TOLERANCE else "TIE_WITHIN_TOLERANCE"


def _paired(models,scores,target,name):
    a,b=sn.SCENARIOS
    first,second=models[a][name],models[b][name]
    if first["status"]!="OK" or second["status"]!="OK":
        return {"status":"NOT_ESTIMABLE_BOTH_SCENARIOS_REQUIRED","n_compared":0,
            "clipped_prediction_difference":None,"clipped_mae_difference_b_minus_a":None,
            "clipped_mae_range":None,"relative_to_own":None}
    left,right=(np.asarray(m["clipped_predictions"],dtype=np.float64) for m in (first,second))
    diff=np.abs(right-left)
    ma,mb=(scores[s][name]["clipped"]["mae"] for s in (a,b))
    baseline=scores[a]["own_lag_ols"]["clipped"]
    relative=None
    if baseline is not None:
        da,db=ma-baseline["mae"],mb-baseline["mae"]
        relative={"mae_minus_own":{a:da,b:db},"directions":{a:_direction(da),b:_direction(db)},
            "same_direction":_direction(da)==_direction(db)}
    return {"status":"OK","n_compared":len(target),
        "clipped_prediction_difference":{"mean_absolute":float(np.mean(diff)),
            "maximum_absolute":float(np.max(diff)),
            "changed_actor_count":int(np.count_nonzero(diff>TOLERANCE))},
        "clipped_mae_difference_b_minus_a":mb-ma,"clipped_mae_range":{"minimum":min(ma,mb),"maximum":max(ma,mb)},
        "relative_to_own":relative}


def _fold(dataset,sensitivity,sensitivity_plan,outcomes,plan,fold):
    actors,source=plan["actors"],plan["outcome_source"]
    cutoff=fold["history_cutoff"]
    history=sf._outcome_context(dataset,outcomes,actors,source,cutoff,fold["origin_as_of"],
        sensitivity_plan["journal_cutoff"])
    spec=sf._behavior_spec(actors,source,cutoff,fold["target_at"])
    _future_stream_gate(outcomes,spec)
    # Slice before feature extraction; later feature windows never enter fit.
    waves=sensitivity["waves"][:fold["history_wave_count"]]
    labels,evidence=[],[]
    for wave in waves:
        values,refs=_behavior_at(outcomes,spec,wave["window"]["end"],history)
        labels.append(values)
        evidence.extend(refs)
    models,features,label_hash,training_rows=_fit_scenarios(waves,actors,plan["action"],labels,source)
    # Both fitted alternatives are now fixed in memory. Only then select the
    # matched target version. This is not an externally timestamped issuance.
    target,target_binding=_target(dataset,outcomes,plan,fold,history,sensitivity_plan["journal_cutoff"])
    scores={scenario:{name:_score(model,target) for name,model in models[scenario].items()}
        for scenario in sn.SCENARIOS}
    result={"fold":fold,"history_wave_ids":[wave["wave_id"] for wave in waves],
        "history_common_case_counts":[wave["common_case_count"] for wave in waves],
        "history_feature_view_hash":_digest(waves),"history_outcome_prefix_hash":history["prefix_content_hash"],
        "history_outcome_evidence_hash":_digest(evidence),"label_hash":label_hash,
        "training_row_count":training_rows,"scenario_feature_bindings":features,**target_binding,
        "actor_count":len(target),"scenarios":scores,
        "paired":{name:_paired(models,scores,target,name) for name in MODELS}}
    result["fold_hash"]=_digest(result)
    return result


def _pool(folds,scenario,name,total):
    rows=[fold["scenarios"][scenario][name] for fold in folds]
    covered=sum(r["n_evaluated"] for r in rows)
    metrics=None
    if covered==total:
        metrics={kind:{"mae":fsum(r[kind]["mae"]*r["n_evaluated"] for r in rows)/total,
            "rmse":sqrt(fsum(r[kind]["rmse"]**2*r["n_evaluated"] for r in rows)/total)}
            for kind in ("raw","clipped")}
    return {"status":"OK" if metrics is not None else "NOT_ESTIMABLE",
        "n_evaluated":covered,"n_planned":total,"metrics":metrics,
        "unavailable_folds":[f["fold"]["fold_id"] for f,r in zip(folds,rows) if r["status"]!="OK"]}


def _aggregate(folds,models,name,total):
    a,b=sn.SCENARIOS
    rows=[f["paired"][name] for f in folds]
    covered=sum(r["n_compared"] for r in rows)
    result={"status":"OK" if covered==total else "NOT_ESTIMABLE_BOTH_SCENARIOS_REQUIRED",
        "n_compared":covered,"n_planned":total,
        "unavailable_folds":[f["fold"]["fold_id"] for f,r in zip(folds,rows) if r["status"]!="OK"],
        "clipped_prediction_difference":None,"clipped_pooled_mae_difference_b_minus_a":None,
        "clipped_pooled_mae_range":None,"relative_to_own":None}
    if covered!=total:
        return result
    ma,mb=(models[s][name]["metrics"]["clipped"]["mae"] for s in (a,b))
    result.update(clipped_prediction_difference={
        "mean_absolute":fsum(r["clipped_prediction_difference"]["mean_absolute"]*r["n_compared"] for r in rows)/total,
        "maximum_absolute":max(r["clipped_prediction_difference"]["maximum_absolute"] for r in rows),
        "changed_actor_forecast_count":sum(r["clipped_prediction_difference"]["changed_actor_count"] for r in rows)},
        clipped_pooled_mae_difference_b_minus_a=mb-ma,
        clipped_pooled_mae_range={"minimum":min(ma,mb),"maximum":max(ma,mb)})
    baseline=models[a]["own_lag_ols"]["metrics"]
    if baseline is not None:
        da,db=ma-baseline["clipped"]["mae"],mb-baseline["clipped"]["mae"]
        result["relative_to_own"]={"mae_minus_own":{a:da,b:db},
            "directions":{a:_direction(da),b:_direction(db)},"same_direction":_direction(da)==_direction(db)}
    return result


def evaluate_review_forecasts(dataset,cases,study_plan,review_bundles,sensitivity_plan,outcomes,plan):
    """Recompute every predeclared retrospective fold; no partial-fold averages."""
    sf._check_hash(plan,"plan_hash")
    sensitivity=sn.evaluate_review_sensitivity(dataset,cases,study_plan,review_bundles,sensitivity_plan)
    rebuilt=_make_plan(dataset,sensitivity,sensitivity_plan,outcomes,source=plan["outcome_source"],
        action=plan["action"],initial_history_waves=plan["initial_history_waves"],
        outcome_schedule=plan["outcome_schedule"],initial_outcome_cutoff=plan["initial_outcome_cutoff"])
    if rebuilt!=plan:
        raise ValueError("review forecast plan does not replay exactly")
    folds=[_fold(dataset,sensitivity,sensitivity_plan,outcomes,plan,fold) for fold in plan["folds"]]
    total=len(plan["actors"])*len(folds)
    models={scenario:{name:_pool(folds,scenario,name,total) for name in MODELS} for scenario in sn.SCENARIOS}
    result={"schema":RESULT,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "fold_count":len(folds),"actor_forecast_count":total,"folds":folds,
        "models":models,"paired":{name:_aggregate(folds,models,name,total) for name in MODELS},
        "comparison_tolerance":TOLERANCE,"runtime":_runtime(),
        "interpretation":"RETROSPECTIVE_CONDITIONAL_MODEL_SENSITIVITY_NOT_PROSPECTIVE_FORECAST_VALIDATION",
        "range_meaning":"TWO_DECLARED_REVIEW_ALTERNATIVES_NOT_STATISTICAL_INTERVAL",
        "feature_availability_at_origin_established":False,"external_issuance_attested":False,
        "empirical_accuracy_established":False,"probabilities_assigned":False,
        "raw_records_exported":False,"individual_predictions_exported":False,
        "observation_status":"NOT_ADMITTED","qualification_status":"NOT_ESTABLISHED",
        "network_mutated":False,"causal_effect_identified":False}
    result["result_hash"]=_digest(result)
    return result
