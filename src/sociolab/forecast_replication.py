"""Predeclared synthetic replicate studies with verified chronological scoring.

A replicate is the uncertainty unit, not an actor-time row. Distinct source
identities and declared seeds are provenance checks, not independent sampling
or externally attested preregistration.
"""
from collections import Counter
from copy import deepcopy
from statistics import mean, stdev

from . import semantic_forecast as sf
from .semantic_llm import _digest

PLAN="sociolab.synthetic-forecast-replication-plan.v1"
REPORT="sociolab.synthetic-forecast-replication-report.v1"
MAX_REPLICATES=32
TOLERANCE=1e-9


def _design(dataset,panel_plan,plan):
    settings={k:v for k,v in panel_plan["settings"].items() if k!="actors"}
    feature=plan["r5_feature"]
    r5=None
    if feature is not None:
        protocol=feature["frozen"]["protocol"]
        r5={"measure":feature["measure"],"relation":protocol["relation"],
            "behavior":protocol["behavior"],
            "clock":{k:v for k,v in feature["binding"]["clock"].items() if k!="run_id"},
            "state_directions":feature["binding"]["state_directions"]}
    return {"actor_count":len(plan["actors"]),"source_clock_kind":dataset.clock["kind"],
        "schedule":panel_plan["schedule"],"panel_settings":settings,
        "outcome_source":plan["outcome_source"],"action":plan["action"],
        "initial_history_waves":plan["initial_history_waves"],
        "folds":plan["folds"],"source_feature":plan["source_feature"],"r5_feature":r5,
        "candidate_models":plan["candidate_models"],"model_features":plan["model_features"],
        "primary_metric":plan["primary_metric"]}


def _plan(studies,*,registration):
    if type(studies) is not list or not 2<=len(studies)<=MAX_REPLICATES:
        raise ValueError("two to 32 declared replicate studies required")
    design=None
    rows=[]
    ids,seeds,sources,protocols=set(),set(),set(),set()
    for entry in studies:
        sf._fields(entry,"replicate_id condition seed dataset store panel_plan outcomes plan"+
            ("" if registration else " folds r5_path"),"replicate study")
        rid,condition,seed=(entry[k] for k in ("replicate_id","condition","seed"))
        for name,value in (("replicate ID",rid),("condition",condition)):
            sf._text(value,name)
            if len(value)>80:
                raise ValueError("replication label exceeds length budget")
        if rid in ids or type(seed) is not int or not 0<=seed<2**32 or seed in seeds:
            raise ValueError("distinct replicate IDs and declared uint32 seeds required")
        ids.add(rid)
        seeds.add(seed)
        dataset,store,panel_plan,outcomes,plan=(entry[k] for k in
            ("dataset","store","panel_plan","outcomes","plan"))
        sf._verify_plan(dataset,store,panel_plan,outcomes,plan)
        if registration:
            reg=panel_plan["registration"]
            if (len(dataset.records)!=reg["journal_cutoff"] or
                    len(store.records)!=reg["observation_cutoff"] or
                    len(outcomes.records)!=plan["registration_outcome_cutoff"]):
                raise ValueError("replication registration requires exact initial study prefixes")
        if (dataset.dataset_id in sources or outcomes.dataset_id in sources or
                dataset.dataset_id==outcomes.dataset_id):
            raise ValueError("distinct feature and outcome dataset IDs required across replicates")
        sources.update((dataset.dataset_id,outcomes.dataset_id))
        r5=plan["r5_feature"]
        protocol_hash=None if r5 is None else r5["frozen"]["protocol_hash"]
        if protocol_hash is not None:
            if protocol_hash in protocols:
                raise ValueError("R5 protocol cannot be reused across replicate studies")
            protocols.add(protocol_hash)
        current=_design(dataset,panel_plan,plan)
        if design is None:
            design=current
        elif current!=design:
            raise ValueError("replicates require identical frozen measurement and evaluation design")
        rows.append({"replicate_id":rid,"condition":condition,"seed":seed,
            "feature_dataset_id":dataset.dataset_id,"outcome_dataset_id":outcomes.dataset_id,
            "panel_plan_hash":panel_plan["plan_hash"],"forecast_plan_hash":plan["plan_hash"],
            "r5_protocol_hash":protocol_hash})
    counts=Counter(row["condition"] for row in rows)
    if any(n<2 for n in counts.values()):
        raise ValueError("at least two planned replicates per condition required")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "design":deepcopy(design),"replicates":rows,
        "conditions":dict(sorted(counts.items())),
        "replicate_unit":"DECLARED_SYNTHETIC_STUDY_NOT_ACTOR_TIME_ROW",
        "independence_attested":False,"external_registration_attested":False,
        "comparison_tolerance":TOLERANCE}
    result["plan_hash"]=_digest(result)
    return result


def freeze_forecast_replication(studies):
    """Freeze every study, condition and seed using its initial source prefixes."""
    return _plan(studies,registration=True)


def _distribution(values):
    return {"mean":mean(values),"sample_sd":stdev(values),
        "minimum":min(values),"maximum":max(values)}


def _complete(rows,values):
    missing=[row["replicate_id"] for row,value in zip(rows,values) if value is None]
    return {"status":"OK" if not missing else "NOT_ESTIMABLE",
        "n_available":len(rows)-len(missing),"n_planned":len(rows),
        "unavailable_replicates":missing}


def _condition(rows,design):
    evaluations=[row["evaluation"] for row in rows]
    models={}
    for name in design["model_features"]:
        values=[e["models"][name]["metrics"] for e in evaluations]
        summary=_complete(rows,values)
        summary["metrics"]=(None if summary["unavailable_replicates"] else
            {variant:{metric:_distribution([v[variant][metric] for v in values])
                for metric in ("mae","rmse")} for variant in ("raw","clipped")})
        # Per-origin complete coverage is separate from whole-study metrics.
        summary["origins"]=[]
        for i,fold in enumerate(design["folds"]):
            scores=[e["scores"][i]["models"][name]["clipped"] for e in evaluations]
            coverage=_complete(rows,scores)
            summary["origins"].append({"fold_id":fold["fold_id"],**coverage,
                "clipped_mae":None if coverage["unavailable_replicates"] else
                    _distribution([s["mae"] for s in scores])})
        models[name]=summary
    comparisons={}
    for name in evaluations[0]["clipped_pooled_mae_differences"]:
        values=[e["clipped_pooled_mae_differences"][name] for e in evaluations]
        summary=_complete(rows,values)
        summary["difference"]=None
        summary["direction_counts"]=None
        if not summary["unavailable_replicates"]:
            summary["difference"]=_distribution(values)
            summary["direction_counts"]={
                "lower_error":sum(v<-TOLERANCE for v in values),
                "within_tolerance":sum(abs(v)<=TOLERANCE for v in values),
                "higher_error":sum(v>TOLERANCE for v in values)}
        comparisons[name]=summary
    return {"replicate_count":len(rows),"models":models,"paired_mae_differences":comparisons,
        "dispersion":"DESCRIPTIVE_ACROSS_DECLARED_REPLICATES_NOT_CONFIDENCE_INTERVAL"}


def evaluate_forecast_replication(plan,studies):
    """Re-score all frozen studies; never accept caller-provided score summaries."""
    sf._check_hash(plan,"plan_hash")
    if plan!=_plan(studies,registration=False):
        raise ValueError("replication plan does not replay exactly")
    rows=[]
    for declared,entry in zip(plan["replicates"],studies):
        evaluation=sf.evaluate_semantic_forecasts(entry["dataset"],entry["store"],
            entry["panel_plan"],entry["outcomes"],entry["plan"],entry["folds"],
            r5_path=entry["r5_path"])
        rows.append({**declared,"evaluation":evaluation})
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "replicate_count":len(rows),"replicates":rows,
        "conditions":{name:_condition([r for r in rows if r["condition"]==name],plan["design"])
            for name in plan["conditions"]},
        "aggregation":"EQUAL_WEIGHT_STUDY_LEVEL_METRIC_DISTRIBUTIONS_WITHIN_CONDITION",
        "independence_attested":False,"confidence_intervals_computed":False,
        "external_registration_attested":False,"empirical_accuracy_established":False,
        "cross_population_transfer_established":False,"causal_effect_identified":False,
        "model_selected":False}
    result["result_hash"]=_digest(result)
    return result
