"""Bounded synthetic study of the registered network monitoring policy.

Execute the same receipt, issuance, per-horizon score and monitor arithmetic
as the live consumer, but use a private stopped-store writer for longer
synthetic trajectories. No real observations or IPC capacity claim.
"""
from copy import deepcopy
from pathlib import Path
from random import Random
from statistics import mean
from tempfile import TemporaryDirectory

from . import network_horizon_forecast as nf
from . import observation_protocol as op
from . import observation_store as receipts
from . import observation_timeline as timeline
from . import relation_blocks as blocks
from .observation_changes import _cursor
from .semantic_llm import _digest

PLAN="sociolab.network-monitor-study-plan.v2"
REPORT="sociolab.network-monitor-study-report.v2"
CONDITIONS=("stationary","regime_change","observation_loss")
MAX_ACTORS=64
MAX_REPLICATES_PER_CONDITION=8


def freeze_network_monitor_study(plan,monitor,*,seeds,change_wave_index,
        baseline_flip_rate,regime_phases,missing_rows):
    protocol=nf._verify_plan(plan)
    nf._verify_monitor_plan(plan,monitor)
    n=len(protocol["actors"])
    if not 4<=n<=MAX_ACTORS:
        raise ValueError("synthetic monitor study requires 4 to 64 actors")
    if any(op._time(w["observed_at"])>=op._time(w["receipt_deadline"])
            for w in protocol["waves"]):
        raise ValueError("study needs distinct relation and behavior receipt instants")
    if (type(seeds) is not dict or set(seeds)!=set(CONDITIONS) or
            any(type(v) is not list or not 2<=len(v)<=MAX_REPLICATES_PER_CONDITION
                for v in seeds.values()) or len({len(v) for v in seeds.values()})!=1):
        raise ValueError("equal groups of 2 to 8 seeds for all three conditions required")
    ordered=[seed for condition in CONDITIONS for seed in seeds[condition]]
    if (any(type(seed) is not int or not 0<=seed<2**32 for seed in ordered) or
            len(set(ordered))!=len(ordered)):
        raise ValueError("distinct declared uint32 study seeds required")
    if type(baseline_flip_rate) not in (int,float) or not 0<baseline_flip_rate<1:
        raise ValueError("explicit baseline flip probability required")
    if type(missing_rows) is not int or not 1<=missing_rows<n:
        raise ValueError("explicit partial outgoing-row loss required")
    if type(change_wave_index) is not int:
        raise ValueError("integer change wave index required")
    # Each horizon needs at least one matured rolling window entirely before
    # the change and one entirely after it. Never use the changed regime as
    # part of the reference or call an unavailable preperiod a null result.
    first=monitor["reference_origins"]+monitor["rolling_origins"]-1
    last=len(plan["folds"])-monitor["rolling_origins"]
    for h in plan["horizons"]:
        pre_end=plan["folds"][first]["history_wave_count"]-1+h
        post_start=plan["folds"][last]["history_wave_count"]-1
        if not pre_end<change_wave_index<=post_start:
            raise ValueError("change must leave full pre- and post-change rolling windows at every horizon")
    _validate_regime_phases(regime_phases,baseline_flip_rate,
        len(protocol["waves"])-change_wave_index)
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "forecast_plan":deepcopy(plan),"monitor_plan":deepcopy(monitor),
        "seeds":{condition:seeds[condition][:] for condition in CONDITIONS},
        "change_wave_index":change_wave_index,"baseline_flip_rate":baseline_flip_rate,
        "regime_phases":deepcopy(regime_phases),"missing_rows":missing_rows,
        "generator":"PYTHON_RANDOM_MT19937_PAIRED_DIRECTION_FLIPS_SHARED_WAVE_SHOCK_V1",
        "initial_directed_edge_probability":.5,
        "wave_shock_policy":"UNIFORM_PLUS_MINUS_HALF_MIN_OF_P_AND_ONE_MINUS_P",
        "missingness_policy":"FIXED_SEED_SELECTED_OUTGOING_ROWS_UNKNOWN_FROM_CHANGE",
        "evaluation_unit":"ENTIRE_SYNTHETIC_NETWORK_TRAJECTORY",
        "delay_unit":"TARGET_WAVE_INDEX_MINUS_CHANGE_WAVE_INDEX",
        "threshold_selection":"NONE_REGISTERED_POLICY_ONLY",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _validate_regime_phases(phases,baseline,length):
    """One explicit destination-wave rate schedule; baseline return is allowed."""
    if type(phases) is not list or not 1<=len(phases)<=length:
        raise ValueError("nonempty registered regime phases required")
    ids={"prechange","boundary_crossing"}
    total=0
    for i,phase in enumerate(phases):
        op._fields(phase,"phase_id flip_rates","regime phase")
        name=phase["phase_id"]
        op._id(name,"regime phase ID")
        if name in ids:
            raise ValueError("distinct nonreserved regime phase IDs required")
        ids.add(name)
        rates=phase["flip_rates"]
        if (type(rates) is not list or not rates or
                any(type(p) not in (int,float) or not baseline<=p<1 for p in rates)):
            raise ValueError("phase rates must be explicit probabilities at or above baseline")
        if not (all(p==baseline for p in rates) or all(p>baseline for p in rates)):
            raise ValueError("split elevated and baseline-rate intervals into separate phases")
        if not i and rates[0]==baseline:
            raise ValueError("first change phase must start above baseline")
        total+=len(rates)
    if total!=length:
        raise ValueError("registered regime phases must cover every post-onset destination wave")


def _phase_ranges(study):
    """Half-open destination-wave intervals, including the initial baseline."""
    change=study["change_wave_index"]
    baseline=study["baseline_flip_rate"]
    rows=[{"phase_id":"prechange","start_wave_index":0,"stop_wave_index":change,
        "rate_kind":"BASELINE_RATE"}]
    start=change
    for phase in study["regime_phases"]:
        rates=phase["flip_rates"]
        stop=start+len(rates)
        rows.append({"phase_id":phase["phase_id"],"start_wave_index":start,
            "stop_wave_index":stop,"rate_kind":"BASELINE_RATE" if rates[0]==baseline else "ELEVATED_RATE"})
        start=stop
    return rows


def _verify(study):
    if type(study) is not dict or study.get("schema")!=PLAN:
        raise ValueError("invalid network monitor study")
    if study!=freeze_network_monitor_study(study["forecast_plan"],study["monitor_plan"],
            **{k:study[k] for k in ("seeds","change_wave_index","baseline_flip_rate",
                "regime_phases","missing_rows")}):
        raise ValueError("network monitor study does not replay exactly")


def _replicate_plans(study,condition,seed):
    template=study["forecast_plan"]
    protocol=deepcopy(template["frozen"]["protocol"])
    protocol["study_id"]=f"monitor-{condition}-{seed}"
    # Tokens are study-local, even if the template declared the same roster.
    protocol["actors"]=[f"p-{((seed<<16)+i):016x}" for i in range(len(protocol["actors"]))]
    frozen=op.freeze_observation_protocol(protocol)
    plan=nf.freeze_network_forecast_plan(frozen,
        initial_history_waves=template["initial_history_waves"],horizons=template["horizons"])
    settings=study["monitor_plan"]
    monitor=nf.freeze_network_monitor_plan(plan,reference_origins=settings["reference_origins"],
        rolling_origins=settings["rolling_origins"],**settings["thresholds"])
    return plan,monitor


def _generated_rows(study,condition,seed,n,waves):
    """Latent trajectory independent of forecast estimates and monitor signals."""
    rng=Random(seed)
    pairs=[(i,j) for i in range(n) for j in range(i+1,n)]
    edges={(i,j) for i in range(n) for j in range(n) if i!=j and rng.random()<.5}
    missing=set(Random(seed^0xA5A5A5A5).sample(range(n),study["missing_rows"]))
    change=study["change_wave_index"]
    rates=[p for phase in study["regime_phases"] for p in phase["flip_rates"]]
    for t in range(waves):
        if t:
            p=(rates[t-change] if condition=="regime_change" and t>=change
                else study["baseline_flip_rate"])
            shock=p+(rng.random()-.5)*min(p,1-p)
            for i,j in pairs:
                if rng.random()<shock:
                    # Reciprocal directions share a transition shock; the
                    # latent chain also depends on each previous endpoint.
                    edges.symmetric_difference_update(((i,j),(j,i)))
        lost=missing if condition=="observation_loss" and t>=study["change_wave_index"] else ()
        yield [{"known":blocks.known_runs(0 if i in lost else ((1<<n)-1)^(1<<i)),
            "positive":sorted(j for j in range(n) if i not in lost and (i,j) in edges)}
            for i in range(n)]


def _submit(writer,packet,at,rid):
    return writer.submit({"schema":receipts.REQUEST,"request_id":rid,"operation":"submit",
        "at":at,"packet":packet,"predecessor":None,"review_ref":None})


def _run_replication(study,condition,seed,path,*,on_deadline=None):
    plan,monitor=_replicate_plans(study,condition,seed)
    frozen=plan["frozen"]
    protocol,spec=op._replay(frozen)
    n=len(protocol["actors"])
    pins,selected,forecasts,scores,cache=[],{},{},{},{}
    receipts.initialize_observation_store(path,frozen)
    with receipts._writer_session(path,cache=timeline._TimelineCache()) as writer:
        for i,rows in enumerate(_generated_rows(study,condition,seed,n,len(protocol["waves"]))):
            wave=protocol["waves"][i]
            for kind,values,at in (
                    ("relation",rows,wave["observed_at"]),
                    ("behavior",[spec.minimum+j%(spec.maximum-spec.minimum+1)
                        for j in range(n)],wave["receipt_deadline"])):
                packet=op.observation_packet_template(frozen,stream=kind,wave_id=wave["wave_id"])
                packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*n,
                    measurements=values)
                _submit(writer,packet,at,f"{kind}-{i}")
            current=_cursor(writer.state["head"],frozen["protocol_hash"])
            pins.append(current)
            selected[i]=nf._network_point(writer.state,protocol,i,current)
            history={j:(point[0],point[2]) for j,point in selected.items()}
            forecasts,scores=nf._advance_network_forecasts(plan,pins,history,forecasts,scores,current)
            # Advance the same monitor at each actual deadline, including
            # warm-up. Its future windows cannot enter issuance.
            monitored=nf._monitor_report(plan,monitor,selected,scores,len(pins),cache)
            if on_deadline is not None:
                on_deadline(plan,pins,history,forecasts,scores,monitored)
    # Verify actual committed prefix after closing the writer.
    final=receipts.inspect_observation_store(path)
    if any(current[k]!=final[k] for k in ("sequence","protocol_hash","checkpoint_hash")):
        raise ValueError("synthetic replication final receipt does not replay")
    if len(forecasts)!=len(plan["folds"]) or len(scores)!=len(plan["folds"])*len(plan["horizons"]):
        raise ValueError("synthetic replication did not execute every scheduled forecast")
    return plan,monitor,monitored,final,forecasts


def _signals(comparison):
    signals=comparison["signals"]
    return {**{"coverage."+k:v for k,v in signals["coverage"].items()},
        **{"structure."+k:v for k,v in signals["observed_structure"].items()},
        **{"model."+name+"."+key:value for name,group in signals["models"].items()
            for key,value in group.items()},
        **{"relative."+k:v for k,v in signals["paired_relative_error_increase"].items()}}


def _period(rows):
    crossings=[row["target_wave_index"] for row in rows if row["status"]=="THRESHOLD_CROSSED"]
    unavailable=sum(row["status"]=="NOT_ESTIMABLE" for row in rows)
    return {"n_windows":len(rows),"n_unavailable_windows":unavailable,
        "status":"ALARM" if crossings else "NO_ALARM" if rows and not unavailable else "NOT_ESTIMABLE",
        "first_alarm_target_wave_index":min(crossings) if crossings else None}


def _replication(study,condition,seed,path):
    plan,monitor,report,final,forecasts=_run_replication(study,condition,seed,path)
    change=None if condition=="stationary" else study["change_wave_index"]
    horizons=[]
    start=monitor["reference_origins"]+monitor["rolling_origins"]-1
    for group in report["horizons"]:
        h=group["horizon"]
        series={}
        for index,comparison in enumerate(group["comparisons"],start):
            target=plan["folds"][index]["history_wave_count"]-1+h
            for key,signal in _signals(comparison).items():
                series.setdefault(key,[]).append({"target_wave_index":target,**deepcopy(signal)})
        signals={}
        for key,rows in series.items():
            pre=_period([row for row in rows if change is None or row["target_wave_index"]<change])
            post=None if change is None else _period([row for row in rows
                if row["target_wave_index"]>=change])
            delay=None if post is None or post["first_alarm_target_wave_index"] is None else (
                post["first_alarm_target_wave_index"]-change)
            signals[key]={"windows":rows,"prechange":pre,"postchange":post,
                "observed_postchange_delay_waves":delay}
        horizons.append({"horizon":h,"signals":signals})
    return {"condition":condition,"seed":seed,"forecast_plan_hash":plan["plan_hash"],
        "monitor_plan_hash":monitor["plan_hash"],"monitor_report_hash":report["result_hash"],
        "protocol_hash":plan["frozen"]["protocol_hash"],"final_checkpoint_hash":final["checkpoint_hash"],
        "committed_request_count":final["sequence"],"forecast_count":len(forecasts),
        "horizons":horizons}


def _aggregate_period(periods):
    n=len(periods)
    alarms=sum(row["status"]=="ALARM" for row in periods)
    no_alarm=sum(row["status"]=="NO_ALARM" for row in periods)
    unknown=n-alarms-no_alarm
    return {"n_planned":n,"n_alarm":alarms,"n_no_alarm":no_alarm,"n_not_estimable":unknown,
        "alarm_fraction_all_planned":alarms/n if not unknown else None,
        "alarm_fraction_bounds":[alarms/n,(alarms+unknown)/n]}


def _expected(condition,key):
    if condition=="stationary":
        return "NO_CHANGE"
    if condition=="regime_change":
        if key.startswith("structure.") or key=="model.persistence.brier_increase":
            return "TARGETED_CHANGE"
        if key.startswith("coverage."):
            return "UNCHANGED_OBSERVATION_COVERAGE"
    if condition=="observation_loss":
        if key.startswith("coverage.") and key!="coverage.issuance_coverage":
            return "TARGETED_COVERAGE_LOSS"
        if key=="coverage.issuance_coverage":
            return "UNCHANGED_ISSUANCE_COVERAGE"
    return "DESCRIPTIVE_ONLY"


def _summarize_condition(condition,rows):
    horizons=[]
    for index,group in enumerate(rows[0]["horizons"]):
        signals={}
        for key in group["signals"]:
            parts=[row["horizons"][index]["signals"][key] for row in rows]
            pre=_aggregate_period([p["prechange"] for p in parts])
            post=None if condition=="stationary" else _aggregate_period([p["postchange"] for p in parts])
            delays=[p["observed_postchange_delay_waves"] for p in parts
                if p["observed_postchange_delay_waves"] is not None]
            signals[key]={"interpretation":_expected(condition,key),
                "prechange_false_alarms":pre,"postchange_alarms":post,
                "delay_among_detected_only":None if not delays else
                    {"n_detected":len(delays),"minimum_waves":min(delays),
                        "maximum_waves":max(delays),"mean_waves":mean(delays)}}
        horizons.append({"horizon":group["horizon"],"signals":signals})
    return {"replicate_count":len(rows),"horizons":horizons}


def run_network_monitor_study(study):
    """Execute all frozen seeds/conditions; no input scores or threshold tuning."""
    _verify(study)
    rows=[]
    with TemporaryDirectory(prefix="sociolab-monitor-") as tmp:
        for condition in CONDITIONS:
            for seed in study["seeds"][condition]:
                rows.append(_replication(study,condition,seed,Path(tmp)/f"{condition}-{seed}"))
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "plan_hash":study["plan_hash"],"replicate_count":len(rows),"replicates":rows,
        "regime_phases":deepcopy(study["regime_phases"]),"phase_ranges":_phase_ranges(study),
        "postchange_period":"POST_ONSET_INCLUDES_BASELINE_RATE_RETURN_IF_REGISTERED",
        "conditions":{condition:_summarize_condition(condition,
            [row for row in rows if row["condition"]==condition]) for condition in CONDITIONS},
        "delay_unit":study["delay_unit"],"evaluation_unit":study["evaluation_unit"],
        "threshold_selection":"NONE_REGISTERED_POLICY_ONLY",
        "statistical_significance_established":False,"independence_attested":False,
        "empirical_accuracy_established":False,"automatic_model_update":False,
        "live_transport_capacity_established":False,"qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"]=_digest(result)
    return result
