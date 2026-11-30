"""Prospective fixed-network adoption forecasts and independent binary measurements.

Synthetic observation research only. Task scores are not adoption outcomes.
No new writer, propagation engine, or inference of edge-specific transmission.
"""
from contextlib import contextmanager,ExitStack
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

from . import network_interference as ni
from . import network_policy_diffusion as diffusion
from .tracking_store import _locked_store
from .semantic_llm import _digest

PLAN="sociolab.network-propagation-observation-plan.v1"
FORECAST="sociolab.network-propagation-observation-forecast.v1"
REPORT="sociolab.network-propagation-observation-report.v1"


def _record_plan(parent):
    return parent["sensitivity_plan"]["policy_plan"]["record_plan"]


def _roots(path,sources,adoption_sources,steps):
    roots=ni._record_roots(path,sources)
    if type(adoption_sources) is not list or len(adoption_sources)!=steps+1:
        raise ValueError("one independent adoption store per registered step required")
    adoption=[Path(p).absolute() for p in adoption_sources]
    all_roots=[Path(path).resolve(),*(p.resolve() for p in roots.values()),
        *(p.resolve() for p in adoption)]
    for i,root in enumerate(all_roots):
        if any(root.is_relative_to(other) or other.is_relative_to(root) for other in all_roots[:i]):
            raise ValueError("adoption and intervention sources must be disjoint")
    return roots,adoption


def _prepare(parent,baseline,logging,adoption_protocols):
    dataset,allocations,_=diffusion._verify_diffusion_plan(parent,baseline,logging)
    record=_record_plan(parent)
    steps=parent["steps"]
    if type(adoption_protocols) is not list or len(adoption_protocols)!=steps+1:
        raise ValueError("one independently registered binary adoption protocol per step required")
    originals=[record["frozen"]["protocol"],*(f["protocol"] for f in record["source_protocols"].values())]
    ids={p["study_id"] for p in originals}
    systems={p[role]["source_system"] for p in originals for role in ni.op.STREAMS}
    protocols=[]
    first=ni.op._time(record["schedule"][0]["assignment"]["observed_at"])
    for frozen in adoption_protocols:
        protocol,spec=ni.op._replay(frozen)
        if (protocol["origin"]!="synthetic" or protocol["actors"]!=list(dataset.actors) or
                spec.behavior_variable!="adoption_state" or (spec.minimum,spec.maximum)!=(0,1)):
            raise ValueError("adoption source requires the declared synthetic roster and binary adoption scale")
        if (protocol["study_id"] in ids or
                any(protocol[role]["source_system"] in systems for role in ni.op.STREAMS)):
            raise ValueError("adoption protocols require distinct study and source systems")
        ids.add(protocol["study_id"])
        systems.update(protocol[role]["source_system"] for role in ni.op.STREAMS)
        if (len(protocol["waves"])!=len(record["schedule"]) or
                ni.op._time(protocol["registered_at"])>=first):
            raise ValueError("adoption protocols must be registered before the complete assignment schedule")
        protocols.append(protocol)
    for i,trial in enumerate(record["schedule"]):
        last=ni.op._time(trial["receipt"]["receipt_deadline"])
        for protocol in protocols:
            wave=protocol["waves"][i]
            if (wave["wave_id"]!=trial["trial_id"] or
                    not last<ni.op._time(wave["observed_at"])<=ni.op._time(wave["receipt_deadline"])):
                raise ValueError("adoption steps must align and strictly follow uptake and prior step closure")
            last=ni.op._time(wave["receipt_deadline"])
        end=(ni.op._time(record["schedule"][i+1]["assignment"]["observed_at"])
            if i+1<len(record["schedule"]) else ni.op._time(record["frozen"]["protocol"]["retention_until"]))
        if last>=end:
            raise ValueError("adoption steps must finish before the next trial or retention")
    models=[{"model_id":"seed_persistence","threshold":None}]+[
        {"model_id":f"ndlib_{i}","threshold":x} for i,x in enumerate(parent["thresholds"])]
    plan={"schema":PLAN,"profile":"SYNTHETIC_ADOPTION_FORECAST_ONLY",
        "diffusion_plan":deepcopy(parent),"diffusion_plan_hash":parent["plan_hash"],
        "record_plan_hash":record["plan_hash"],"baseline_hash":record["baseline_hash"],
        "adoption_protocols":deepcopy(adoption_protocols),"steps":steps,"models":models,
        "issuance_policy":"ACTUAL_COMPLETE_INITIAL_HEAD_BEFORE_ANY_CURRENT_TARGET",
        "initial_policy":"COMPLETE_BINARY_UPTAKE_EQUALS_SEPARATELY_MEASURED_INITIAL_STATE",
        "score_policy":"MATCHED_KNOWN_BINARY_CELLS_WITH_FULL_PLANNED_DENOMINATOR",
        "qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"]=_digest(plan)
    return plan,dataset,allocations


def freeze_propagation_observation_plan(path,diffusion_plan,*,sources,adoption_sources,adoption_protocols):
    record=_record_plan(diffusion_plan)
    roots,adoption=_roots(path,sources,adoption_sources,diffusion_plan["steps"])
    baseline,logging,_=ni._verify_record_design(path,record,require_current=True)
    plan,_,_=_prepare(diffusion_plan,baseline,logging,adoption_protocols)
    # Freeze all source identities and empty heads under their original
    # writer locks. No external registration-time attestation is implied.
    with ExitStack() as locks:
        for role in ni.RECORD_ROLES:
            root=locks.enter_context(_locked_store(roots[role]))
            ni._record_stream(root,record["source_protocols"][role],[],require_empty=True)
        for root,frozen in zip(adoption,adoption_protocols):
            root=locks.enter_context(_locked_store(root))
            ni._record_stream(root,frozen,[],require_empty=True)
    return plan


@contextmanager
def _load(path,plan,sources,adoption_sources,cursors,*,issuing):
    parent=plan["diffusion_plan"]
    record=_record_plan(parent)
    roots,adoption=_roots(path,sources,adoption_sources,plan["steps"])
    baseline,logging,draws=ni._verify_record_design(path,record,require_current=False)
    rebuilt,dataset,allocations=_prepare(parent,baseline,logging,plan["adoption_protocols"])
    if plan!=rebuilt:
        raise ValueError("propagation observation plan does not replay exactly")
    ni.op._fields(cursors,"assignment receipt adoption","propagation receipt prefixes")
    count=len(cursors["assignment"])
    expected=[count]+[count-1 if issuing else count]*plan["steps"]
    if (not 1<=count<=len(draws) or (not issuing and count not in record["analysis_trial_counts"]) or
            len(cursors["receipt"])!=count or type(cursors["adoption"]) is not list or
            [len(p) for p in cursors["adoption"]]!=expected):
        raise ValueError("exact registered propagation source prefixes required")
    with ExitStack() as locks:
        records={}
        for role in ("assignment","receipt"):
            root=locks.enter_context(_locked_store(roots[role]))
            records[role]=ni._record_stream(root,record["source_protocols"][role],cursors[role],
                require_current=issuing)
        records["adoption"]=[]
        for path,frozen,pins in zip(adoption,plan["adoption_protocols"],cursors["adoption"]):
            root=locks.enter_context(_locked_store(path))
            records["adoption"].append(ni._record_stream(root,frozen,pins,require_current=issuing))
        for i,row in enumerate(records["assignment"]):
            ni._recorded_allocation(row[0],draws[i])
        yield dataset,allocations,records


def _initial_status(allocations,received,initial):
    if any(x is None for x in received) or any(x is None for x in initial):
        return "INCOMPLETE_INITIAL_OR_UPTAKE"
    if received!=initial:
        return "INITIAL_DIFFERS_FROM_RECORDED_UPTAKE"
    if sum(z<<i for i,z in enumerate(initial)) not in allocations:
        return "INITIAL_OUTSIDE_REGISTERED_BUDGET"
    return "ELIGIBLE"


def _issuance_prefix(cursors,index):
    return {"assignment":deepcopy(cursors["assignment"][:index+1]),
        "receipt":deepcopy(cursors["receipt"][:index+1]),
        "adoption":[deepcopy(pins[:index+1 if step==0 else index])
            for step,pins in enumerate(cursors["adoption"])]}


def _make_forecasts(dataset,plan,records,indices,cursors):
    parent=plan["diffusion_plan"]
    candidates=parent["thresholds"]
    cases=[]
    for i in indices:
        initial=records["adoption"][0][i][0]
        seeds=tuple(actor for actor,value in zip(dataset.actors,initial) if value)
        cases.extend((seeds,threshold) for threshold in candidates)
    reports=diffusion._run_cases(dataset,parent,cases) if cases else []
    forecasts=[]
    for offset,i in enumerate(indices):
        initial=records["adoption"][0][i][0]
        models={"seed_persistence":[initial[:] for _ in range(plan["steps"])]}
        for j,report in enumerate(reports[offset*len(candidates):(offset+1)*len(candidates)]):
            models[f"ndlib_{j}"]=[[int(actor in row) for actor in dataset.actors]
                for row in report["adopted_by_step"][1:]]
        forecast={"schema":FORECAST,"plan_hash":plan["plan_hash"],"baseline_hash":plan["baseline_hash"],
            "trial_index":i,"trial_id":_record_plan(parent)["schedule"][i]["trial_id"],
            "issuance_cursors":_issuance_prefix(cursors,i),
            "initial_measurement_hash":_digest(records["adoption"][0][i]),
            "models":models,"individual_predictions_private":True,
            "issuance_time_externally_authenticated":False}
        forecast["forecast_hash"]=_digest(forecast)
        forecasts.append(forecast)
    return forecasts


def issue_propagation_forecast(path,plan,*,sources,adoption_sources,cursors):
    """Issue from actual current heads while every current target is absent.

    The caller owns the returned private immutable forecast artifact.
    No claim of independently authenticated wall-clock issuance is made.
    """
    with _load(path,plan,sources,adoption_sources,cursors,issuing=True) as (dataset,allocations,records):
        i=len(cursors["assignment"])-1
        status=_initial_status(allocations,records["receipt"][i][0],records["adoption"][0][i][0])
        if status!="ELIGIBLE":
            raise ValueError("propagation forecast initial state not eligible: "+status)
        return _make_forecasts(dataset,plan,records,[i],cursors)[0]


def _score(errors,scored,known,planned,missing_forecast):
    return {"planned_cells":planned,"known_outcome_cells":known,
        "missing_outcome_cells":planned-known,"missing_forecast_cells":missing_forecast,
        "scored_cells":scored,"error_count":errors,
        "known_cell_brier":ni._ratio(Fraction(errors,scored)) if scored else None,
        "complete_planned_brier":ni._ratio(Fraction(errors,planned)) if scored==planned else None,
        "planned_brier_completion_range":{"lower":ni._ratio(Fraction(errors,planned)),
            "upper":ni._ratio(Fraction(errors+planned-scored,planned))}}


def evaluate_propagation_forecasts(path,plan,*,sources,adoption_sources,cursors,forecasts):
    """Verify saved predictions, then score only their separately pinned targets."""
    with _load(path,plan,sources,adoption_sources,cursors,issuing=False) as (dataset,allocations,records):
        count=len(cursors["assignment"])
        if type(forecasts) is not list or len(forecasts)!=count:
            raise ValueError("one explicit saved forecast or missing slot per registered trial required")
        statuses=[_initial_status(allocations,records["receipt"][i][0],records["adoption"][0][i][0])
            for i in range(count)]
        issued=[i for i,f in enumerate(forecasts) if f is not None]
        if any(statuses[i]!="ELIGIBLE" for i in issued):
            raise ValueError("saved propagation forecast has ineligible initial state")
        expected=_make_forecasts(dataset,plan,records,issued,cursors)
        if any(forecasts[i]!=f for i,f in zip(issued,expected)):
            raise ValueError("saved propagation forecast does not replay exactly")
        n=len(dataset.actors)
        totals={}
        for model in plan["models"]:
            key=model["model_id"]
            horizons=[]
            for step in range(1,plan["steps"]+1):
                known=scored=errors=0
                for i in range(count):
                    target=records["adoption"][step][i][0]
                    known+=sum(y is not None for y in target)
                    if forecasts[i] is not None:
                        prediction=forecasts[i]["models"][key][step-1]
                        for y,p in zip(target,prediction):
                            if y is not None:
                                scored+=1
                                errors+=int(p!=y)
                horizons.append({"step":step,**_score(errors,scored,known,count*n,(count-len(issued))*n)})
            totals[key]={"horizons":horizons,"pooled":_score(
                sum(h["error_count"] for h in horizons),sum(h["scored_cells"] for h in horizons),
                sum(h["known_outcome_cells"] for h in horizons),count*n*plan["steps"],
                (count-len(issued))*n*plan["steps"])}
        result={"schema":REPORT,"profile":plan["profile"],"plan_hash":plan["plan_hash"],
            "baseline_hash":plan["baseline_hash"],"analysis_trial_count":count,
            "registered_trial_count":len(_record_plan(plan["diffusion_plan"])["schedule"]),
            "issued_forecast_count":len(issued),"missing_forecast_count":count-len(issued),
            "trial_bindings":[{"trial_id":_record_plan(plan["diffusion_plan"])["schedule"][i]["trial_id"],
                "initial_status":statuses[i],"forecast_hash":None if forecasts[i] is None else forecasts[i]["forecast_hash"],
                "measurement_cursors":{"assignment":deepcopy(cursors["assignment"][i]),
                    "receipt":deepcopy(cursors["receipt"][i]),
                    "adoption":[deepcopy(p[i]) for p in cursors["adoption"]]}} for i in range(count)],
            "scores":totals,"score_range_meaning":"FULL_PLANNED_BINARY_STATISTIC_COMPLETIONS_NOT_CAUSAL_BOUNDS",
            "model_selected":False,"task_score_records_used":False,"observed_transmissions_established":False,
            "independent_source_authority_verified":False,"issuance_time_externally_authenticated":False,
            "empirical_forecast_qualified":False,"empirical_causal_effect_identified":False,
            "individual_outcomes_exported":False,"qualification_status":"NOT_ESTABLISHED"}
        result["result_hash"]=_digest(result)
        return result
