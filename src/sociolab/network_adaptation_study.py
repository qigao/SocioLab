"""Prospective synthetic comparison of training-history policies.

Use the existing committed receipt runner, sentinel monitor, direct frequency
estimator and score arithmetic. No online production model replacement.
"""
from copy import deepcopy
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory

from . import network_horizon_forecast as nf
from . import network_monitor_study as ns
from . import network_monitor_calibration as nc
from .semantic_llm import _digest

PLAN="sociolab.network-adaptation-study-plan.v1"
REPORT="sociolab.network-adaptation-study-report.v2"
FORECAST="sociolab.network-adaptation-forecast.v1"
EPOCH="sociolab.network-adaptation-epoch.v1"
ARMS=("fixed","expanding","rolling","drift_triggered")


def freeze_network_adaptation_study(study,*,selected_policy,excluded_seeds,
        rolling_history_waves,minimum_known_pairs_per_state,minimum_refit_gap_waves):
    ns._verify(study)
    plan=study["forecast_plan"]
    if (type(selected_policy) is not dict or selected_policy.get("schema")!=nc.POLICY or
            selected_policy.get("policy_hash")!=_digest({k:v for k,v in selected_policy.items()
                if k!="policy_hash"}) or selected_policy.get("thresholds")!=study["monitor_plan"]["thresholds"]):
        raise ValueError("exact declared selected monitor policy required")
    if (type(excluded_seeds) is not list or not excluded_seeds or
            any(type(seed) is not int or not 0<=seed<2**32 for seed in excluded_seeds) or
            excluded_seeds!=sorted(set(excluded_seeds))):
        raise ValueError("sorted distinct prior-study seeds required")
    if set(excluded_seeds)&{seed for values in study["seeds"].values() for seed in values}:
        raise ValueError("adaptation seeds must be disjoint from prior study seeds")
    if (type(rolling_history_waves) is not int or
            not max(plan["horizons"])+1<=rolling_history_waves<=plan["initial_history_waves"]):
        raise ValueError("rolling history must support every horizon at initial issuance")
    if type(minimum_known_pairs_per_state) is not int or minimum_known_pairs_per_state<1:
        raise ValueError("positive minimum known training pairs required")
    if type(minimum_refit_gap_waves) is not int or minimum_refit_gap_waves<1:
        raise ValueError("positive refit gap required")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY","study":deepcopy(study),
        "declared_selected_policy":deepcopy(selected_policy),"excluded_seeds":excluded_seeds[:],
        "rolling_history_waves":rolling_history_waves,
        "minimum_known_pairs_per_state":minimum_known_pairs_per_state,
        "minimum_refit_gap_waves":minimum_refit_gap_waves,
        "model":"direct_transition_frequency","arms":list(ARMS),
        "sentinel":"model.persistence.brier_increase",
        "refit_policy":"FRESH_HORIZON_ALARM_COMPLETE_ROLLING_HISTORY_SUPPORTED_STATES_MINIMUM_GAP",
        "evaluation_policy":"ALL_ORIGINS_AND_FIXED_LATE_ORIGINS_FULL_DYAD_RISK",
        "declared_policy_provenance_externally_verified":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify(plan):
    if type(plan) is not dict or plan.get("schema")!=PLAN:
        raise ValueError("invalid network adaptation study")
    if plan!=freeze_network_adaptation_study(plan["study"],selected_policy=plan["declared_selected_policy"],
            **{key:plan[key] for key in ("excluded_seeds","rolling_history_waves",
                "minimum_known_pairs_per_state","minimum_refit_gap_waves")}):
        raise ValueError("network adaptation study does not replay exactly")


def _epoch(cursors,h,start,stop,counts,minimum,complete):
    support={state:counts[state]["absent"]+counts[state]["present"] for state in nf.STATES}
    probabilities=nf._frequency_probabilities(counts,nf.STATES)
    for state in nf.STATES:
        if support[state]<minimum:
            probabilities[state]=None
    result={"schema":EPOCH,"horizon":h,"start_wave_index":start,"end_wave_index":stop-1,
        "training_cursors":deepcopy(cursors[start:stop]),"training_endpoint_pairs":stop-start-h,
        "training_transition_counts":deepcopy(counts),"known_training_pairs_by_state":support,
        "complete_training_history":complete,"probability_present":probabilities}
    result["epoch_hash"]=_digest(result)
    return result


def _complete_history(history,start,stop):
    return all(all(known.bit_count()==len(history[i][0].masks)-1
        for known,_ in history[i][0].masks) for i in range(start,stop))


def _decision(plan,monitor,h,cursor,index,active,rolling,*,last_switch=None):
    group=next(row for row in monitor["horizons"] if row["horizon"]==h)
    latest=group["comparisons"][-1] if group["comparisons"] else None
    result={"monitor_report_hash":monitor["result_hash"],"comparison_hash":None,
        "sentinel":None,"status":"KEEP_NO_FRESH_COMPARISON"}
    if latest is None or latest["rolling"]["evidence"][-1]["target_cursor"]!=cursor:
        return result
    signal=latest["signals"]["models"]["persistence"]["brier_increase"]
    result.update(comparison_hash=_digest(latest),sentinel=deepcopy(signal))
    if signal["status"]=="NOT_ESTIMABLE":
        result["status"]="KEEP_UNAVAILABLE_SENTINEL"
    elif signal["status"]!="THRESHOLD_CROSSED":
        result["status"]="KEEP_WITHIN_THRESHOLD"
    elif index-(active["end_wave_index"] if last_switch is None else last_switch)<plan["minimum_refit_gap_waves"]:
        result["status"]="KEEP_MINIMUM_REFIT_GAP"
    elif not rolling["complete_training_history"]:
        result["status"]="KEEP_INCOMPLETE_HISTORY"
    elif any(p is None for p in rolling["probability_present"].values()):
        result["status"]="KEEP_UNSUPPORTED_TRAINING"
    else:
        result["status"]="REFIT"
    return result


class _AdaptiveRun:
    """Research-only tracker invoked at actual committed synthetic deadlines."""
    def __init__(self,plan,*,recovery=None):
        self.plan=plan
        self.recovery=recovery
        self.arms=ARMS if recovery is None else (*ARMS,"recovery_aware")
        self.issued={}
        self.scores={}
        self.fixed={}
        self.active={}
        self.refits=[]

    def clear(self):
        """Evict all retained prediction, score and model state."""
        self.issued.clear()
        self.scores.clear()
        self.fixed.clear()
        self.active.clear()
        self.refits.clear()
        if self.recovery is not None:
            self.recovery.clear()

    def advance(self,forecast_plan,cursors,history,forecasts,scores,monitor,*,current):
        if not cursors:
            return
        n=len(cursors)
        index=n-1
        # Score only saved, earlier-origin forecasts against newly matured
        # canonical target counts; do not estimate again during scoring.
        for origin,forecast in self.issued.items():
            for estimate in forecast["horizons"]:
                h=estimate["horizon"]
                key=(origin,h)
                if key in self.scores or key not in scores:
                    continue
                base=scores[key]
                risk=estimate["origin_risk"]
                scored={arm:nf._score_model(epoch["probability_present"],
                    base["transition_counts"],risk) for arm,epoch in estimate["arms"].items()}
                value={"forecast_hash":forecast["forecast_hash"],"horizon":h,
                    "target_cursor":deepcopy(base["target_cursor"]),
                    "canonical_score_hash":_digest(base),"universe":estimate["universe"],
                    "transition_counts":deepcopy(base["transition_counts"]),"models":scored}
                if self.recovery is not None:
                    value["shadow_evaluation"]=self.recovery.score(forecast,estimate,base)
                value["score_hash"]=_digest(value)
                self.scores[key]=value
        fold=next((f for f in forecast_plan["folds"] if f["history_wave_count"]==n),None)
        if fold is None or current!=cursors[-1]:
            return
        origin=fold["origin_wave_id"]
        # Exact canonical issuance is necessary. Repeated refresh is
        # idempotent; missed origins cannot be reconstructed retrospectively.
        if origin in self.issued or origin not in forecasts:
            return
        baseline=forecasts[origin]
        minimum=self.plan["minimum_known_pairs_per_state"]
        start=n-self.plan["rolling_history_waves"]
        universe=len(history[index][0].masks)*(len(history[index][0].masks)-1)
        horizons=[]
        for base in baseline["horizon_forecasts"]:
            h=base["horizon"]
            expanding=_epoch(cursors,h,0,n,base["training_transition_counts"],minimum,
                _complete_history(history,0,n))
            if start==0:
                rolling=expanding
            else:
                rolling=_epoch(cursors,h,start,n,nf._direct_transition_counts(history,start,n,h),minimum,
                    _complete_history(history,start,n))
            if h not in self.fixed:
                self.fixed[h]=expanding
                self.active[h]=expanding
                decision={"status":"INITIALIZE","monitor_report_hash":monitor["result_hash"],
                    "comparison_hash":None,"sentinel":None}
            else:
                decision=_decision(self.plan,monitor,h,current,index,self.active[h],rolling)
                if decision["status"]=="REFIT":
                    self.active[h]=rolling
                    self.refits.append({"horizon":h,"origin_wave_index":index,
                        "epoch_hash":rolling["epoch_hash"],"decision":deepcopy(decision)})
            estimate={"horizon":h,"universe":universe,
                "origin_risk":deepcopy(base["model_origin_risk_counts"]["direct_transition_frequency"]),
                "decision":decision,"arms":deepcopy({"fixed":self.fixed[h],"expanding":expanding,
                    "rolling":rolling,"drift_triggered":self.active[h]})}
            if self.recovery is not None:
                recovery=self.recovery.issue(self.plan,monitor,h,current,index,expanding,rolling)
                estimate["arms"]["recovery_aware"]=deepcopy(recovery["active_epoch"])
                estimate["recovery"]=recovery
            horizons.append(estimate)
        result={"schema":FORECAST,"study_plan_hash":self.plan["plan_hash"],
            "forecast_plan_hash":forecast_plan["plan_hash"],"canonical_forecast_hash":baseline["forecast_hash"],
            "origin_wave_id":origin,"origin_wave_index":index,"issuance_head":deepcopy(current),
            "horizons":horizons}
        result["forecast_hash"]=_digest(result)
        self.issued[origin]=result

    def _summary(self,origins,h):
        models={}
        for arm in self.arms:
            values=[(self.scores[origin,h]["universe"],self.scores[origin,h]["models"][arm])
                for origin in origins]
            planned=sum(size for size,_ in values)
            unavailable=[origin for origin,(size,score) in zip(origins,values)
                if score["n_planned"]!=size or score["brier_complete"] is None]
            models[arm]={"n_universe_dyads":planned,
                "n_origin_known":sum(score["n_planned"] for _,score in values),
                "n_scored":sum(score["n_scored"] for _,score in values),
                "unavailable_origins":unavailable,"brier_full_universe":None if unavailable or not planned else
                    fsum(size*score["brier_complete"] for size,score in values)/planned}
        differences={}
        for candidate in self.arms[3:]:
            for arm in self.arms[:self.arms.index(candidate)]:
                a=models[candidate]["brier_full_universe"]
                b=models[arm]["brier_full_universe"]
                differences[candidate+"_minus_"+arm]=None if a is None or b is None else a-b
        return {"origin_count":len(origins),"models":models,"paired_brier_differences":differences}

    def _phase_evaluation(self,origins,h):
        # Evaluation bins are fixed by the registered latent schedule, never
        # used by the update decision. A forecast spans the destination waves
        # origin+1 through origin+h, which may cross a rate-phase boundary.
        phases=ns._phase_ranges(self.plan["study"])
        targets={phase["phase_id"]:[] for phase in phases}
        targets["boundary_crossing"]=[]
        timing=[]
        for origin in origins:
            index=self.issued[origin]["origin_wave_index"]
            name=next((p["phase_id"] for p in phases
                if p["start_wave_index"]<=index+1 and index+h<p["stop_wave_index"]),
                "boundary_crossing")
            targets[name].append(origin)
        evaluation=[{"phase_id":name,"origins":members,"metrics":self._summary(members,h)}
            for name,members in targets.items()]
        for phase in phases:
            start,stop=phase["start_wave_index"],phase["stop_wave_index"]
            issued=[self.issued[origin] for origin in origins
                if start<=self.issued[origin]["origin_wave_index"]<stop]
            refits=[r["origin_wave_index"] for r in self.refits
                if r["horizon"]==h and start<=r["origin_wave_index"]<stop]
            ages=[]
            for forecast in issued:
                estimate=next(e for e in forecast["horizons"] if e["horizon"]==h)
                ages.append(estimate["arms"]["drift_triggered"]["end_wave_index"])
            timing.append({**phase,"issued_origin_count":len(issued),
                "refit_origin_indices":refits,"refit_count":len(refits),
                "active_epoch_predates_phase_count":sum(end<start for end in ages),
                "first_refit_offset":refits[0]-start if refits else None})
        return evaluation,timing

    def finish(self,forecast_plan):
        origins=[f["origin_wave_id"] for f in forecast_plan["folds"]]
        if list(self.issued)!=origins or len(self.scores)!=len(origins)*len(forecast_plan["horizons"]):
            raise ValueError("adaptive comparison requires every planned forecast and score")
        late=[origin for origin in origins if self.issued[origin]["origin_wave_index"]>=
            self.plan["study"]["change_wave_index"]]
        horizons=[]
        for h in forecast_plan["horizons"]:
            epochs={}
            for arm in self.arms:
                unique={estimate["arms"][arm]["epoch_hash"]:estimate["arms"][arm]
                    for origin in origins for estimate in self.issued[origin]["horizons"]
                    if estimate["horizon"]==h}
                epochs[arm]={"logical_fit_count":len(unique),
                    "logical_training_endpoint_pairs":sum(epoch["training_endpoint_pairs"] for epoch in unique.values())}
            evaluation,timing=self._phase_evaluation(origins,h)
            horizons.append({"horizon":h,"all_origins":self._summary(origins,h),
                "late_origins":self._summary(late,h),"logical_training_work":epochs,
                "phase_evaluation":evaluation,"phase_refit_timing":timing,
                "refit_count":sum(row["horizon"]==h for row in self.refits)})
        return {"forecasts":list(self.issued.values()),"scores":[self.scores[origin,h]
            for origin in origins for h in forecast_plan["horizons"]],
            "refits":self.refits,"horizons":horizons}


def _aggregate(rows):
    horizons=[]
    for i,group in enumerate(rows[0]["horizons"]):
        phases={}
        for phase in ("all_origins","late_origins"):
            metrics={}
            for key in group[phase]["paired_brier_differences"]:
                values=[row["horizons"][i][phase]["paired_brier_differences"][key] for row in rows]
                metrics[key]={"n_planned":len(rows),"n_available":sum(v is not None for v in values),
                    "mean_difference":None if any(v is None for v in values) else fsum(values)/len(values)}
            phases[phase]=metrics
        horizons.append({"horizon":group["horizon"],"comparisons":phases,
            "total_refits":sum(row["horizons"][i]["refit_count"] for row in rows)})
    return {"replicate_count":len(rows),"horizons":horizons}


def _run_policies(study,plans,*,tracker_factory=lambda name,plan:_AdaptiveRun(plan)):
    """Share each actual committed trajectory and monitor across registered policies."""
    results={name:[] for name in plans}
    with TemporaryDirectory(prefix="sociolab-adaptation-") as tmp:
        for condition in ns.CONDITIONS:
            for seed in study["seeds"][condition]:
                trackers={name:tracker_factory(name,plan) for name,plan in plans.items()}
                def advance(*args):
                    for tracker in trackers.values():
                        tracker.advance(*args,current=args[1][-1])
                forecast_plan,monitor,report,final,_=ns._run_replication(study,condition,seed,
                    Path(tmp)/f"{condition}-{seed}",on_deadline=advance)
                evidence={"condition":condition,"seed":seed,"forecast_plan_hash":forecast_plan["plan_hash"],
                    "monitor_plan_hash":monitor["plan_hash"],"monitor_report_hash":report["result_hash"],
                    "final_checkpoint_hash":final["checkpoint_hash"],
                    "committed_request_count":final["sequence"]}
                for name,tracker in trackers.items():
                    results[name].append({**evidence,**tracker.finish(forecast_plan)})
    return results


def run_network_adaptation_study(plan):
    _verify(plan)
    rows=_run_policies(plan["study"],{"registered":plan})["registered"]
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "replicates":rows,"conditions":{condition:_aggregate([row for row in rows
            if row["condition"]==condition]) for condition in ns.CONDITIONS},
        "work_unit":"LOGICAL_EPOCH_FITS_AND_TRAINING_PAIRS_NOT_WALL_TIME",
        "production_model_update":False,"empirical_accuracy_established":False,
        "statistical_significance_established":False,"qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
