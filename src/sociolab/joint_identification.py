"""Fixed-design factorial and local joint moment identification diagnostics.

Compare selection similarity and behavior average similarity under the
same pinned simulator. Numerical sensitivity is not empirical identification.
"""
from copy import deepcopy
from math import isfinite, sqrt

import numpy as np

from . import joint_moment_recovery as mr
from .semantic_llm import _digest
from .saom import _diagnostic_array

PLAN="sociolab.joint-selection-behavior-plan.v1"
RESULT="sociolab.joint-selection-behavior-identification.v1"
EFFECTS=("simX","beh avSim")
CONDITIONS=("neither","selection_only","behavior_only","both")
CONTRASTS={
    "selection_without_behavior":{"selection_only":1,"neither":-1},
    "selection_with_behavior":{"both":1,"behavior_only":-1},
    "behavior_without_selection":{"behavior_only":1,"neither":-1},
    "behavior_with_selection":{"both":1,"selection_only":-1},
    "interaction":{"both":1,"selection_only":-1,"behavior_only":-1,"neither":1},
}
MEAN_SAMPLE_SIZES=(1,16,128,8192)


def _check_digest(value,key):
    if type(value) is not dict or value.get(key)!=_digest({k:v for k,v in value.items() if k!=key}):
        raise ValueError("invalid "+key)


def _condition_vectors(truth,names):
    if len(names)!=len(truth) or len(set(names))!=len(names) or any(n not in names for n in EFFECTS):
        raise ValueError("selection and behavior effect parameter layout required")
    a,b=(names.index(n) for n in EFFECTS)
    if any(type(truth[i]) not in (int,float) or not isfinite(truth[i]) or truth[i]<=0 for i in (a,b)):
        raise ValueError("positive predeclared effect strengths required")
    vectors={}
    for label,(selection,behavior) in zip(CONDITIONS,((False,False),(True,False),(False,True),(True,True))):
        vector=list(truth)
        vector[a]=truth[a] if selection else 0.0
        vector[b]=truth[b] if behavior else 0.0
        vectors[label]=vector
    return [a,b],vectors


def _prepare(network,outcomes,bundle,recovery,*,seeds,replicates):
    _check_digest(recovery,"result_hash")
    if recovery["schema"]!=mr.RESULT or recovery["scope"]!="FIXED_DESIGN_SIMULATOR_SELF_RECOVERY_NOT_INDEPENDENT_IMPLEMENTATION_OR_OBSERVED_PANEL":
        raise ValueError("completed fixed-design recovery report required")
    previous=recovery["plan"]
    _check_digest(previous,"plan_hash")
    rebuilt,panel,spec=mr._plan(network,outcomes,bundle,previous["config"])
    if rebuilt!=previous or recovery["plan_hash"]!=previous["plan_hash"]:
        raise ValueError("recovery design does not replay exactly")
    if recovery["total_period_paths_checked"]!=previous["total_period_path_budget"]:
        raise ValueError("incomplete prior recovery path audit")
    names=previous["design"]["parameter_names"]
    indices,vectors=_condition_vectors(previous["config"]["truth"],names)
    if type(seeds) is not list or len(seeds)!=2:
        raise ValueError("two explicit independent study seeds required")
    mr._integers(seeds,"factorial study seeds",0,2**31-1)
    earlier={previous["config"][k] for k in ("reference_seed","fit_seed","validation_seed")}
    if len(set(seeds))!=2 or set(seeds)&earlier:
        raise ValueError("study seeds must differ from each other and prior recovery seeds")
    mr._integers([replicates],"factorial replicate budget",len(names)+1,mr.MAX_BATCH)
    paths=2*len(CONDITIONS)*replicates*(len(panel.waves)-1)
    if paths>mr.MAX_PATHS:
        raise ValueError("factorial study exceeds total path budget")
    result={"schema":PLAN,"profile":"SYNTHETIC_FIXED_DESIGN_FACTORIAL_AND_LOCAL_MOMENT_SENSITIVITY",
        "recovery_result_hash":recovery["result_hash"],"recovery_plan_hash":previous["plan_hash"],
        "panel_bundle_hash":bundle["bundle_hash"],"design":deepcopy(previous["design"]),
        "effect_names":list(EFFECTS),"effect_indices":indices,"condition_order":list(CONDITIONS),
        "condition_vectors":vectors,"contrasts":deepcopy(CONTRASTS),"seeds":list(seeds),
        "replicates_per_condition_per_seed":replicates,"total_period_path_budget":paths,
        "mean_sample_sizes":list(MEAN_SAMPLE_SIZES),
        "simulation_policy":"COMMON_RANDOM_NUMBERS_WITHIN_SEED_TWO_DISTINCT_SEEDS",
        "linearization_point":"both",
        "local_metric":"FULL_MOMENT_COVARIANCE_WHITENED_DERIVATIVE_WITH_NUISANCE_PROJECTION",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result,panel,spec,previous


def freeze_joint_identification(network,outcomes,bundle,recovery,*,seeds,replicates):
    plan,_,_,_=_prepare(network,outcomes,bundle,recovery,seeds=seeds,replicates=replicates)
    return plan


def _rank_and_singular(matrix):
    values=np.linalg.svd(matrix,compute_uv=False)
    return int(np.linalg.matrix_rank(matrix)),values.tolist()


def _local_geometry(derivative,covariance,indices):
    """Whiten the original moment map; remove other parameter directions.

    At a full-rank square map, the local linearized moment-matching
    covariance is inv(W) inv(W).T, W=chol(Sigma)^-1 D. This is not a
    likelihood Fisher information matrix or an empirical confidence interval.
    """
    d=np.asarray(derivative,dtype=np.float64)
    c=np.asarray(covariance,dtype=np.float64)
    if d.ndim!=2 or d.shape[0]!=d.shape[1] or d.shape!=c.shape or len(d)<3:
        raise ValueError("equal square moment derivative and covariance required")
    p=len(d)
    _diagnostic_array(d,(p,p),"local derivative")
    _diagnostic_array(c,(p,p),"local covariance")
    if (type(indices) is not list or len(indices)!=2 or len(set(indices))!=2 or
            any(type(i) is not int or not 0<=i<p for i in indices)):
        raise ValueError("two distinct focal parameter indices required")
    if not np.allclose(c,c.T,rtol=1e-12,atol=1e-12):
        raise ValueError("moment covariance must be symmetric")
    rank=int(np.linalg.matrix_rank(c))
    report={"covariance_rank":rank,"derivative_rank":int(np.linalg.matrix_rank(d)),
        "whitened_rank":None,"whitened_singular_values":None,
        "whitened_condition_number":None,"nuisance_rank":None,"profiled_focal_rank":None,
        "profiled_focal_singular_values":None,"profiled_focal_condition_number":None,
        "profiled_column_norms":None,"profiled_column_cosine":None,
        "linearized_focal_covariance_single_path":None,"linearized_focal_correlation":None,
        "linearized_focal_sd_by_mean_sample_size":None,
        "known_effect_to_linearized_sd_single_path":None}
    if rank!=p:
        return {**report,"status":"NOT_ESTIMABLE","reason":"rank_deficient_moment_covariance"}
    try:
        root=np.linalg.cholesky(c)
    except np.linalg.LinAlgError:
        return {**report,"status":"NOT_ESTIMABLE","reason":"moment_covariance_not_positive_definite"}
    w=np.linalg.solve(root,d)
    full_rank,singular=_rank_and_singular(w)
    report.update(whitened_rank=full_rank,whitened_singular_values=singular,
        whitened_condition_number=singular[0]/singular[-1] if full_rank==p else None)
    nuisance=[i for i in range(p) if i not in indices]
    x=w[:,nuisance]
    rank=int(np.linalg.matrix_rank(x))
    report["nuisance_rank"]=rank
    if rank!=len(nuisance):
        return {**report,"status":"NOT_ESTIMABLE","reason":"rank_deficient_nuisance_directions"}
    # Only project onto the actual full-rank nuisance column space.
    q,_=np.linalg.qr(x,mode="reduced")
    focal=w[:,indices]
    residual=focal-q@(q.T@focal)
    norms=np.linalg.norm(residual,axis=0)
    values=np.linalg.svd(residual,compute_uv=False)
    # Use the full whitened map's scale for numerical rank after projection:
    # a residual consisting only of round-off cannot create a new direction.
    tol=np.finfo(np.float64).eps*max(w.shape)*singular[0]
    rank=int(np.count_nonzero(values>tol))
    report.update(profiled_focal_rank=rank,profiled_focal_singular_values=values.tolist(),
        profiled_focal_condition_number=float(values[0]/values[-1]) if rank==2 else None,
        profiled_column_norms=norms.tolist(),
        profiled_column_cosine=float(np.dot(residual[:,0],residual[:,1])/(norms[0]*norms[1]))
            if np.all(norms>tol) else None)
    if full_rank!=p or rank!=2:
        return {**report,"status":"NOT_ESTIMABLE","reason":"rank_deficient_profiled_moment_map"}
    inverse=np.linalg.solve(w,np.eye(p))
    full_cov=inverse@inverse.T
    focal_cov=full_cov[np.ix_(indices,indices)]
    sd=np.sqrt(np.diag(focal_cov))
    if not np.isfinite(focal_cov).all() or np.any(sd<=0):
        raise ValueError("invalid linearized focal covariance")
    report.update(status="OK",reason=None,
        linearized_focal_covariance_single_path=focal_cov.tolist(),
        linearized_focal_correlation=float(focal_cov[0,1]/(sd[0]*sd[1])),
        linearized_focal_sd_by_mean_sample_size={str(n):(sd/sqrt(n)).tolist() for n in MEAN_SAMPLE_SIZES})
    return report


def _contrast(arrays,weights,reference_sd):
    shapes={arrays[k].shape for k in weights}
    if len(shapes)!=1:
        raise ValueError("matched factorial replicate shapes required")
    # Preserve common random number pairing, including the interaction.
    difference=sum(weight*arrays[key] for key,weight in weights.items())
    n,p=difference.shape
    _diagnostic_array(difference,(n,p),"paired factorial difference")
    if n<2:
        raise ValueError("at least two paired simulations required")
    mean=difference.mean(axis=0)
    se=difference.std(axis=0,ddof=1)/sqrt(n)
    return {"mean":mean.tolist(),"paired_mean_standard_error":se.tolist(),
        "mean_in_joint_sd_units":[float(x/y) if y>0 else None for x,y in zip(mean,reference_sd)],
        "replicates":n}


def _seed_comparison(first,second):
    results={}
    for label in CONTRASTS:
        a,b=(r["contrasts"][label] for r in (first,second))
        delta=np.asarray(b["mean"])-np.asarray(a["mean"])
        se=np.hypot(a["paired_mean_standard_error"],b["paired_mean_standard_error"])
        results[label]={"second_minus_first_mean":delta.tolist(),
            "independent_stream_difference_standard_error":se.tolist(),
            "difference_in_combined_mc_se_units":[float(x/y) if y>0 else None for x,y in zip(delta,se)]}
    return results


def run_joint_identification(network,outcomes,bundle,recovery,plan):
    _check_digest(plan,"plan_hash")
    rebuilt,panel,spec,previous=_prepare(network,outcomes,bundle,recovery,
        seeds=plan["seeds"],replicates=plan["replicates_per_condition_per_seed"])
    if rebuilt!=plan:
        raise ValueError("joint identification plan does not replay exactly")
    rows=[]
    checked=0
    for seed in plan["seeds"]:
        stats,reports={},{}
        for label in CONDITIONS:
            stats[label],reports[label]=mr._simulate(panel,spec,previous,
                plan["condition_vectors"][label],seed,plan["replicates_per_condition_per_seed"])
            checked+=reports[label]["path_audit"]["period_paths_checked"]
        joint=reports["both"]
        geometry=_local_geometry(joint["derivative"],joint["covariance"],plan["effect_indices"])
        if geometry["status"]=="OK":
            sd=geometry["linearized_focal_sd_by_mean_sample_size"]["1"]
            truth=[plan["condition_vectors"]["both"][i] for i in plan["effect_indices"]]
            geometry["known_effect_to_linearized_sd_single_path"]=[t/s for t,s in zip(truth,sd)]
        rows.append({"seed":seed,"conditions":reports,"local_geometry":geometry,
            "contrasts":{name:_contrast(stats,weights,joint["standard_deviation"])
                for name,weights in CONTRASTS.items()}})
    if checked!=plan["total_period_path_budget"]:
        raise RuntimeError("incomplete factorial path audit")
    result={"schema":RESULT,"profile":plan["profile"],"plan":deepcopy(plan),"plan_hash":plan["plan_hash"],
        "seed_results":rows,"independent_seed_contrast_comparison":_seed_comparison(*rows),
        "total_period_paths_checked":checked,"local_geometry_meaning":
            "LINEARIZED_FIXED_DESIGN_MOMENT_SENSITIVITY_NOT_EMPIRICAL_STANDARD_ERRORS",
        "mean_sample_size_meaning":"INDEPENDENT_SIMULATED_FULL_PANEL_MOMENT_AVERAGES_NOT_ACTOR_COUNTS",
        "selection_behavior_effects_empirically_distinguished":False,
        "parameter_recovery_qualified":False,"forecast_validated":False,
        "empirical_model_qualified":False,"causal_effect_identified":False,
        "statistical_equivalence_claimed":False,"individual_paths_exported":False,"network_mutated":False}
    result["result_hash"]=_digest(result)
    return result
