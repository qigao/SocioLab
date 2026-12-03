"""Independent joint MoM fits and cross-engine checks on matched synthetic panels."""
import csv
from copy import deepcopy
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import joint_rsiena_reference as rr
from . import joint_budget_comparison as bc
from . import joint_trajectory_recovery as tr
from . import joint_design_information as di
from . import joint_identification as ji
from . import joint_moment_recovery as mr
from .coevolution import _prepare_model, fit_coevolution_saom
from .saom import _diagnostic_array
from .semantic_llm import _digest

PLAN="sociolab.joint-rsiena-estimator-plan.v1"
RESULT="sociolab.joint-rsiena-estimator.v1"
PREVIOUS_RESULT="sha256:f39c10e00b076bb38074a7ac453d8f71bc307b885a69d11299b46869099312e7"
SELECTION=((40,17,20261204),(40,29,20261204))
ENGINE_NAMES=("cusna","rsiena")
FIT_SEEDS=((20261212,20261213),(20261214,20261215))
CHECK_SEEDS=((20261216,20261217),(20261218,20261219))
R_PHASE3=4000
CHECK_REPLICATES=4096


def _previous(grid,trajectory,budget,reference):
    rr._previous(grid,trajectory,budget)
    ji._check_digest(reference,"result_hash")
    if reference.get("schema")!=rr.RESULT or reference["result_hash"]!=PREVIOUS_RESULT:
        raise ValueError("exact archived independent simulator reference required")
    plan=reference["plan"]
    ji._check_digest(plan,"plan_hash")
    for row in reference["rows"]:
        ji._check_digest(row,"row_hash")
    if (reference["plan_hash"]!=plan["plan_hash"] or
            reference["row_hashes"]!=[r["row_hash"] for r in reference["rows"]] or
            plan["grid_result_hash"]!=grid["result_hash"] or
            plan["trajectory_result_hash"]!=trajectory["result_hash"] or
            plan["previous_budget_result_hash"]!=budget["result_hash"] or
            not reference["summary"]["all_target_vectors_match"] or
            reference["summary"]["outside_mean_screen_count"]!=0 or
            reference["cusna_period_paths_checked"]!=plan["planned_period_paths_per_engine"] or
            reference["rsiena_full_panel_replicates_completed"]!=plan["planned_full_panel_replicates_per_engine"]):
        raise ValueError("incomplete preceding independent reference evidence")
    return plan


def freeze_joint_estimator_reference(grid,trajectory,budget,reference):
    previous=_previous(grid,trajectory,budget,reference)
    if rr.freeze_joint_reference(grid,trajectory,budget)!=previous:
        raise ValueError("prior independent design does not replay exactly")
    selected=[]
    for key,fit_seeds,check_seeds in zip(SELECTION,FIT_SEEDS,CHECK_SEEDS):
        row=next(r for r in trajectory["rows"] if bc._run_key(r)==key)
        run=next(r for r in trajectory["plan"]["runs"] if bc._run_key(r)==key)
        cell=next(c for c in trajectory["plan"]["cells"] if
            (c["actor_count"],c["design_seed"])==key[:2])
        old=row["fits"]["4"]
        if old["status"]!="VALID_FIT" or old["wave_count"]!=4:
            raise ValueError("frozen trajectory reference requires actual prior fit")
        selected.append({"run":deepcopy(run),"prior_row_hash":row["row_hash"],
            "template_hash":cell["template_hash"],"panel_hash":row["trajectory_hash"],
            "parameter_names":old["parameter_names"],"initial":old["initial"],
            "sample_calibration":old["natural_sample_calibration"],
            "fit_seeds":dict(zip(ENGINE_NAMES,fit_seeds)),
            "check_seeds":dict(zip(ENGINE_NAMES,check_seeds))})
    full=bc._replicates(bc.FULL_BUDGET)
    paths=len(selected)*3*(1+full+2*CHECK_REPLICATES)
    if paths>mr.MAX_PATHS:
        raise ValueError("estimator reference exceeds planned CPU path budget")
    plan={"schema":PLAN,"profile":"SYNTHETIC_MATCHED_INDEPENDENT_ESTIMATOR_REFERENCE",
        "previous_reference_result_hash":reference["result_hash"],"grid_result_hash":grid["result_hash"],
        "trajectory_result_hash":trajectory["result_hash"],"budget_result_hash":budget["result_hash"],
        "reference_source":deepcopy(previous["reference_source"]),"selected":selected,
        "specification":di.SPEC.to_dict(),"cusna_fit_budgets":deepcopy(bc.FULL_BUDGET),
        "cusna_fit_replicates_per_panel":full,
        "rsiena_fit_settings":{"nsub":4,"n3":R_PHASE3,"dolby":False,"useStdInits":False,"conditional":False},
        "validation_replicates_per_engine_per_estimate":CHECK_REPLICATES,
        "planned_cusna_period_paths":paths,"planned_rsiena_fit_phase3_replicates":len(selected)*R_PHASE3,
        "planned_rsiena_crosscheck_replicates":len(selected)*2*CHECK_REPLICATES,
        "calibration_policy":"ORDINARY_SAMPLE_DERIVED_BOTH_ENGINES_NOT_GENERATING_CALIBRATION",
        "initial_policy":"SAME_REGISTERED_DEFAULT_VECTOR_NO_TRUTH_OR_PRIOR_ESTIMATE_INITIALIZATION",
        "comparison_policy":"SAME_PANEL_SEPARATE_OPTIMIZERS_AND_FIXED_ESTIMATE_CROSSCHECKS",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan


def _optional_number(value):
    if value=="NA":
        return None
    x=float(value)
    return x if np.isfinite(x) else None


def _optional_matrix(path,p):
    with Path(path).open(encoding="utf-8",newline="") as stream:
        rows=list(csv.reader(stream,delimiter="\t"))
    if len(rows)!=p or any(len(r)!=p for r in rows):
        raise ValueError("invalid RSiena fit covariance shape")
    return [[_optional_number(x) for x in row] for row in rows]


def _moment_check(mean,covariance,targets):
    p=len(targets)
    mean=_diagnostic_array(mean,(p,),"moment mean")
    target=_diagnostic_array(targets,(p,),"moment targets")
    cov=_diagnostic_array(covariance,(p,p),"moment covariance")
    if not np.allclose(cov,cov.T,rtol=1e-12,atol=1e-12):
        raise ValueError("invalid asymmetric moment covariance")
    delta=mean-target
    rank=int(np.linalg.matrix_rank(cov))
    base={"covariance_rank":rank,"mean_minus_target":delta.tolist(),"tconv":None,
        "max_abs_tconv":None,"tconv_max":None,"moment_screen_passed":None}
    if rank!=p:
        return {**base,"status":"NOT_ESTIMABLE","reason":"rank_deficient_moment_covariance"}
    try:
        root=np.linalg.cholesky(cov)
    except np.linalg.LinAlgError:
        return {**base,"status":"NOT_ESTIMABLE","reason":"moment_covariance_not_positive_definite"}
    individual=delta/np.sqrt(np.diag(cov))
    overall=float(np.linalg.norm(np.linalg.solve(root,delta)))
    maximum=float(np.max(np.abs(individual)))
    if not np.isfinite(individual).all() or not np.isfinite(overall):
        raise ValueError("nonfinite moment check")
    return {**base,"status":"OK","reason":None,"tconv":individual.tolist(),
        "max_abs_tconv":maximum,"tconv_max":overall,
        "moment_screen_passed":maximum<.1 and overall<.25}


def _read_fit(folder,design,initial,seed):
    folder=Path(folder)
    p=len(initial)
    names=design["parameter_names"]
    rows=rr._table(folder/"fit.tsv",
        ["key","initial","theta","target","mean","sd","se","tconv","fixed","diver"])
    keys=[r["key"] for r in rows]
    if len(keys)!=p or len(set(keys))!=p or set(keys)!=set(names):
        raise ValueError("exact RSiena fit effect identities required")
    order=[keys.index(k) for k in names]
    def vector(key):
        return _diagnostic_array([float(rows[i][key]) for i in order],(p,),"RSiena fit "+key)
    actual_initial=vector("initial")
    if not np.allclose(actual_initial,initial,rtol=0,atol=1e-12):
        raise ValueError("RSiena requested initial vector mismatch")
    target,mean,sd,theta=(vector(k) for k in ("target","mean","sd","theta"))
    if np.any(sd<0):
        raise ValueError("negative RSiena fitted moment SD")
    covariance=_diagnostic_array(np.loadtxt(folder/"fit-moment-covariance.tsv",delimiter="\t",ndmin=2),
        (p,p),"RSiena fitted moment covariance")[np.ix_(order,order)]
    if not np.allclose(np.diag(covariance),sd**2,rtol=1e-10,atol=1e-10):
        raise ValueError("RSiena fit moment covariance differs from SD")
    pcov=np.asarray(_optional_matrix(folder/"fit-parameter-covariance.tsv",p),dtype=object)[np.ix_(order,order)]
    optional={k:[_optional_number(rows[i][k]) for i in order] for k in ("se","tconv")}
    flags={}
    for k in ("fixed","diver"):
        values=[rows[i][k] for i in order]
        if any(v not in ("0","1") for v in values):
            raise ValueError("invalid RSiena fit flag")
        flags[k]=[v=="1" for v in values]
    meta=rr._table(folder/"fit-metadata.tsv",["key","value"])
    metadata={r["key"]:r["value"] for r in meta}
    if len(meta)!=9 or set(metadata)!={"RSiena","R","replicates","seed","behavior_range",
            "similarity_mean","tconv_max","iteration_counter","restarted"}:
        raise ValueError("invalid RSiena fit metadata")
    if (metadata["RSiena"]!=rr.RSIENA_VERSION or int(metadata["replicates"])!=R_PHASE3 or
            int(metadata["seed"])!=seed or metadata["restarted"] not in ("0","1")):
        raise ValueError("RSiena fit runtime binding mismatch")
    behavior=_diagnostic_array([float(metadata["behavior_range"]),float(metadata["similarity_mean"])],
        (2,),"RSiena fit behavior properties")
    overall=_optional_number(metadata["tconv_max"])
    reasons=[]
    if any(flags["fixed"]) or any(flags["diver"]):
        reasons.append("fixed_or_divergent_parameter")
    if any(x is None or x<=0 for x in optional["se"]):
        reasons.append("unavailable_or_nonpositive_standard_error")
    if any(x is None for x in optional["tconv"]) or overall is None or overall<0:
        reasons.append("unavailable_convergence_diagnostics")
    if any(x is None for x in pcov.flat):
        reasons.append("unavailable_parameter_covariance")
    else:
        c=np.asarray(pcov,dtype=np.float64)
        if (not np.allclose(c,c.T,rtol=1e-10,atol=1e-10) or
                np.linalg.matrix_rank(c)!=p):
            reasons.append("invalid_parameter_covariance")
        else:
            try:
                np.linalg.cholesky(c)
            except np.linalg.LinAlgError:
                reasons.append("nonpositive_parameter_covariance")
        if all(x is not None for x in optional["se"]) and not np.allclose(
                np.diag(c),np.asarray(optional["se"])**2,rtol=1e-9,atol=1e-10):
            reasons.append("parameter_covariance_standard_error_mismatch")
    check=_moment_check(mean,covariance,target)
    if check["status"]!="OK":
        reasons.append(check["reason"])
    individual=None if any(x is None for x in optional["tconv"]) else max(abs(x) for x in optional["tconv"])
    converged=None if reasons else individual<.1 and overall<.25
    return {"engine":"RSiena","engine_version":rr.RSIENA_VERSION,"R_version":metadata["R"],
        "source_revision":rr.RSIENA_REVISION,"seed":seed,"parameter_names":names,
        "requested_initial":actual_initial.tolist(),"estimates":theta.tolist(),"targets":target.tolist(),
        "simulated_mean":mean.tolist(),"moment_covariance":covariance.tolist(),
        "standard_errors":optional["se"],"parameter_covariance":pcov.tolist(),
        "tconv":optional["tconv"],"max_abs_tconv":individual,"tconv_max":overall,
        "fixed":flags["fixed"],"divergent":flags["diver"],
        "phase3_replicates":R_PHASE3,"upstream_iteration_counter":int(metadata["iteration_counter"]),
        "upstream_restarted":metadata["restarted"]=="1",
        "behavior_range":float(behavior[0]),"similarity_mean":float(behavior[1]),
        "phase3_moment_check":check,"status":"NOT_ESTIMABLE" if reasons else "VALID_FIT",
        "reasons":reasons,"convergence_is_validated":converged,
        "path_audit_available":False}


def _rsiena_fit(panel,design,initial,seed,script):
    with TemporaryDirectory(prefix="sociolab-rsiena-fit-") as temp:
        folder=Path(temp)
        rr._write_inputs(folder,panel,{"design":design,"truth":initial})
        subprocess.run(["Rscript","--vanilla",str(script),str(folder),str(len(panel.waves)),
            str(seed),str(R_PHASE3)],cwd=folder,check=True)
        return _read_fit(folder,design,initial,seed)


def _fit_cusna(panel,initial,design,seed,plan):
    budget={**plan["cusna_fit_budgets"],"n2":tuple(plan["cusna_fit_budgets"]["n2"])}
    fit=fit_coevolution_saom(panel,di.SPEC,seed=seed,**budget)
    if (fit["initial_theta"]!=initial or fit["parameter_names"]!=design["parameter_names"] or
            fit["targets"]!=design["targets"] or fit["n_simulations"]!=plan["cusna_fit_replicates_per_panel"]):
        raise RuntimeError("cusna estimator changed frozen ordinary model")
    check=_moment_check(fit["diagnostics"]["sim_means"],fit["diagnostics"]["msf"],fit["targets"])
    return {"status":"VALID_FIT","convergence_is_validated":fit["convergence_is_validated"],
        "estimates":fit["estimates"],"standard_errors":fit["standard_errors"],
        "targets":fit["targets"],"phase3_moment_check":check,"fit":fit}


def _alignment(design,reference):
    target=_diagnostic_array(reference["targets"],(len(design["targets"]),),"reference target")
    delta=target-np.asarray(design["targets"])
    pre=design["behavior_preprocessing"]
    diff=[reference["behavior_range"]-pre["range"],reference["similarity_mean"]-pre["similarity_mean"]]
    return {"targets_all_match":bool(np.all(np.abs(delta)<=rr.TARGET_ATOL)),
        "max_absolute_target_difference":float(np.max(np.abs(delta))),
        "behavior_range_difference":diff[0],"similarity_mean_difference":diff[1],
        "calibration_matches":all(abs(x)<=rr.TARGET_ATOL for x in diff)}


def _crosscheck(panel,design,source,fit,seeds,script,alignment):
    if not alignment["targets_all_match"] or not alignment["calibration_matches"]:
        return {"status":"NOT_RUN","reason":"reference_target_or_calibration_mismatch","source":source}
    if fit["status"]!="VALID_FIT":
        return {"status":"NOT_RUN","reason":"unavailable_fit","source":source}
    estimates=fit["estimates"]
    try:
        vector=mr._theta(estimates,len(design["parameter_names"]),len(panel.waves)-1,"crosscheck estimate")
    except ValueError:
        return {"status":"NOT_RUN","reason":"estimate_outside_declared_simulation_envelope","source":source}
    _,cusna=mr._simulate(panel,di.SPEC,{"design":design},vector,seeds["cusna"],CHECK_REPLICATES)
    cell={"design":design,"truth":vector}
    reference=rr._reference(panel,cell,seeds["rsiena"],CHECK_REPLICATES,script)
    comparison=rr._compare(cell,cusna,reference)
    return {"status":"OK","source":source,"estimates":vector,"cusna":cusna,"rsiena":reference,
        "comparison":comparison,"moment_checks":{"cusna":_moment_check(cusna["mean"],cusna["covariance"],design["targets"]),
            "rsiena":_moment_check(reference["mean"],reference["covariance"],reference["targets"])}}


def _parameter_comparison(names,cusna,reference,alignment):
    if (cusna["status"]!="VALID_FIT" or reference["status"]!="VALID_FIT" or
            not alignment["targets_all_match"] or not alignment["calibration_matches"]):
        return None
    result=[]
    for i,name in enumerate(names):
        a,b=cusna["estimates"][i],reference["estimates"][i]
        sa,sb=cusna["standard_errors"][i],reference["standard_errors"][i]
        result.append({"parameter":name,"cusna_estimate":a,"rsiena_estimate":b,
            "cusna_standard_error":sa,"rsiena_standard_error":sb,
            "difference_rsiena_minus_cusna":b-a,"absolute_difference":abs(b-a),
            "difference_over_cusna_se":(b-a)/sa,"difference_over_rsiena_se":(b-a)/sb})
    return {"parameters":result,"max_absolute_difference":max(r["absolute_difference"] for r in result),
        "both_fit_converged":cusna["convergence_is_validated"] and reference["convergence_is_validated"],
        "comparison_meaning":"SAME_PANEL_DEPENDENT_ESTIMATES_DESCRIPTIVE_NOT_INDEPENDENT_SE_TEST"}


def _one(trajectory,plan,item,fit_script,moment_script):
    run=item["run"]
    old=next(r for r in trajectory["rows"] if bc._run_key(r)==bc._run_key(run))
    cell=next(c for c in trajectory["plan"]["cells"] if
        (c["actor_count"],c["design_seed"])==bc._run_key(run)[:2])
    panel,generated=tr._generate(cell,run)
    if (old["row_hash"]!=item["prior_row_hash"] or cell["template_hash"]!=item["template_hash"] or
            panel.content_hash!=item["panel_hash"] or
            any(generated[k]!=old[k] for k in ("trajectory_hash","wave_summary","period_links","generation_path_audit"))):
        raise ValueError("archived generated panel does not replay exactly")
    _,model=_prepare_model(panel,di.SPEC,seed=0)
    design=mr._design(model)
    initial=model["initial_theta"]
    if (initial!=item["initial"] or design["parameter_names"]!=item["parameter_names"] or
            tr._calibration(design["behavior_preprocessing"])!=item["sample_calibration"]):
        raise ValueError("ordinary sample-derived model differs from archived initial and calibration")
    cusna=_fit_cusna(panel,initial,design,item["fit_seeds"]["cusna"],plan)
    reference=_rsiena_fit(panel,design,initial,item["fit_seeds"]["rsiena"],fit_script)
    alignment=_alignment(design,reference)
    cross={k:_crosscheck(panel,design,k,f,item["check_seeds"],moment_script,alignment)
        for k,f in (("cusna",cusna),("rsiena",reference))}
    row={**run,**generated,"prior_row_hash":old["row_hash"],"ordinary_design":design,"initial":initial,
        "cusna":cusna,"rsiena":reference,"alignment":alignment,"crosschecks":cross,
        "parameter_comparison":_parameter_comparison(design["parameter_names"],cusna,reference,alignment)}
    row["row_hash"]=_digest(row)
    return row


def _summary(rows,plan):
    if (len(rows)!=len(plan["selected"]) or
            {bc._run_key(r) for r in rows}!={bc._run_key(x["run"]) for x in plan["selected"]}):
        raise ValueError("complete independent fit panel coverage required")
    groups={k:{"planned_fits":len(rows),"valid_fits":sum(r[k]["status"]=="VALID_FIT" for r in rows),
        "converged_fits":sum(r[k]["convergence_is_validated"] is True for r in rows)} for k in ENGINE_NAMES}
    checks=[v for r in rows for v in r["crosschecks"].values()]
    available=[v for v in checks if v["status"]=="OK"]
    return {"groups":groups,"aligned_panels":sum(r["alignment"]["targets_all_match"] and
        r["alignment"]["calibration_matches"] for r in rows),"planned_panels":len(rows),
        "comparable_parameter_vectors":sum(r["parameter_comparison"] is not None for r in rows),
        "both_converged_panels":sum(r["parameter_comparison"] is not None and
            r["parameter_comparison"]["both_fit_converged"] for r in rows),
        "planned_crosschecks":len(checks),"completed_crosschecks":len(available),
        "crosscheck_outside_mean_screen_count":sum(v["comparison"]["outside_mean_screen_count"] for v in available),
        "crosscheck_moment_screen_passed_by_engine":{k:sum(v["moment_checks"][k]["moment_screen_passed"] is True
            for v in available) for k in ENGINE_NAMES}}


def run_joint_estimator_reference(grid,trajectory,budget,reference,plan,fit_script,moment_script):
    ji._check_digest(plan,"plan_hash")
    if freeze_joint_estimator_reference(grid,trajectory,budget,reference)!=plan:
        raise ValueError("independent estimator reference plan does not replay exactly")
    fit_script=Path(fit_script).resolve(strict=True)
    moment_script=Path(moment_script).resolve(strict=True)
    rows=[_one(trajectory,plan,item,fit_script,moment_script) for item in plan["selected"]]
    checked=sum(r["generation_path_audit"]["period_paths_checked"]+
        r["cusna"]["fit"]["simulation_diagnostics"]["period_paths_checked"]+
        sum(v["cusna"]["path_audit"]["period_paths_checked"] for v in r["crosschecks"].values()
            if v["status"]=="OK") for r in rows)
    summary=_summary(rows,plan)
    expected=len(rows)*3*(1+plan["cusna_fit_replicates_per_panel"]+
        summary["completed_crosschecks"]*CHECK_REPLICATES/len(rows))
    if checked!=expected or checked>plan["planned_cusna_period_paths"]:
        raise RuntimeError("independent fit CPU path accounting mismatch")
    result={"schema":RESULT,"profile":plan["profile"],"plan":deepcopy(plan),"plan_hash":plan["plan_hash"],
        "rows":rows,"row_hashes":[r["row_hash"] for r in rows],"summary":summary,
        "cusna_period_paths_checked":checked,
        "rsiena_fit_phase3_replicates_completed":sum(r["rsiena"]["phase3_replicates"] for r in rows),
        "rsiena_crosscheck_replicates_completed":summary["completed_crosschecks"]*CHECK_REPLICATES,
        "rsiena_period_path_audit_available":False,
        "independent_estimator_comparison_executed":True,"independent_estimator_equivalence_established":False,
        "generating_parameter_recovery_claimed":False,"empirical_model_qualified":False,
        "forecast_validated":False,"causal_effect_identified":False,"network_mutated":False}
    result["result_hash"]=_digest(result)
    return result
