"""Independent RSiena fixed-parameter numerical reference on synthetic designs.

Compare original implementation outputs by declared effect identity.
No fitted-model equivalence, empirical inference or graph admission.
"""
import csv
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import joint_budget_comparison as bc
from . import joint_trajectory_recovery as tr
from . import joint_design_information as di
from . import joint_identification as ji
from . import joint_moment_recovery as mr
from .coevolution import _prepare_model
from .saom import _diagnostic_array, saom_wave_matrices
from .semantic_llm import _digest

PLAN="sociolab.joint-rsiena-reference-plan.v1"
RESULT="sociolab.joint-rsiena-reference.v1"
RSIENA_VERSION="1.5.0"
RSIENA_REVISION="a4145a5d4dbfddc74222320fabc76cea2edc612f"
RSIENA_SOURCE="https://github.com/cran/RSiena"
CASES=((20,17,2),(40,17,4))
SEEDS=((20261208,20261209),(20261210,20261211))
REPLICATES=4096
TARGET_ATOL=1e-8
MEAN_MC_SE_SCREEN=4.0


def _previous(grid,trajectory,budget):
    prior=bc._previous(trajectory)
    ji._check_digest(budget,"result_hash")
    if (budget.get("schema")!=bc.RESULT or budget["result_hash"]!=
            "sha256:6473fb1bd50d83e1a970000706a28f7a40471e86db1a7f88c0799a9e06b0907b"):
        raise ValueError("exact archived R4k comparison required")
    ji._check_digest(budget["plan"],"plan_hash")
    for row in budget["rows"]:
        ji._check_digest(row,"row_hash")
    if (budget["row_hashes"]!=[r["row_hash"] for r in budget["rows"]] or
            budget["plan_hash"]!=budget["plan"]["plan_hash"] or
            budget["plan"]["previous_result_hash"]!=trajectory["result_hash"] or
            budget["plan"]["grid_result_hash"]!=grid["result_hash"] or
            budget["new_period_paths_checked"]!=budget["plan"]["total_period_path_budget"] or
            len(budget["rows"])!=4):
        raise ValueError("incomplete prior budget comparison evidence")
    grid_plan=tr._previous(grid)
    if prior["previous_result_hash"]!=grid["result_hash"]:
        raise ValueError("prior design and trajectory evidence disagree")
    return grid_plan


def freeze_joint_reference(grid,trajectory,budget):
    previous=_previous(grid,trajectory,budget)
    if version("cusna")!="0.1.0":
        raise ValueError("exact pinned cusna runtime required")
    cells=[]
    for n,seed,waves in CASES:
        cell=next(c for c in previous["cells"] if
            (c["actor_count"],c["design_seed"],c["wave_count"])==(n,seed,waves))
        panel=di._panel(n,seed,waves)
        estimator,report=_prepare_model(panel,di.SPEC,seed=0)
        if mr._design(report)!=cell["design"] or di._design_summary(panel)!=cell["wave_summary"]:
            raise ValueError("reference design differs from archived native design")
        if estimator.P!=waves-1 or estimator.p!=len(cell["truth"]):
            raise ValueError("reference model layout mismatch")
        cells.append(deepcopy(cell))
    replicates=len(cells)*len(SEEDS)*REPLICATES
    periods=sum(c["period_count"]*len(SEEDS)*REPLICATES for c in cells)
    plan={"schema":PLAN,"profile":"SYNTHETIC_FIXED_PARAMETER_INDEPENDENT_IMPLEMENTATION_REFERENCE",
        "previous_budget_result_hash":budget["result_hash"],"grid_result_hash":grid["result_hash"],
        "trajectory_result_hash":trajectory["result_hash"],"cells":cells,
        "specification":di.SPEC.to_dict(),"seed_pairs":[{"cusna":a,"rsiena":b} for a,b in SEEDS],
        "reference_source":{"repository":RSIENA_SOURCE,"revision":RSIENA_REVISION,
            "version":RSIENA_VERSION},"replicates_per_engine_per_stream":REPLICATES,
        "planned_full_panel_replicates_per_engine":replicates,
        "planned_period_paths_per_engine":periods,"target_absolute_tolerance":TARGET_ATOL,
        "mean_mc_se_screen":MEAN_MC_SE_SCREEN,
        "simulation_policy":"UNCONDITIONAL_FIXED_PARAMETER_NO_FIT_NO_MONOTONICITY_CONSTRAINTS",
        "comparison_policy":"INDEPENDENT_SEEDS_EFFECT_KEY_ALIGNMENT_UNADJUSTED_MOMENTS",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan


def _table(path,fields):
    with Path(path).open(encoding="utf-8",newline="") as stream:
        reader=csv.DictReader(stream,delimiter="\t")
        if reader.fieldnames!=fields:
            raise ValueError("invalid RSiena table fields")
        rows=list(reader)
    if any(set(r)!=set(fields) or any(v is None or v=="" for v in r.values()) for r in rows):
        raise ValueError("incomplete RSiena table")
    return rows


def _read_reference(folder,cell,seed,replicates):
    folder=Path(folder)
    names=cell["design"]["parameter_names"]
    p=len(names)
    meta=_table(folder/"metadata.tsv",["key","value"])
    if len(meta)!=6 or len({r["key"] for r in meta})!=6:
        raise ValueError("invalid RSiena runtime metadata")
    metadata={r["key"]:r["value"] for r in meta}
    if set(metadata)!={"RSiena","R","replicates","seed","behavior_range","similarity_mean"}:
        raise ValueError("invalid RSiena metadata keys")
    if (metadata["RSiena"]!=RSIENA_VERSION or int(metadata["seed"])!=seed or
            int(metadata["replicates"])!=replicates):
        raise ValueError("RSiena runtime seed or replicate binding mismatch")
    rows=_table(folder/"reference.tsv",["key","theta","target","mean","sd"])
    keys=[r["key"] for r in rows]
    if len(keys)!=p or len(set(keys))!=p or set(keys)!=set(names):
        raise ValueError("exact independent effect identities required")
    order=[keys.index(name) for name in names]
    values={k:_diagnostic_array([float(rows[i][k]) for i in order],(p,),"RSiena "+k)
        for k in ("theta","target","mean","sd")}
    if not np.allclose(values["theta"],cell["truth"],rtol=0,atol=1e-12):
        raise ValueError("RSiena did not use the frozen parameter values")
    if np.any(values["sd"]<0):
        raise ValueError("negative RSiena simulation standard deviation")
    cov=_diagnostic_array(np.loadtxt(folder/"covariance.tsv",delimiter="\t",ndmin=2),(p,p),
        "RSiena moment covariance")[np.ix_(order,order)]
    if (not np.allclose(cov,cov.T,rtol=1e-12,atol=1e-12) or
            not np.allclose(np.diag(cov),values["sd"]**2,rtol=1e-10,atol=1e-10)):
        raise ValueError("RSiena covariance differs from reported moment SD")
    center=_diagnostic_array([float(metadata[k]) for k in ("behavior_range","similarity_mean")],
        (2,),"RSiena behavior properties")
    return {"engine":"RSiena","engine_version":RSIENA_VERSION,"R_version":metadata["R"],
        "source_revision":RSIENA_REVISION,"seed":seed,"replicates":replicates,
        "parameter_names":names,"theta":values["theta"].tolist(),"targets":values["target"].tolist(),
        "mean":values["mean"].tolist(),"standard_deviation":values["sd"].tolist(),
        "covariance":cov.tolist(),"covariance_rank":int(np.linalg.matrix_rank(cov)),
        "behavior_range":float(center[0]),"similarity_mean":float(center[1]),
        "reference_path_audit_available":False}


def _write_inputs(folder,panel,cell):
    for i,matrix in enumerate(saom_wave_matrices(panel),1):
        np.savetxt(folder/f"net-{i}.tsv",matrix,fmt="%d",delimiter="\t")
    values=[[dict(w.behavior)[a] for w in panel.waves] for a in panel.actors]
    np.savetxt(folder/"behavior.tsv",np.asarray(values,dtype=np.int32),fmt="%d",delimiter="\t")
    with (folder/"parameters.tsv").open("w",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream,delimiter="\t",lineterminator="\n")
        writer.writerow(["key","theta"])
        writer.writerows(zip(cell["design"]["parameter_names"],cell["truth"]))


def _reference(panel,cell,seed,replicates,script):
    with TemporaryDirectory(prefix="sociolab-rsiena-") as temp:
        folder=Path(temp)
        _write_inputs(folder,panel,cell)
        subprocess.run(["Rscript","--vanilla",str(script),str(folder),str(len(panel.waves)),
            str(seed),str(replicates)],cwd=folder,check=True)
        return _read_reference(folder,cell,seed,replicates)


def _compare(cell,cusna,reference):
    names=cell["design"]["parameter_names"]
    p=len(names)
    if (reference["parameter_names"]!=names or
            cusna["replicates"]!=reference["replicates"]):
        raise ValueError("matched parameter order and replicate budgets required")
    def vector(report,key):
        return _diagnostic_array(report[key],(p,),key)
    target=vector(cell["design"],"targets")
    ref_target=vector(reference,"targets")
    a,b=vector(cusna,"mean"),vector(reference,"mean")
    sa,sb=vector(cusna,"standard_deviation"),vector(reference,"standard_deviation")
    if np.any(sa<0) or np.any(sb<0):
        raise ValueError("invalid moment standard deviation")
    delta=b-a
    se=np.sqrt(sa**2/cusna["replicates"]+sb**2/reference["replicates"])
    rows=[]
    for i,name in enumerate(names):
        z=float(delta[i]/se[i]) if se[i]>0 else None
        target_difference=float(ref_target[i]-target[i])
        rows.append({"parameter":name,"cusna_target":float(target[i]),"rsiena_target":float(ref_target[i]),
            "target_difference_rsiena_minus_cusna":target_difference,
            "target_matches":abs(target_difference)<=TARGET_ATOL,
            "cusna_mean":float(a[i]),"rsiena_mean":float(b[i]),
            "mean_difference_rsiena_minus_cusna":float(delta[i]),
            "combined_mean_standard_error":float(se[i]),
            "difference_in_combined_mc_se_units":z,
            "mean_screen_status":("WITHIN_SCREEN" if abs(z)<=MEAN_MC_SE_SCREEN else "OUTSIDE_SCREEN")
                if z is not None else ("ZERO_VARIANCE_EQUAL" if delta[i]==0 else "ZERO_VARIANCE_DIFFERENT"),
            "rsiena_over_cusna_sd":float(sb[i]/sa[i]) if sa[i]>0 else None})
    pre=cell["design"]["behavior_preprocessing"]
    return {"moments":rows,"target_match_count":sum(r["target_matches"] for r in rows),
        "moment_count":p,"targets_all_match":all(r["target_matches"] for r in rows),
        "outside_mean_screen_count":sum(r["mean_screen_status"] in
            ("OUTSIDE_SCREEN","ZERO_VARIANCE_DIFFERENT") for r in rows),
        "undefined_standardized_count":sum(r["difference_in_combined_mc_se_units"] is None for r in rows),
        "range_difference":reference["behavior_range"]-pre["range"],
        "similarity_mean_difference":reference["similarity_mean"]-pre["similarity_mean"],
        "statistical_equivalence_claimed":False}


def _summary(rows,plan):
    expected={(c["cell_hash"],s["cusna"],s["rsiena"]) for c in plan["cells"] for s in plan["seed_pairs"]}
    keys={(r["cell_hash"],r["cusna"]["seed"],r["rsiena"]["seed"]) for r in rows}
    if len(rows)!=len(expected) or keys!=expected:
        raise ValueError("complete independent reference grid required")
    groups=[]
    for c in plan["cells"]:
        batch=[r["comparison"] for r in rows if r["cell_hash"]==c["cell_hash"]]
        groups.append({"actor_count":c["actor_count"],"wave_count":c["wave_count"],
            "stream_count":len(batch),"moment_comparisons":sum(x["moment_count"] for x in batch),
            "target_matches":sum(x["target_match_count"] for x in batch),
            "outside_mean_screen_count":sum(x["outside_mean_screen_count"] for x in batch),
            "undefined_standardized_count":sum(x["undefined_standardized_count"] for x in batch)})
    return {"groups":groups,"all_target_vectors_match":all(r["comparison"]["targets_all_match"] for r in rows),
        "outside_mean_screen_count":sum(r["comparison"]["outside_mean_screen_count"] for r in rows),
        "mean_screen_meaning":"DESCRIPTIVE_FOUR_MC_STANDARD_ERRORS_NOT_EQUIVALENCE_OR_MULTIPLICITY_ADJUSTED_TEST"}


def run_joint_reference(grid,trajectory,budget,plan,script):
    ji._check_digest(plan,"plan_hash")
    if freeze_joint_reference(grid,trajectory,budget)!=plan:
        raise ValueError("joint reference plan does not replay exactly")
    script=Path(script).resolve(strict=True)
    rows=[]
    checked=reference_replicates=0
    for cell in plan["cells"]:
        panel=di._panel(cell["actor_count"],cell["design_seed"],cell["wave_count"])
        for seeds in plan["seed_pairs"]:
            _,cusna=mr._simulate(panel,di.SPEC,{"design":cell["design"]},
                cell["truth"],seeds["cusna"],plan["replicates_per_engine_per_stream"])
            reference=_reference(panel,cell,seeds["rsiena"],
                plan["replicates_per_engine_per_stream"],script)
            checked+=cusna["path_audit"]["period_paths_checked"]
            reference_replicates+=reference["replicates"]
            row={"cell_hash":cell["cell_hash"],"actor_count":cell["actor_count"],
                "wave_count":cell["wave_count"],"cusna":cusna,"rsiena":reference,
                "comparison":_compare(cell,cusna,reference)}
            row["row_hash"]=_digest(row)
            rows.append(row)
    if (checked!=plan["planned_period_paths_per_engine"] or
            reference_replicates!=plan["planned_full_panel_replicates_per_engine"]):
        raise RuntimeError("incomplete reference simulation accounting")
    result={"schema":RESULT,"profile":plan["profile"],"plan":deepcopy(plan),
        "plan_hash":plan["plan_hash"],"rows":rows,"row_hashes":[r["row_hash"] for r in rows],
        "summary":_summary(rows,plan),"cusna_period_paths_checked":checked,
        "rsiena_full_panel_replicates_completed":reference_replicates,
        "rsiena_nominal_period_paths":plan["planned_period_paths_per_engine"],
        "rsiena_period_path_audit_available":False,
        "independent_simulator_comparison_executed":True,
        "independent_estimator_validated":False,"statistical_equivalence_claimed":False,
        "empirical_model_qualified":False,"forecast_validated":False,"causal_effect_identified":False,
        "individual_simulated_paths_exported":False,"network_mutated":False}
    result["result_hash"]=_digest(result)
    return result
