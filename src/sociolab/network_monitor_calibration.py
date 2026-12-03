"""Registered calibration and untouched synthetic holdout for monitor thresholds.

Candidate policies reclassify the same receipt-derived calibration windows
using the original monitor rule; no candidate refits the forecast or reruns
the generator. Holdout execution begins only after the policy is selected.
"""
from copy import deepcopy
from statistics import mean

from . import network_horizon_forecast as nf
from . import network_monitor_study as ns
from .semantic_llm import _digest

PLAN="sociolab.network-monitor-calibration-plan.v1"
REPORT="sociolab.network-monitor-calibration-report.v1"
POLICY="sociolab.network-monitor-selected-policy.v1"
MAX_CANDIDATES=12
# One threshold per metric family, shared across all registered horizons.
# Primary performance signals are not selected after inspecting outcomes.
FAMILIES={
    "brier_increase":("increase","regime_change",("model.persistence.brier_increase",)),
    "coverage_drop":("decrease","observation_loss",
        ("coverage.origin_coverage","coverage.target_coverage_on_origin_risk")),
    "transition_rate_change":("absolute","regime_change",
        ("structure.formation_rate_complete","structure.dissolution_rate_complete")),
}


def freeze_network_monitor_calibration(calibration,holdout,*,candidates,
        maximum_false_alarm,minimum_detection):
    ns._verify(calibration)
    ns._verify(holdout)
    # All design choices other than the explicitly different seeds and
    # changed-regime probability must match. No holdout-driven redesign.
    excluded={"seeds","regime_phases","plan_hash"}
    if ({k:v for k,v in calibration.items() if k not in excluded}!=
            {k:v for k,v in holdout.items() if k not in excluded}):
        raise ValueError("calibration and holdout require the same frozen study design")
    # The existing calibration targets a sustained increase. Do not
    # reinterpret a recovery period as a positive detection target.
    for study in (calibration,holdout):
        phases=study["regime_phases"]
        if len(phases)!=1 or len(set(phases[0]["flip_rates"]))!=1:
            raise ValueError("threshold calibration requires a constant sustained change")
    seeds=lambda study: {s for values in study["seeds"].values() for s in values}
    if seeds(calibration)&seeds(holdout):
        raise ValueError("calibration and holdout seeds must be disjoint")
    if (type(candidates) is not dict or set(candidates)!=set(FAMILIES) or
            any(type(values) is not list or not 2<=len(values)<=MAX_CANDIDATES or
                any(type(x) not in (int,float) or not 0<x<=1 for x in values) or
                values!=sorted(set(values)) for values in candidates.values())):
        raise ValueError("each family requires 2 to 12 sorted distinct candidate thresholds in (0,1]")
    if (type(maximum_false_alarm) not in (int,float) or not 0<=maximum_false_alarm<=1 or
            type(minimum_detection) not in (int,float) or not 0<minimum_detection<=1):
        raise ValueError("explicit false-alarm ceiling and positive detection floor required")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "calibration_study":deepcopy(calibration),"holdout_study":deepcopy(holdout),
        "candidates":deepcopy(candidates),"maximum_false_alarm":maximum_false_alarm,
        "minimum_detection":minimum_detection,
        "families":{name:{"direction":direction,"detection_condition":condition,
            "primary_signals":list(signals)} for name,(direction,condition,signals) in FAMILIES.items()},
        "false_alarm_policy":"WORST_UPPER_BOUND_OVER_PRIMARY_SIGNALS_HORIZONS_AND_NULL_PERIODS",
        "detection_policy":"WORST_LOWER_BOUND_OVER_PRIMARY_SIGNALS_AND_HORIZONS",
        "delay_policy":"ALL_PLANNED_MISS_PENALTY_LAST_OPPORTUNITY_PLUS_ONE_NOT_IMPUTED_DELAY",
        "selection_order":["maximum_worst_detection_lower_bound","minimum_worst_false_alarm_upper_bound",
            "minimum_worst_mean_penalized_delay","largest_threshold"],
        "holdout_policy":"RUN_ONCE_IF_ALL_FAMILIES_SELECTED_NO_RESELECTION",
        "evaluation_unit":"ENTIRE_SYNTHETIC_NETWORK_TRAJECTORY",
        "external_registration_attested":False,"qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify(plan):
    if type(plan) is not dict or plan.get("schema")!=PLAN:
        raise ValueError("invalid network monitor calibration plan")
    if plan!=freeze_network_monitor_calibration(plan["calibration_study"],plan["holdout_study"],
            candidates=plan["candidates"],maximum_false_alarm=plan["maximum_false_alarm"],
            minimum_detection=plan["minimum_detection"]):
        raise ValueError("network monitor calibration plan does not replay exactly")


def _series(replicate,h,key,threshold,direction):
    group=next(item for item in replicate["horizons"] if item["horizon"]==h)
    return [{"target_wave_index":row["target_wave_index"],
        **nf._monitor_signal(row["reference"],row["rolling"],threshold,direction)}
        for row in group["signals"][key]["windows"]]


def _family_metrics(study,report,family,threshold):
    direction,positive,keys=FAMILIES[family]
    change=study["change_wave_index"]
    groups={name:[row for row in report["replicates"] if row["condition"]==name]
        for name in ns.CONDITIONS}
    details=[]
    for h in study["forecast_plan"]["horizons"]:
        for key in keys:
            false_periods={}
            for condition,replicates in groups.items():
                before=[]
                after=[]
                for row in replicates:
                    series=_series(row,h,key,threshold,direction)
                    before.append(ns._period([w for w in series if condition=="stationary"
                        or w["target_wave_index"]<change]))
                    if family=="coverage_drop" and condition=="regime_change":
                        # Genuine regime change does not remove observations.
                        after.append(ns._period([w for w in series if w["target_wave_index"]>=change]))
                false_periods[condition+"_prechange"]=ns._aggregate_period(before)
                if after:
                    false_periods[condition+"_postchange"]=ns._aggregate_period(after)
            detected=[]
            delays=[]
            penalized=[]
            for row in groups[positive]:
                series=[w for w in _series(row,h,key,threshold,direction)
                    if w["target_wave_index"]>=change]
                period=ns._period(series)
                detected.append(period)
                first=period["first_alarm_target_wave_index"]
                if first is None:
                    penalized.append(series[-1]["target_wave_index"]-change+1)
                else:
                    delay=first-change
                    delays.append(delay)
                    penalized.append(delay)
            details.append({"horizon":h,"signal":key,"false_alarm_periods":false_periods,
                "detection":ns._aggregate_period(detected),
                "delay_among_detected_only":None if not delays else
                    {"n_detected":len(delays),"minimum_waves":min(delays),
                        "maximum_waves":max(delays),"mean_waves":mean(delays)},
                "mean_miss_penalized_delay":mean(penalized)})
    return {"threshold":threshold,"details":details,
        "worst_false_alarm_upper_bound":max(period["alarm_fraction_bounds"][1]
            for row in details for period in row["false_alarm_periods"].values()),
        "worst_detection_lower_bound":min(row["detection"]["alarm_fraction_bounds"][0]
            for row in details),
        "worst_mean_miss_penalized_delay":max(row["mean_miss_penalized_delay"] for row in details)}


def _eligible(plan,row):
    return (row["worst_false_alarm_upper_bound"]<=plan["maximum_false_alarm"] and
        row["worst_detection_lower_bound"]>=plan["minimum_detection"])


def _rank(row):
    return (-row["worst_detection_lower_bound"],row["worst_false_alarm_upper_bound"],
        row["worst_mean_miss_penalized_delay"],-row["threshold"])


def _select(plan,report):
    families={}
    thresholds={}
    for family in FAMILIES:
        rows=[]
        for threshold in plan["candidates"][family]:
            row=_family_metrics(plan["calibration_study"],report,family,threshold)
            rows.append({**row,"eligible":_eligible(plan,row)})
        eligible=[row for row in rows if row["eligible"]]
        selected=None if not eligible else min(eligible,key=_rank)["threshold"]
        families[family]={"candidates":rows,"selected_threshold":selected}
        if selected is not None:
            thresholds[family]=selected
    return families,thresholds


def _selected_holdout(template,thresholds):
    monitor=template["monitor_plan"]
    selected=nf.freeze_network_monitor_plan(template["forecast_plan"],
        reference_origins=monitor["reference_origins"],rolling_origins=monitor["rolling_origins"],
        **thresholds)
    return ns.freeze_network_monitor_study(template["forecast_plan"],selected,
        **{key:template[key] for key in ("seeds","change_wave_index","baseline_flip_rate",
            "regime_phases","missing_rows")})


def run_network_monitor_calibration(plan):
    """Run the registered experiment, select using calibration, then holdout."""
    _verify(plan)
    calibration=ns.run_network_monitor_study(plan["calibration_study"])
    families,thresholds=_select(plan,calibration)
    policy=None
    holdout=None
    validation=None
    if len(thresholds)==len(FAMILIES):
        selected=_selected_holdout(plan["holdout_study"],thresholds)
        # Construct immutable policy identity before executing any holdout.
        policy={"schema":POLICY,"calibration_plan_hash":plan["plan_hash"],
            "calibration_report_hash":calibration["result_hash"],
            "thresholds":thresholds,"holdout_study_plan_hash":selected["plan_hash"],
            "holdout_monitor_plan_hash":selected["monitor_plan"]["plan_hash"]}
        policy["policy_hash"]=_digest(policy)
        holdout=ns.run_network_monitor_study(selected)
        validation={}
        for family,threshold in thresholds.items():
            metrics=_family_metrics(selected,holdout,family,threshold)
            validation[family]={**metrics,"meets_registered_gates":_eligible(plan,metrics)}
        passed=all(row["meets_registered_gates"] for row in validation.values())
        status="HELDOUT_GATES_MET" if passed else "HELDOUT_GATES_NOT_MET"
    else:
        status="NO_ELIGIBLE_POLICY"
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "plan_hash":plan["plan_hash"],"calibration_report":calibration,
        "calibration_candidates":families,"selected_policy":policy,"holdout_report":holdout,
        "holdout_validation":validation,"status":status,
        "holdout_used_for_selection":False,"thresholds_reselected_after_holdout":False,
        "statistical_significance_established":False,"empirical_accuracy_established":False,
        "automatic_model_update":False,"qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
