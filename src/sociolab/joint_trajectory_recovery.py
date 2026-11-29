"""Repeated generated joint trajectories with frozen generating calibration.

An isolated experiment using the pinned upstream simulator and estimator,
not the observed-panel fitting API. The known calibration is established
before generation; the optimizer never receives the true coefficients.
"""
from copy import deepcopy
from importlib.metadata import version
from math import sqrt

import numpy as np

from . import joint_design_information as di
from . import joint_identification as ji
from . import joint_moment_recovery as mr
from .coevolution import (_joint_data, _model_from_joint_data, _prepare_model,
    _record_cpu_batch)
from .panels import LongitudinalPanel
from .saom import _assess_mom_diagnostics, _diagnostic_array, saom_wave_matrices
from .semantic_llm import _digest

PLAN="sociolab.joint-trajectory-recovery-plan.v1"
RESULT="sociolab.joint-trajectory-recovery.v1"
PREVIOUS_RESULT="sha256:b5f9bea2c0f76fab3612a0d02091782857b4ccdfa1f50b10ce51e1696e4dea93"
ACTOR_COUNTS=(40,80)
WAVE_COUNTS=(2,4)
DESIGN_SEEDS=(17,29)
GENERATION_SEEDS=(20261204,20261205)
FIT_SEED_DOMAIN=20261206
BUDGETS={"n1":512,"nD":512,"n3":1024,"batch2":128,"n2":[8,8,12,16]}
CALIBRATION_FIELDS=("minimum","maximum","range","overall_mean","similarity_mean")
NUMERICAL_REJECTIONS={
    "upstream SAOM returned negative tconv_max",
    "upstream SAOM standard errors must be positive for all free effects",
    "upstream SAOM statistic covariance msf is not symmetric",
    "upstream SAOM returned rank-deficient D or msf diagnostics",
    "upstream SAOM statistic covariance msf is not positive definite",
    "upstream SAOM returned nonfinite matrix condition numbers",
}


def _previous(report):
    ji._check_digest(report,"result_hash")
    if report.get("schema")!=di.RESULT or report["result_hash"]!=PREVIOUS_RESULT:
        raise ValueError("exact archived R4i design evidence required")
    plan=report["plan"]
    ji._check_digest(plan,"plan_hash")
    if (plan["plan_hash"]!=report["plan_hash"] or
            report["total_period_paths_checked"]!=plan["total_period_path_budget"] or
            len(report["rows"])!=24 or len(plan["cells"])!=12):
        raise ValueError("incomplete preceding design evidence")
    for row in report["rows"]:
        ji._check_digest(row,"row_hash")
    if report["row_hashes"]!=[r["row_hash"] for r in report["rows"]]:
        raise ValueError("preceding design row hash order mismatch")
    return plan


def _calibration(preprocessing):
    return {k:preprocessing[k] for k in CALIBRATION_FIELDS}


def _seed(*parts):
    return int(np.random.default_rng(np.random.SeedSequence(list(parts))).integers(2**62))


def _fit_replicates():
    return (BUDGETS["n1"]+4*BUDGETS["nD"]+BUDGETS["n3"]+
        BUDGETS["batch2"]*sum(BUDGETS["n2"]))


def freeze_joint_trajectory_recovery(previous_report):
    previous=_previous(previous_report)
    if version("cusna")!="0.1.0":
        raise ValueError("exact pinned cusna runtime required")
    cells=[]
    for n in ACTOR_COUNTS:
        for d in DESIGN_SEEDS:
            source=next(c for c in previous["cells"] if
                (c["actor_count"],c["design_seed"],c["wave_count"])==(n,d,4))
            template=di._panel(n,d,4)
            _,report=_prepare_model(template,di.SPEC,seed=0)
            if mr._design(report)!=source["design"] or di._design_summary(template)!=source["wave_summary"]:
                raise ValueError("archived generating template does not replay")
            prefixes={}
            for w in WAVE_COUNTS:
                old=next(c for c in previous["cells"] if
                    (c["actor_count"],c["design_seed"],c["wave_count"])==(n,d,w))
                prefixes[str(w)]={"truth":deepcopy(old["truth"]),
                    "parameter_names":old["design"]["parameter_names"],
                    "effect_indices":old["effect_indices"],"reference_cell_hash":old["cell_hash"]}
            cells.append({"actor_count":n,"design_seed":d,
                "template_hash":template.content_hash,"template_cell_hash":source["cell_hash"],
                "initial_wave_hash":template.waves[0].source_revision,
                "calibration":_calibration(report["behavior_preprocessing"]),
                "generation_truth":deepcopy(source["truth"]),"prefixes":prefixes,
                "runtime_versions":report["runtime_versions"]})
    runs=[]
    seeds=[]
    for cell in cells:
        n,d=cell["actor_count"],cell["design_seed"]
        for seed in GENERATION_SEEDS:
            generation=[_seed(seed,n,d,m) for m in range(3)]
            fitting={str(w):_seed(FIT_SEED_DOMAIN,seed,n,d,w) for w in WAVE_COUNTS}
            seeds.extend(generation+list(fitting.values()))
            runs.append({"actor_count":n,"design_seed":d,"trajectory_seed":seed,
                "period_seeds":generation,"fit_seeds":fitting})
    if len(seeds)!=len(set(seeds)):
        raise RuntimeError("derived random stream collision")
    paths=len(runs)*(3+sum(w-1 for w in WAVE_COUNTS)*_fit_replicates())
    if paths>mr.MAX_PATHS:
        raise ValueError("trajectory experiment exceeds total path budget")
    plan={"schema":PLAN,"profile":"SYNTHETIC_REPEATED_GENERATED_TRAJECTORY_RECOVERY",
        "previous_result_hash":previous_report["result_hash"],"previous_plan_hash":previous["plan_hash"],
        "actor_counts":list(ACTOR_COUNTS),"wave_counts":list(WAVE_COUNTS),"design_seeds":list(DESIGN_SEEDS),
        "trajectory_seed_labels":list(GENERATION_SEEDS),"cells":cells,"runs":runs,
        "specification":di.SPEC.to_dict(),"fit_budgets":deepcopy(BUDGETS),
        "fit_replicates_per_panel":_fit_replicates(),"total_period_path_budget":paths,
        "calibration_policy":"FIXED_GENERATING_TEMPLATE_BEFORE_GENERATION_AND_ESTIMATION",
        "fit_initial_policy":"ORIGINAL_DEFAULT_THETA0_FROM_GENERATED_PANEL_NOT_TRUTH",
        "generation_policy":"SEQUENTIAL_ACTUAL_END_STATE_STARTS_NEXT_PERIOD",
        "failure_policy":"RETAIN_RECOGNIZED_NUMERICAL_FAILURES_NO_RETRY_OR_IMPUTATION",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan


def _audit(periods):
    from cusna.saom.cpu import MAX_STEPS
    return {"backend":"cpu","kernel_step_limit":int(MAX_STEPS),
        "batch_calls":0,"period_paths_checked":0,"max_steps_per_path":0,
        "max_steps_by_period":[0]*periods,"truncated_paths_detected":False}


def _state_hash(x,z):
    return _digest([x.tolist(),z.tolist()])


def _validate_state(x,z,n):
    if (x.shape!=(n,n) or x.dtype.kind not in "iub" or
            np.any((x!=0)&(x!=1)) or np.any(np.diag(x)!=0)):
        raise ValueError("upstream trajectory endpoint must be binary directed state without self ties")
    if (z.shape!=(n,) or z.dtype.kind not in "iu" or np.any(z<1) or np.any(z>5)):
        raise ValueError("upstream trajectory endpoint must have complete bounded ordinal state")


def _generate_period(estimator,truth,period,x,z,seed,audit):
    # The original CPU kernel accepts a start state and behavior tables.
    # Replace only the start state fields in a fresh copy of the template
    # period arguments, retaining its fixed calibration and complete masks.
    p,k=estimator.P,estimator.k
    beh=dict(estimator._beh_period[period])
    beh.update(z0=np.asarray(z,dtype=np.int32),z_start_stat=np.asarray(z,dtype=np.float64),
        v_dyn=np.asarray(z,dtype=np.float64)-beh["zbar"],
        lamb=float(truth[p+period]),thb=np.asarray(truth[2*p+k:],dtype=np.float64))
    before=_state_hash(x,z)
    output=estimator._cpu(x,float(truth[period]),np.asarray(truth[2*p:2*p+k],dtype=np.float64),
        1,seed,effects=estimator.effects,conditional=False,target_dist=0,
        maxdegree=estimator.maxdegree,beh=beh,period=period,keep_nets=True,
        symmetric=False,rate=None,**estimator._masks[period])
    _record_cpu_batch(output,n_sims=1,period=period,
        step_limit=audit["kernel_step_limit"],audit=audit)
    if _state_hash(x,z)!=before:
        raise RuntimeError("upstream mutated trajectory start state")
    a=np.asarray(output["a_ends"])
    b=np.asarray(output["z_end"])
    if a.shape!=(1,len(z),len(z)) or b.shape!=(1,len(z)):
        raise ValueError("unexpected upstream trajectory endpoint shape")
    end,values=a[0].copy(),b[0].copy()
    _validate_state(end,values,len(z))
    return end,values,{"period":period,"seed":seed,"start_state_hash":before,
        "end_state_hash":_state_hash(end,values),"network_hamming":int(np.count_nonzero(end!=x)),
        "behavior_absolute_change":int(np.abs(values.astype(np.int64)-z).sum()),
        "steps":int(output["steps"][0]),"end_time":float(output["ntim"][0])}


def _wave(actors,index,x,z):
    row={"time_index":index,"network_complete":True,
        "edges":[[actors[i],actors[j]] for i,j in np.argwhere(x)],
        "behavior":{a:int(v) for a,v in zip(actors,z)}}
    row["source_revision"]=_digest(row)
    return row


def _generate(cell,run):
    template=di._panel(cell["actor_count"],cell["design_seed"],4)
    estimator,report=_prepare_model(template,di.SPEC,seed=0)
    if (template.content_hash!=cell["template_hash"] or
            _calibration(report["behavior_preprocessing"])!=cell["calibration"] or
            report["runtime_versions"]!=cell["runtime_versions"]):
        raise ValueError("generating template changed")
    x=saom_wave_matrices(template)[0].copy()
    z=np.asarray([v for _,v in template.waves[0].behavior],dtype=np.int32)
    actors=list(template.actors)
    rows=[_wave(actors,0,x,z)]
    if rows[0]!=template.waves[0].to_dict():
        raise RuntimeError("generated trajectory initial state differs from template")
    audit=_audit(3)
    links=[]
    for m,seed in enumerate(run["period_seeds"]):
        x,z,link=_generate_period(estimator,cell["generation_truth"],m,x,z,seed,audit)
        rows.append(_wave(actors,m+1,x,z))
        links.append(link)
    if audit["period_paths_checked"]!=3:
        raise RuntimeError("incomplete generated trajectory")
    panel=LongitudinalPanel.from_mapping({"schema":"sociolab.longitudinal.v1",
        "dataset_id":f"generated-joint-{cell['actor_count']}-{cell['design_seed']}-{run['trajectory_seed']}",
        "origin":"synthetic","source_reference":None,"actors":actors,
        "relation":"directed_observed_social_tie","behavior_variable":di.SPEC.behavior_variable,"waves":rows})
    return panel,{"trajectory_hash":panel.content_hash,"wave_summary":di._design_summary(panel),
        "period_links":links,"generation_path_audit":audit}


def _prefix(panel,waves):
    value=panel.to_dict()
    value["waves"]=value["waves"][:waves]
    return LongitudinalPanel.from_mapping(value)


def _prepare_calibrated(panel,calibration,**settings):
    """Only the synthetic experiment freezes preprocessing before construction."""
    data=_joint_data(panel,di.SPEC)
    beh=data.beh
    natural={"minimum":int(beh.zmin),"maximum":int(beh.zmax),"range":float(beh.range),
        "overall_mean":float(beh.overall_mean),"similarity_mean":float(beh.sim_mean)}
    if any(natural[k]!=calibration[k] for k in ("minimum","maximum","range")):
        raise ValueError("generated panel changed fixed ordinal bounds")
    # Fresh private BehaviorData object. Upstream constructs ALL dynamic
    # tables and moment targets after these two assignments.
    beh.overall_mean=calibration["overall_mean"]
    beh.sim_mean=calibration["similarity_mean"]
    estimator,report=_model_from_joint_data(panel,di.SPEC,data,**settings)
    if _calibration(report["behavior_preprocessing"])!=calibration:
        raise RuntimeError("upstream estimator changed fixed generating calibration")
    for m,table in enumerate(estimator._beh_period):
        if (table["beh_obj"] is not beh or table["zbar"]!=calibration["overall_mean"] or
                table["sim_mean"]!=calibration["similarity_mean"] or
                not np.array_equal(table["z0"],beh.imputed[:,m]) or
                not np.array_equal(table["v_dyn"],beh.values_less_missing_starts(m)-beh.overall_mean)):
            raise RuntimeError("upstream dynamic behavior table differs from generating calibration")
    # The production model report describes sample-derived preprocessing.
    # Explicitly relabel the isolated research model before retention.
    report["behavior_preprocessing"].update(scope="fixed synthetic generating template",
        centering="frozen generating-template overall mean",
        similarity_centering="frozen generating-template similarity mean")
    return estimator,report,natural


def _numerical_reason(error):
    msg=str(error)
    if msg in NUMERICAL_REJECTIONS or msg.startswith("upstream SAOM returned nonfinite "):
        return msg
    return None


def _fit(panel,cell,waves,seed,plan):
    info=cell["prefixes"][str(waves)]
    budgets={**plan["fit_budgets"],"n2":tuple(plan["fit_budgets"]["n2"])}
    estimator,report,natural=_prepare_calibrated(panel,cell["calibration"],seed=seed,**budgets)
    if (report["parameter_names"]!=info["parameter_names"] or
            report["runtime_versions"]!=cell["runtime_versions"]):
        raise RuntimeError("generated panel estimator changed registered parameter layout or runtime")
    audit=_audit(estimator.P)
    cpu=estimator._cpu
    def audited(*args,**kwargs):
        result=cpu(*args,**kwargs)
        _record_cpu_batch(result,n_sims=args[3],period=kwargs["period"],
            step_limit=audit["kernel_step_limit"],audit=audit)
        return result
    estimator._cpu=audited
    base={"wave_count":waves,"seed":seed,"panel_hash":panel.content_hash,
        "wave_hashes":[w.source_revision for w in panel.waves],"parameter_names":info["parameter_names"],
        "truth":info["truth"],"effect_indices":info["effect_indices"],"initial":report["initial_theta"],
        "natural_sample_calibration":natural,"used_calibration":deepcopy(cell["calibration"]),
        "targets":report["targets"],"path_audit":audit,
        "planned_period_paths":estimator.P*plan["fit_replicates_per_panel"]}
    def failed(reason):
        return {**base,"status":"NUMERICAL_FAILURE","reason":reason,
            "fit":None,"focal_errors":None}
    try:
        fitted=estimator.estimate(verbose=False)
    except np.linalg.LinAlgError as error:
        return failed("upstream linear algebra failure: "+str(error))
    if (list(fitted.param_names)!=info["parameter_names"] or fitted.backend!="cpu" or
            fitted.conditional is not False or fitted.rate_est is not None or fitted.rate_sd is not None or
            fitted.n_sims!=plan["fit_replicates_per_panel"] or
            audit["period_paths_checked"]!=base["planned_period_paths"] or
            not np.array_equal(fitted.targets,report["targets"])):
        raise RuntimeError("upstream generated-panel fit changed its frozen contract")
    try:
        assessment=_assess_mom_diagnostics(theta=fitted.theta,se=fitted.se,tconv=fitted.tconv,
            tconv_max=fitted.tconv_max,targets=fitted.targets,sim_means=fitted.sim_means,
            D=fitted.D,msf=fitted.msf,parameter_count=estimator.p)
    except ValueError as error:
        reason=_numerical_reason(error)
        if reason is None:
            raise
        return failed(reason)
    trace=_diagnostic_array(fitted.theta_trace,(estimator.nsub+2,estimator.p),"trajectory fit trace")
    if (np.any(trace[:,:2*estimator.P]<=0) or
            not np.array_equal(trace[0],report["initial_theta"]) or
            not np.array_equal(trace[-1],assessment["estimates"])):
        raise ValueError("invalid generated-panel parameter trace")
    errors=np.asarray(assessment["estimates"])-np.asarray(info["truth"])
    return {**base,"status":"VALID_FIT","reason":None,"fit":{**assessment,"theta_trace":trace.tolist(),
        "parameter_errors":errors.tolist(),"parameter_rmse":float(np.sqrt(np.mean(errors**2)))},
        "focal_errors":[float(errors[i]) for i in info["effect_indices"]]}


def _metrics(fits):
    e=np.asarray([f["focal_errors"] for f in fits],dtype=np.float64)
    return {name:{"bias":float(e[:,i].mean()),"rmse":float(np.sqrt(np.mean(e[:,i]**2))),
        "mean_absolute_error":float(np.abs(e[:,i]).mean()),
        "descriptive_error_sd":float(e[:,i].std(ddof=1)) if len(e)>1 else None}
        for i,name in enumerate(ji.EFFECTS)}


def _summary(rows,plan):
    expected={(r["actor_count"],r["design_seed"],r["trajectory_seed"]) for r in plan["runs"]}
    lookup={(r["actor_count"],r["design_seed"],r["trajectory_seed"]):r for r in rows}
    if len(rows)!=len(expected) or set(lookup)!=expected:
        raise ValueError("complete distinct trajectory coverage required")
    groups,comparisons=[],[]
    for n in plan["actor_counts"]:
        batch=[lookup[key] for key in sorted(expected) if key[0]==n]
        for w in plan["wave_counts"]:
            fits=[row["fits"][str(w)] for row in batch]
            valid=[f for f in fits if f["status"]=="VALID_FIT"]
            converged=[f for f in valid if f["fit"]["convergence_is_validated"]]
            groups.append({"actor_count":n,"wave_count":w,"planned_fits":len(fits),
                "valid_fits":len(valid),"converged_fits":len(converged),
                "nonconverged_valid_fits":len(valid)-len(converged),
                "numerical_failures":len(fits)-len(valid),
                "full_valid_fit_error_metrics":_metrics(valid) if len(valid)==len(fits) else None,
                "converged_subset_error_metrics":_metrics(converged) if converged else None,
                "converged_subset_count":len(converged)})
        pairs=[]
        for row in batch:
            a,b=(row["fits"][str(w)] for w in plan["wave_counts"])
            ok=a["status"]==b["status"]=="VALID_FIT"
            pairs.append({"design_seed":row["design_seed"],"trajectory_seed":row["trajectory_seed"],
                "absolute_error_delta_four_minus_two":None if not ok else
                    [abs(y)-abs(x) for x,y in zip(a["focal_errors"],b["focal_errors"])]})
        deltas=[p["absolute_error_delta_four_minus_two"] for p in pairs
            if p["absolute_error_delta_four_minus_two"] is not None]
        comparisons.append({"actor_count":n,"planned_pairs":len(pairs),"valid_pairs":len(deltas),
            "pairs":pairs,"full_pair_comparison":{effect:{
                "lower_error_pairs":sum(v[i]<-di.TOLERANCE for v in deltas),
                "higher_error_pairs":sum(v[i]>di.TOLERANCE for v in deltas),
                "tied_pairs":sum(abs(v[i])<=di.TOLERANCE for v in deltas),
                "mean_absolute_error_delta":float(np.mean([v[i] for v in deltas]))}
                for i,effect in enumerate(ji.EFFECTS)} if len(deltas)==len(pairs) else None})
    return {"groups":groups,"nested_wave_pairs":comparisons,
        "error_scope":"ALL_DIAGNOSTICALLY_VALID_FITS_INCLUDING_NONCONVERGED",
        "subset_scope":"CONVERGED_SUBSET_DESCRIPTIVE_NOT_REPLACEMENT_FOR_FULL_COVERAGE"}


def run_joint_trajectory_recovery(previous_report,plan):
    ji._check_digest(plan,"plan_hash")
    if freeze_joint_trajectory_recovery(previous_report)!=plan:
        raise ValueError("trajectory recovery plan does not replay exactly")
    rows=[]
    checked=0
    for run in plan["runs"]:
        cell=next(c for c in plan["cells"] if
            (c["actor_count"],c["design_seed"])==(run["actor_count"],run["design_seed"]))
        panel,generated=_generate(cell,run)
        fits={}
        for waves in plan["wave_counts"]:
            selected=_prefix(panel,waves)
            fits[str(waves)]=_fit(selected,cell,waves,run["fit_seeds"][str(waves)],plan)
        checked+=generated["generation_path_audit"]["period_paths_checked"]+sum(
            f["path_audit"]["period_paths_checked"] for f in fits.values())
        row={**run,**generated,"fits":fits}
        row["row_hash"]=_digest(row)
        rows.append(row)
    if checked>plan["total_period_path_budget"]:
        raise RuntimeError("trajectory recovery exceeded frozen path budget")
    summary=_summary(rows,plan)
    failures=sum(g["numerical_failures"] for g in summary["groups"])
    if failures==0 and checked!=plan["total_period_path_budget"]:
        raise RuntimeError("incomplete valid-fit path audit")
    result={"schema":RESULT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "plan":deepcopy(plan),"rows":rows,"row_hashes":[r["row_hash"] for r in rows],
        "summary":summary,"total_period_paths_checked":checked,
        "total_period_paths_planned":plan["total_period_path_budget"],
        "interpretation":"SMALL_SYNTHETIC_TRAJECTORY_RECOVERY_WITH_KNOWN_CALIBRATION",
        "independent_estimator_validated":False,"sample_size_recommendation_established":False,
        "empirical_model_qualified":False,"forecast_validated":False,"causal_effect_identified":False,
        "individual_generated_states_exported":False,"network_mutated":False}
    result["result_hash"]=_digest(result)
    return result
