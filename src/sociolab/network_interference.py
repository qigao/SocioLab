"""Bounded synthetic randomized allocation on a fixed directed observation graph.

This is a finite-population design-based reference experiment, not an
observational causal estimator or an intervention execution service.
"""
from copy import deepcopy
from fractions import Fraction
from math import sqrt
from random import Random
from statistics import variance

from . import observation_protocol as op
from . import observation_store as receipts
from .observation_alignment import _capture_point,_selected_sequences
from .observation_changes import _cursor
from .tracking_store import _locked_store
from .semantic_llm import _digest

PLAN="sociolab.network-interference-randomized-plan.v1"
REPORT="sociolab.network-interference-randomized-report.v1"
EXPOSURES=("00","01","10","11")
CONTRASTS={"direct_without_neighbor":("10","00"),
    "direct_with_neighbor":("11","01"),
    "spillover_untreated":("01","00"),
    "spillover_treated":("11","10")}


def _baseline(path,frozen,wave_id,cursor,*,require_current):
    protocol,_=op._replay(frozen)
    n=len(protocol["actors"])
    if protocol["origin"]!="synthetic" or not 2<=n<=8:
        raise ValueError("randomized network reference requires 2 to 8 synthetic actors")
    wave=next((w for w in protocol["waves"] if w["wave_id"]==wave_id),None)
    if wave is None:
        raise ValueError("baseline wave must be registered")
    _selected_sequences([cursor],1,1)
    selected=[]
    def capture(state):
        if state["frozen"]!=frozen:
            raise ValueError("store protocol differs from randomized network design")
        if state["head"]["sequence"]==cursor["sequence"]:
            selected.append(_capture_point(state,protocol,wave,wave["receipt_deadline"],cursor))
    with _locked_store(path) as root:
        state,_=receipts._load(root,visitor=capture)
    if state["withdrawal"]:
        raise ValueError("R5 withdrawal requires governance review before causal research")
    if require_current and _cursor(state["head"],frozen["protocol_hash"])!=cursor:
        raise ValueError("randomized network design must freeze at the actual baseline head")
    if len(selected)!=1:
        raise ValueError("registered baseline cursor not found")
    relation,behavior,metadata=selected[0]
    universe=(1<<n)-1
    if (metadata["actor_status_disagreement_count"] or
            any(known!=(universe^(1<<i)) for i,(known,_) in enumerate(relation.masks)) or
            any(value is None for value in behavior)):
        raise ValueError("randomized network reference requires complete baseline observation")
    return tuple(positive for _,positive in relation.masks),tuple(behavior),metadata


def _plan(frozen,wave_id,cursor,baseline,*,treatment_at,outcome_at,treated_counts,
        direct_effect,spillover_effect,seeds,replicates):
    masks,behavior,metadata=baseline
    n=len(masks)
    if not op._time(metadata["observation_as_of"])<op._time(treatment_at)<op._time(outcome_at)<op._time(
            frozen["protocol"]["retention_until"]):
        raise ValueError("treatment and outcome must follow baseline in declared source time")
    if (type(treated_counts) is not list or not treated_counts or
            any(type(k) is not int or not 0<=k<=n for k in treated_counts) or
            treated_counts!=sorted(set(treated_counts))):
        raise ValueError("explicit sorted distinct feasible treatment counts required")
    assignments=[z for z in range(1<<n) if z.bit_count() in treated_counts]
    if len(assignments)<2:
        raise ValueError("randomization requires at least two feasible allocations")
    if any(type(x) is not int or not 1<=x<=100 for x in (direct_effect,spillover_effect)):
        raise ValueError("positive bounded integer known-truth effects required")
    if (type(seeds) is not list or not 2<=len(seeds)<=4 or
            any(type(s) is not int or not 0<=s<2**32 for s in seeds) or len(set(seeds))!=len(seeds) or
            type(replicates) is not int or not 128<=replicates<=2048):
        raise ValueError("two to four independent seed blocks and 128 to 2048 draws required")
    result={"schema":PLAN,"profile":"SYNTHETIC_KNOWN_TRUTH_ONLY","frozen":deepcopy(frozen),
        "baseline_wave_id":wave_id,"baseline_cursor":deepcopy(cursor),
        "baseline_hash":_digest({"masks":list(masks),"behavior":list(behavior),"metadata":metadata}),
        "actor_count":n,"directed_edge_count":sum(mask.bit_count() for mask in masks),
        "treatment_at":treatment_at,"outcome_at":outcome_at,
        "treated_counts":treated_counts[:],"allocation_count":len(assignments),
        "allocation_policy":"UNIFORM_OVER_ALL_FEASIBLE_BINARY_ALLOCATIONS",
        "exposure_policy":"OWN_TREATMENT_AND_ANY_TREATED_BASELINE_OUTGOING_NEIGHBOR",
        "outcome_model":"GENERATED_TASK_SCORE_BASELINE_BEHAVIOR_PLUS_DECLARED_ADDITIVE_EFFECTS",
        "conditions":{"null":{"direct":0,"spillover":0},
            "direct_only":{"direct":direct_effect,"spillover":0},
            "spillover_only":{"direct":0,"spillover":spillover_effect}},
        "seeds":seeds[:],"replicates_per_seed":replicates,
        "estimand":"FINITE_POPULATION_MEAN_CONTROLLED_EXPOSURE_CONTRAST",
        "estimator":"HORVITZ_THOMPSON_WITH_EXACT_DESIGN_EXPOSURE_PROBABILITIES",
        "uncertainty_unit":"INDEPENDENT_WHOLE_NETWORK_ALLOCATION_DRAW",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result,assignments


def freeze_network_interference_plan(path,frozen,*,baseline_wave_id,baseline_cursor,
        treatment_at,outcome_at,treated_counts,direct_effect,spillover_effect,seeds,replicates):
    """Freeze a prospective reference design before generating any outcomes."""
    baseline=_baseline(path,frozen,baseline_wave_id,baseline_cursor,require_current=True)
    plan,_=_plan(frozen,baseline_wave_id,baseline_cursor,baseline,treatment_at=treatment_at,
        outcome_at=outcome_at,treated_counts=treated_counts,direct_effect=direct_effect,
        spillover_effect=spillover_effect,seeds=seeds,replicates=replicates)
    return plan


def _exposures(masks,allocation):
    return tuple(f"{int(bool(allocation&(1<<i)))}{int(bool(mask&allocation))}"
        for i,mask in enumerate(masks))


def _outcomes(behavior,exposures,condition):
    # A separate known-truth generator; the estimator receives only
    # assigned exposure and the realized score, never these coefficients.
    return tuple(value+condition["direct"]*int(e[0])+condition["spillover"]*int(e[1])
        for value,e in zip(behavior,exposures))


def _ht(exposures,outcomes,counts,total,supported):
    n=len(exposures)
    return {cell:(sum((Fraction(value*total,counts[i][cell])
        for i,(e,value) in enumerate(zip(exposures,outcomes)) if e==cell),Fraction(0))/n
        if supported[cell] else None) for cell in EXPOSURES}


def _contrasts(means):
    return {name:(None if means[hi] is None or means[lo] is None else means[hi]-means[lo])
        for name,(hi,lo) in CONTRASTS.items()}


def _ratio(value):
    return None if value is None else {"numerator":value.numerator,"denominator":value.denominator}


def _exact(rows,truth):
    if truth is None:
        return {"status":"NOT_ESTIMABLE","reason":"zero_exposure_probability_for_some_actor",
            "truth":None,"expectation":None,"variance":None}
    mean=sum(rows,Fraction(0))/len(rows)
    spread=sum(((x-mean)**2 for x in rows),Fraction(0))/len(rows)
    return {"status":"ESTIMABLE_IN_DECLARED_DESIGN","reason":None,
        "truth":_ratio(truth),"expectation":_ratio(mean),"variance":_ratio(spread)}


def _sample(rows,draws,exact):
    if exact["status"]=="NOT_ESTIMABLE":
        return {"mean":None,"sample_standard_error":None,"exact_design_standard_error":None,
            "draw_count":len(draws)}
    values=[rows[i] for i in draws]
    v=exact["variance"]
    return {"mean":float(sum(values,Fraction(0))/len(values)),
        "sample_standard_error":sqrt(float(variance(values))/len(values)),
        "exact_design_standard_error":sqrt(v["numerator"]/v["denominator"]/len(values)),
        "draw_count":len(draws)}


def run_network_interference_study(path,plan):
    """Enumerate and sample the same registered finite allocation design."""
    baseline=_baseline(path,plan["frozen"],plan["baseline_wave_id"],plan["baseline_cursor"],
        require_current=False)
    rebuilt,allocations=_plan(plan["frozen"],plan["baseline_wave_id"],plan["baseline_cursor"],baseline,
        treatment_at=plan["treatment_at"],outcome_at=plan["outcome_at"],
        treated_counts=plan["treated_counts"],direct_effect=plan["conditions"]["direct_only"]["direct"],
        spillover_effect=plan["conditions"]["spillover_only"]["spillover"],
        seeds=plan["seeds"],replicates=plan["replicates_per_seed"])
    if plan!=rebuilt:
        raise ValueError("randomized network design does not replay exactly")
    masks,behavior,_=baseline
    n=len(masks)
    exposures=[_exposures(masks,z) for z in allocations]
    counts=[{cell:sum(row[i]==cell for row in exposures) for cell in EXPOSURES} for i in range(n)]
    supported={cell:all(row[cell]>0 for row in counts) for cell in EXPOSURES}
    support={cell:{"supported_actor_count":sum(row[cell]>0 for row in counts),
        "minimum_probability":_ratio(Fraction(min(row[cell] for row in counts),len(allocations))),
        "maximum_probability":_ratio(Fraction(max(row[cell] for row in counts),len(allocations)))}
        for cell in EXPOSURES}
    draws={}
    for seed in plan["seeds"]:
        rng=Random(seed)
        draws[seed]=[rng.randrange(len(allocations)) for _ in range(plan["replicates_per_seed"])]
    reports={}
    for name,condition in plan["conditions"].items():
        means=[_ht(e,_outcomes(behavior,e,condition),counts,len(allocations),supported)
            for e in exposures]
        contrasts=[_contrasts(row) for row in means]
        # Known potential-outcome mean is an independent analytic reference
        # to the allocation-weighted estimator, not an estimator input.
        baseline_mean=Fraction(sum(behavior),n)
        truth_means={e:baseline_mean+condition["direct"]*int(e[0])+condition["spillover"]*int(e[1])
            if supported[e] else None for e in EXPOSURES}
        truth_contrasts=_contrasts(truth_means)
        cells={cell:_exact([row[cell] for row in means],truth_means[cell]) for cell in EXPOSURES}
        exact={k:_exact([row[k] for row in contrasts],truth_contrasts[k]) for k in CONTRASTS}
        reports[name]={"exposure_means":cells,"contrasts":exact,
            "seed_blocks":[{"seed":seed,"allocation_draw_hash":_digest(indices),
                "contrasts":{k:_sample([row[k] for row in contrasts],indices,exact[k])
                    for k in CONTRASTS}} for seed,indices in draws.items()]}
    result={"schema":REPORT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "baseline_hash":plan["baseline_hash"],"allocation_count":len(allocations),
        "exposure_support":support,"conditions":reports,
        "allocation_draw_count":len(draws)*plan["replicates_per_seed"],
        "condition_draw_count":len(reports)*len(draws)*plan["replicates_per_seed"],
        "exact_allocation_count_per_condition":len(allocations),
        "individual_outcomes_exported":False,"observed_treatment_outcomes_admitted":False,
        "empirical_causal_effect_identified":False,"real_intervention_executed":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
