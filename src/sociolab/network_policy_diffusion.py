"""Bounded multi-step synthetic policy response using original NDlib.

This profile does not convert observed relationships to observed
transmissions or use task-score outcomes as diffusion observations.
"""
from copy import deepcopy
from fractions import Fraction
from importlib.metadata import version
from math import isfinite

from . import network_interference as ni
from . import network_policy as policy
from .dataset import NetworkDataset
from .diffusion import _threshold_reports
from .semantic_llm import _digest

PLAN="sociolab.network-policy-diffusion-plan.v1"
REPORT="sociolab.network-policy-diffusion-report.v1"


def _opportunity_dataset(actors,masks,source_revision,time_index):
    """Project outgoing observation dyads into incoming NDlib opportunity edges."""
    edges=tuple(sorted((actors[j],actors[i]) for i,mask in enumerate(masks)
        for j in range(len(actors)) if mask&(1<<j)))
    return NetworkDataset("synthetic-threshold-policy","synthetic",source_revision,
        time_index,"contact_opportunity",actors,edges)


def _prepare(parent,baseline,logging,*,thresholds,steps,random_seed):
    allocations,support,_=policy._verify_sensitivity_plan(parent,baseline,logging)
    if (type(thresholds) is not list or not 2<=len(thresholds)<=4 or
            any(type(x) not in (float,int) or not isfinite(x) or not 0<x<=1 for x in thresholds) or
            thresholds!=sorted(set(thresholds))):
        raise ValueError("two to four ordered distinct positive thresholds required")
    if type(steps) is not int or not 2<=steps<=8:
        raise ValueError("two to eight explicit propagation steps required")
    if type(random_seed) is not int or not 0<=random_seed<2**32:
        raise ValueError("explicit uint32 upstream random seed required")
    if len(allocations)*len(thresholds)>256:
        raise ValueError("registered diffusion case budget exceeded")
    record=parent["policy_plan"]["record_plan"]
    actors=tuple(record["frozen"]["protocol"]["actors"])
    masks,_,meta=baseline
    wave=next(w for w in record["frozen"]["protocol"]["waves"]
        if w["wave_id"]==record["baseline_wave_id"])
    # NDlib directed thresholds use incoming neighbors. A prior observation
    # i -> j meant j was an outgoing neighbor of i; explicitly project
    # j -> i as a synthetic influence opportunity, not a source assertion.
    dataset=_opportunity_dataset(actors,masks,record["baseline_hash"],wave["time_index"])
    result={"schema":PLAN,"profile":"SYNTHETIC_DIFFUSION_ONLY",
        "sensitivity_plan":deepcopy(parent),"sensitivity_plan_hash":parent["plan_hash"],
        "baseline_hash":record["baseline_hash"],"dataset_hash":dataset.content_hash,
        "orientation":"BASELINE_OUTGOING_NEIGHBOR_TO_ACTOR_REVERSED_OPPORTUNITY",
        "engine":"ndlib","engine_version":version("ndlib"),"model":"ThresholdModel",
        "thresholds":[float(x) for x in thresholds],"steps":steps,"random_seed":random_seed,
        "case_count":len(allocations)*len(thresholds),
        "objective":"FINAL_ADOPTED_FRACTION_AT_REGISTERED_STEP",
        "adoption_meaning":"SYNTHETIC_PERSISTENT_THRESHOLD_STATUS_NOT_OBSERVED_BEHAVIOR",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result,dataset,allocations,support


def freeze_network_policy_diffusion(path,sensitivity_plan,*,sources,thresholds,steps,random_seed):
    record=sensitivity_plan["policy_plan"]["record_plan"]
    roots=ni._record_roots(path,sources)
    baseline,logging,_=ni._verify_record_design(path,record,require_current=True)
    plan,_,_,_=_prepare(sensitivity_plan,baseline,logging,thresholds=thresholds,
        steps=steps,random_seed=random_seed)
    ni._require_empty_record_sources(roots,record["source_protocols"])
    return plan


def _run_cases(dataset,plan,cases):
    reports=_threshold_reports(dataset,cases=cases,steps=plan["steps"],random_seed=plan["random_seed"])
    for (seeds,threshold),report in zip(cases,reports):
        trace=report["adopted_by_step"]
        if (report["dataset_hash"]!=dataset.content_hash or report["engine"]!="ndlib" or
                report["engine_version"]!=plan["engine_version"] or report["model"]!=plan["model"] or
                report["threshold"]!=threshold or report["steps"]!=plan["steps"] or
                report["random_seed"]!=plan["random_seed"] or trace[0]!=list(seeds) or
                len(trace)!=plan["steps"]+1):
            raise ValueError("upstream diffusion response identity differs")
    return reports


def _verify_diffusion_plan(plan,baseline,logging):
    rebuilt,dataset,allocations,support=_prepare(plan["sensitivity_plan"],baseline,logging,
        thresholds=plan["thresholds"],steps=plan["steps"],random_seed=plan["random_seed"])
    if rebuilt!=plan:
        raise ValueError("network diffusion plan does not replay exactly")
    return dataset,allocations,support


def evaluate_network_policy_diffusion(path,plan):
    """Run exact finite candidate support with a single isolated NDlib batch."""
    parent=plan["sensitivity_plan"]
    record=parent["policy_plan"]["record_plan"]
    baseline,logging,_=ni._verify_record_design(path,record,require_current=False)
    dataset,allocations,support=_verify_diffusion_plan(plan,baseline,logging)
    n=len(dataset.actors)
    cases=[(tuple(dataset.actors[i] for i in policy._members(z,n)),threshold)
        for threshold in plan["thresholds"] for z in allocations]
    reports=_run_cases(dataset,plan,cases)
    scenarios=[]
    offset=0
    for threshold in plan["thresholds"]:
        traces={}
        groups={}
        for z in allocations:
            report=reports[offset]
            offset+=1
            trace=report["adopted_by_step"]
            traces[z]=[len(row) for row in trace]
            groups[z]=[[sum(dataset.actors[i] in row for i in g)
                for g in parent["policy_plan"]["groups"]] for row in trace]
        values={z:Fraction(trace[-1],n) for z,trace in traces.items()}
        optimum=min(allocations,key=lambda z:(-values[z],policy._members(z,n)))
        candidates={**support,"threshold_oracle":[optimum]}
        rows=policy._model_summary(values,candidates)
        for name,allowed in candidates.items():
            rows["policies"][name]["adopted_fraction_by_step"]=[
                ni._ratio(sum((Fraction(traces[z][i],n) for z in allowed),Fraction(0))/len(allowed))
                for i in range(plan["steps"]+1)]
            rows["policies"][name]["mean_group_adopted_counts_by_step"]=[
                [ni._ratio(sum((Fraction(groups[z][i][g]) for z in allowed),Fraction(0))/len(allowed))
                    for g in range(len(parent["policy_plan"]["groups"]))]
                for i in range(plan["steps"]+1)]
        scenarios.append({"threshold":threshold,**rows,
            "allocation_count_traces":[{"allocation_hash":_digest(z),"adopted_counts":traces[z]}
                for z in allocations]})
    result={"schema":REPORT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "baseline_hash":plan["baseline_hash"],"dataset_hash":plan["dataset_hash"],
        "engine":"ndlib","engine_version":plan["engine_version"],"model":plan["model"],
        "orientation":plan["orientation"],"steps":plan["steps"],"actual_engine_cases":offset,
        "scenarios":scenarios,"oracle_meaning":"FINITE_EXACT_MODEL_REFERENCE_PER_THRESHOLD",
        "outcome_records_used":False,"observed_transmissions_established":False,
        "empirical_causal_effect_identified":False,"network_mutated":False,
        "individual_outcomes_exported":False,"real_intervention_executed":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
