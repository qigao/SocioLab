"""Synthetic fixed-design moment recovery with the original cusna estimator.

A Monte Carlo moment mean is a research target, not an observed panel.
Retain the original design and preprocessing. No empirical or causal claim.
"""
from copy import deepcopy
from importlib.metadata import version
from math import isfinite

import numpy as np

from .coevolution import _prepare_model, _record_cpu_batch
from .journal_coevolution import replay_joint_journal_panel
from .saom import _assess_mom_diagnostics, _diagnostic_array
from .semantic_llm import _digest

PLAN = "sociolab.joint-moment-recovery-plan.v1"
RESULT = "sociolab.joint-moment-recovery.v1"
MAX_BATCH = 32768
MAX_PATHS = 2_000_000
TOLERANCE = 1e-9
SETTINGS = ("n1","nD","n3","batch2","n2")


def _fields(value, keys, label):
    if type(value) is not dict or set(value)!=set(keys.split()):
        raise ValueError("invalid "+label+" fields")


def _integers(values, name, minimum, maximum):
    if any(type(x) is not int or not minimum<=x<=maximum for x in values):
        raise ValueError("invalid "+name)


def _theta(values, count, periods, label):
    if type(values) is not list or len(values)!=count:
        raise ValueError("exact "+label+" parameter vector required")
    if any(type(x) not in (float,int) or not isfinite(x) or abs(x)>20 for x in values):
        raise ValueError("bounded finite "+label+" parameters required")
    if any(not 0<x<=10 for x in values[:2*periods]):
        raise ValueError("positive bounded "+label+" rate parameters required")
    return [float(x) for x in values]


def _config(config, count, periods):
    _fields(config,"truth initial reference_replicates validation_replicates reference_seed fit_seed validation_seed fit","recovery config")
    result=deepcopy(config)
    result["truth"]=_theta(config["truth"],count,periods,"truth")
    result["initial"]=_theta(config["initial"],count,periods,"initial")
    seeds=[config[k] for k in ("reference_seed","fit_seed","validation_seed")]
    _integers(seeds,"distinct random stream seeds",0,2**31-1)
    if len(set(seeds))!=3:
        raise ValueError("three distinct random stream seeds required")
    _integers([config["reference_replicates"],config["validation_replicates"]],
        "reference/validation replicate budgets",count+1,MAX_BATCH)
    fit=config["fit"]
    _fields(fit," ".join(SETTINGS),"fit budgets")
    _integers([fit[k] for k in SETTINGS[:-1]],"fit simulation budgets",1,MAX_BATCH)
    if type(fit["n2"]) is not list or len(fit["n2"])!=4:
        raise ValueError("four explicit phase-two iteration counts required")
    _integers(fit["n2"],"phase-two iteration counts",1,128)
    if fit["n3"]<=count:
        raise ValueError("phase-three budget must exceed parameter count")
    total=fit["n1"]+4*fit["nD"]+sum(fit["n2"])*fit["batch2"]+fit["n3"]
    # Truth validation and fitted validation each use the same declared
    # independent validation seed (common random numbers), not fit draws.
    paths=periods*(config["reference_replicates"]+total+2*config["validation_replicates"])
    if paths>MAX_PATHS:
        raise ValueError("recovery exceeds total path budget")
    return result,total,paths


def _design(report):
    return {k:deepcopy(report[k]) for k in (
        "dataset_hash","specification_hash","model_descriptor","parameter_names",
        "behavior_preprocessing","target_conventions","targets","runtime_versions","engine_version")}


def _plan(network,outcomes,bundle,config):
    panel,spec=replay_joint_journal_panel(network,outcomes,bundle)
    if panel.origin!="synthetic":
        raise ValueError("synthetic fixed-design panel required")
    if version("cusna")!="0.1.0":
        raise ValueError("exact pinned cusna runtime required")
    estimator,report=_prepare_model(panel,spec,seed=0)
    normalized,total,paths=_config(config,estimator.p,estimator.P)
    plan={"schema":PLAN,"profile":"SYNTHETIC_FIXED_DESIGN_MOMENT_RECOVERY",
        "panel_bundle_hash":bundle["bundle_hash"],"design":_design(report),
        "config":normalized,"fit_replicates":total,"total_period_path_budget":paths,
        "target_policy":"INDEPENDENT_SIMULATOR_MEAN_NOT_OBSERVED_PANEL",
        "validation_policy":"SAME_NEW_SEED_FOR_TRUTH_AND_ESTIMATED_VECTOR",
        "preprocessing_policy":"EXACT_FIXED_INPUT_DESIGN_NO_ENDPOINT_RECENTERING",
        "parameter_recovery_qualified":False,"empirical_model_qualified":False}
    plan["plan_hash"]=_digest(plan)
    return plan,panel,spec


def freeze_joint_moment_recovery(network,outcomes,bundle,config):
    plan,_,_=_plan(network,outcomes,bundle,config)
    return plan


def _audited_estimator(panel,spec,plan,seed,**kwargs):
    from cusna.saom.cpu import MAX_STEPS
    estimator,report=_prepare_model(panel,spec,seed=seed,**kwargs)
    if _design(report)!=plan["design"]:
        raise RuntimeError("joint recovery design or preprocessing changed")
    audit={"backend":"cpu","kernel_step_limit":int(MAX_STEPS),
        "batch_calls":0,"period_paths_checked":0,"max_steps_per_path":0,
        "max_steps_by_period":[0]*estimator.P,"truncated_paths_detected":False}
    cpu=estimator._cpu
    def audited(*args,**kwargs):
        result=cpu(*args,**kwargs)
        _record_cpu_batch(result,n_sims=args[3],period=kwargs["period"],
            step_limit=int(MAX_STEPS),audit=audit)
        return result
    estimator._cpu=audited
    return estimator,audit


def _check_count(estimator,audit,n):
    if estimator.n_sims!=n or audit["period_paths_checked"]!=n*estimator.P:
        raise RuntimeError("joint recovery simulation count mismatch")


def _simulate(panel,spec,plan,theta,seed,n):
    estimator,audit=_audited_estimator(panel,spec,plan,seed)
    stats,scores,pieces,ntim=estimator.simulate(np.asarray(theta,dtype=np.float64),n)
    p=estimator.p
    stats=_diagnostic_array(stats,(n,p),"simulated moments")
    _diagnostic_array(scores,(n,p),"simulation scores")
    times=_diagnostic_array(ntim,(n,estimator.P),"simulation period times")
    if np.any(times<=1.0):
        raise ValueError("incomplete unconditional period")
    if len(pieces)!=estimator.P:
        raise ValueError("unexpected simulated period count")
    for s,sc in pieces:
        _diagnostic_array(s,(n,p),"period statistics")
        _diagnostic_array(sc,(n,p),"period scores")
    derivative=_diagnostic_array(estimator.derivative(pieces),(p,p),"moment derivative")
    covariance=_diagnostic_array(np.cov(stats.T,ddof=1),(p,p),"moment covariance")
    _check_count(estimator,audit,n)
    deviation=np.sqrt(np.diag(covariance))
    # Scale rows by the observed simulation SD to distinguish raw units
    # from the local standardized sensitivity. Do not repair zero variance.
    nonzero=bool(np.all(deviation>0))
    scaled=derivative/deviation[:,None] if nonzero else None
    singular=None if scaled is None else np.linalg.svd(scaled,compute_uv=False)
    rank=None if scaled is None else int(np.linalg.matrix_rank(scaled))
    condition=None if rank!=p else float(singular[0]/singular[-1])
    return stats,{"seed":seed,"replicates":n,"mean":stats.mean(axis=0).tolist(),
        "standard_deviation":deviation.tolist(),"mean_standard_error":(deviation/np.sqrt(n)).tolist(),
        "derivative":derivative.tolist(),"covariance":covariance.tolist(),
        "derivative_rank":int(np.linalg.matrix_rank(derivative)),
        "covariance_rank":int(np.linalg.matrix_rank(covariance)),
        "standardized_derivative_rank":rank,
        "standardized_derivative_singular_values":None if singular is None else singular.tolist(),
        "standardized_derivative_condition_number":condition,"path_audit":audit}


def _fit(panel,spec,plan,target):
    config=plan["config"]
    budgets={**config["fit"],"n2":tuple(config["fit"]["n2"])}
    estimator,audit=_audited_estimator(panel,spec,plan,config["fit_seed"],**budgets)
    # Explicit experimental moment-target replacement on the pinned
    # upstream implementation. No panel or observed outcome is fabricated.
    # The unconditional estimator uses self.targets in all three phases;
    # observed starts, effect tables, bounds and centering remain unchanged.
    original=estimator.targets.copy()
    estimator.targets=np.asarray(target,dtype=np.float64).copy()
    fitted=estimator.estimate(theta0=np.asarray(config["initial"],dtype=np.float64),verbose=False)
    if (list(fitted.param_names)!=plan["design"]["parameter_names"] or
            fitted.backend!="cpu" or fitted.conditional is not False or
            fitted.rate_est is not None or fitted.rate_sd is not None or
            not np.array_equal(fitted.targets,target) or
            not np.array_equal(original,plan["design"]["targets"])):
        raise RuntimeError("joint recovery fit changed fixed experiment semantics")
    _check_count(estimator,audit,plan["fit_replicates"])
    if fitted.n_sims!=plan["fit_replicates"]:
        raise RuntimeError("unexpected fitted replicate count")
    assessment=_assess_mom_diagnostics(theta=fitted.theta,se=fitted.se,
        tconv=fitted.tconv,tconv_max=fitted.tconv_max,targets=fitted.targets,
        sim_means=fitted.sim_means,D=fitted.D,msf=fitted.msf,parameter_count=estimator.p)
    trace=_diagnostic_array(fitted.theta_trace,(estimator.nsub+2,estimator.p),"recovery trace")
    if (np.any(trace[:,:2*estimator.P]<=0) or
            not np.array_equal(trace[0],config["initial"]) or
            not np.array_equal(trace[-1],assessment["estimates"])):
        raise ValueError("invalid fixed-design estimate trace")
    truth=np.asarray(config["truth"],dtype=np.float64)
    errors=np.asarray(assessment["estimates"])-truth
    return {**assessment,"seed":config["fit_seed"],"replicates":fitted.n_sims,
        "initial":config["initial"],"theta_trace":trace.tolist(),"parameter_errors":errors.tolist(),
        "parameter_rmse":float(np.sqrt(np.mean(errors**2))),
        "parameter_max_absolute_error":float(np.max(np.abs(errors))),
        "path_audit":audit,"target_replaced_only_for_synthetic_experiment":True}


def _validation(truth,estimate,truth_stats,estimate_stats):
    if truth_stats.shape!=estimate_stats.shape:
        raise ValueError("matched validation batch shape required")
    diff=estimate_stats-truth_stats
    means=diff.mean(axis=0)
    sd=truth_stats.std(axis=0,ddof=1)
    se=diff.std(axis=0,ddof=1)/np.sqrt(len(diff))
    # Descriptive differences, not a test of parameter equivalence.
    standardized=[float(x/y) if y>0 else None for x,y in zip(means,sd)]
    return {"truth":truth,"estimated":estimate,"paired_mean_differences":means.tolist(),
        "paired_mean_standard_errors":se.tolist(),"differences_in_truth_sd_units":standardized,
        "common_random_numbers":True,"statistical_equivalence_claimed":False}


def run_joint_moment_recovery(network,outcomes,bundle,plan):
    """Generate reference moments, fit the upstream estimator, and validate independently."""
    rebuilt,panel,spec=_plan(network,outcomes,bundle,plan["config"])
    if rebuilt!=plan:
        raise ValueError("joint recovery plan does not replay exactly")
    config=plan["config"]
    _,reference=_simulate(panel,spec,plan,config["truth"],config["reference_seed"],
        config["reference_replicates"])
    fit=_fit(panel,spec,plan,reference["mean"])
    # A valid nonconverged estimate is still a measured result. If its
    # parameters are outside the predeclared simulation envelope, reject
    # rather than clip or substitute a different estimate.
    estimates=_theta(fit["estimates"],len(config["truth"]),len(panel.waves)-1,"estimated")
    true_stats,true_report=_simulate(panel,spec,plan,config["truth"],config["validation_seed"],
        config["validation_replicates"])
    est_stats,est_report=_simulate(panel,spec,plan,estimates,config["validation_seed"],
        config["validation_replicates"])
    validation=_validation(true_report,est_report,true_stats,est_stats)
    checked=sum(x["path_audit"]["period_paths_checked"] for x in (reference,fit,true_report,est_report))
    if checked!=plan["total_period_path_budget"]:
        raise RuntimeError("incomplete recovery path audit")
    report={"schema":RESULT,"plan":deepcopy(plan),"plan_hash":plan["plan_hash"],"profile":plan["profile"],
        "reference":reference,"fit":fit,"validation":validation,
        "total_period_paths_checked":checked,
        "scope":"FIXED_DESIGN_SIMULATOR_SELF_RECOVERY_NOT_INDEPENDENT_IMPLEMENTATION_OR_OBSERVED_PANEL",
        "parameter_recovery_qualified":False,"empirical_model_qualified":False,
        "forecast_validated":False,"causal_effect_identified":False,"network_mutated":False}
    report["result_hash"]=_digest(report)
    return report
