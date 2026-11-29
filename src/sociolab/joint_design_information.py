"""Controlled fixed-design local joint-moment sensitivity by actor/wave count.

The designs are invented complete state panels, not simulated SAOM
trajectories or actual observation samples. Only moment simulation uses cusna.
"""
from copy import deepcopy
from importlib.metadata import version

import numpy as np

from . import joint_identification as ji
from . import joint_moment_recovery as mr
from .coevolution import _prepare_model
from .coevolution_input import CoevolutionSpec
from .panels import LongitudinalPanel
from .semantic_llm import _digest

PLAN = "sociolab.joint-design-information-plan.v1"
RESULT = "sociolab.joint-design-information.v1"
ACTOR_COUNTS = (20,40,80)
WAVE_COUNTS = (2,4)
DESIGN_SEEDS = (17,29)
SIMULATION_SEEDS = (20261202,20261203)
REPLICATES = 4096
OUT_DEGREE = 4
PREVIOUS_RESULT = "sha256:fddfe840d8ffaadd82982b8fed50b355171ac19ef3f6fe484c636dae86f2c9b1"
SPEC = CoevolutionSpec("controlled_ordinal_level",1,5,
    "synthetic:balanced-fixed-design-levels",
    "Compare local moment sensitivity across fixed actor and wave designs.")
TOLERANCE = 1e-9


def _previous(report):
    ji._check_digest(report,"result_hash")
    if report.get("schema")!=ji.RESULT or report["result_hash"]!=PREVIOUS_RESULT:
        raise ValueError("exact archived R4h identification evidence required")
    plan=report["plan"]
    ji._check_digest(plan,"plan_hash")
    if (plan["plan_hash"]!=report["plan_hash"] or
            report["total_period_paths_checked"]!=plan["total_period_path_budget"]):
        raise ValueError("previous identification evidence binding mismatch")
    return plan


def _panel(actor_count,design_seed,wave_count):
    """Regenerate nested wave prefixes using separate topology/behavior RNGs."""
    if (type(actor_count) is not int or actor_count not in ACTOR_COUNTS or
            type(design_seed) is not int or design_seed not in DESIGN_SEEDS or
            type(wave_count) is not int or wave_count not in WAVE_COUNTS):
        raise ValueError("unregistered fixed design cell")
    topology_seed,behavior_seed=np.random.SeedSequence([design_seed,actor_count]).spawn(2)
    topology=np.random.default_rng(topology_seed)
    behavior=np.random.default_rng(behavior_seed)
    actors=[f"actor-{i:03d}" for i in range(actor_count)]
    indices=set(range(actor_count))
    neighbors=[set(int(v) for v in topology.choice(sorted(indices-{i}),size=OUT_DEGREE,
        replace=False)) for i in range(actor_count)]
    waves=[]
    for t in range(wave_count):
        if t:
            # Exactly one outgoing neighbor replaced per ego per transition.
            # Choose the added neighbor outside the original row, not the
            # row after removal, to make Hamming distance exactly 2N.
            for i,old in enumerate(neighbors):
                removed=int(topology.choice(sorted(old)))
                added=int(topology.choice(sorted(indices-old-{i})))
                neighbors[i]=(old-{removed})|{added}
        labels=behavior.permutation(np.repeat(np.arange(1,6),actor_count//5))
        wave={"time_index":t,"network_complete":True,
            "edges":[[actors[i],actors[j]] for i,row in enumerate(neighbors) for j in sorted(row)],
            "behavior":{a:int(v) for a,v in zip(actors,labels)}}
        wave["source_revision"]=_digest(wave)
        waves.append(wave)
    return LongitudinalPanel.from_mapping({"schema":"sociolab.longitudinal.v1",
        "dataset_id":f"fixed-design-{design_seed}-{actor_count}",
        "origin":"synthetic","source_reference":None,"actors":actors,
        "relation":"directed_observed_social_tie","behavior_variable":SPEC.behavior_variable,
        "waves":waves})


def _design_summary(panel):
    counts=[]
    previous=None
    for wave in panel.waves:
        edges=set(wave.edges)
        values=dict(wave.behavior)
        counts.append({"time_index":wave.time_index,"wave_revision":wave.source_revision,
            "edge_count":len(edges),"mean_out_degree":len(edges)/len(panel.actors),
            "behavior_counts":{str(k):sum(v==k for v in values.values()) for k in range(1,6)},
            "network_hamming_from_previous":None if previous is None else len(edges^previous)})
        previous=edges
    return counts


def _truth_vector(previous,descriptor):
    """Match effects by upstream layout, retaining separate rates per period."""
    layout=previous["design"]["model_descriptor"]["parameter_layout"]
    truth=previous["condition_vectors"]["both"]
    rates,effects={},{}
    for row in layout:
        if row["block"] in ("network_rate","behavior_rate"):
            if row["block"] in rates:
                raise ValueError("R4h reference must have one period")
            rates[row["block"]]=truth[row["index"]]
        else:
            effects[row["name"]]=truth[row["index"]]
    vector=[]
    for i,row in enumerate(descriptor["parameter_layout"]):
        if row["index"]!=i:
            raise ValueError("unexpected upstream parameter order")
        vector.append(rates[row["block"]] if row["block"] in rates else effects[row["name"]])
    names=[row["name"] for row in descriptor["parameter_layout"]]
    indices=[names.index(name) for name in ji.EFFECTS]
    return vector,indices


def freeze_joint_design_information(previous_report):
    """Freeze all twelve panel designs and their actual upstream descriptors."""
    previous=_previous(previous_report)
    if version("cusna")!="0.1.0":
        raise ValueError("exact pinned cusna runtime required")
    cells=[]
    for seed in DESIGN_SEEDS:
        for n in ACTOR_COUNTS:
            first=None
            for waves in WAVE_COUNTS:
                panel=_panel(n,seed,waves)
                estimator,report=_prepare_model(panel,SPEC,seed=0)
                design=mr._design(report)
                if design["runtime_versions"]!=previous["design"]["runtime_versions"]:
                    raise ValueError("design grid runtime differs from archived R4h runtime")
                truth,indices=_truth_vector(previous,design["model_descriptor"])
                truth=mr._theta(truth,estimator.p,estimator.P,"grid truth")
                summary=_design_summary(panel)
                if first is not None:
                    if summary[:len(first["wave_summary"])]!=first["wave_summary"]:
                        raise RuntimeError("nested design lost earlier wave prefix")
                    # Balanced marginal counts preserve within-size
                    # centering, apart from floating summation roundoff.
                    for key in ("overall_mean","similarity_mean","minimum","maximum","range"):
                        a=first["design"]["behavior_preprocessing"][key]
                        b=design["behavior_preprocessing"][key]
                        if not np.isclose(a,b,rtol=0,atol=1e-12):
                            raise RuntimeError("within-size preprocessing changed")
                cell={"design_seed":seed,"actor_count":n,"wave_count":waves,
                    "period_count":estimator.P,"parameter_count":estimator.p,
                    "design":design,"truth":truth,"effect_indices":indices,"wave_summary":summary}
                cell["cell_hash"]=_digest(cell)
                cells.append(cell)
                if first is None:
                    first=cell
    paths=sum(c["period_count"]*len(SIMULATION_SEEDS)*REPLICATES for c in cells)
    if paths>mr.MAX_PATHS:
        raise ValueError("grid exceeds total path budget")
    plan={"schema":PLAN,"profile":"SYNTHETIC_FIXED_DESIGN_LOCAL_INFORMATION",
        "previous_result_hash":previous_report["result_hash"],"previous_plan_hash":previous["plan_hash"],
        "actor_counts":list(ACTOR_COUNTS),"wave_counts":list(WAVE_COUNTS),
        "design_seeds":list(DESIGN_SEEDS),"simulation_seeds":list(SIMULATION_SEEDS),
        "replicates_per_cell_stream":REPLICATES,"total_period_path_budget":paths,
        "out_degree":OUT_DEGREE,"behavior_levels":[1,2,3,4,5],
        "specification":SPEC.to_dict(),"cells":cells,"effect_names":list(ji.EFFECTS),
        "design_policy":"FIXED_OUTDEGREE_BALANCED_ORDINAL_PERMUTATIONS_NESTED_WAVE_PREFIXES",
        "simulation_policy":"SAME_TWO_SEED_LABELS_ACROSS_DESIGNS_NOT_INDEPENDENT_ACTOR_REPLICATIONS",
        "rate_policy":"DISTINCT_FREE_NETWORK_AND_BEHAVIOR_RATE_PER_PERIOD_SAME_KNOWN_VALUES",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan


def _key(row):
    return (row["design_seed"],row["simulation_seed"],row["actor_count"],row["wave_count"])


def _sd(row):
    g=row["local_geometry"]
    if g["status"]!="OK":
        return None
    sd=g["linearized_focal_sd_by_mean_sample_size"]["1"]
    if len(sd)!=2 or any(type(x) not in (int,float) or not np.isfinite(x) or x<=0 for x in sd):
        raise ValueError("invalid focal single-path SD")
    return sd


def _range(values):
    return {"minimum":min(values),"maximum":max(values)}


def _summarize(rows,actor_counts,wave_counts,design_seeds,simulation_seeds):
    expected={(d,s,n,w) for d in design_seeds for s in simulation_seeds
        for n in actor_counts for w in wave_counts}
    by_key={_key(row):row for row in rows}
    if len(rows)!=len(expected) or set(by_key)!=expected:
        raise ValueError("complete distinct grid coverage required")
    groups=[]
    for n in actor_counts:
        for w in wave_counts:
            batch=[by_key[(d,s,n,w)] for d in design_seeds for s in simulation_seeds]
            available=[v for row in batch if (v:=_sd(row)) is not None]
            complete=len(available)==len(batch)
            groups.append({"actor_count":n,"wave_count":w,"available_design_stream_count":len(available),
                "planned_design_stream_count":len(batch),"status":"OK" if complete else "NOT_ESTIMABLE",
                "single_path_sd_ranges":{effect:_range([v[i] for v in available])
                    for i,effect in enumerate(ji.EFFECTS)} if complete else None})
    comparisons=[]
    def compare(dimension,small,large,other):
        pairs=[]
        for d in design_seeds:
            for s in simulation_seeds:
                before,after=((small,other),(large,other)) if dimension=="actors" else (
                    (other,small),(other,large))
                a,b=(_sd(by_key[(d,s,n,w)]) for n,w in (before,after))
                ratios=None if a is None or b is None else [v/u for u,v in zip(a,b)]
                pairs.append({"design_seed":d,"simulation_seed":s,
                    "sd_ratio_larger_over_smaller":ratios})
        available=[p["sd_ratio_larger_over_smaller"] for p in pairs
            if p["sd_ratio_larger_over_smaller"] is not None]
        complete=len(available)==len(pairs)
        comparisons.append({"dimension":dimension,"smaller":small,"larger":large,
            "fixed_other_dimension":other,"available_pair_count":len(available),
            "planned_pair_count":len(pairs),"pairs":pairs,
            "status":"OK" if complete else "NOT_ESTIMABLE",
            "effect_comparison":{effect:{
                "sd_ratio_range":_range([v[i] for v in available]),
                "lower_sd_pair_count":sum(v[i]<1-TOLERANCE for v in available),
                "higher_sd_pair_count":sum(v[i]>1+TOLERANCE for v in available),
                "tie_pair_count":sum(abs(v[i]-1)<=TOLERANCE for v in available)}
                for i,effect in enumerate(ji.EFFECTS)} if complete else None})
    for w in wave_counts:
        for a,b in zip(actor_counts,actor_counts[1:]):
            compare("actors",a,b,w)
    for n in actor_counts:
        for a,b in zip(wave_counts,wave_counts[1:]):
            compare("waves",a,b,n)
    return {"groups":groups,"comparisons":comparisons,
        "comparison_tolerance":TOLERANCE,
        "pairing_meaning":"MATCHED_DESIGN_SEED_AND_SIMULATION_SEED_LABELS_NOT_SAME_ACTORS",
        "partial_coverage_policy":"NO_FULL_GRID_RANGE_OR_DIRECTION_COUNTS_FOR_INCOMPLETE_COMPARISON"}


def run_joint_design_information(previous_report,plan):
    ji._check_digest(plan,"plan_hash")
    if freeze_joint_design_information(previous_report)!=plan:
        raise ValueError("design information plan does not replay exactly")
    rows=[]
    checked=0
    for cell in plan["cells"]:
        panel=_panel(cell["actor_count"],cell["design_seed"],cell["wave_count"])
        for seed in plan["simulation_seeds"]:
            _,moment=mr._simulate(panel,SPEC,{"design":cell["design"]},cell["truth"],seed,
                plan["replicates_per_cell_stream"])
            g=ji._local_geometry(moment["derivative"],moment["covariance"],cell["effect_indices"])
            if g["status"]=="OK":
                sd=g["linearized_focal_sd_by_mean_sample_size"]["1"]
                g["known_effect_to_linearized_sd_single_path"]=[
                    cell["truth"][i]/s for i,s in zip(cell["effect_indices"],sd)]
            paths=moment["path_audit"]["period_paths_checked"]
            checked+=paths
            row={"cell_hash":cell["cell_hash"],"design_seed":cell["design_seed"],
                "simulation_seed":seed,"actor_count":cell["actor_count"],"wave_count":cell["wave_count"],
                "period_count":cell["period_count"],"parameter_count":cell["parameter_count"],
                "moment":moment,"local_geometry":g}
            row["row_hash"]=_digest(row)
            rows.append(row)
    if checked!=plan["total_period_path_budget"]:
        raise RuntimeError("incomplete design information path audit")
    summary=_summarize(rows,plan["actor_counts"],plan["wave_counts"],
        plan["design_seeds"],plan["simulation_seeds"])
    result={"schema":RESULT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "plan":deepcopy(plan),"rows":rows,"summary":summary,"total_period_paths_checked":checked,
        "row_hashes":[r["row_hash"] for r in rows],
        "interpretation":"LOCAL_FIXED_DESIGN_SIMULATOR_MOMENT_SENSITIVITY_NOT_ACTUAL_ESTIMATOR_PRECISION",
        "design_comparisons_causal":False,"minimum_sample_size_established":False,
        "parameter_recovery_qualified":False,"empirical_model_qualified":False,
        "forecast_validated":False,"causal_effect_identified":False,
        "individual_paths_exported":False,"network_mutated":False}
    result["result_hash"]=_digest(result)
    return result
