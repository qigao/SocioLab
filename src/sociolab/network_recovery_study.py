"""Prospective reuse of retained model epochs on committed synthetic trajectories.

The existing adaptation tracker supplies immutable estimates and scores. An
archive candidate is evaluated only on shadows actually issued before their
targets, never by retrospectively scoring a newly fitted model.
"""
from copy import deepcopy
from math import fsum

from . import network_adaptation_study as adaptation
from . import network_adaptation_sensitivity as sensitivity
from . import network_horizon_forecast as nf
from . import network_monitor_study as ns
from . import observation_protocol as op
from .semantic_llm import _digest

PLAN="sociolab.network-recovery-study-plan.v1"
REPORT="sociolab.network-recovery-study-report.v1"
SHADOW="sociolab.network-recovery-shadow-score.v1"
MAX_ARCHIVE_EPOCHS=6


def freeze_network_recovery_study(scenarios,*,shadow_origins,minimum_brier_gain,archive_capacity):
    if type(scenarios) is not list or not 2<=len(scenarios)<=sensitivity.MAX_SCENARIOS:
        raise ValueError("two to four registered recovery scenarios required")
    if type(shadow_origins) is not int or not 2<=shadow_origins<=4:
        raise ValueError("two to four contiguous matured shadow origins required")
    if type(minimum_brier_gain) not in (int,float) or not 0<minimum_brier_gain<=1:
        raise ValueError("positive registered Brier improvement margin required")
    if type(archive_capacity) is not int or not 2<=archive_capacity<=MAX_ARCHIVE_EPOCHS:
        raise ValueError("archive must retain two to six epochs per horizon")
    ids=set()
    seeds=set()
    schedules=set()
    baseline=None
    for scenario in scenarios:
        op._fields(scenario,"scenario_id adaptation_plan","recovery scenario")
        name=scenario["scenario_id"]
        op._id(name,"recovery scenario ID")
        plan=scenario["adaptation_plan"]
        adaptation._verify(plan)
        study=plan["study"]
        schedule=tuple(p for phase in study["regime_phases"] for p in phase["flip_rates"])
        if name in ids or schedule in schedules:
            raise ValueError("distinct recovery scenarios and regime schedules required")
        ids.add(name)
        schedules.add(schedule)
        if study["baseline_flip_rate"] not in schedule:
            raise ValueError("recovery scenario must register a baseline-rate return")
        current={k:v for k,v in plan.items() if k not in ("study","plan_hash")}
        current["study"]={k:v for k,v in study.items() if k not in
            ("seeds","regime_phases","plan_hash")}
        if baseline is None:
            baseline=current
        elif baseline!=current:
            raise ValueError("recovery scenarios must share the same registered settings")
        new_seeds={seed for group in study["seeds"].values() for seed in group}
        if seeds&new_seeds:
            raise ValueError("distinct trajectory seeds across recovery scenarios required")
        seeds.update(new_seeds)
        # Every horizon needs a scheduled origin with enough earlier matured
        # shadows. Inadequate later phase opportunities remain explicit.
        folds=study["forecast_plan"]["folds"]
        if len(folds)<shadow_origins+max(study["forecast_plan"]["horizons"]):
            raise ValueError("insufficient prospective shadow comparison opportunities")
    if len(seeds)>sensitivity.MAX_TRAJECTORIES:
        raise ValueError("recovery trajectory budget exceeded")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY","scenarios":deepcopy(scenarios),
        "shadow_origins":shadow_origins,"minimum_brier_gain":minimum_brier_gain,
        "archive_capacity":archive_capacity,"trajectory_count":len(seeds),
        "candidate_policy":"INITIAL_AND_PREVIOUSLY_ACTIVE_EPOCHS_ONLY",
        "comparison_policy":"EXACT_CONTIGUOUS_MATURED_PROSPECTIVE_FULL_RISK_SHADOWS",
        "switch_policy":"REUSE_WITH_GAIN_ELSE_FRESH_ALARM_REFIT_AFTER_ACTIVE_SHADOW_EVIDENCE",
        "eviction_policy":"PRESERVE_INITIAL_AND_CURRENT_EVICT_OLDEST_INACTIVE",
        "selection_policy":"NO_TUNING_OR_POLICY_SELECTION",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify(plan):
    if type(plan) is not dict or plan.get("schema")!=PLAN:
        raise ValueError("invalid network recovery study")
    if plan!=freeze_network_recovery_study(plan["scenarios"],
            **{key:plan[key] for key in ("shadow_origins","minimum_brier_gain","archive_capacity")}):
        raise ValueError("network recovery study does not replay exactly")


class _RecoveryState:
    """Per-horizon research archive; never receives the latent rate schedule."""
    def __init__(self,settings):
        self.settings={k:settings[k] for k in
            ("shadow_origins","minimum_brier_gain","archive_capacity")}
        self.study_plan_hash=settings["plan_hash"]
        self.archives={}
        self.initial={}
        self.active={}
        self.last_switch={}
        self.shadows={}

    def clear(self):
        self.archives.clear()
        self.initial.clear()
        self.active.clear()
        self.last_switch.clear()
        self.shadows.clear()

    def score(self,forecast,estimate,base):
        h=estimate["horizon"]
        index=forecast["origin_wave_index"]
        candidates={}
        for epoch in estimate["recovery"]["shadow_epochs"]:
            row=nf._score_model(epoch["probability_present"],base["transition_counts"],
                estimate["origin_risk"])
            complete=row["n_planned"]==estimate["universe"] and row["brier_complete"] is not None
            candidates[epoch["epoch_hash"]]={"n_planned":row["n_planned"],
                "n_scored":row["n_scored"],"brier_full_universe":row["brier_complete"] if complete else None}
        result={"schema":SHADOW,"forecast_hash":forecast["forecast_hash"],"origin_wave_index":index,
            "horizon":h,"target_cursor":deepcopy(base["target_cursor"]),
            "universe":estimate["universe"],"candidates":candidates}
        result["shadow_score_hash"]=_digest(result)
        self.shadows[h,index]=result
        return deepcopy(result)

    def _comparison(self,h,index,cursor):
        size=self.settings["shadow_origins"]
        indices=list(range(index-h-size+1,index-h+1))
        rows=[self.shadows.get((h,i)) for i in indices]
        # Never skip an unavailable origin or reuse a stale target comparison.
        current=rows[-1]
        ready=all(row is not None for row in rows) and current["target_cursor"]==cursor
        evidence=[None if row is None else {k:deepcopy(row[k]) for k in
            ("origin_wave_index","target_cursor","shadow_score_hash")} for row in rows]
        candidates={}
        for key in self.archives[h]:
            values=[None if row is None else row["candidates"].get(key) for row in rows]
            available=[v for v in values if v is not None and v["brier_full_universe"] is not None]
            candidates[key]={"n_required":size,"n_available":len(available),
                "brier_full_universe":(fsum(v["brier_full_universe"] for v in available)/size
                    if ready and len(available)==size else None)}
        return {"origin_wave_indices":indices,"evidence":evidence,
            "complete_scheduled_window":ready,"candidates":candidates}

    def _remember(self,h,epoch):
        key=epoch["epoch_hash"]
        archive=self.archives[h]
        archive[key]=epoch
        self.active[h]=key
        evicted=None
        if len(archive)>self.settings["archive_capacity"]:
            evicted=min((k for k in archive if k not in (key,self.initial[h])),
                key=lambda k:(archive[k]["end_wave_index"],k))
            del archive[evicted]
        return evicted

    def issue(self,plan,monitor,h,cursor,index,expanding,rolling):
        evicted=None
        if h not in self.archives:
            key=expanding["epoch_hash"]
            self.archives[h]={key:expanding}
            self.initial[h]=key
            self.active[h]=key
            self.last_switch[h]=index
            decision={"status":"INITIALIZE","previous_epoch_hash":None,
                "selected_epoch_hash":key,"monitor_report_hash":monitor["result_hash"],
                "sentinel":None,"comparison":None,"evicted_epoch_hash":None}
        else:
            prior=self.active[h]
            active=self.archives[h][prior]
            base=adaptation._decision(plan,monitor,h,cursor,index,active,rolling,
                last_switch=self.last_switch[h])
            comparison=None
            status=base["status"]
            # Recovery is allowed even when the current sentinel is within
            # its threshold, but not with stale/unavailable evidence or
            # incomplete current training history.
            if status in ("REFIT","KEEP_WITHIN_THRESHOLD"):
                if index-self.last_switch[h]<plan["minimum_refit_gap_waves"]:
                    status="KEEP_MINIMUM_SWITCH_GAP"
                elif not rolling["complete_training_history"]:
                    status="KEEP_INCOMPLETE_HISTORY"
                else:
                    comparison=self._comparison(h,index,cursor)
                    active_loss=comparison["candidates"][prior]["brier_full_universe"]
                    if active_loss is None:
                        # Wait for the active epoch's own prospective shadows
                        # instead of repeatedly refitting an untested model.
                        status="KEEP_AWAITING_ACTIVE_SHADOW_EVIDENCE"
                    else:
                        eligible=[(value["brier_full_universe"],self.archives[h][key]["end_wave_index"],key)
                            for key,value in comparison["candidates"].items()
                            if key!=prior and value["brier_full_universe"] is not None and
                            active_loss-value["brier_full_universe"]>=self.settings["minimum_brier_gain"]]
                        if eligible:
                            _,_,winner=min(eligible)
                            self.active[h]=winner
                            self.last_switch[h]=index
                            status="REUSE_ARCHIVED_EPOCH"
                        elif base["status"]=="REFIT":
                            evicted=self._remember(h,rolling)
                            self.last_switch[h]=index
                            status="REFIT"
            decision={"status":status,"previous_epoch_hash":prior,"selected_epoch_hash":self.active[h],
                "monitor_report_hash":monitor["result_hash"],"sentinel":base["sentinel"],
                "monitor_comparison_hash":base["comparison_hash"],"comparison":comparison,
                "evicted_epoch_hash":evicted}
        archive=self.archives[h]
        return deepcopy({"recovery_plan_hash":self.study_plan_hash,"active_epoch":archive[self.active[h]],
            "shadow_epochs":list(archive.values()),"decision":decision})


def _recovery_summary(row,study):
    groups=[]
    for group in row["horizons"]:
        h=group["horizon"]
        phases=ns._phase_ranges(study)
        decisions=[]
        for forecast in row["forecasts"]:
            estimate=next(e for e in forecast["horizons"] if e["horizon"]==h)
            decision=estimate["recovery"]["decision"]
            decisions.append({"origin_wave_index":forecast["origin_wave_index"],
                "status":decision["status"],"epoch_hash":decision["selected_epoch_hash"],
                "epoch_end_wave_index":estimate["arms"]["recovery_aware"]["end_wave_index"],
                "evicted_epoch_hash":decision["evicted_epoch_hash"]})
        phase_actions=[]
        for phase in phases:
            rows=[d for d in decisions if phase["start_wave_index"]<=d["origin_wave_index"]<
                phase["stop_wave_index"]]
            refits=[d["origin_wave_index"] for d in rows if d["status"]=="REFIT"]
            reuses=[d["origin_wave_index"] for d in rows if d["status"]=="REUSE_ARCHIVED_EPOCH"]
            phase_actions.append({**phase,"issued_origin_count":len(rows),
                "refit_origin_indices":refits,"reuse_origin_indices":reuses,
                "n_refits":len(refits),"n_reuses":len(reuses)})
        groups.append({"horizon":h,"decisions":decisions,"phase_actions":phase_actions,
            "n_refits":sum(d["status"]=="REFIT" for d in decisions),
            "n_reuses":sum(d["status"]=="REUSE_ARCHIVED_EPOCH" for d in decisions),
            "n_evictions":sum(d["evicted_epoch_hash"] is not None for d in decisions),
            "n_waiting_for_active_evidence":sum(d["status"]=="KEEP_AWAITING_ACTIVE_SHADOW_EVIDENCE"
                for d in decisions)})
    return groups


def _condition_summary(rows):
    horizons=[]
    for i,group in enumerate(rows[0]["horizons"]):
        key="recovery_aware_minus_drift_triggered"
        comparisons={phase:sensitivity._difference([r["horizons"][i][phase]["paired_brier_differences"][key]
            for r in rows]) for phase in ("all_origins","late_origins")}
        phase_comparisons=[]
        for j,phase in enumerate(group["phase_evaluation"]):
            phase_comparisons.append({"phase_id":phase["phase_id"],
                "origin_count_per_trajectory":len(phase["origins"]),
                "recovery_minus_drift_triggered":sensitivity._difference([
                    row["horizons"][i]["phase_evaluation"][j]["metrics"]["paired_brier_differences"][key]
                    for row in rows]),
                "recovery_minus_fixed":sensitivity._difference([
                    row["horizons"][i]["phase_evaluation"][j]["metrics"]["paired_brier_differences"][
                        "recovery_aware_minus_fixed"] for row in rows])})
        actions=[row["recovery_actions"][i] for row in rows]
        phase_actions=[]
        for j,phase in enumerate(actions[0]["phase_actions"]):
            phase_actions.append({k:phase[k] for k in
                ("phase_id","rate_kind","issued_origin_count")} | {
                "n_refits":sum(a["phase_actions"][j]["n_refits"] for a in actions),
                "n_reuses":sum(a["phase_actions"][j]["n_reuses"] for a in actions)})
        work={k:sensitivity._difference([
            row["horizons"][i]["logical_training_work"]["recovery_aware"][k]-
            row["horizons"][i]["logical_training_work"]["drift_triggered"][k] for row in rows])
            for k in ("logical_fit_count","logical_training_endpoint_pairs")}
        horizons.append({"horizon":group["horizon"],"comparisons":comparisons,
            "phase_comparisons":phase_comparisons,"phase_actions":phase_actions,
            "logical_work_difference":work,"n_refits":sum(a["n_refits"] for a in actions),
            "n_reuses":sum(a["n_reuses"] for a in actions),
            "n_evictions":sum(a["n_evictions"] for a in actions),
            "n_waiting_for_active_evidence":sum(a["n_waiting_for_active_evidence"] for a in actions)})
    return {"replicate_count":len(rows),"horizons":horizons}


def _report(plan,scenarios):
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "trajectory_count":plan["trajectory_count"],"scenarios":scenarios,
        "policy_selected":False,"production_model_update":False,"empirical_accuracy_established":False,
        "statistical_significance_established":False,"qualification_status":"NOT_ESTABLISHED",
        "work_unit":"LOGICAL_EPOCH_FITS_NOT_SHADOW_SCORING_COST_OR_WALL_TIME"}
    result["result_hash"]=_digest(result)
    return result


def _run_recovery_studies(plans):
    """Execute registered parameter variants on one canonical receipt stream per seed."""
    for plan in plans.values():
        _verify(plan)
    registered=next(iter(plans.values()))["scenarios"]
    if any(plan["scenarios"]!=registered for plan in plans.values()):
        raise ValueError("recovery variants require identical registered scenarios")
    results={name:[] for name in plans}
    for scenario in registered:
        base=scenario["adaptation_plan"]
        study=base["study"]
        executed=adaptation._run_policies(study,{name:base for name in plans},
            tracker_factory=lambda name,policy:adaptation._AdaptiveRun(policy,
                recovery=_RecoveryState(plans[name])))
        for name,rows in executed.items():
            for row in rows:
                row["recovery_actions"]=_recovery_summary(row,study)
            results[name].append({"scenario_id":scenario["scenario_id"],
                "adaptation_plan_hash":base["plan_hash"],"phase_ranges":ns._phase_ranges(study),
                "replicates":rows,"conditions":{condition:_condition_summary([r for r in rows
                    if r["condition"]==condition]) for condition in ns.CONDITIONS}})
    return {name:_report(plan,results[name]) for name,plan in plans.items()}


def run_network_recovery_study(plan):
    """Compare the archive policy to the original drift-triggered arm."""
    return _run_recovery_studies({"registered":plan})["registered"]
