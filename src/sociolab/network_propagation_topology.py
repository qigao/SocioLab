"""Receipt-bound pretrial topology inputs for rolling propagation research.

The graph is private, fixed within each forecast window, and never inferred
from later adoption measurements.
"""
from contextlib import ExitStack,contextmanager
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

from . import network_interference as ni
from . import network_policy_diffusion as diffusion
from . import network_propagation_observation as propagation
from .dataset import NetworkDataset
from .observation_alignment import _LiveObservationReader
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


LIVE_REPORT="sociolab.network-propagation-rolling-live.v2"
MONITOR_PLAN="sociolab.network-propagation-rolling-monitor-plan.v1"
MONITOR_REPORT="sociolab.network-propagation-rolling-monitor-report.v1"


def _live_points(reader,frozen,pins,stream):
    protocol,_=ni.op._replay(frozen)
    wanted=ni._selected_sequences(pins,len(protocol["waves"]),0)
    def capture(state,bound,i,cursor):
        wave=bound["waves"][i]
        return ni._capture_point(state,bound,wave,wave["receipt_deadline"],cursor)
    _,head=reader._read_points(wanted,pins,lambda state:protocol,capture,
        visit=lambda state:ni._check_record_state(state,frozen,stream))
    if reader._state["withdrawal"]:
        raise ValueError("R5 withdrawal requires governance review before rolling propagation")
    value_index=0 if stream=="relation" else 1
    return [(reader._selected[i][value_index],reader._selected[i][2])
        for i in range(len(pins))],head


def _merge_trial_scores(rows,selected,steps):
    """Combine existing exact sufficient bin counts, never rescore actors."""
    result={}
    for key in ("seed_persistence","fixed_topology","current_topology"):
        denominator=1 if key=="seed_persistence" else selected["probability_denominator"]
        def merge(items):
            bins=[[0,0] for _ in range(denominator+1)]
            for row in items:
                for bucket,observed in zip(bins,row["reliability"]):
                    bucket[0]+=observed["scored_cells"]
                    bucket[1]+=observed["positive_outcomes"]
            return propagation._score(bins,denominator,
                sum(r["known_outcome_cells"] for r in items),
                sum(r["planned_cells"] for r in items),
                sum(r["missing_forecast_cells"] for r in items))
        result[key]={"horizons":[{"step":i+1,**merge([r[key]["horizons"][i] for r in rows])}
            for i in range(steps)],"pooled":merge([r[key]["pooled"] for r in rows])}
    return result


def freeze_rolling_monitor_plan(plan,*,reference_trials,rolling_trials,brier_increase_bp,
        coverage_drop_bp,calibration_gap_increase_bp,gain_drop_bp):
    """Register descriptive whole-trial windows and exact basis-point gates."""
    parent=plan["propagation_plan"]
    available=len(propagation._record_plan(parent["diffusion_plan"])["schedule"])-parent["calibration_trial_count"]
    if (type(reference_trials) is not int or type(rolling_trials) is not int or
            min(reference_trials,rolling_trials)<2 or reference_trials+rolling_trials>available):
        raise ValueError("two or more trials per disjoint monitoring window required")
    thresholds={"brier_increase_bp":brier_increase_bp,"coverage_drop_bp":coverage_drop_bp,
        "calibration_gap_increase_bp":calibration_gap_increase_bp,"gain_drop_bp":gain_drop_bp}
    if any(type(v) is not int or not 1<=v<=10000 for v in thresholds.values()):
        raise ValueError("monitor thresholds require integer basis points in [1,10000]")
    result={"schema":MONITOR_PLAN,"profile":"SYNTHETIC_ROLLING_PROPAGATION_ONLY",
        "rolling_plan_hash":plan["plan_hash"],"reference_trials":reference_trials,
        "rolling_trials":rolling_trials,"thresholds":thresholds,
        "window_policy":"FIRST_HELD_OUT_TRIALS_VS_LATER_CONTIGUOUS_ROLLING_TRIALS",
        "error_policy":"ALL_TRIALS_AND_ALL_PLANNED_CELLS_REQUIRED",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify_rolling_monitor(plan,monitor):
    if monitor!=freeze_rolling_monitor_plan(plan,reference_trials=monitor["reference_trials"],
            rolling_trials=monitor["rolling_trials"],**monitor["thresholds"]):
        raise ValueError("rolling monitor plan does not replay exactly")


def _fraction(row):
    return None if row is None else Fraction(row["numerator"],row["denominator"])


def _monitor_window(plan,selected,scores,forecasts,snapshots,start,stop):
    """Aggregate cached complete-trial scores; never fit or rescore actors."""
    rows=[scores[i] for i in range(start,stop)]
    pooled=_merge_trial_scores(rows,selected,plan["propagation_plan"]["steps"])
    current=pooled["current_topology"]["pooled"]
    planned=current["planned_cells"]
    issued=sum(forecasts[i] is not None for i in range(start,stop))
    complete=sum(r["current_topology"]["pooled"]["scored_cells"]==
        r["current_topology"]["pooled"]["planned_cells"] for r in rows)
    full=complete==stop-start
    means={}
    for key in ("seed_persistence","fixed_topology","current_topology"):
        means[key]=ni._ratio(sum((_fraction(r[key]["pooled"]["complete_planned_brier"])
            for r in rows),Fraction(0))/len(rows)) if full else None
    gap=None
    gain=None
    if full:
        # Reliability gap is a descriptive weighted absolute bin gap,
        # not an independently validated probability calibration test.
        gap=sum((abs(_fraction(b["signed_calibration_gap"]))*b["scored_cells"]
            for b in current["reliability"] if b["scored_cells"]),Fraction(0))/planned
        gain=_fraction(means["fixed_topology"])-_fraction(means["current_topology"])
    return {"start_trial_index":start,"stop_trial_index_exclusive":stop,
        "trial_count":stop-start,"issued_trial_count":issued,"complete_trial_count":complete,
        "planned_cells":planned,"known_outcome_cells":current["known_outcome_cells"],
        "scored_cells":current["scored_cells"],
        "issuance_coverage":ni._ratio(Fraction(issued,stop-start)),
        "outcome_coverage":ni._ratio(Fraction(current["known_outcome_cells"],planned)),
        "score_coverage":ni._ratio(Fraction(current["scored_cells"],planned)),
        "mean_complete_trial_brier":means,"current_weighted_absolute_calibration_gap":ni._ratio(gap),
        "current_vs_fixed_mean_brier_gain":ni._ratio(gain),
        "evidence":[{"trial_id":snapshots[i]["trial_id"],
            "topology_snapshot_hash":snapshots[i]["snapshot_hash"],
            "forecast_hash":None if forecasts[i] is None else forecasts[i]["forecast_hash"],
            "score_hash":_digest(scores[i])} for i in range(start,stop)]}


def _monitor_signal(reference,rolling,threshold_bp,*,decrease=False):
    a,b=_fraction(reference),_fraction(rolling)
    delta=None if a is None or b is None else b-a
    return {"reference":reference,"rolling":rolling,"delta":ni._ratio(delta),
        "status":"NOT_ESTIMABLE" if delta is None else
            "THRESHOLD_CROSSED" if (-delta if decrease else delta)>=Fraction(threshold_bp,10000)
            else "WITHIN_THRESHOLD"}


def _compare_monitor_windows(reference,rolling,thresholds):
    coverage={key:_monitor_signal(reference[key],rolling[key],thresholds["coverage_drop_bp"],decrease=True)
        for key in ("issuance_coverage","outcome_coverage","score_coverage")}
    error={key:_monitor_signal(reference["mean_complete_trial_brier"][key],
        rolling["mean_complete_trial_brier"][key],thresholds["brier_increase_bp"])
        for key in ("seed_persistence","fixed_topology","current_topology")}
    gap=_monitor_signal(reference["current_weighted_absolute_calibration_gap"],
        rolling["current_weighted_absolute_calibration_gap"],thresholds["calibration_gap_increase_bp"])
    gain=_monitor_signal(reference["current_vs_fixed_mean_brier_gain"],
        rolling["current_vs_fixed_mean_brier_gain"],thresholds["gain_drop_bp"],decrease=True)
    complete=all(w["complete_trial_count"]==w["trial_count"] for w in (reference,rolling))
    if not complete:
        status="OBSERVATION_REVIEW"
    elif any(r["status"]=="THRESHOLD_CROSSED" for r in (error["current_topology"],gap,gain)):
        status="RECALIBRATION_REVIEW"
    else:
        status="WITHIN_THRESHOLDS"
    return {"coverage":coverage,"brier_increase":error,"calibration_gap_increase":gap,
        "relative_gain_drop":gain,"status":status,
        "automatic_model_update":False}


def _monitor_report(plan,monitor,selected,scores,forecasts,snapshots,matured,cache):
    start=plan["propagation_plan"]["calibration_trial_count"]
    boundary=start+monitor["reference_trials"]
    width=monitor["rolling_trials"]
    def window(a,b):
        key=(a,b)
        if key not in cache:
            cache[key]=_monitor_window(plan,selected,scores,forecasts,snapshots,a,b)
        return cache[key]
    reference=window(start,boundary) if matured>=boundary else None
    comparisons=[]
    for stop in range(boundary+width,matured+1):
        rolling=window(stop-width,stop)
        key=("comparison",stop)
        if key not in cache:
            cache[key]=_compare_monitor_windows(reference,rolling,monitor["thresholds"])
        comparisons.append({"rolling":rolling,"signals":cache[key]})
    result={"schema":MONITOR_REPORT,"profile":"SYNTHETIC_ROLLING_PROPAGATION_ONLY",
        "monitor_plan_hash":monitor["plan_hash"],"rolling_plan_hash":plan["plan_hash"],
        "matured_validation_trial_count":matured-start,
        "status":comparisons[-1]["signals"]["status"] if comparisons else "WARMUP",
        "reference":reference,"comparisons":comparisons,
        "thresholds":deepcopy(monitor["thresholds"]),
        "thresholds_are_statistical_tests":False,"automatic_model_update":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result


class RollingPropagationConsumer:
    """Caller-driven same-account live comparison after a closed calibration.

    Source services are sampled independently. There is no atomic multi-store
    timestamp, background worker, fallback to stopped reads or retroactive
    issuance. The caller pins each closed receipt and retains preassignment
    topology artifacts. Score a trial once all its target horizons close.
    """
    def __init__(self,path,plan,calibration,calibration_forecasts,*,sources,
            adoption_sources,topology_source,addresses,monitor_plan):
        _verify_rolling_monitor(plan,monitor_plan)
        self._monitor=deepcopy(monitor_plan)
        self._monitor_cache={}
        self._path=Path(path).absolute()
        self._plan=deepcopy(plan)
        self._calibration=deepcopy(calibration)
        self._calibration_forecasts=deepcopy(calibration_forecasts)
        parent=plan["propagation_plan"]
        self._record=propagation._record_plan(parent["diffusion_plan"])
        roots,adoption,topology=_roots(path,parent,sources,adoption_sources,topology_source)
        ni.op._fields(addresses,"assignment receipt adoption topology","live rolling source addresses")
        if type(addresses["adoption"]) is not list or len(addresses["adoption"])!=len(adoption):
            raise ValueError("one service address per adoption journal required")
        self._readers={role:_LiveObservationReader(roots[role],addresses[role])
            for role in ("assignment","receipt")}
        self._readers["topology"]=_LiveObservationReader(topology,addresses["topology"])
        self._adoption=[_LiveObservationReader(root,address)
            for root,address in zip(adoption,addresses["adoption"])]
        self._snapshots=[]
        self._selected=None
        self._forecasts={}
        self._scores={}
        self._looks={}
        self._failed=False

    def refresh(self,*,cursors,snapshots):
        if self._failed:
            raise ValueError("rolling consumer failed; a new consumer cannot recover missed issuance")
        try:
            return self._refresh(cursors,snapshots)
        except Exception:
            # A failed cross-source sample must not publish partial scores.
            # The instance is terminal: no guessed recovery or fallback.
            self._failed=True
            self._forecasts.clear()
            self._scores.clear()
            self._looks.clear()
            self._monitor_cache.clear()
            self._snapshots.clear()
            self._readers.clear()
            self._adoption.clear()
            self._calibration_forecasts.clear()
            self._calibration=None
            self._selected=None
            raise

    def _refresh(self,cursors,snapshots):
        plan=self._plan
        parent=plan["propagation_plan"]
        start=parent["calibration_trial_count"]
        steps=parent["steps"]
        ni.op._fields(cursors,"assignment receipt adoption","live rolling receipt prefixes")
        count=len(cursors["assignment"])
        lengths=[len(p) for p in cursors["adoption"]]
        if (not start<=count<=len(self._record["schedule"]) or len(cursors["receipt"])!=count or
                len(lengths)!=steps+1 or lengths[0]!=count or
                any(not count-1<=k<=count or k<start for k in lengths) or
                lengths!=sorted(lengths,reverse=True) or len(snapshots)!=count):
            raise ValueError("live rolling requires aligned closed input and consecutive target prefixes")
        if snapshots[:len(self._snapshots)]!=self._snapshots:
            raise ValueError("previously pinned rolling topology snapshots cannot change")
        baseline,allocations,draws=ni._verify_record_design(self._path,self._record,require_current=False)
        rebuilt,dataset=_prepare(parent,baseline,allocations,plan["topology_protocol"])
        if rebuilt!=plan:
            raise ValueError("rolling topology plan does not replay exactly")
        records={}
        samples=[]
        def sample(reader,frozen,pins,stream):
            rows,head=_live_points(reader,frozen,pins,stream)
            samples.append((reader,head,pins))
            return rows
        for role in ("assignment","receipt"):
            records[role]=sample(self._readers[role],self._record["source_protocols"][role],
                cursors[role],"behavior")
        records["adoption"]=[sample(reader,frozen,pins,"behavior")
            for reader,frozen,pins in zip(self._adoption,parent["adoption_protocols"],cursors["adoption"])]
        pins=[s["topology_cursor"] for s in snapshots]
        rows=sample(self._readers["topology"],plan["topology_protocol"],pins,"relation")
        if snapshots!=_snapshots(plan,dataset,rows,pins,cursors["assignment"][:-1]):
            raise ValueError("rolling topology snapshots do not replay exactly")
        for i,row in enumerate(records["assignment"]):
            ni._recorded_allocation(row[0],draws[i])
        if self._selected is None:
            prefix={"assignment":cursors["assignment"][:start],"receipt":cursors["receipt"][:start],
                "adoption":[p[:start] for p in cursors["adoption"]]}
            statuses=propagation._verified_forecasts(dataset,allocations,parent,records,prefix,
                self._calibration_forecasts)
            if self._calibration!=propagation._calibration(dataset,parent,records,prefix,
                    self._calibration_forecasts,statuses):
                raise ValueError("propagation calibration artifact does not replay exactly")
            selected=self._calibration["selected_model"]
            if selected is None or selected["model_id"]=="seed_persistence":
                raise ValueError("rolling comparison requires a frozen propagation candidate")
            self._selected=deepcopy(selected)
        selected=self._selected
        self._snapshots=deepcopy(snapshots)
        # Current origin is the sole possible issuance. Every earlier
        # unissued trial is permanently missed, not a late reconstruction.
        origin=count-1
        for i in range(start,origin):
            self._forecasts.setdefault(i,None)
        if origin>=start and origin not in self._forecasts:
            if lengths[1:]!=[count-1]*steps:
                self._forecasts[origin]=None
            elif all(head==(p[-1] if p else None) for _,head,p in samples):
                status=_eligibility(allocations,records,snapshots,origin)
                if status!="ELIGIBLE":
                    self._forecasts[origin]=None
                else:
                    forecast=_make_pair(dataset,plan,self._calibration,records,cursors,snapshots,origin,selected)
                    # Reject a changed vector during model execution; this
                    # is a sampled-head check, not a distributed transaction.
                    if any(reader._sample_head()[1]!=head for reader,head,_ in samples):
                        raise ValueError("rolling issuance source head advanced during prediction")
                    self._forecasts[origin]=forecast
        matured=min(lengths)
        for i in range(start,matured):
            self._forecasts.setdefault(i,None)
            if i not in self._scores:
                self._scores[i]=_score_pairs(dataset,parent,records,[self._forecasts[i]],i,i+1,selected)
        for look in parent["validation_trial_counts"]:
            if look>matured or look in self._looks:
                continue
            prefix={"assignment":cursors["assignment"][:look],"receipt":cursors["receipt"][:look],
                "adoption":[p[:look] for p in cursors["adoption"]]}
            forecasts=[self._forecasts[i] for i in range(start,look)]
            statuses=[_eligibility(allocations,records,snapshots,i) for i in range(start,look)]
            scores=_merge_trial_scores([self._scores[i] for i in range(start,look)],selected,steps)
            self._looks[look]=_rolling_report(plan,self._calibration,prefix,snapshots[:look],
                forecasts,statuses,selected,scores)
        monitoring=_monitor_report(plan,self._monitor,selected,self._scores,self._forecasts,
            snapshots,matured,self._monitor_cache)
        result={"schema":LIVE_REPORT,"profile":"SYNTHETIC_LIVE_ROLLING_PROPAGATION_ONLY",
            "plan_hash":plan["plan_hash"],"calibration_hash":self._calibration["calibration_hash"],
            "selected_model_id":selected["model_id"],
            "sampled_heads":[head for _,head,_ in samples],
            "pinned_trial_count":count,"matured_validation_trial_count":matured-start,
            "trials":[{"trial_id":self._record["schedule"][i]["trial_id"],
                "status":"ISSUED" if self._forecasts.get(i) is not None else
                    "MISSED_OR_INELIGIBLE" if i in self._forecasts else "PENDING",
                "forecast_hash":None if self._forecasts.get(i) is None else self._forecasts[i]["forecast_hash"],
                "scored":i in self._scores} for i in range(start,count)],
            "registered_looks":[self._looks[k] for k in parent["validation_trial_counts"] if k in self._looks],
            "monitoring":monitoring,
            "multi_source_atomic_sample":False,"individual_outcomes_exported":False,
            "empirical_forecast_qualified":False,"qualification_status":"NOT_ESTABLISHED"}
        result["result_hash"]=_digest(result)
        return deepcopy(result)
