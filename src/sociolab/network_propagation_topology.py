"""Receipt-bound pretrial topology inputs for rolling propagation research.

The graph is private, fixed within each forecast window, and never inferred
from later adoption measurements.
"""
from contextlib import ExitStack,contextmanager
from copy import deepcopy
from pathlib import Path

from . import network_interference as ni
from . import network_policy_diffusion as diffusion
from . import network_propagation_observation as propagation
from .dataset import NetworkDataset
from .semantic_llm import _digest
from .tracking_store import _locked_store

PLAN="sociolab.network-propagation-topology-plan.v2"
SNAPSHOT="sociolab.network-propagation-topology-snapshot.v1"
FORECAST="sociolab.network-propagation-rolling-forecast.v1"
REPORT="sociolab.network-propagation-rolling-validation.v1"


def _prepare(parent,baseline,logging,topology_protocol):
    rebuilt,dataset,_=propagation._prepare(parent["diffusion_plan"],baseline,logging,parent["adoption_protocols"])
    if rebuilt!=parent:
        raise ValueError("propagation observation plan does not replay exactly")
    record=propagation._record_plan(parent["diffusion_plan"])
    protocol,_=ni.op._replay(topology_protocol)
    originals=[record["frozen"]["protocol"],*(p["protocol"] for p in record["source_protocols"].values()),
        *(p["protocol"] for p in parent["adoption_protocols"])]
    systems={p[k]["source_system"] for p in originals for k in ni.op.STREAMS}
    if (protocol["origin"]!="synthetic" or protocol["actors"]!=list(dataset.actors) or
            protocol["study_id"] in {p["study_id"] for p in originals} or
            any(protocol[k]["source_system"] in systems for k in ni.op.STREAMS)):
        raise ValueError("topology requires a distinct synthetic relation source and identical actor order")
    if len(protocol["waves"])!=len(record["schedule"]):
        raise ValueError("one pretrial topology window per registered trial required")
    first=ni.op._time(protocol["waves"][0]["observed_at"])
    if ni.op._time(protocol["registered_at"])>=first:
        raise ValueError("topology protocol must precede the first topology window")
    last=ni.op._time(baseline[2]["observation_as_of"])
    for i,(wave,trial) in enumerate(zip(protocol["waves"],record["schedule"])):
        if (wave["wave_id"]!=trial["trial_id"] or
                not last<ni.op._time(wave["observed_at"])<=ni.op._time(wave["receipt_deadline"])<
                    ni.op._time(trial["assignment"]["observed_at"])):
            raise ValueError("topology must close between the previous trial and current assignment")
        last=max(ni.op._time(trial["outcome"]["receipt_deadline"]),
            ni.op._time(parent["adoption_protocols"][-1]["protocol"]["waves"][i]["receipt_deadline"]))
    result={"schema":PLAN,"profile":"SYNTHETIC_ROLLING_PROPAGATION_ONLY",
        "propagation_plan":deepcopy(parent),"propagation_plan_hash":parent["plan_hash"],
        "topology_protocol":deepcopy(topology_protocol),
        "orientation":parent["diffusion_plan"]["orientation"],
        "topology_policy":"COMPLETE_PREASSIGNMENT_FIXED_ROSTER_DIRECTED_ENDPOINT_PER_TRIAL",
        "within_forecast_window":"FIXED_AT_PRETRIAL_OBSERVATION",
        "comparison_policy":"FROZEN_CALIBRATION_WINNER_CURRENT_VERSUS_FIXED_BASELINE_AND_PERSISTENCE",
        "validation_policy":"REGISTERED_LATER_TRIALS_MATCHED_ISSUED_KNOWN_CELLS_FULL_PLANNED_DENOMINATOR",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result,dataset


def _roots(path,parent,sources,adoption_sources,topology_source):
    roots,adoption=propagation._roots(path,sources,adoption_sources,parent["steps"])
    topology=Path(topology_source).absolute()
    resolved=topology.resolve()
    for other in [Path(path).resolve(),*(p.resolve() for p in roots.values()),*(p.resolve() for p in adoption)]:
        if resolved.is_relative_to(other) or other.is_relative_to(resolved):
            raise ValueError("topology and propagation stores must be disjoint")
    return roots,adoption,topology


def freeze_rolling_topology_plan(path,parent,*,sources,adoption_sources,topology_source,topology_protocol):
    roots,adoption,topology=_roots(path,parent,sources,adoption_sources,topology_source)
    record=propagation._record_plan(parent["diffusion_plan"])
    baseline,logging,_=ni._verify_record_design(path,record,require_current=True)
    plan,_=_prepare(parent,baseline,logging,topology_protocol)
    with ExitStack() as locks:
        for role in ni.RECORD_ROLES:
            root=locks.enter_context(_locked_store(roots[role]))
            ni._record_stream(root,record["source_protocols"][role],[],require_empty=True)
        for root,frozen in zip(adoption,parent["adoption_protocols"]):
            root=locks.enter_context(_locked_store(root))
            ni._record_stream(root,frozen,[],require_empty=True)
        root=locks.enter_context(_locked_store(topology))
        ni._record_stream(root,topology_protocol,[],require_empty=True,stream="relation")
    return plan


def _capture(path,plan,sources,adoption_sources,topology_source,cursors,assignment_prefix,*,require_current):
    parent=plan["propagation_plan"]
    roots,_,topology=_roots(path,parent,sources,adoption_sources,topology_source)
    record=propagation._record_plan(parent["diffusion_plan"])
    baseline,logging,draws=ni._verify_record_design(path,record,require_current=False)
    rebuilt,base_dataset=_prepare(parent,baseline,logging,plan["topology_protocol"])
    if rebuilt!=plan:
        raise ValueError("rolling topology plan does not replay exactly")
    if type(cursors) is not list or not 1<=len(cursors)<=len(record["schedule"]):
        raise ValueError("nonempty exact registered topology prefix required")
    if type(assignment_prefix) is not list or len(assignment_prefix)!=len(cursors)-1:
        raise ValueError("exact assignment prefix preceding the current topology required")
    with ExitStack() as locks:
        assignment=locks.enter_context(_locked_store(roots["assignment"]))
        prior=ni._record_stream(assignment,record["source_protocols"]["assignment"],assignment_prefix,
            require_current=require_current)
        for i,row in enumerate(prior):
            ni._recorded_allocation(row[0],draws[i])
        root=locks.enter_context(_locked_store(topology))
        rows=ni._record_stream(root,plan["topology_protocol"],cursors,
            require_current=require_current,stream="relation")
    return _snapshots(plan,base_dataset,rows,cursors,assignment_prefix)


def _snapshots(plan,base_dataset,rows,cursors,assignment_prefix):
    record=propagation._record_plan(plan["propagation_plan"]["diffusion_plan"])
    snapshots=[]
    n=len(base_dataset.actors)
    full=(1<<n)-1
    previous=None
    for i,(relation,meta) in enumerate(rows):
        known=sum(k.bit_count() for k,_ in relation.masks)
        complete=all(k==(full^(1<<j)) for j,(k,_) in enumerate(relation.masks))
        dataset=None
        added=removed=None
        if complete:
            dataset=diffusion._opportunity_dataset(base_dataset.actors,
                tuple(p for _,p in relation.masks),relation.source_revision,relation.time_index)
            if previous is not None:
                added=len(set(dataset.edges)-set(previous.edges))
                removed=len(set(previous.edges)-set(dataset.edges))
        snapshot={"schema":SNAPSHOT,"plan_hash":plan["plan_hash"],
            "trial_id":record["schedule"][i]["trial_id"],"topology_cursor":deepcopy(cursors[i]),
            "preceding_assignment_cursor":deepcopy(assignment_prefix[i-1]) if i else None,
            "status":"COMPLETE" if complete else "INCOMPLETE_TOPOLOGY",
            "known_dyads":known,"planned_dyads":n*(n-1),
            "dataset":None if dataset is None else dataset.to_dict(),
            "dataset_hash":None if dataset is None else dataset.content_hash,
            "adjacent_edge_additions":added,"adjacent_edge_removals":removed,
            "private_topology":True,"external_timestamp_attested":False}
        snapshot["snapshot_hash"]=_digest(snapshot)
        snapshots.append(snapshot)
        previous=dataset
    return snapshots


def capture_rolling_topology(path,plan,*,sources,adoption_sources,topology_source,cursors,assignment_prefix):
    """Capture the current topology before the assignment source advances."""
    return _capture(path,plan,sources,adoption_sources,topology_source,cursors,assignment_prefix,require_current=True)


def replay_rolling_topology(path,plan,*,sources,adoption_sources,topology_source,cursors,assignment_prefix):
    """Rebuild historical topology inputs while enforcing sticky withdrawal."""
    return _capture(path,plan,sources,adoption_sources,topology_source,cursors,assignment_prefix,require_current=False)


@contextmanager
def _load_rolling(path,plan,calibration,calibration_forecasts,*,sources,adoption_sources,
        topology_source,cursors,snapshots,issuing):
    parent=plan["propagation_plan"]
    _,_,topology=_roots(path,parent,sources,adoption_sources,topology_source)
    record=propagation._record_plan(parent["diffusion_plan"])
    baseline,logging,_=ni._verify_record_design(path,record,require_current=False)
    rebuilt,_=_prepare(parent,baseline,logging,plan["topology_protocol"])
    if rebuilt!=plan:
        raise ValueError("rolling topology plan does not replay exactly")
    start=parent["calibration_trial_count"]
    count=len(cursors["assignment"])
    if count<=start:
        raise ValueError("rolling forecast requires a post-calibration trial")
    if type(snapshots) is not list or len(snapshots)!=count:
        raise ValueError("one retained topology snapshot per trial in the prefix required")
    with propagation._load(path,parent,sources,adoption_sources,cursors,issuing=issuing) as (
            dataset,allocations,records):
        # The original assignment/uptake/target locks are already held.
        # Keep the relation lock through reconstruction, issuance and scoring.
        with _locked_store(topology) as root:
            pins=[s["topology_cursor"] for s in snapshots]
            rows=ni._record_stream(root,plan["topology_protocol"],pins,
                require_current=issuing,stream="relation")
            expected=_snapshots(plan,dataset,rows,pins,cursors["assignment"][:-1])
            if snapshots!=expected:
                raise ValueError("rolling topology snapshots do not replay exactly")
            prefix={"assignment":cursors["assignment"][:start],"receipt":cursors["receipt"][:start],
                "adoption":[p[:start] for p in cursors["adoption"]]}
            statuses=propagation._verified_forecasts(dataset,allocations,parent,records,prefix,
                calibration_forecasts)
            if calibration!=propagation._calibration(dataset,parent,records,prefix,calibration_forecasts,statuses):
                raise ValueError("propagation calibration artifact does not replay exactly")
            selected=calibration["selected_model"]
            if selected is None or selected["model_id"]=="seed_persistence":
                raise ValueError("rolling comparison requires a frozen propagation candidate")
            yield dataset,allocations,records,selected


def _eligibility(allocations,records,snapshots,index):
    if snapshots[index]["status"]!="COMPLETE":
        return "INCOMPLETE_TOPOLOGY"
    return propagation._initial_status(allocations,records["receipt"][index][0],
        records["adoption"][0][index][0])


def _make_pair(dataset,plan,calibration,records,cursors,snapshots,index,selected):
    parent=plan["propagation_plan"]
    current=NetworkDataset.from_mapping(snapshots[index]["dataset"])
    fixed=propagation._make_forecasts(dataset,parent,records,[index],cursors)[0]
    rolling=propagation._make_forecasts(current,parent,records,[index],cursors)[0]
    key=selected["model_id"]
    forecast={"schema":FORECAST,"plan_hash":plan["plan_hash"],
        "calibration_hash":calibration["calibration_hash"],"selected_model_id":key,
        "trial_index":index,"trial_id":snapshots[index]["trial_id"],
        "topology_snapshot_hash":snapshots[index]["snapshot_hash"],
        "fixed_dataset_hash":dataset.content_hash,"current_dataset_hash":current.content_hash,
        "issuance_cursors":fixed["issuance_cursors"],
        "initial_measurement_hash":fixed["initial_measurement_hash"],
        "models":{"seed_persistence":fixed["models"]["seed_persistence"],
            "fixed_topology":fixed["models"][key],"current_topology":rolling["models"][key]},
        "probability_denominator":selected["probability_denominator"],
        "private_forecast":True,"external_timestamp_attested":False}
    forecast["forecast_hash"]=_digest(forecast)
    return forecast


def issue_rolling_propagation_forecast(path,plan,calibration,calibration_forecasts,*,sources,
        adoption_sources,topology_source,cursors,snapshots):
    """Issue paired forecasts at actual current source heads before current targets."""
    with _load_rolling(path,plan,calibration,calibration_forecasts,sources=sources,
            adoption_sources=adoption_sources,topology_source=topology_source,cursors=cursors,
            snapshots=snapshots,issuing=True) as (dataset,allocations,records,selected):
        index=len(cursors["assignment"])-1
        status=_eligibility(allocations,records,snapshots,index)
        if status!="ELIGIBLE":
            raise ValueError("rolling forecast not eligible: "+status)
        return _make_pair(dataset,plan,calibration,records,cursors,snapshots,index,selected)


def validate_rolling_propagation(path,plan,calibration,calibration_forecasts,*,sources,
        adoption_sources,topology_source,cursors,snapshots,forecasts):
    """Score only retained pairs on later registered independent trial targets."""
    parent=plan["propagation_plan"]
    start=parent["calibration_trial_count"]
    count=len(cursors["assignment"])
    if count not in parent["validation_trial_counts"]:
        raise ValueError("rolling evaluation requires a registered validation look")
    if type(forecasts) is not list or len(forecasts)!=count-start:
        raise ValueError("one retained rolling forecast or explicit missing slot per validation trial required")
    with _load_rolling(path,plan,calibration,calibration_forecasts,sources=sources,
            adoption_sources=adoption_sources,topology_source=topology_source,cursors=cursors,
            snapshots=snapshots,issuing=False) as (dataset,allocations,records,selected):
        statuses=[_eligibility(allocations,records,snapshots,i) for i in range(start,count)]
        for i,(forecast,status) in enumerate(zip(forecasts,statuses),start):
            if forecast is None:
                continue
            if status!="ELIGIBLE":
                raise ValueError("saved rolling forecast has ineligible inputs")
            if forecast!=_make_pair(dataset,plan,calibration,records,cursors,snapshots,i,selected):
                raise ValueError("saved rolling forecast does not replay exactly")
        scores=_score_pairs(dataset,parent,records,forecasts,start,count,selected)
        return _rolling_report(plan,calibration,cursors,snapshots,forecasts,statuses,selected,scores)


def _score_pairs(dataset,parent,records,forecasts,start,count,selected):
    keys=["seed_persistence","fixed_topology","current_topology"]
    score_plan={"steps":parent["steps"],"models":[{"model_id":k,
        "probability_denominator":1 if k=="seed_persistence" else selected["probability_denominator"]}
        for k in keys]}
    return propagation._score_window(dataset,score_plan,records,[None]*start+forecasts,start,count,keys)


def _rolling_report(plan,calibration,cursors,snapshots,forecasts,statuses,selected,scores):
    parent=plan["propagation_plan"]
    start=parent["calibration_trial_count"]
    count=len(cursors["assignment"])
    keys=["seed_persistence","fixed_topology","current_topology"]
    gains={}
    current=scores["current_topology"]
    for key in keys[:2]:
        other=scores[key]
        gains[key]={"horizons":[{"step":step+1,**propagation._paired_gain(a,b)}
            for step,(a,b) in enumerate(zip(other["horizons"],current["horizons"]))],
            "pooled":propagation._paired_gain(other["pooled"],current["pooled"])}
    pooled=gains["fixed_topology"]["pooled"]
    if pooled["scored_cells"]!=pooled["planned_cells"]:
        status="INCOMPLETE_VALIDATION"
    elif propagation._loss_sum(scores["fixed_topology"]["pooled"])>propagation._loss_sum(current["pooled"]):
        status="SYNTHETIC_TOPOLOGY_IMPROVEMENT"
    else:
        status="NO_TOPOLOGY_IMPROVEMENT"
    result={"schema":REPORT,"profile":"SYNTHETIC_ROLLING_PROPAGATION_ONLY",
        "plan_hash":plan["plan_hash"],"calibration_hash":calibration["calibration_hash"],
        "selected_model_id":selected["model_id"],"calibration_trial_count":start,
        "validation_trial_count":count-start,"validation_status":status,
        "trial_bindings":[{"trial_id":snapshots[i]["trial_id"],"input_status":statuses[i-start],
            "topology_snapshot_hash":snapshots[i]["snapshot_hash"],
            "topology_cursor":deepcopy(snapshots[i]["topology_cursor"]),
            "forecast_hash":None if forecasts[i-start] is None else forecasts[i-start]["forecast_hash"],
            "measurement_cursors":{"assignment":deepcopy(cursors["assignment"][i]),
                "receipt":deepcopy(cursors["receipt"][i]),
                "adoption":[deepcopy(p[i]) for p in cursors["adoption"]]}}
            for i in range(start,count)],
        "scores":scores,"paired_brier_gain":gains,
        "gain_range_meaning":"CONSERVATIVE_PLANNED_PAIRED_LOSS_COMPLETIONS_NOT_CONFIDENCE_OR_CAUSAL_BOUNDS",
        "model_reselected":False,"within_window_topology_updated":False,
        "external_timestamp_attested":False,"individual_outcomes_exported":False,
        "empirical_forecast_qualified":False,"empirical_causal_effect_identified":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
