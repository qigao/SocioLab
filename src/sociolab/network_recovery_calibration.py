"""Registered recovery-policy selection and untouched synthetic holdout.

Every candidate is executed prospectively on the same calibration receipts.
Only the selected policy is executed on the disjoint holdout trajectories.
"""
from copy import deepcopy
from math import fsum

from . import network_recovery_study as recovery
from . import network_adaptation_sensitivity as sensitivity
from . import network_monitor_study as ns
from . import observation_protocol as op
from .semantic_llm import _digest

PLAN="sociolab.network-recovery-calibration-plan.v1"
REPORT="sociolab.network-recovery-calibration-report.v1"
POLICY="sociolab.network-recovery-selected-policy.v1"
PARAMETERS=("shadow_origins","minimum_brier_gain","archive_capacity")
GATES=("maximum_recovery_brier_excess","maximum_all_origin_brier_excess",
    "maximum_null_switches","maximum_shadow_scores_per_origin")


def _registered(scenarios,candidate):
    return recovery.freeze_network_recovery_study(scenarios,
        **{key:candidate[key] for key in PARAMETERS})


def _design(scenarios):
    rows=[]
    for scenario in scenarios:
        plan=scenario["adaptation_plan"]
        study=plan["study"]
        rows.append({"scenario_id":scenario["scenario_id"],
            "adaptation":{k:v for k,v in plan.items() if k not in ("study","plan_hash")},
            "study":{k:v for k,v in study.items() if k not in
                ("seeds","regime_phases","plan_hash")}})
    return rows


def _seeds(scenarios):
    return {seed for scenario in scenarios for group in
        scenario["adaptation_plan"]["study"]["seeds"].values() for seed in group}


def _require_recovery_targets(scenarios):
    for scenario in scenarios:
        study=scenario["adaptation_plan"]["study"]
        phases=[p for p in ns._phase_ranges(study)
            if p["phase_id"]!="prechange" and p["rate_kind"]=="BASELINE_RATE"]
        for h in study["forecast_plan"]["horizons"]:
            if not any(p["start_wave_index"]<=fold["history_wave_count"] and
                    fold["history_wave_count"]-1+h<p["stop_wave_index"]
                    for p in phases for fold in study["forecast_plan"]["folds"]):
                raise ValueError("each scenario and horizon needs a pure baseline-return target opportunity")


def freeze_network_recovery_calibration(calibration_scenarios,holdout_scenarios,*,candidates,
        maximum_recovery_brier_excess,maximum_all_origin_brier_excess,
        maximum_null_switches,maximum_shadow_scores_per_origin):
    if type(candidates) is not list or not 2<=len(candidates)<=4:
        raise ValueError("two to four registered recovery candidates required")
    ids=set()
    settings=set()
    for candidate in candidates:
        op._fields(candidate,"candidate_id "+" ".join(PARAMETERS),"recovery candidate")
        name=candidate["candidate_id"]
        op._id(name,"recovery candidate ID")
        # Reuse the actual recovery-plan validation for both splits.
        _registered(calibration_scenarios,candidate)
        _registered(holdout_scenarios,candidate)
        values=tuple(candidate[key] for key in PARAMETERS)
        if name in ids or values in settings:
            raise ValueError("distinct recovery candidate IDs and settings required")
        ids.add(name)
        settings.add(values)
    if _design(calibration_scenarios)!=_design(holdout_scenarios):
        raise ValueError("calibration and holdout must share registered design except seeds and regime schedules")
    cal_seeds=_seeds(calibration_scenarios)
    held_seeds=_seeds(holdout_scenarios)
    if cal_seeds&held_seeds:
        raise ValueError("calibration and holdout trajectory seeds must be disjoint")
    if len(cal_seeds)+len(held_seeds)>sensitivity.MAX_TRAJECTORIES:
        raise ValueError("combined recovery calibration trajectory budget exceeded")
    _require_recovery_targets(calibration_scenarios)
    _require_recovery_targets(holdout_scenarios)
    if any(type(v) not in (int,float) or not -1<=v<=1 for v in
            (maximum_recovery_brier_excess,maximum_all_origin_brier_excess)):
        raise ValueError("registered signed Brier excess ceilings required")
    if type(maximum_null_switches) is not int or maximum_null_switches<0:
        raise ValueError("nonnegative null-period switch ceiling required")
    if (type(maximum_shadow_scores_per_origin) not in (int,float) or
            not 1<=maximum_shadow_scores_per_origin<=recovery.MAX_ARCHIVE_EPOCHS):
        raise ValueError("registered shadow-score work ceiling required")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "calibration_scenarios":deepcopy(calibration_scenarios),
        "holdout_scenarios":deepcopy(holdout_scenarios),"candidates":deepcopy(candidates),
        "maximum_recovery_brier_excess":maximum_recovery_brier_excess,
        "maximum_all_origin_brier_excess":maximum_all_origin_brier_excess,
        "maximum_null_switches":maximum_null_switches,
        "maximum_shadow_scores_per_origin":maximum_shadow_scores_per_origin,
        "calibration_trajectory_count":len(cal_seeds),"holdout_trajectory_count":len(held_seeds),
        "recovery_estimand":"MATCHED_FULL_RISK_BRIER_OVER_ALL_PURE_POST_ONSET_BASELINE_RETURN_TARGETS",
        "all_origin_estimand":"MATCHED_FULL_RISK_BRIER_STATIONARY_AND_REGIME_CHANGE",
        "switch_gate":"MAXIMUM_PER_TRAJECTORY_HORIZON_NULL_SWITCHES_AND_ZERO_POST_LOSS_SWITCHES",
        "work_gate":"MAXIMUM_PER_TRAJECTORY_HORIZON_MEAN_SHADOW_CANDIDATE_SCORES",
        "selection_order":["minimum_worst_recovery_brier_excess","minimum_worst_all_origin_brier_excess",
            "minimum_worst_shadow_scores_per_origin","minimum_worst_null_switches","candidate_id"],
        "holdout_policy":"EXECUTE_SELECTED_POLICY_ONLY_IF_ELIGIBLE_NO_RESELECTION",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify(plan):
    if type(plan) is not dict or plan.get("schema")!=PLAN:
        raise ValueError("invalid recovery calibration plan")
    if plan!=freeze_network_recovery_calibration(plan["calibration_scenarios"],
            plan["holdout_scenarios"],candidates=plan["candidates"],
            **{key:plan[key] for key in GATES}):
        raise ValueError("recovery calibration plan does not replay exactly")


def _return_targets(group,phases):
    names={p["phase_id"] for p in phases
        if p["phase_id"]!="prechange" and p["rate_kind"]=="BASELINE_RATE"}
    rows=[]
    for phase in group["phase_evaluation"]:
        if phase["phase_id"] not in names:
            continue
        metrics=phase["metrics"]
        models=metrics["models"]
        rows.append({"phase_id":phase["phase_id"],"origin_count":len(phase["origins"]),
            "n_universe_dyads":models["recovery_aware"]["n_universe_dyads"],
            "brier_difference":metrics["paired_brier_differences"][
                "recovery_aware_minus_drift_triggered"]})
    count=sum(p["origin_count"] for p in rows)
    planned=sum(p["n_universe_dyads"] for p in rows)
    nonempty=[p for p in rows if p["origin_count"]]
    available=all(p["brier_difference"] is not None for p in nonempty)
    return {"origin_count":count,"n_universe_dyads":planned,"phases":rows,
        "brier_difference":fsum(p["brier_difference"]*p["n_universe_dyads"]
            for p in nonempty)/planned if planned and available else None}


def _compact(row,phases,change):
    horizons=[]
    for group,actions in zip(row["horizons"],row["recovery_actions"]):
        h=group["horizon"]
        saved=[score["shadow_evaluation"] for score in row["scores"] if score["horizon"]==h]
        candidate_scores=sum(len(score["candidates"]) for score in saved)
        work={"scored_origin_count":len(saved),"shadow_candidate_scores":candidate_scores,
            "additional_inactive_candidate_scores":candidate_scores-len(saved),
            "shadow_scored_dyads":sum(v["n_scored"] for score in saved
                for v in score["candidates"].values()),
            "mean_shadow_candidate_scores_per_origin":candidate_scores/len(saved),
            "peak_scored_archive_size":max(len(score["candidates"]) for score in saved),
            "logical_training_work":group["logical_training_work"]["recovery_aware"]}
        switched=[d for d in actions["decisions"] if d["status"] in ("REFIT","REUSE_ARCHIVED_EPOCH")]
        null=sum(row["condition"]=="stationary" or d["origin_wave_index"]<change for d in switched)
        loss=sum(row["condition"]=="observation_loss" and d["origin_wave_index"]>=change
            for d in switched)
        return_phases=[p for p in actions["phase_actions"]
            if p["phase_id"]!="prechange" and p["rate_kind"]=="BASELINE_RATE"]
        opportunity=sum(p["issued_origin_count"] for p in return_phases)
        reuses=sum(p["n_reuses"] for p in return_phases)
        horizons.append({"horizon":h,"all_origin_count":group["all_origins"]["origin_count"],
            "all_origin_brier_difference":group["all_origins"]["paired_brier_differences"][
                "recovery_aware_minus_drift_triggered"],
            "baseline_return_targets":_return_targets(group,phases),
            "null_switches":null,"post_loss_switches":loss,
            "refits":actions["n_refits"],"reuses":actions["n_reuses"],
            "evictions":actions["n_evictions"],"baseline_return_issued_origins":opportunity,
            "baseline_return_reuses":reuses,"work":work})
    return {"condition":row["condition"],"seed":row["seed"],
        "forecast_plan_hash":row["forecast_plan_hash"],"monitor_report_hash":row["monitor_report_hash"],
        "final_checkpoint_hash":row["final_checkpoint_hash"],
        "committed_request_count":row["committed_request_count"],
        "canonical_forecast_hashes":[f["canonical_forecast_hash"] for f in row["forecasts"]],
        "canonical_score_hashes":[s["canonical_score_hash"] for s in row["scores"]],
        "replicate_result_hash":_digest(row),"horizons":horizons}


def _metrics(report):
    scenarios=[]
    recovery_means=[]
    all_means=[]
    null_switches=[]
    loss_switches=[]
    work=[]
    for scenario in report["scenarios"]:
        phases=scenario["phase_ranges"]
        change=phases[0]["stop_wave_index"]
        rows=[_compact(row,phases,change) for row in scenario["replicates"]]
        groups=[]
        for condition in ns.CONDITIONS:
            members=[r for r in rows if r["condition"]==condition]
            horizons=[]
            for i,first in enumerate(members[0]["horizons"]):
                items=[r["horizons"][i] for r in members]
                all_origins=sensitivity._difference([v["all_origin_brier_difference"] for v in items])
                returned=sensitivity._difference([v["baseline_return_targets"]["brier_difference"]
                    for v in items])
                if condition!="observation_loss":
                    all_means.append(all_origins["mean_difference"])
                if condition=="regime_change":
                    recovery_means.append(returned["mean_difference"])
                null_switches.extend(v["null_switches"] for v in items)
                loss_switches.extend(v["post_loss_switches"] for v in items)
                work.extend(v["work"]["mean_shadow_candidate_scores_per_origin"] for v in items)
                opportunities=[v for v in items if v["baseline_return_issued_origins"]]
                horizons.append({"horizon":first["horizon"],"all_origins":all_origins,
                    "baseline_return_targets":returned,"null_switches":sum(v["null_switches"] for v in items),
                    "post_loss_switches":sum(v["post_loss_switches"] for v in items),
                    "refits":sum(v["refits"] for v in items),"reuses":sum(v["reuses"] for v in items),
                    "n_trajectories_with_return_issuance":len(opportunities),
                    "n_return_trajectories_without_reuse":sum(not v["baseline_return_reuses"]
                        for v in opportunities),
                    "shadow_candidate_scores":sum(v["work"]["shadow_candidate_scores"] for v in items),
                    "additional_inactive_candidate_scores":sum(
                        v["work"]["additional_inactive_candidate_scores"] for v in items)})
            groups.append({"condition":condition,"replicate_count":len(members),"horizons":horizons})
        scenarios.append({"scenario_id":scenario["scenario_id"],"phase_ranges":deepcopy(phases),
            "replicates":rows,"conditions":groups})
    return {"source_plan_hash":report["plan_hash"],"source_report_hash":report["result_hash"],
        "trajectory_count":report["trajectory_count"],"scenarios":scenarios,
        "worst_recovery_brier_excess":None if any(v is None for v in recovery_means) else max(recovery_means),
        "worst_all_origin_brier_excess":None if any(v is None for v in all_means) else max(all_means),
        "worst_null_switches":max(null_switches),"total_post_loss_switches":sum(loss_switches),
        "worst_shadow_scores_per_origin":max(work)}


def _gate(plan,metrics):
    pairs=(("worst_recovery_brier_excess","maximum_recovery_brier_excess"),
        ("worst_all_origin_brier_excess","maximum_all_origin_brier_excess"),
        ("worst_null_switches","maximum_null_switches"),
        ("worst_shadow_scores_per_origin","maximum_shadow_scores_per_origin"))
    gates={ceiling:metrics[key] is not None and metrics[key]<=plan[ceiling] for key,ceiling in pairs}
    gates["zero_post_loss_switches"]=metrics["total_post_loss_switches"]==0
    return gates


def _rank(row):
    m=row["metrics"]
    return (m["worst_recovery_brier_excess"],m["worst_all_origin_brier_excess"],
        m["worst_shadow_scores_per_origin"],m["worst_null_switches"],row["candidate_id"])


def _evaluate(plan,candidate,report):
    metrics=_metrics(report)
    gates=_gate(plan,metrics)
    return {"candidate_id":candidate["candidate_id"],"settings":deepcopy(candidate),
        "metrics":metrics,"gates":gates,"eligible":all(gates.values())}


def run_network_recovery_calibration(plan):
    """Choose only on calibration trajectories, then run one held-out policy."""
    _verify(plan)
    candidates=plan["candidates"]
    registered={c["candidate_id"]:_registered(plan["calibration_scenarios"],c) for c in candidates}
    actual=recovery._run_recovery_studies(registered)
    rows=[_evaluate(plan,c,actual[c["candidate_id"]]) for c in candidates]
    eligible=[row for row in rows if row["eligible"]]
    policy=None
    heldout=None
    if not eligible:
        status="NO_ELIGIBLE_POLICY"
    else:
        chosen=min(eligible,key=_rank)
        candidate=chosen["settings"]
        name=chosen["candidate_id"]
        held_plan=_registered(plan["holdout_scenarios"],candidate)
        policy={"schema":POLICY,"calibration_plan_hash":plan["plan_hash"],
            "candidate_id":name,"settings":deepcopy(candidate),
            "calibration_report_hash":chosen["metrics"]["source_report_hash"],
            "holdout_plan_hash":held_plan["plan_hash"]}
        policy["policy_hash"]=_digest(policy)
        heldout=_evaluate(plan,candidate,recovery._run_recovery_studies({name:held_plan})[name])
        status="HELDOUT_GATES_MET" if heldout["eligible"] else "HELDOUT_GATES_NOT_MET"
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY","plan_hash":plan["plan_hash"],
        "calibration_candidates":rows,"selected_policy":policy,"holdout_validation":heldout,
        "status":status,"holdout_used_for_selection":False,"thresholds_reselected_after_holdout":False,
        "work_unit":"ACTUAL_SHADOW_CANDIDATE_SCORE_ROWS_AND_LOGICAL_FITS_NOT_WALL_TIME",
        "return_without_reuse_is_not_proof_of_missed_recovery":True,
        "production_model_update":False,"empirical_accuracy_established":False,
        "statistical_significance_established":False,"qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
