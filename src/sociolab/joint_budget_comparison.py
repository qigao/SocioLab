"""Matched higher-budget fit and independent moment check on fixed trajectories.

Only an isolated synthetic study. No change to the production observed-panel
estimator, automatic retries, or claims of empirical accuracy.
"""
from copy import deepcopy
from math import sqrt

import numpy as np

from . import joint_trajectory_recovery as tr
from . import joint_identification as ji
from . import joint_design_information as di
from . import joint_moment_recovery as mr
from .coevolution import _record_cpu_batch
from .saom import _diagnostic_array
from .semantic_llm import _digest

PLAN="sociolab.joint-budget-comparison-plan.v1"
RESULT="sociolab.joint-budget-comparison.v1"
PREVIOUS_RESULT="sha256:95fa2aa8ca433913abd11cfbc0028b675dd664fbc39c4c79c4749024d69bb7b0"
ACTORS=80
WAVES=4
# Original upstream MomEstimator defaults, not chosen per trajectory.
FULL_BUDGET={"n1":1000,"nD":1000,"n3":4000,"batch2":256,"n2":[40,40,60,80]}
VALIDATION_REPLICATES=4096
VALIDATION_SEED_DOMAIN=20261207
INDIVIDUAL_LIMIT=0.1
OVERALL_LIMIT=0.25
TOLERANCE=1e-9


def _replicates(budget):
    return budget["n1"]+4*budget["nD"]+budget["n3"]+budget["batch2"]*sum(budget["n2"])


def _previous(report):
    ji._check_digest(report,"result_hash")
    if report.get("schema")!=tr.RESULT or report["result_hash"]!=PREVIOUS_RESULT:
        raise ValueError("exact archived R4j trajectory evidence required")
    plan=report["plan"]
    ji._check_digest(plan,"plan_hash")
    if (plan["plan_hash"]!=report["plan_hash"] or
            report["total_period_paths_checked"]!=plan["total_period_path_budget"] or
            len(report["rows"])!=len(plan["runs"]) or len(report["rows"])!=8):
        raise ValueError("incomplete preceding trajectory evidence")
    for row in report["rows"]:
        ji._check_digest(row,"row_hash")
    if report["row_hashes"]!=[r["row_hash"] for r in report["rows"]]:
        raise ValueError("preceding trajectory row hash order mismatch")
    return plan


def _run_key(row):
    return (row["actor_count"],row["design_seed"],row["trajectory_seed"])


def freeze_joint_budget_comparison(grid_report,trajectory_report):
    preceding=_previous(trajectory_report)
    if tr.freeze_joint_trajectory_recovery(grid_report)!=preceding:
        raise ValueError("preceding trajectory plan does not replay exactly")
    rows={_run_key(r):r for r in trajectory_report["rows"]}
    if len(rows)!=len(preceding["runs"]) or set(rows)!={_run_key(r) for r in preceding["runs"]}:
        raise ValueError("incomplete distinct prior trajectory coverage")
    selected=[]
    used_seeds={s for run in preceding["runs"] for s in
        run["period_seeds"]+list(run["fit_seeds"].values())}
    for run in preceding["runs"]:
        if run["actor_count"]!=ACTORS:
            continue
        row=rows[_run_key(run)]
        fit=row["fits"][str(WAVES)]
        if fit["status"]!="VALID_FIT" or fit["fit"]["convergence_status"]!="NOT_CONVERGED":
            raise ValueError("exact prior valid nonconverged baseline required")
        if fit["seed"]!=run["fit_seeds"][str(WAVES)] or fit["wave_count"]!=WAVES:
            raise ValueError("prior baseline fit binding mismatch")
        seed=tr._seed(VALIDATION_SEED_DOMAIN,*_run_key(run))
        if seed in used_seeds:
            raise RuntimeError("independent validation seed collision")
        used_seeds.add(seed)
        selected.append({"run":deepcopy(run),"prior_row_hash":row["row_hash"],
            "trajectory_hash":row["trajectory_hash"],"baseline_fit_hash":_digest(fit),
            "independent_validation_seed":seed})
    if len(selected)!=4:
        raise ValueError("all four 80-person trajectories required")
    full=_replicates(FULL_BUDGET)
    paths=len(selected)*((WAVES-1)*(1+full+2*VALIDATION_REPLICATES))
    if paths>mr.MAX_PATHS:
        raise ValueError("budget comparison exceeds planned path limit")
    plan={"schema":PLAN,"profile":"SYNTHETIC_MATCHED_FIT_BUDGET_COMPARISON",
        "previous_result_hash":trajectory_report["result_hash"],
        "previous_plan_hash":preceding["plan_hash"],
        "grid_result_hash":grid_report["result_hash"],"actor_count":ACTORS,"wave_count":WAVES,
        "baseline_budgets":deepcopy(preceding["fit_budgets"]),
        "baseline_replicates_per_panel":preceding["fit_replicates_per_panel"],
        "full_budget":deepcopy(FULL_BUDGET),"full_replicates_per_panel":full,
        "validation_replicates_per_estimate":VALIDATION_REPLICATES,
        "validation_seed_domain":VALIDATION_SEED_DOMAIN,"selected":selected,
        "total_period_path_budget":paths,"effect_names":list(ji.EFFECTS),
        "fit_policy":"MATCHED_PANEL_CALIBRATION_DEFAULT_INITIAL_VECTOR_AND_FIT_SEED",
        "validation_policy":"FIXED_ESTIMATES_NEW_COMMON_RANDOM_NUMBERS_NO_REFIT",
        "scope_policy":"ALL_PRIOR_80_ACTOR_FOUR_WAVE_TRAJECTORIES_NO_CASE_SELECTION",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan


def _residual_diagnostics(stats,targets):
    stats=np.asarray(stats,dtype=np.float64)
    if stats.ndim!=2 or stats.shape[0]<=stats.shape[1]:
        raise ValueError("validation requires more replicate rows than moments")
    n,p=stats.shape
    stats=_diagnostic_array(stats,(n,p),"validation statistics")
    target=_diagnostic_array(targets,(p,),"validation targets")
    means=stats.mean(axis=0)
    difference=means-target
    covariance=_diagnostic_array(np.cov(stats.T,ddof=1),(p,p),"validation covariance")
    rank=int(np.linalg.matrix_rank(covariance))
    sd=np.sqrt(np.diag(covariance))
    result={"replicates":n,"targets":target.tolist(),"mean":means.tolist(),
        "mean_minus_target":difference.tolist(),"covariance":covariance.tolist(),
        "covariance_rank":rank,"mean_standard_error":(sd/sqrt(n)).tolist(),
        "tconv":None,"max_abs_tconv":None,"tconv_max":None,"moment_screen_passed":None,
        "screen_meaning":"INDEPENDENT_FIXED_ESTIMATE_MOMENT_CHECK_NOT_NEW_FIT_CONVERGENCE"}
    if rank!=p:
        return {**result,"status":"NOT_ESTIMABLE","reason":"rank_deficient_validation_covariance"}
    try:
        root=np.linalg.cholesky(covariance)
    except np.linalg.LinAlgError:
        return {**result,"status":"NOT_ESTIMABLE","reason":"validation_covariance_not_positive_definite"}
    individual=difference/sd
    whitened=np.linalg.solve(root,difference)
    overall=float(np.linalg.norm(whitened))
    maximum=float(np.max(np.abs(individual)))
    if not np.isfinite(individual).all() or not np.isfinite(overall):
        raise ValueError("nonfinite validation moment ratios")
    return {**result,"status":"OK","reason":None,"tconv":individual.tolist(),
        "max_abs_tconv":maximum,"tconv_max":overall,
        "moment_screen_passed":maximum<INDIVIDUAL_LIMIT and overall<OVERALL_LIMIT}


def _fit_binding(fit):
    return {k:fit[k] for k in ("wave_count","seed","panel_hash","wave_hashes","parameter_names",
        "truth","effect_indices","initial","natural_sample_calibration","used_calibration","targets")}


def _validate_estimate(panel,cell,fit,seed,replicates):
    if fit["status"]!="VALID_FIT":
        return {"status":"NOT_RUN","reason":"no_diagnostically_valid_fit",
            "seed":seed,"path_audit":None,"diagnostics":None}
    # Explicit bounded simulator safety envelope, not a parameter adjustment.
    estimates=fit["fit"]["estimates"]
    try:
        vector=mr._theta(estimates,len(fit["truth"]),len(panel.waves)-1,"validation estimate")
    except ValueError:
        return {"status":"NOT_RUN","reason":"estimate_outside_declared_simulation_envelope",
            "seed":seed,"path_audit":None,"diagnostics":None}
    estimator,report,natural=tr._prepare_calibrated(panel,cell["calibration"],seed=seed)
    if (report["parameter_names"]!=fit["parameter_names"] or report["targets"]!=fit["targets"] or
            natural!=fit["natural_sample_calibration"] or
            tr._calibration(report["behavior_preprocessing"])!=fit["used_calibration"]):
        raise RuntimeError("independent validation differs from frozen fit model")
    audit=tr._audit(estimator.P)
    original=estimator._cpu
    def audited(*args,**kwargs):
        result=original(*args,**kwargs)
        _record_cpu_batch(result,n_sims=args[3],period=kwargs["period"],
            step_limit=audit["kernel_step_limit"],audit=audit)
        return result
    estimator._cpu=audited
    stats,scores,pieces,ntim=estimator.simulate(np.asarray(vector,dtype=np.float64),replicates)
    _diagnostic_array(scores,(replicates,estimator.p),"validation scores")
    times=_diagnostic_array(ntim,(replicates,estimator.P),"validation period times")
    if np.any(times<=1.0) or len(pieces)!=estimator.P:
        raise ValueError("incomplete validation periods")
    mr._check_count(estimator,audit,replicates)
    diagnostic=_residual_diagnostics(stats,fit["targets"])
    return {"status":diagnostic["status"],"reason":diagnostic["reason"],
        "seed":seed,"path_audit":audit,"diagnostics":diagnostic}


def _one(grid,previous,plan,selection):
    run=selection["run"]
    row=next(r for r in previous["rows"] if _run_key(r)==_run_key(run))
    if row["row_hash"]!=selection["prior_row_hash"]:
        raise ValueError("selected trajectory archive binding mismatch")
    cell=next(c for c in previous["plan"]["cells"] if
        (c["actor_count"],c["design_seed"])==(run["actor_count"],run["design_seed"]))
    panel,generated=tr._generate(cell,run)
    if (generated["trajectory_hash"]!=selection["trajectory_hash"] or
            any(generated[k]!=row[k] for k in ("trajectory_hash","wave_summary","period_links","generation_path_audit"))):
        raise ValueError("previous generated trajectory does not replay exactly")
    baseline=row["fits"][str(WAVES)]
    if _digest(baseline)!=selection["baseline_fit_hash"]:
        raise ValueError("baseline fit digest mismatch")
    fit=tr._fit(panel,cell,WAVES,baseline["seed"],
        {"fit_budgets":plan["full_budget"],"fit_replicates_per_panel":plan["full_replicates_per_panel"]})
    if _fit_binding(baseline)!=_fit_binding(fit):
        raise RuntimeError("budget comparison changed the matched fit input")
    validation={name:_validate_estimate(panel,cell,item,selection["independent_validation_seed"],
        plan["validation_replicates_per_estimate"]) for name,item in (("baseline",baseline),("full",fit))}
    result={**run,"prior_row_hash":row["row_hash"],**generated,
        "baseline":deepcopy(baseline),"full":fit,"independent_validation":validation}
    result["row_hash"]=_digest(result)
    return result


def _summary(rows,selected):
    expected={_run_key(x["run"]) for x in selected}
    lookup={_run_key(row):row for row in rows}
    if len(rows)!=len(expected) or set(lookup)!=expected:
        raise ValueError("complete matched budget comparison coverage required")
    groups={}
    for name in ("baseline","full"):
        fits=[row[name] for row in rows]
        valid=[f for f in fits if f["status"]=="VALID_FIT"]
        converged=[f for f in valid if f["fit"]["convergence_is_validated"]]
        validation=[row["independent_validation"][name] for row in rows]
        available=[v["diagnostics"] for v in validation if v["status"]=="OK"]
        groups[name]={"planned_fits":len(fits),"valid_fits":len(valid),
            "converged_fits":len(converged),"numerical_failures":len(fits)-len(valid),
            "full_valid_fit_error_metrics":tr._metrics(valid) if len(valid)==len(fits) else None,
            "converged_subset_error_metrics":tr._metrics(converged) if converged else None,
            "independent_validation_available":len(available),
            "independent_moment_screen_passed_count":sum(v["moment_screen_passed"] for v in available),
            "full_coverage_mean_validation_tconv_max":float(np.mean([v["tconv_max"] for v in available]))
                if len(available)==len(fits) else None}
    pairs=[]
    for row in rows:
        before,after=row["baseline"],row["full"]
        va,vb=(row["independent_validation"][k] for k in ("baseline","full"))
        valid=before["status"]==after["status"]=="VALID_FIT"
        comparable=va["status"]==vb["status"]=="OK"
        pairs.append({"design_seed":row["design_seed"],"trajectory_seed":row["trajectory_seed"],
            "focal_absolute_error_delta_full_minus_baseline":None if not valid else
                [abs(b)-abs(a) for a,b in zip(before["focal_errors"],after["focal_errors"])],
            "fit_tconv_max_delta_full_minus_baseline":None if not valid else
                after["fit"]["tconv_max"]-before["fit"]["tconv_max"],
            "independent_tconv_max_delta_full_minus_baseline":None if not comparable else
                vb["diagnostics"]["tconv_max"]-va["diagnostics"]["tconv_max"]})
    def delta_summary(key,index=None):
        available=[p[key] if index is None else p[key][index] for p in pairs if p[key] is not None]
        return {"available_pairs":len(available),"planned_pairs":len(pairs),
            "full_coverage":None if len(available)!=len(pairs) else {
                "mean_delta":float(np.mean(available)),
                "lower_count":sum(v< -TOLERANCE for v in available),
                "higher_count":sum(v>TOLERANCE for v in available),
                "tie_count":sum(abs(v)<=TOLERANCE for v in available)}}
    return {"groups":groups,"pairs":pairs,
        "focal_error_delta_summary":{effect:delta_summary("focal_absolute_error_delta_full_minus_baseline",i)
            for i,effect in enumerate(ji.EFFECTS)},
        "fit_moment_delta_summary":delta_summary("fit_tconv_max_delta_full_minus_baseline"),
        "independent_moment_delta_summary":delta_summary("independent_tconv_max_delta_full_minus_baseline"),
        "comparison_tolerance":TOLERANCE,
        "error_scope":"ALL_DIAGNOSTICALLY_VALID_FITS_INCLUDING_NONCONVERGED"}


def run_joint_budget_comparison(grid_report,trajectory_report,plan):
    ji._check_digest(plan,"plan_hash")
    if freeze_joint_budget_comparison(grid_report,trajectory_report)!=plan:
        raise ValueError("budget comparison plan does not replay exactly")
    rows=[_one(grid_report,trajectory_report,plan,s) for s in plan["selected"]]
    checked=0
    for row in rows:
        checked+=row["generation_path_audit"]["period_paths_checked"]
        checked+=row["full"]["path_audit"]["period_paths_checked"]
        checked+=sum(v["path_audit"]["period_paths_checked"] for v in row["independent_validation"].values()
            if v["path_audit"] is not None)
    if checked>plan["total_period_path_budget"]:
        raise RuntimeError("budget comparison exceeded path budget")
    summary=_summary(rows,plan["selected"])
    if (all(row["full"]["status"]=="VALID_FIT" and
            all(v["path_audit"] is not None for v in row["independent_validation"].values()) for row in rows)
            and checked!=plan["total_period_path_budget"]):
        raise RuntimeError("incomplete valid-fit and independent validation path audit")
    result={"schema":RESULT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "plan":deepcopy(plan),"rows":rows,"row_hashes":[r["row_hash"] for r in rows],
        "summary":summary,"new_period_paths_checked":checked,
        "new_period_paths_planned":plan["total_period_path_budget"],
        "historical_baseline_fit_paths_rerun":False,
        "interpretation":"SMALL_MATCHED_SYNTHETIC_OPTIMIZATION_BUDGET_PILOT",
        "independent_estimator_validated":False,"empirical_model_qualified":False,
        "forecast_validated":False,"causal_effect_identified":False,
        "sample_size_recommendation_established":False,"network_mutated":False}
    result["result_hash"]=_digest(result)
    return result
