"""Bounded synthetic randomized allocation on a fixed directed observation graph.

This is a finite-population design-based reference experiment, not an
observational causal estimator or an intervention execution service.
"""
from copy import deepcopy
from contextlib import ExitStack
from pathlib import Path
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
RECORD_PLAN="sociolab.network-interference-record-plan.v1"
RECORD_REPORT="sociolab.network-interference-record-report.v1"
RECORD_ROLES=("assignment","receipt","outcome")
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


def _allocations(n,treated_counts):
    if (type(treated_counts) is not list or not treated_counts or
            any(type(k) is not int or not 0<=k<=n for k in treated_counts) or
            treated_counts!=sorted(set(treated_counts))):
        raise ValueError("explicit sorted distinct feasible treatment counts required")
    assignments=[z for z in range(1<<n) if z.bit_count() in treated_counts]
    if len(assignments)<2:
        raise ValueError("randomization requires at least two feasible allocations")
    return assignments


def _plan(frozen,wave_id,cursor,baseline,*,treatment_at,outcome_at,treated_counts,
        direct_effect,spillover_effect,seeds,replicates):
    masks,behavior,metadata=baseline
    n=len(masks)
    if not op._time(metadata["observation_as_of"])<op._time(treatment_at)<op._time(outcome_at)<op._time(
            frozen["protocol"]["retention_until"]):
        raise ValueError("treatment and outcome must follow baseline in declared source time")
    assignments=_allocations(n,treated_counts)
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


def _design(masks,allocations):
    n=len(masks)
    exposures=[_exposures(masks,z) for z in allocations]
    counts=[{cell:sum(row[i]==cell for row in exposures) for cell in EXPOSURES} for i in range(n)]
    supported={cell:all(row[cell]>0 for row in counts) for cell in EXPOSURES}
    support={cell:{"supported_actor_count":sum(row[cell]>0 for row in counts),
        "minimum_probability":_ratio(Fraction(min(row[cell] for row in counts),len(allocations))),
        "maximum_probability":_ratio(Fraction(max(row[cell] for row in counts),len(allocations)))}
        for cell in EXPOSURES}
    return exposures,counts,supported,support


def _linear_outcomes(behavior,own,neighbor,direct,spillover):
    """Shared additive synthetic response; coefficients are declared, not fitted."""
    return tuple(b+d*z+s*g for b,z,g,d,s in zip(behavior,own,neighbor,direct,spillover))


def _outcomes(behavior,exposures,condition):
    # The estimator receives only assigned exposure and the realized score.
    return _linear_outcomes(behavior,[int(e[0]) for e in exposures],
        [int(e[1]) for e in exposures],[condition["direct"]]*len(behavior),
        [condition["spillover"]]*len(behavior))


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
    exposures,counts,supported,support=_design(masks,allocations)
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


def _record_roots(path,sources):
    op._fields(sources,"assignment receipt outcome","independent intervention sources")
    roots={role:Path(sources[role]).absolute() for role in RECORD_ROLES}
    all_roots=[Path(path).resolve(),*(root.resolve() for root in roots.values())]
    for i,root in enumerate(all_roots):
        if any(root.is_relative_to(other) or other.is_relative_to(root) for other in all_roots[:i]):
            raise ValueError("intervention records require disjoint baseline and source stores")
    return roots


def _record_plan(frozen,baseline_wave_id,baseline_cursor,baseline,source_protocols,*,
        treated_counts,seed,analysis_trial_counts):
    masks,behavior,metadata=baseline
    op._fields(source_protocols,"assignment receipt outcome","independent intervention protocols")
    protocols={}
    used={frozen["protocol"]["study_id"]}
    systems={frozen["protocol"][kind]["source_system"] for kind in op.STREAMS}
    for role in RECORD_ROLES:
        protocol,spec=op._replay(source_protocols[role])
        if protocol["origin"]!="synthetic" or protocol["actors"]!=frozen["protocol"]["actors"]:
            raise ValueError("intervention records require identical declared synthetic actor order")
        if (protocol["study_id"] in used or
                any(protocol[k]["source_system"] in systems for k in op.STREAMS)):
            raise ValueError("intervention records require distinct study and source systems")
        used.add(protocol["study_id"])
        systems.update(protocol[k]["source_system"] for k in op.STREAMS)
        variable={"assignment":"assigned_treatment","receipt":"received_treatment",
            "outcome":"task_score"}[role]
        if spec.behavior_variable!=variable:
            raise ValueError("intervention source measurement role differs")
        if role!="outcome" and (spec.minimum,spec.maximum)!=(0,1):
            raise ValueError("assignment and receipt require declared binary measurements")
        if role=="outcome" and spec.maximum>1000:
            raise ValueError("bounded numerical outcome scale required")
        protocols[role]=protocol
    waves=protocols["assignment"]["waves"]
    n=len(masks)
    count=len(waves)
    if not 4<=count<=16 or any(len(protocol["waves"])!=count for protocol in protocols.values()):
        raise ValueError("equal bounded intervention trial schedules required")
    if (type(analysis_trial_counts) is not list or not analysis_trial_counts or
            any(type(k) is not int or not 4<=k<=count for k in analysis_trial_counts) or
            analysis_trial_counts!=sorted(set(analysis_trial_counts)) or analysis_trial_counts[-1]!=count):
        raise ValueError("register ordered analysis prefixes including the full trial schedule")
    baseline_at=op._time(metadata["observation_as_of"])
    last=baseline_at
    schedule=[]
    for i in range(count):
        trial={role:protocols[role]["waves"][i] for role in RECORD_ROLES}
        if len({w["wave_id"] for w in trial.values()})!=1:
            raise ValueError("intervention trial IDs must align explicitly across sources")
        for role in RECORD_ROLES:
            w=trial[role]
            if not last<op._time(w["observed_at"])<=op._time(w["receipt_deadline"]):
                raise ValueError("baseline, assignment, receipt and outcome windows must be strictly ordered")
            last=op._time(w["receipt_deadline"])
        schedule.append({"trial_id":waves[i]["wave_id"],
            **{role:deepcopy(trial[role]) for role in RECORD_ROLES}})
    first=op._time(waves[0]["observed_at"])
    if any(op._time(protocol["registered_at"])>=first for protocol in protocols.values()):
        raise ValueError("all intervention protocols must be registered before the first assignment")
    if last>=op._time(frozen["protocol"]["retention_until"]):
        raise ValueError("intervention trials must finish within baseline retention")
    allocations=_allocations(n,treated_counts)
    if type(seed) is not int or not 0<=seed<2**32:
        raise ValueError("bounded explicit random allocation seed required")
    rng=Random(seed)
    draws=[allocations[rng.randrange(len(allocations))] for _ in schedule]
    scale=protocols["outcome"]["behavior"]["specification"]["behavior"]
    plan={"schema":RECORD_PLAN,"profile":"SYNTHETIC_RECORDED_ASSIGNMENT_ONLY",
        "frozen":deepcopy(frozen),"baseline_wave_id":baseline_wave_id,
        "baseline_cursor":deepcopy(baseline_cursor),
        "baseline_hash":_digest({"masks":list(masks),"behavior":list(behavior),"metadata":metadata}),
        "source_protocols":deepcopy(source_protocols),"schedule":schedule,
        "treated_counts":treated_counts[:],"allocation_count":len(allocations),
        "seed":seed,"allocation_draw_hash":_digest(draws),
        "analysis_trial_counts":analysis_trial_counts[:],
        "outcome_bounds":[scale["minimum"],scale["maximum"]],
        "assignment_policy":"UNIFORM_OVER_ALL_FEASIBLE_BINARY_ALLOCATIONS",
        "exposure_policy":"OWN_ASSIGNMENT_AND_ANY_ASSIGNED_BASELINE_OUTGOING_NEIGHBOR",
        "estimand":"ASSIGNMENT_EXPOSURE_INTENTION_TO_TREAT_CONTRAST",
        "uncertainty_unit":"DECLARED_INDEPENDENT_RESET_WHOLE_NETWORK_TRIAL",
        "missing_outcome_policy":"PRESERVE_FULL_DESIGN_WITH_BOUNDED_REALIZED_ESTIMATOR_RANGE",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan,allocations,draws


def _check_record_state(state,frozen,stream):
    if state["frozen"]!=frozen:
        raise ValueError("intervention source differs from registered protocol")
    request=state["head"]["request"]
    if request is not None and request["packet"] is not None and request["packet"]["stream"]!=stream:
        raise ValueError("intervention source accepts only its declared measurement stream")


def _record_stream(root,frozen,cursors,*,require_empty=False,require_current=False,stream="behavior"):
    protocol,_=op._replay(frozen)
    wanted=_selected_sequences(cursors,len(protocol["waves"]),0)
    selected={}
    def capture(state):
        _check_record_state(state,frozen,stream)
        head=state["head"]
        i=wanted.get(head["sequence"])
        if i is not None:
            point=protocol["waves"][i]
            relation,values,metadata=_capture_point(state,protocol,point,point["receipt_deadline"],cursors[i])
            selected[i]=(relation if stream=="relation" else values,metadata)
    state,_=receipts._load(root,visitor=capture)
    if state["withdrawal"]:
        raise ValueError("R5 withdrawal requires governance review before causal research")
    if require_empty and state["head"]["sequence"]!=0:
        raise ValueError("intervention design must freeze before any source collection")
    if len(selected)!=len(cursors):
        raise ValueError("intervention source cursor not found")
    if require_current:
        if cursors:
            if _cursor(state["head"],frozen["protocol_hash"])!=cursors[-1]:
                raise ValueError("issuance requires the actual source head, not a historical cursor")
        elif state["head"]["sequence"]!=0:
            raise ValueError("issuance requires an empty source before its first target")
    return [selected[i] for i in range(len(cursors))]


def freeze_recorded_interference_plan(path,frozen,*,baseline_wave_id,baseline_cursor,
        sources,source_protocols,treated_counts,seed,analysis_trial_counts):
    """Register independent synthetic sources before their first measurement."""
    roots=_record_roots(path,sources)
    baseline=_baseline(path,frozen,baseline_wave_id,baseline_cursor,require_current=True)
    plan,_,_=_record_plan(frozen,baseline_wave_id,baseline_cursor,baseline,source_protocols,
        treated_counts=treated_counts,seed=seed,analysis_trial_counts=analysis_trial_counts)
    _require_empty_record_sources(roots,source_protocols)
    return plan


def _require_empty_record_sources(roots,source_protocols):
    with ExitStack() as locks:
        for role in RECORD_ROLES:
            root=locks.enter_context(_locked_store(roots[role]))
            _record_stream(root,source_protocols[role],[],require_empty=True)


def _record_estimate(lower,upper,complete,*,
        unsupported_reason="zero_exposure_probability_for_some_actor",
        missing_reason="missing_realized_outcome_for_contrast"):
    if lower[0] is None:
        return {"status":"NOT_ESTIMABLE","reason":unsupported_reason,
            "estimate":None,"sample_standard_error":None,"realized_estimator_range":None}
    a=sum(lower,Fraction(0))/len(lower)
    b=sum(upper,Fraction(0))/len(upper)
    return {"status":"ESTIMABLE_IN_DECLARED_DESIGN" if complete else "NOT_ESTIMABLE",
        "reason":None if complete else missing_reason,
        "estimate":_ratio(a) if complete else None,
        "sample_standard_error":sqrt(float(variance(lower))/len(lower)) if complete else None,
        "realized_estimator_range":{"lower":_ratio(a),"upper":_ratio(b)}}


def _verify_record_design(path,plan,*,require_current):
    baseline=_baseline(path,plan["frozen"],plan["baseline_wave_id"],plan["baseline_cursor"],
        require_current=require_current)
    rebuilt,allocations,draws=_record_plan(plan["frozen"],plan["baseline_wave_id"],
        plan["baseline_cursor"],baseline,plan["source_protocols"],treated_counts=plan["treated_counts"],
        seed=plan["seed"],analysis_trial_counts=plan["analysis_trial_counts"])
    if plan!=rebuilt:
        raise ValueError("recorded network interference plan does not replay exactly")
    return baseline,allocations,draws


def _recorded_allocation(assigned,expected):
    if any(z is None for z in assigned):
        raise ValueError("complete recorded assignment required; do not impute from seed")
    allocation=sum(z<<j for j,z in enumerate(assigned))
    if allocation!=expected:
        raise ValueError("recorded assignment differs from registered random draw")
    return allocation


def _load_recorded_trials(path,plan,*,sources,cursors):
    roots=_record_roots(path,sources)
    baseline,allocations,draws=_verify_record_design(path,plan,require_current=False)
    op._fields(cursors,"assignment receipt outcome","intervention receipt prefixes")
    ntrials=len(cursors["assignment"])
    if ntrials not in plan["analysis_trial_counts"] or any(len(cursors[r])!=ntrials for r in RECORD_ROLES):
        raise ValueError("one registered equal analysis prefix across intervention sources required")
    records={}
    with ExitStack() as locks:
        for role in RECORD_ROLES:
            root=locks.enter_context(_locked_store(roots[role]))
            records[role]=_record_stream(root,plan["source_protocols"][role],cursors[role])
    trials=[]
    bindings=[]
    for i in range(ntrials):
        assigned=records["assignment"][i][0]
        received=records["receipt"][i][0]
        outcome=records["outcome"][i][0]
        allocation=_recorded_allocation(assigned,draws[i])
        trials.append((allocation,assigned,received,outcome))
        bindings.append({"trial_id":plan["schedule"][i]["trial_id"],
            "receipt_cursors":{role:deepcopy(cursors[role][i]) for role in RECORD_ROLES},
            "measurement_hash":_digest({role:records[role][i] for role in RECORD_ROLES})})
    return baseline,allocations,trials,bindings


def evaluate_recorded_interference(path,plan,*,sources,cursors):
    """Estimate assigned exposure effects from separately pinned records.

    Do not use received treatment to redefine assignment or infer a causal
    as-treated effect. Unknown outcomes remain in the planned denominator.
    """
    baseline,allocations,trials,bindings=_load_recorded_trials(path,plan,sources=sources,cursors=cursors)
    ntrials=len(trials)
    registered_trial_count=len(plan["schedule"])
    masks,_,_=baseline
    _,counts,supported,support=_design(masks,allocations)
    low,high=plan["outcome_bounds"]
    lower=[]
    upper=[]
    missing={cell:0 for cell in EXPOSURES}
    totals={"assigned_treated":0,"received_treated_known":0,"receipt_unknown":0,
        "assigned_not_received":0,"unassigned_received":0,"outcome_unknown":0}
    for allocation,assigned,received,outcome in trials:
        exposure=_exposures(masks,allocation)
        totals["assigned_treated"]+=sum(assigned)
        totals["received_treated_known"]+=sum(z for z in received if z is not None)
        totals["receipt_unknown"]+=sum(z is None for z in received)
        totals["assigned_not_received"]+=sum(a==1 and z==0 for a,z in zip(assigned,received))
        totals["unassigned_received"]+=sum(a==0 and z==1 for a,z in zip(assigned,received))
        totals["outcome_unknown"]+=sum(y is None for y in outcome)
        for e,y in zip(exposure,outcome):
            missing[e]+=int(y is None)
        lower.append(_ht(exposure,[low if y is None else y for y in outcome],
            counts,len(allocations),supported))
        upper.append(_ht(exposure,[high if y is None else y for y in outcome],
            counts,len(allocations),supported))
    means={cell:_record_estimate([row[cell] for row in lower],[row[cell] for row in upper],
        not missing[cell]) for cell in EXPOSURES}
    contrasts={}
    for name,(hi,lo) in CONTRASTS.items():
        if not supported[hi] or not supported[lo]:
            contrasts[name]=_record_estimate([None]*ntrials,[None]*ntrials,False)
        else:
            contrasts[name]=_record_estimate([a[hi]-b[lo] for a,b in zip(lower,upper)],
                [b[hi]-a[lo] for a,b in zip(lower,upper)],not (missing[hi] or missing[lo]))
    result={"schema":RECORD_REPORT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
        "baseline_hash":plan["baseline_hash"],"analysis_trial_count":ntrials,
        "registered_trial_count":registered_trial_count,"full_schedule":ntrials==registered_trial_count,
        "allocation_count":len(allocations),"exposure_support":support,
        "trial_bindings":bindings,"record_counts":totals,"missing_outcomes_by_assignment_exposure":missing,
        "assignment_exposure_means":means,"assignment_exposure_contrasts":contrasts,
        "estimand":plan["estimand"],"uncertainty_unit":plan["uncertainty_unit"],
        "range_meaning":"REALIZED_HT_STATISTIC_COMPLETIONS_NOT_CAUSAL_IDENTIFICATION_BOUNDS",
        "received_treatment_effect_status":"NOT_IDENTIFIED",
        "assignment_exposure_sufficiency_verified":False,"trial_reset_independence_verified":False,
        "independent_source_authority_verified":False,
        "individual_outcomes_exported":False,"empirical_causal_effect_identified":False,
        "real_intervention_executed":False,"qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
