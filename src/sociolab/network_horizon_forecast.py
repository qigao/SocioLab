"""Direct-horizon synthetic directed endpoint forecasts over exact R5 receipts.

The target is a later observed endpoint of the same relation instrument, not
an event count, an independently collected empirical source or a simulation.
Reuse the canonical bitset endpoint transition arithmetic; no graph completion.
"""
from copy import deepcopy
from math import fsum

from . import observation_protocol as op
from . import observation_store as receipts
from . import observation_timeline as timeline
from .observation_alignment import _capture_point,_selected_sequences
from .observation_changes import _cursor
from .partial_changes import _period_report,_EndpointWave
from .semantic_llm import _digest
from .tracking_store import _locked_store

PLAN="sociolab.network-horizon-forecast-plan.v1"
FORECAST="sociolab.network-horizon-forecast.v1"
SCORE="sociolab.network-horizon-forecast-score.v1"
EVALUATION="sociolab.network-horizon-forecast-evaluation.v1"
STATES=("absent","present")
MODELS=("persistence","direct_transition_frequency")


def freeze_network_forecast_plan(frozen,*,initial_history_waves,horizons):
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
    folds=[]
    for i in range(initial_history_waves-1,len(waves)-max(horizons)):
        folds.append({"origin_wave_id":waves[i]["wave_id"],"history_wave_count":i+1,
            "issue_as_of":waves[i]["receipt_deadline"],
            "targets":[{"horizon":h,"wave_id":waves[i+h]["wave_id"],
                "observed_at":waves[i+h]["observed_at"],"score_as_of":waves[i+h]["receipt_deadline"]}
                for h in horizons]})
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY","frozen":deepcopy(frozen),
        "initial_history_waves":initial_history_waves,"horizons":horizons[:],"folds":folds,
        "models":list(MODELS),"target":"DIRECTED_RELATION_ENDPOINT_PRESENT",
        "receipt_policy":"EXACT_REGISTERED_WAVE_DEADLINE_CHECKPOINT",
        "training_policy":"PAST_KNOWN_ENDPOINT_PAIRS_DIRECT_PER_HORIZON",
        "primary_metric":"BRIER_ON_COMPLETE_ORIGIN_KNOWN_RISK_SET",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify_plan(plan):
    if type(plan) is not dict or plan.get("schema")!=PLAN:
        raise ValueError("invalid network horizon plan")
    if plan!=freeze_network_forecast_plan(plan["frozen"],
            initial_history_waves=plan["initial_history_waves"],horizons=plan["horizons"]):
        raise ValueError("network horizon plan does not replay exactly")
    return plan["frozen"]["protocol"]


def _fold(plan,origin):
    matches=[f for f in plan["folds"] if f["origin_wave_id"]==origin]
    if len(matches)!=1:
        raise ValueError("origin must be in frozen network forecast schedule")
    return matches[0]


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
        wave=protocol["waves"][index]
        # Exact deadline plus closure excludes both an early snapshot and
        # a later revision, and fixes the original source-time target.
        relation,_,metadata=_capture_point(state,protocol,wave,wave["receipt_deadline"],expected)
        if metadata["actor_status_disagreement_count"]:
            relation=_EndpointWave(relation.time_index,relation.source_revision,
                ((0,0),)*len(protocol["actors"]))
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


def _risk(wave):
    known=sum(k.bit_count() for k,_ in wave.masks)
    present=sum(p.bit_count() for _,p in wave.masks)
    return {"absent":known-present,"present":present}


def _fit_horizons(fold,selected):
    """Two state strata, fitted separately at each direct horizon."""
    n=fold["history_wave_count"]
    origin=selected[n-1][0]
    universe=len(origin.masks)*(len(origin.masks)-1)
    risk=_risk(origin)
    result=[]
    for target in fold["targets"]:
        h=target["horizon"]
        counts={a:{b:0 for b in (*STATES,"unknown")} for a in (*STATES,"unknown")}
        for i in range(n-h):
            table=_counts(selected[i][0],selected[i+h][0],universe)
            for a in counts:
                for b in counts[a]:
                    counts[a][b]+=table[a][b]
        probabilities={}
        for a in STATES:
            total=counts[a]["absent"]+counts[a]["present"]
            probabilities[a]=counts[a]["present"]/total if total else None
        result.append({"horizon":h,"target":deepcopy(target),"training_endpoint_pairs":n-h,
            "training_transition_counts":counts,"origin_risk_counts":dict(risk),
            "origin_unknown_dyads":universe-sum(risk.values()),
            "probability_present":{
                "persistence":{"absent":0.0,"present":1.0},
                "direct_transition_frequency":probabilities}})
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
    for state in STATES:
        counts=table[state]
        planned=risk[state]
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
    loss=fsum(row["brier_sum_observed"] for row in strata.values() if row["brier_sum_observed"] is not None)
    return {"status":"OK" if planned and scored==planned else "NOT_ESTIMABLE",
        "n_planned":planned,"n_scored":scored,
        "brier_observed":loss/scored if scored else None,
        "brier_complete":loss/planned if planned and scored==planned else None,
        "strata":strata}


def score_network_forecast(path,plan,forecast,*,target_cursors):
    protocol=_verify_plan(plan)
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
    universe=len(protocol["actors"])*(len(protocol["actors"])-1)
    results=[]
    for estimate,cursor in zip(forecast["horizon_forecasts"],target_cursors):
        h=estimate["horizon"]
        relation,meta=selected[n-1+h]
        table=_counts(origin,relation,universe)
        results.append({"horizon":h,"target_cursor":deepcopy(cursor),
            "target_metadata_hash":_digest(meta),"transition_counts":table,
            "observed_formations":table["absent"]["present"],
            "observed_dissolutions":table["present"]["absent"],
            "models":{name:_score_model(probabilities,table,estimate["origin_risk_counts"])
                for name,probabilities in estimate["probability_present"].items()}})
    result={"schema":SCORE,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "forecast_hash":forecast["forecast_hash"],"origin_wave_id":fold["origin_wave_id"],
        "horizons":results,"qualification_status":"NOT_ESTABLISHED",
        "probability_calibration_established":False,"causal_effect_identified":False}
    result["score_hash"]=_digest(result)
    return result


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
    summary=[]
    for i,h in enumerate(plan["horizons"]):
        rows=[s["horizons"][i] for s in scores]
        models={}
        for name in MODELS:
            results=[row["models"][name] for row in rows]
            planned=sum(row["n_planned"] for row in results)
            scored=sum(row["n_scored"] for row in results)
            complete=all(row["brier_complete"] is not None for row in results)
            value=(fsum(row["brier_complete"]*row["n_planned"] for row in results)/planned
                if complete else None)
            models[name]={"n_planned":planned,"n_scored":scored,
                "brier_complete":value,"unavailable_origins":[s["origin_wave_id"]
                    for s,row in zip(scores,results) if row["brier_complete"] is None]}
        a,b=(models[name]["brier_complete"] for name in MODELS)
        summary.append({"horizon":h,"models":models,
            "direct_minus_persistence_brier":None if a is None or b is None else b-a})
    result={"schema":EVALUATION,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "fold_count":len(scores),"scores":scores,"horizons":summary,
        "qualification_status":"NOT_ESTABLISHED","empirical_accuracy_established":False,
        "probability_calibration_established":False,"causal_effect_identified":False}
    result["result_hash"]=_digest(result)
    return result
