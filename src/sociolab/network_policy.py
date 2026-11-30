"""Fixed-budget synthetic policy comparison over the registered allocation design.

Model-conditional counterfactual values and design-based recorded-policy
estimates are deliberately separate. No intervention is executed.
"""
from copy import deepcopy
from fractions import Fraction
from importlib.metadata import version

import networkx as nx

from . import network_interference as ni
from .semantic_llm import _digest

PLAN="sociolab.network-allocation-policy-plan.v1"
REPORT="sociolab.network-allocation-policy-report.v1"
POLICIES=("uniform","incoming_degree","directed_betweenness","group_balanced","model_optimal")


def _members(allocation,n):
    return tuple(i for i in range(n) if allocation&(1<<i))


def _model_values(masks,behavior,allocations,condition):
    return {z:Fraction(sum(ni._outcomes(behavior,ni._exposures(masks,z),condition)),len(masks))
        for z in allocations}


def _policy_plan(record_plan,baseline,logging,*,budget,groups,direct_effect,spillover_effect):
    masks,behavior,_=baseline
    n=len(masks)
    if type(budget) is not int or not 1<=budget<n:
        raise ValueError("fixed policy budget must be between one and actor count minus one")
    if (type(groups) is not list or len(groups)<2 or
            any(type(g) is not list or not g or any(type(i) is not int or not 0<=i<n for i in g)
                or g!=sorted(set(g)) for g in groups) or groups!=sorted(groups) or
            sorted(i for g in groups for i in g)!=list(range(n))):
        raise ValueError("declared groups must partition the canonical actor order")
    if any(type(v) is not int or not 1<=v<=100 for v in (direct_effect,spillover_effect)):
        raise ValueError("positive bounded model effects required")
    allocations=ni._allocations(n,[budget])
    graph=nx.DiGraph()
    graph.add_nodes_from(range(n))
    graph.add_edges_from((i,j) for i,mask in enumerate(masks) for j in range(n) if mask&(1<<j))
    degree=dict(graph.in_degree())
    centrality=nx.betweenness_centrality(graph,normalized=False,weight=None)
    def ranked(scores):
        return sum(1<<i for i in sorted(range(n),key=lambda i:(-scores[i],i))[:budget])
    group_masks=[sum(1<<i for i in g) for g in groups]
    balanced=[]
    for z in allocations:
        counts=[(z&g).bit_count() for g in group_masks]
        if max(counts)-min(counts)<=1:
            balanced.append(z)
    if not balanced:
        raise ValueError("no feasible group-balanced allocation at registered budget")
    conditions={"null":{"direct":0,"spillover":0},
        "direct_only":{"direct":direct_effect,"spillover":0},
        "spillover_only":{"direct":0,"spillover":spillover_effect},
        "joint":{"direct":direct_effect,"spillover":spillover_effect},
        "adverse_spillover":{"direct":direct_effect,"spillover":-spillover_effect}}
    low,high=record_plan["outcome_bounds"]
    for condition in conditions.values():
        for z in allocations:
            if any(not low<=y<=high for y in ni._outcomes(behavior,ni._exposures(masks,z),condition)):
                raise ValueError("synthetic response law exceeds registered outcome scale")
    joint=_model_values(masks,behavior,allocations,conditions["joint"])
    optimum=min(allocations,key=lambda z:(-joint[z],_members(z,n)))
    support={"uniform":allocations,"incoming_degree":[ranked(degree)],
        "directed_betweenness":[ranked(centrality)],"group_balanced":balanced,
        "model_optimal":[optimum]}
    plan={"schema":PLAN,"profile":"SYNTHETIC_POLICY_COMPARISON_ONLY",
        "record_plan":deepcopy(record_plan),"record_plan_hash":record_plan["plan_hash"],
        "baseline_hash":record_plan["baseline_hash"],"budget":budget,"groups":deepcopy(groups),
        "actor_count":n,"feasible_allocation_count":len(allocations),
        "logging_allocation_count":len(logging),
        "objective":"WHOLE_NETWORK_MEAN_DECLARED_NUMERICAL_TASK_SCORE",
        "policy_distribution":"UNIFORM_OVER_EACH_FROZEN_POLICY_SUPPORT",
        "tie_break":"LEXICOGRAPHIC_CANONICAL_ACTOR_ORDER",
        "optimization_condition":"joint","conditions":conditions,
        "networkx_version":version("networkx"),
        "policies":{name:{"support_count":len(support[name]),
            "allocation_support_hash":_digest(support[name])} for name in POLICIES},
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan,allocations,support


def freeze_network_policy_plan(path,record_plan,*,sources,budget,groups,direct_effect,spillover_effect):
    """Freeze policies from baseline and model only, before any trial collection."""
    roots=ni._record_roots(path,sources)
    baseline,logging,_=ni._verify_record_design(path,record_plan,require_current=True)
    plan,_,_=_policy_plan(record_plan,baseline,logging,budget=budget,groups=groups,
        direct_effect=direct_effect,spillover_effect=spillover_effect)
    ni._require_empty_record_sources(roots,record_plan["source_protocols"])
    return plan


def _model_report(masks,behavior,allocations,support,conditions):
    result={}
    for name,condition in conditions.items():
        values=_model_values(masks,behavior,allocations,condition)
        means={policy:sum((values[z] for z in allowed),Fraction(0))/len(allowed)
            for policy,allowed in support.items()}
        best=max(values.values())
        result[name]={"oracle_value":ni._ratio(best),
            "oracle_tie_count":sum(value==best for value in values.values()),
            "policies":{policy:{"value":ni._ratio(mean),
                "difference_from_uniform":ni._ratio(mean-means["uniform"]),
                "model_optimality_gap":ni._ratio(best-mean)} for policy,mean in means.items()}}
    return result


def _weight_diagnostics(weights):
    total=sum(weights,Fraction(0))
    squares=sum((w*w for w in weights),Fraction(0))
    return {"positive_weight_trials":sum(w>0 for w in weights),
        "zero_weight_trials":sum(w==0 for w in weights),
        "weight_sum":ni._ratio(total),"maximum_weight":ni._ratio(max(weights)),
        "effective_sample_size":ni._ratio(total*total/squares) if squares else None}


def _weighted_statistic(trials,weights,bounds,*,no_observed_support=False):
    lower=[]
    upper=[]
    complete=True
    low,high=bounds
    for (_,_,_,outcomes),weight in zip(trials,weights):
        if weight==0:
            lower.append(Fraction(0))
            upper.append(Fraction(0))
            continue
        complete=complete and all(y is not None for y in outcomes)
        a=Fraction(sum(low if y is None else y for y in outcomes),len(outcomes))*weight
        b=Fraction(sum(high if y is None else y for y in outcomes),len(outcomes))*weight
        lower.append(min(a,b))
        upper.append(max(a,b))
    result=ni._record_estimate(lower,upper,complete,
        missing_reason="missing_outcome_on_nonzero_weight_trial")
    if no_observed_support:
        result.update(status="NOT_ESTIMABLE",reason="no_observed_positive_policy_weight",
            estimate=None,sample_standard_error=None)
    return result


def _observed_report(trials,logging,support,bounds):
    logged=set(logging)
    diagnostics={}
    weights={}
    for name,allowed in support.items():
        covered=sum(z in logged for z in allowed)
        available=covered==len(allowed)
        diagnostics[name]={"target_allocation_count":len(allowed),
            "logging_supported_target_count":covered,
            "full_logging_support":available}
        if available:
            allowed_set=set(allowed)
            weights[name]=[Fraction(len(logging),len(allowed)) if z in allowed_set else Fraction(0)
                for z,_,_,_ in trials]
    rows={}
    for name in POLICIES:
        info=diagnostics[name]
        if name not in weights:
            value=ni._record_estimate([None]*len(trials),[None]*len(trials),False,
                unsupported_reason="policy_allocation_outside_logging_support")
            contrast=deepcopy(value)
            weight_info=None
            paired_nonzero=None
        else:
            w=weights[name]
            weight_info=_weight_diagnostics(w)
            no_hits=weight_info["positive_weight_trials"]==0
            value=_weighted_statistic(trials,w,bounds,no_observed_support=no_hits)
            if "uniform" not in weights:
                contrast=ni._record_estimate([None]*len(trials),[None]*len(trials),False,
                    unsupported_reason="reference_policy_outside_logging_support")
                paired_nonzero=None
            else:
                reference=weights["uniform"]
                diff=[a-b for a,b in zip(w,reference)]
                paired_nonzero=sum(x!=0 for x in diff)
                contrast=_weighted_statistic(trials,diff,bounds,
                    no_observed_support=no_hits or not any(reference))
        rows[name]={**info,"weights":weight_info,"policy_value":value,
            "difference_from_uniform":contrast,"paired_nonzero_weight_trials":paired_nonzero}
    return rows


def evaluate_network_policies(path,plan,*,sources,cursors):
    """Compare frozen hypothetical values and pinned randomized-record estimates."""
    record=plan["record_plan"]
    baseline,logging,trials,bindings=ni._load_recorded_trials(path,record,sources=sources,cursors=cursors)
    rebuilt,allocations,support=_policy_plan(record,baseline,logging,budget=plan["budget"],
        groups=plan["groups"],direct_effect=plan["conditions"]["joint"]["direct"],
        spillover_effect=plan["conditions"]["joint"]["spillover"])
    if rebuilt!=plan:
        raise ValueError("network policy plan does not replay exactly")
    masks,behavior,_=baseline
    result={"schema":REPORT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "record_plan_hash":record["plan_hash"],"baseline_hash":plan["baseline_hash"],
        "budget":plan["budget"],"feasible_allocation_count":len(allocations),
        "analysis_trial_count":len(trials),"registered_trial_count":len(record["schedule"]),
        "trial_bindings":bindings,
        "model_conditional":_model_report(masks,behavior,allocations,support,plan["conditions"]),
        "recorded_assignment_policy":_observed_report(trials,logging,support,record["outcome_bounds"]),
        "model_value_meaning":"EXACT_EXPECTATION_UNDER_DECLARED_SYNTHETIC_RESPONSE_LAW",
        "recorded_value_meaning":"WHOLE_ALLOCATION_IMPORTANCE_WEIGHTED_ASSIGNMENT_POLICY_STATISTIC",
        "range_meaning":"REALIZED_STATISTIC_COMPLETIONS_NOT_CAUSAL_IDENTIFICATION_BOUNDS",
        "trial_reset_independence_verified":False,"independent_source_authority_verified":False,
        "policy_model_empirically_qualified":False,"empirical_causal_effect_identified":False,
        "individual_outcomes_exported":False,"real_intervention_executed":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
