"""Matched, preregistered sensitivity of prospective training-history policies.

Run each actual synthetic receipt trajectory once. Compare all variants at
the same issuance and target checkpoints, with the same monitor and estimator.
This experiment is descriptive; it selects no production update policy.
"""
from copy import deepcopy
from math import fsum

from . import network_adaptation_study as adaptation
from . import network_monitor_study as ns
from . import observation_protocol as op
from .semantic_llm import _digest

PLAN="sociolab.network-adaptation-sensitivity-plan.v2"
REPORT="sociolab.network-adaptation-sensitivity-report.v2"
MAX_SCENARIOS=4
MAX_VARIANTS=6
MAX_TRAJECTORIES=36
PARAMETERS=("rolling_history_waves","minimum_known_pairs_per_state","minimum_refit_gap_waves")


def freeze_network_adaptation_sensitivity(scenarios,*,selected_policy,excluded_seeds,
        variants,reference_variant):
    if type(scenarios) is not list or not 2<=len(scenarios)<=MAX_SCENARIOS:
        raise ValueError("two to four registered shift scenarios required")
    if type(variants) is not list or not 2<=len(variants)<=MAX_VARIANTS:
        raise ValueError("two to six registered policy variants required")
    ids=set()
    settings=set()
    for variant in variants:
        op._fields(variant,"variant_id "+" ".join(PARAMETERS),"adaptation variant")
        name=variant["variant_id"]
        op._id(name,"adaptation variant ID")
        values=tuple(variant[key] for key in PARAMETERS)
        if any(type(value) is not int for value in values):
            raise ValueError("integer variant parameters required")
        if name in ids or values in settings:
            raise ValueError("distinct variant IDs and parameter settings required")
        ids.add(name)
        settings.add(values)
    if reference_variant not in ids:
        raise ValueError("registered reference variant required")
    scenario_ids=set()
    all_seeds=set()
    schedules=set()
    baseline=None
    for scenario in scenarios:
        op._fields(scenario,"scenario_id study","adaptation scenario")
        name=scenario["scenario_id"]
        op._id(name,"adaptation scenario ID")
        study=scenario["study"]
        ns._verify(study)
        schedule=tuple(rate for phase in study["regime_phases"] for rate in phase["flip_rates"])
        if name in scenario_ids or schedule in schedules:
            raise ValueError("distinct scenario IDs and regime rate schedules required")
        scenario_ids.add(name)
        schedules.add(schedule)
        current={k:v for k,v in study.items() if k not in ("seeds","regime_phases","plan_hash")}
        if baseline is None:
            baseline=current
        elif baseline!=current:
            raise ValueError("scenarios must share the same frozen design except seeds and regime schedule")
        seeds={seed for group in study["seeds"].values() for seed in group}
        if all_seeds&seeds:
            raise ValueError("distinct trajectory seeds across scenarios required")
        all_seeds.update(seeds)
        for variant in variants:
            adaptation.freeze_network_adaptation_study(study,selected_policy=selected_policy,
                excluded_seeds=excluded_seeds,**{key:variant[key] for key in PARAMETERS})
    if len(all_seeds)>MAX_TRAJECTORIES:
        raise ValueError("sensitivity trajectory budget exceeded")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "scenarios":deepcopy(scenarios),"variants":deepcopy(variants),
        "reference_variant":reference_variant,"selected_policy":deepcopy(selected_policy),
        "excluded_seeds":excluded_seeds[:],"trajectory_count":len(all_seeds),
        "comparison_policy":"MATCHED_FULL_UNIVERSE_BRIER_AND_LOGICAL_WORK_NO_POLICY_SELECTION",
        "refit_timing_policy":"STATIONARY_AND_PRECHANGE_UPDATES_SEPARATE_FROM_POSTCHANGE_DELAY",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify(plan):
    if type(plan) is not dict or plan.get("schema")!=PLAN:
        raise ValueError("invalid network adaptation sensitivity plan")
    if plan!=freeze_network_adaptation_sensitivity(plan["scenarios"],
            **{key:plan[key] for key in ("selected_policy","excluded_seeds","variants","reference_variant")}):
        raise ValueError("network adaptation sensitivity plan does not replay exactly")


def _difference(values):
    available=[value for value in values if value is not None]
    complete=len(available)==len(values)
    return {"n_planned":len(values),"n_available":len(available),
        "mean_difference":fsum(available)/len(values) if complete else None,
        "minimum_difference":min(available) if complete else None,
        "maximum_difference":max(available) if complete else None,
        "n_lower":sum(value<0 for value in available),
        "n_equal":sum(value==0 for value in available),
        "n_higher":sum(value>0 for value in available)}


def _compact(row,change):
    horizons=[]
    for group in row["horizons"]:
        h=group["horizon"]
        refits=[r["origin_wave_index"] for r in row["refits"] if r["horizon"]==h]
        before=[i for i in refits if i<change]
        after=[i for i in refits if i>=change]
        decisions={}
        for forecast in row["forecasts"]:
            estimate=next(e for e in forecast["horizons"] if e["horizon"]==h)
            status=estimate["decision"]["status"]
            decisions[status]=decisions.get(status,0)+1
        horizons.append({**group,"refit_origin_indices":refits,
            "prechange_refits":len(before),"postchange_refits":len(after),
            "first_postchange_refit_delay":after[0]-change if after else None,
            "decision_counts":decisions})
    return {"condition":row["condition"],"seed":row["seed"],
        "forecast_plan_hash":row["forecast_plan_hash"],"monitor_plan_hash":row["monitor_plan_hash"],
        "monitor_report_hash":row["monitor_report_hash"],"final_checkpoint_hash":row["final_checkpoint_hash"],
        "committed_request_count":row["committed_request_count"],
        "forecast_count":len(row["forecasts"]),"score_count":len(row["scores"]),
        "canonical_forecast_hashes":[f["canonical_forecast_hash"] for f in row["forecasts"]],
        "canonical_score_hashes":[s["canonical_score_hash"] for s in row["scores"]],
        "adaptation_result_hash":_digest(row),"horizons":horizons}


def _phase_comparisons(groups,refs):
    evaluation=[]
    for i,phase in enumerate(groups[0]["phase_evaluation"]):
        rows=[group["phase_evaluation"][i] for group in groups]
        other=[group["phase_evaluation"][i] for group in refs]
        deltas=[]
        for a,b in zip(rows,other):
            x=a["metrics"]["models"]["drift_triggered"]["brier_full_universe"]
            y=b["metrics"]["models"]["drift_triggered"]["brier_full_universe"]
            deltas.append(None if x is None or y is None else x-y)
        original={key:_difference([row["metrics"]["paired_brier_differences"][key]
            for row in rows]) for key in phase["metrics"]["paired_brier_differences"]}
        evaluation.append({"phase_id":phase["phase_id"],
            "origin_count_per_trajectory":len(phase["origins"]),
            "versus_reference":_difference(deltas),"original_arm_comparisons":original})
    timing=[]
    for i,phase in enumerate(groups[0]["phase_refit_timing"]):
        rows=[group["phase_refit_timing"][i] for group in groups]
        other=[group["phase_refit_timing"][i] for group in refs]
        offsets=[row["first_refit_offset"] for row in rows if row["first_refit_offset"] is not None]
        timing.append({key:phase[key] for key in ("phase_id","start_wave_index",
            "stop_wave_index","rate_kind")} | {
            "n_trajectories":len(rows),"issued_origin_count_per_trajectory":phase["issued_origin_count"],
            "n_trajectories_with_refit":len(offsets),"total_refits":sum(row["refit_count"] for row in rows),
            "refit_count_difference":_difference([row["refit_count"]-ref["refit_count"]
                for row,ref in zip(rows,other)]),
            "active_epoch_predates_phase_count":sum(row["active_epoch_predates_phase_count"] for row in rows),
            "first_refit_offset_among_updated":None if not offsets else {
                "n_updated":len(offsets),"minimum_waves":min(offsets),"maximum_waves":max(offsets),
                "mean_waves":fsum(offsets)/len(offsets)}})
    return evaluation,timing


def _condition_summary(rows,reference,condition):
    # These two lists share the same ordered receipt trajectories by construction.
    base=adaptation._aggregate(rows)
    horizons=[]
    for i,group in enumerate(rows[0]["horizons"]):
        phase_summary={}
        for phase in ("all_origins","late_origins"):
            deltas=[]
            for row,other in zip(rows,reference):
                a=row["horizons"][i][phase]["models"]["drift_triggered"]["brier_full_universe"]
                b=other["horizons"][i][phase]["models"]["drift_triggered"]["brier_full_universe"]
                deltas.append(None if a is None or b is None else a-b)
            phase_summary[phase]=_difference(deltas)
        groups=[row["horizons"][i] for row in rows]
        refs=[row["horizons"][i] for row in reference]
        delays=[g["first_postchange_refit_delay"] for g in groups if g["first_postchange_refit_delay"] is not None]
        work={key:_difference([g["logical_training_work"]["drift_triggered"][key]-
            r["logical_training_work"]["drift_triggered"][key] for g,r in zip(groups,refs)])
            for key in ("logical_fit_count","logical_training_endpoint_pairs")}
        timing={"n_trajectories":len(groups),
            "n_any_refit":sum(bool(g["refit_count"]) for g in groups),
            "total_refits":sum(g["refit_count"] for g in groups),
            "n_prechange_refit":sum(bool(g["prechange_refits"]) for g in groups),
            "total_prechange_refits":sum(g["prechange_refits"] for g in groups),
            "n_postchange_refit":sum(bool(g["postchange_refits"]) for g in groups),
            "postchange_refit_delay_among_updated":None if not delays or condition!="regime_change" else
                {"n_updated":len(delays),"minimum_waves":min(delays),"maximum_waves":max(delays),
                    "mean_waves":fsum(delays)/len(delays)}}
        phase_evaluation,phase_timing=_phase_comparisons(groups,refs)
        horizons.append({"horizon":group["horizon"],"versus_reference":phase_summary,
            "logical_work_difference":work,"refit_timing":timing,
            "phase_evaluation":phase_evaluation,"phase_refit_timing":phase_timing})
    return {"replicate_count":len(rows),"original_arm_comparisons":base["horizons"],
        "matched_variant_comparisons":horizons}


def run_network_adaptation_sensitivity(plan):
    """Execute every registered variant on the same raw committed trajectory."""
    _verify(plan)
    results=[]
    for scenario in plan["scenarios"]:
        study=scenario["study"]
        registered={variant["variant_id"]:adaptation.freeze_network_adaptation_study(study,
            selected_policy=plan["selected_policy"],excluded_seeds=plan["excluded_seeds"],
            **{key:variant[key] for key in PARAMETERS}) for variant in plan["variants"]}
        executed=adaptation._run_policies(study,registered)
        compact={name:[_compact(row,study["change_wave_index"]) for row in rows]
            for name,rows in executed.items()}
        variants=[]
        for name,rows in compact.items():
            conditions={}
            for condition in ns.CONDITIONS:
                subset=[row for row in rows if row["condition"]==condition]
                reference=[row for row in compact[plan["reference_variant"]] if row["condition"]==condition]
                conditions[condition]=_condition_summary(subset,reference,condition)
            variants.append({"variant_id":name,"adaptation_plan_hash":registered[name]["plan_hash"],
                "replicates":rows,"conditions":conditions})
        results.append({"scenario_id":scenario["scenario_id"],"study_plan_hash":study["plan_hash"],
            "regime_phases":deepcopy(study["regime_phases"]),
            "phase_ranges":ns._phase_ranges(study),"variants":variants})
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "reference_variant":plan["reference_variant"],"trajectory_count":plan["trajectory_count"],
        "scenario_results":results,"policy_selected":False,"empirical_accuracy_established":False,
        "production_model_update":False,"statistical_significance_established":False,
        "work_unit":"LOGICAL_EPOCH_FITS_AND_TRAINING_PAIRS_NOT_WALL_TIME",
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
