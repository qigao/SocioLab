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
SENSITIVITY_PLAN="sociolab.network-policy-sensitivity-plan.v1"
SENSITIVITY_REPORT="sociolab.network-policy-sensitivity-report.v1"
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


def _policy_means(values,support):
    return {policy:sum((values[z] for z in allowed),Fraction(0))/len(allowed)
        for policy,allowed in support.items()}


def _model_summary(values,support):
    means=_policy_means(values,support)
    best=max(values.values())
    return {"oracle_value":ni._ratio(best),
        "oracle_tie_count":sum(value==best for value in values.values()),
        "policies":{policy:{"value":ni._ratio(mean),
            "difference_from_uniform":ni._ratio(mean-means["uniform"]),
            "model_optimality_gap":ni._ratio(best-mean)} for policy,mean in means.items()}}


def _model_report(masks,behavior,allocations,support,conditions):
    return {name:_model_summary(_model_values(masks,behavior,allocations,condition),support)
        for name,condition in conditions.items()}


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
    for name in support:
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


def _verify_policy_plan(plan,baseline,logging):
    rebuilt,allocations,support=_policy_plan(plan["record_plan"],baseline,logging,budget=plan["budget"],
        groups=plan["groups"],direct_effect=plan["conditions"]["joint"]["direct"],
        spillover_effect=plan["conditions"]["joint"]["spillover"])
    if rebuilt!=plan:
        raise ValueError("network policy plan does not replay exactly")
    return allocations,support


def evaluate_network_policies(path,plan,*,sources,cursors):
    """Compare frozen hypothetical values and pinned randomized-record estimates."""
    record=plan["record_plan"]
    baseline,logging,trials,bindings=ni._load_recorded_trials(path,record,sources=sources,cursors=cursors)
    allocations,support=_verify_policy_plan(plan,baseline,logging)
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


def _scenario_values(baseline,allocations,groups,scenario,bounds):
    masks,behavior,_=baseline
    n=len(masks)
    positions={i:g for g,group in enumerate(groups) for i in group}
    direct=[scenario["group_direct"][positions[i]] for i in range(n)]
    spillover=[scenario["group_spillover"][positions[i]] for i in range(n)]
    low,high=bounds
    values={}
    for z in allocations:
        counts=[(mask&z).bit_count() for mask in masks]
        exposure=[int(c>0) for c in counts] if scenario["exposure"]=="ANY_OUTGOING" else counts
        outcomes=ni._linear_outcomes(behavior,[int(bool(z&(1<<i))) for i in range(n)],
            exposure,direct,spillover)
        if any(not low<=y<=high for y in outcomes):
            raise ValueError("sensitivity response law exceeds registered outcome scale")
        values[z]=Fraction(sum(outcomes),n)
    return values


def _sensitivity_plan(parent,baseline,logging,*,scenarios,precision_trial_counts):
    allocations,support=_verify_policy_plan(parent,baseline,logging)
    if set(logging)!=set(allocations):
        raise ValueError("sensitivity reference requires full uniform fixed-budget logging support")
    if type(scenarios) is not list or not 3<=len(scenarios)<=8:
        raise ValueError("register three to eight explicit response scenarios")
    groups=parent["groups"]
    ids=[]
    for scenario in scenarios:
        ni.op._fields(scenario,"scenario_id exposure group_direct group_spillover","response scenario")
        ni.op._id(scenario["scenario_id"],"response scenario ID")
        ids.append(scenario["scenario_id"])
        if scenario["exposure"] not in ("ANY_OUTGOING","COUNT_OUTGOING"):
            raise ValueError("explicit supported outgoing exposure mechanism required")
        for k in ("group_direct","group_spillover"):
            values=scenario[k]
            if (type(values) is not list or len(values)!=len(groups) or
                    any(type(x) is not int or not -100<=x<=100 for x in values)):
                raise ValueError("bounded integer coefficient per declared group required")
    if len(set(ids))!=len(ids):
        raise ValueError("distinct response scenario IDs required")
    if ({c["exposure"] for c in scenarios}!={"ANY_OUTGOING","COUNT_OUTGOING"} or
            not any(len(set(c[k]))>1 for c in scenarios for k in ("group_direct","group_spillover"))):
        raise ValueError("sensitivity requires both exposure mechanisms and group heterogeneity")
    if (type(precision_trial_counts) is not list or not 1<=len(precision_trial_counts)<=4 or
            any(type(k) is not int or not 4<=k<=64 for k in precision_trial_counts) or
            precision_trial_counts!=sorted(set(precision_trial_counts))):
        raise ValueError("bounded ordered precision trial counts required")
    bounds=parent["record_plan"]["outcome_bounds"]
    values={c["scenario_id"]:_scenario_values(baseline,allocations,groups,c,bounds)
        for c in scenarios}
    oracles={k:max(v.values()) for k,v in values.items()}
    def rank(z):
        return (max(oracles[k]-v[z] for k,v in values.items()),
            -min(v[z] for v in values.values()),_members(z,len(baseline[0])))
    robust=min(allocations,key=rank)
    support={**support,"minimax_regret":[robust]}
    result={"schema":SENSITIVITY_PLAN,"profile":"SYNTHETIC_ROBUSTNESS_ONLY",
        "policy_plan":deepcopy(parent),"policy_plan_hash":parent["plan_hash"],
        "baseline_hash":parent["baseline_hash"],"scenarios":deepcopy(scenarios),
        "precision_trial_counts":precision_trial_counts[:],
        "robust_rule":"MINIMIZE_MAXIMUM_REGRET_THEN_MAXIMIZE_WORST_VALUE_THEN_CANONICAL_ORDER",
        "robust_support_hash":_digest([robust]),
        "logging_designs":["uniform","half_uniform_half_balanced","balanced_only"],
        "logging_precision_scope":"EXACT_SYNTHETIC_SINGLE_ALLOCATION_VARIANCE_NOT_EMPIRICAL_SE",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result,allocations,support,values


def freeze_network_policy_sensitivity(path,policy_plan,*,sources,scenarios,precision_trial_counts):
    record=policy_plan["record_plan"]
    roots=ni._record_roots(path,sources)
    baseline,logging,_=ni._verify_record_design(path,record,require_current=True)
    plan,_,_,_=_sensitivity_plan(policy_plan,baseline,logging,
        scenarios=scenarios,precision_trial_counts=precision_trial_counts)
    ni._require_empty_record_sources(roots,record["source_protocols"])
    return plan


def _logging_precision(values,support,allocations,trial_counts):
    uniform={z:Fraction(1,len(allocations)) for z in allocations}
    balanced_set=set(support["group_balanced"])
    balanced={z:Fraction(1,len(balanced_set)) if z in balanced_set else Fraction(0)
        for z in allocations}
    designs={"uniform":uniform,
        "half_uniform_half_balanced":{z:(uniform[z]+balanced[z])/2 for z in allocations},
        "balanced_only":balanced}
    result={}
    for design,p in designs.items():
        rows={}
        for name,allowed in support.items():
            covered=sum(p[z]>0 for z in allowed)
            target_set=set(allowed)
            mass=sum((p[z] for z in allowed),Fraction(0))
            row={"target_allocation_count":len(allowed),"supported_target_count":covered,
                "positive_weight_probability":ni._ratio(mass),
                "no_positive_weight_probability":{str(k):ni._ratio((1-mass)**k) for k in trial_counts},
                "maximum_importance_weight":None,"asymptotic_ess_fraction":None,
                "exact_expectation":None,"exact_single_draw_variance":None,
                "exact_mean_variance_by_trial_count":None,
                "status":"NOT_ESTIMABLE" if covered!=len(allowed) else "ESTIMABLE_IN_DECLARED_DESIGN"}
            if covered==len(allowed):
                weights={z:(Fraction(1,len(allowed))/p[z] if z in target_set else Fraction(0))
                    for z in allocations if p[z]>0}
                second=sum((p[z]*w*w for z,w in weights.items()),Fraction(0))
                expectation=sum((p[z]*w*values[z] for z,w in weights.items()),Fraction(0))
                spread=sum((p[z]*(w*values[z]-expectation)**2 for z,w in weights.items()),Fraction(0))
                row.update(maximum_importance_weight=ni._ratio(max(weights.values())),
                    asymptotic_ess_fraction=ni._ratio(1/second),
                    exact_expectation=ni._ratio(expectation),exact_single_draw_variance=ni._ratio(spread),
                    exact_mean_variance_by_trial_count={str(k):ni._ratio(spread/k) for k in trial_counts})
            rows[name]=row
        result[design]=rows
    return result


def _verify_sensitivity_plan(plan,baseline,logging):
    rebuilt,allocations,support,values=_sensitivity_plan(plan["policy_plan"],baseline,logging,
        scenarios=plan["scenarios"],precision_trial_counts=plan["precision_trial_counts"])
    if rebuilt!=plan:
        raise ValueError("network policy sensitivity plan does not replay exactly")
    return allocations,support,values


def evaluate_network_policy_sensitivity(path,plan,*,sources,cursors):
    parent=plan["policy_plan"]
    record=parent["record_plan"]
    baseline,logging,trials,bindings=ni._load_recorded_trials(path,record,sources=sources,cursors=cursors)
    allocations,support,values=_verify_sensitivity_plan(plan,baseline,logging)
    means={k:_policy_means(v,support) for k,v in values.items()}
    oracles={k:max(v.values()) for k,v in values.items()}
    result={"schema":SENSITIVITY_REPORT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "policy_plan_hash":parent["plan_hash"],"baseline_hash":plan["baseline_hash"],
        "analysis_trial_count":len(trials),"trial_bindings":bindings,
        "scenario_results":{k:_model_summary(v,support) for k,v in values.items()},
        "robustness":{name:{"worst_value":ni._ratio(min(m[name] for m in means.values())),
            "maximum_regret":ni._ratio(max(oracles[k]-m[name] for k,m in means.items())),
            "strictly_better_than_uniform_count":sum(m[name]>m["uniform"] for m in means.values()),
            "strictly_worse_than_uniform_count":sum(m[name]<m["uniform"] for m in means.values())}
            for name in support},
        "logging_precision":{k:_logging_precision(v,support,allocations,plan["precision_trial_counts"])
            for k,v in values.items()},
        "recorded_assignment_policy":_observed_report(trials,logging,support,record["outcome_bounds"]),
        "logging_designs_executed":False,"scenario_probabilities_assigned":False,
        "robust_rule_scope":"FINITE_DECLARED_SCENARIOS_DETERMINISTIC_ALLOCATIONS_ONLY",
        "empirical_response_heterogeneity_established":False,"policy_model_empirically_qualified":False,
        "empirical_causal_effect_identified":False,"individual_outcomes_exported":False,
        "real_intervention_executed":False,"qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
