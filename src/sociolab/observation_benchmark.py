"""Repeatable native synthetic workload benchmark for the observation engine.

Run with python -m sociolab.observation_benchmark. Instrument actual calls
only for this single-process benchmark. Timings are inclusive and overlap.
"""
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import wraps
from importlib.metadata import version
import argparse
import io
import json
import os
from pathlib import Path
import platform
import resource
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter_ns
from unittest.mock import patch

from . import observation_protocol as op
from . import observation_store as store
from . import observation_stream as stream
from . import observation_journal_bridge as bridge
from . import observation_checkpoint as checkpoint
from . import observation_changes as changes
from . import observation_timeline as timeline
from . import observation_analysis as analysis
from . import snapshots, network_tracking, events
from . import relation_blocks as blocks
from .semantic_llm import _digest

SCHEMA="sociolab.observation-scaling-benchmark.v4"
# Fully observed and sparse partial-coverage workloads are distinct.
CASES={
    "baseline":(4,4,"sparse",0,0),
    "actor-12":(12,4,"sparse",0,0),
    "actor-20":(20,4,"sparse",0,0),
    "dense-12":(12,4,"dense",0,0),
    "wave-8":(8,8,"sparse",0,0),
    "receipt-history":(4,4,"sparse",32,16),
    "actor-50":(50,4,"sparse",0,0),
    "actor-100":(100,4,"sparse",0,0),
    "actor-250":(250,4,"sparse",0,0),
    "actor-1000":(1000,4,"sparse",0,0),
    "actor-1000-partial":(1000,4,"sparse-partial",0,0),
    "actor-1000-two-edge":(1000,4,"sparse-two",0,0),
}
BASE=datetime(2027,1,1,tzinfo=timezone.utc)
TAIL=3


def _at(days=0,seconds=0):
    return (BASE+timedelta(days=days,seconds=seconds)).isoformat().replace("+00:00","Z")


def _request(rid,operation,at,packet=None,predecessor=None):
    return {"schema":store.REQUEST,"request_id":rid,"operation":operation,"at":at,
        "packet":deepcopy(packet),"predecessor":predecessor,
        "review_ref":"synthetic-review:benchmark" if predecessor is not None else None}


def _workload(case):
    n,waves,density,revisions,advances=CASES[case]
    actors=[f"p-{i+1:016x}" for i in range(n)]
    protocol={"schema":op.PROTOCOL,"study_id":"benchmark-"+case,"origin":"synthetic",
        "source_reference":None,"registered_at":_at(),"actors":actors,
        "population_definition":"Invented fixed cohort for a native performance workload.",
        "purpose":"Compare deterministic synthetic receipt and graph workloads.",
        "authorization":{"status":"SYNTHETIC_ONLY","decision_ref":"synthetic:benchmark",
            "decision_at":_at(),"scope":"VOLUNTARY_ADULT_NON_SENSITIVE_TASK_RESEARCH"},
        "retention_until":_at(90),
        "relation":{"source_system":"relation-form","instrument_revision":"v1",
            "definition":"Invented directed collaboration measurement."},
        "behavior":{"source_system":"behavior-form","instrument_revision":"v1",
            "definition":"Invented ordinal measurement.",
            "specification":{"schema":"sociolab.coevolution.v1",
                "profile":"directed-selection-similarity-v1",
                "behavior":{"variable":"task_level","minimum":1,"maximum":5,
                    "measurement_reference":"synthetic:benchmark-rubric"},
                "research_question":"Synthetic workload only."}},
        "waves":[{"wave_id":f"w{i}","time_index":i,"observed_at":_at(7*(i+1)),
            "receipt_deadline":_at(7*(i+1),7200)} for i in range(waves)]}
    frozen=op.freeze_observation_protocol(protocol)
    requests=[]
    for i,wave in enumerate(protocol["waves"]):
        day=7*(i+1)
        relation=op.observation_packet_template(frozen,stream="relation",wave_id=wave["wave_id"])
        relation["actor_status"]=["PRESENT"]*n
        relation["source_revision"]=f"relation-{i}"
        degree=n//2 if density=="dense" else 2 if density=="sparse-two" else 1
        # Ensure every row has exactly the declared number of off-diagonal
        # edges even when the rotating offset wraps across the diagonal.
        if density=="sparse-partial":
            # Three rotating measured targets, with the middle one positive.
            # Every other off-diagonal dyad is unknown, not absent.
            observed_offsets=(i+1,i+2,i+3)
            relation["measurements"]=[{"known":blocks.known_runs(sum(
                1<<((a+offset)%n) for offset in observed_offsets)),
                "positive":[(a+i+2)%n]} for a in range(n)]
        else:
            offsets=[x for x in ((i+j)%n for j in range(1,n+1)) if x][:degree]
            universe=(1<<n)-1
            relation["measurements"]=[{"known":blocks.known_runs(universe ^ (1<<a)),
                "positive":sorted((a+offset)%n for offset in offsets)} for a in range(n)]
        received=_at(day,3600)
        requests.append(_request(f"relation-{i}","submit",received,relation))
        if i==0:
            for j in range(revisions):
                predecessor=_digest({**relation,"received_at":received})
                relation=deepcopy(relation)
                relation["source_revision"]=f"relation-0-revision-{j}"
                positives=set(relation["measurements"][0]["positive"])
                positives.symmetric_difference_update({1})
                relation["measurements"][0]["positive"]=sorted(positives)
                received=_at(day,3601+j)
                requests.append(_request(f"revision-{j}","revise",received,relation,predecessor))
        behavior=op.observation_packet_template(frozen,stream="behavior",wave_id=wave["wave_id"])
        behavior["actor_status"]=["PRESENT"]*n
        behavior["source_revision"]=f"behavior-{i}"
        behavior["measurements"]=[1+(a+i)%5 for a in range(n)]
        requests.append(_request(f"behavior-{i}","submit",_at(day,3660),behavior))
        requests.append(_request(f"close-{i}","advance",_at(day,7200)))
    last_day=7*waves
    for i in range(advances):
        requests.append(_request(f"clock-{i}","advance",_at(last_day,7201+i)))
    # One late relation replacement invalidates prior on-time evidence;
    # one behavior retraction removes its measured values; then clock only.
    late=deepcopy(relation)
    late["source_revision"]="tail-late-relation"
    tail=[_request("tail-revise","revise",_at(last_day,8000),late,
                _digest({**relation,"received_at":received})),
          _request("tail-retract","retract",_at(last_day,8001),
                predecessor=_digest({**behavior,"received_at":_at(last_day,3660)})),
          _request("tail-clock","advance",_at(last_day,8002))]
    if len(tail)!=TAIL:
        raise RuntimeError("benchmark tail definition changed")
    if len(requests)+len(tail)>=bridge.MAX_CHECKPOINTS:
        raise ValueError("benchmark workload exceeds bridge checkpoint budget")
    return frozen,requests,tail


def _source(requests):
    return io.StringIO("".join(json.dumps(r,sort_keys=True,allow_nan=False)+"\n" for r in requests))


def _summarize(samples):
    ordered=sorted(samples)
    if not ordered:
        return {"calls":0,"total_ns":0,"median_ns":None,"p95_ns":None,"max_ns":None}
    return {"calls":len(ordered),"total_ns":sum(ordered),"median_ns":median(ordered),
        "p95_ns":ordered[(95*len(ordered)+99)//100-1],"max_ns":ordered[-1]}


# Inclusive nested calls: do not sum these categories or derive percentages
# of total from their sum. Each sample is an observed call to original code.
TARGETS=(
    ("receipt_transition",store,"_next"),
    ("receipt_commit",store,"_commit"),
    ("timeline",store,"_report"),
    ("community_structure",timeline,"_structure_summary"),
    ("adjacent_community",timeline,"_community_changes"),
    ("joint_degree_behavior",timeline,"_joint_degree_behavior_changes"),
    ("joint_community_behavior",timeline,"_joint_community_behavior"),
    ("community_detection",timeline,"community_report"),
    ("community_lineage",timeline,"compare_communities"),
    ("component_structure",timeline,"_component_structure"),
    ("exact_betweenness",timeline.nx,"betweenness_centrality"),
    ("upstream_louvain",timeline.nx.community,"louvain_communities"),
    ("indexed_journal_import",stream,"ingest_records"),
    ("bridge_journal_import",bridge,"ingest_records"),
    ("original_journal_import",network_tracking,"ingest_records"),
    ("journal_validation",events,"_validate_dataset"),
    ("journal_receipt_acceptance",events,"_accept_receipt"),
    ("incremental_journal_admission",events._FixedRosterJournal,"append"),
    ("packet_validation",op,"_packet"),
    ("packet_projection_verification",bridge,"_verify_projection"),
    ("snapshot_materialization",snapshots,"_materialize_from_temporal"),
    ("snapshot_construction",snapshots.NetworkSnapshot,"create"),
    ("serialized_snapshot_admission",snapshots.NetworkSnapshot,"from_mapping"),
    ("snapshot_prefix",snapshots,"_snapshot_prefix"),
    ("tracking_transition",network_tracking,"_transition"),
    ("durable_receipt_publish",store,"_publish"),
    ("checkpoint_write",checkpoint,"_write_checkpoint"),
    ("checkpoint_restore",stream._IncrementalProjection,"restore"),
    ("checkpoint_prefix_file_hash",checkpoint,"_file_hash"),
    ("change_history",changes,"_history"),
    ("change_publish",changes.ObservationChangeFeed,"_publish"),
    ("acknowledgement_write",store,"_write_receipt"),
)


def _measure(fn):
    samples={label:[] for label,_,_ in TARGETS}
    def wrap(label,original):
        @wraps(original)
        def timed(*args,**kwargs):
            started=perf_counter_ns()
            try:
                return original(*args,**kwargs)
            finally:
                samples[label].append(perf_counter_ns()-started)
        return timed
    with ExitStack() as stack:
        for label,owner,name in TARGETS:
            stack.enter_context(patch.object(owner,name,wrap(label,getattr(owner,name))))
        started=perf_counter_ns()
        value=fn()
        elapsed=perf_counter_ns()-started
    return value,{"wall_ns":elapsed,"calls":{key:_summarize(values) for key,values in samples.items()}}


class _BenchmarkFeed(changes.ObservationChangeFeed):
    """Attach a real consumer at startup before the first benchmark commit."""
    def __init__(self):
        super().__init__()
        self.delivered=[]
        self.error=None
        self.consumer=None

    def _start(self,root,projection):
        super()._start(root,projection)
        subscription=self.subscribe(capacity=changes.MAX_CAPACITY)
        def consume():
            try:
                with subscription:
                    while (event:=subscription.get()) is not None:
                        self.delivered.append(event)
            except Exception as error:
                self.error=error
        self.consumer=Thread(target=consume,name="benchmark-consumer")
        self.consumer.start()

    def drain(self):
        if self.consumer is not None:
            self.consumer.join()
        if self.error is not None:
            raise self.error
        return self.delivered


def _stream(path,requests,key,*,feed=None):
    out=io.StringIO()
    count=stream.consume_observation_tracking_stream(path,_source(requests),out,
        checkpoint_key=key,checkpoint_every=8,change_feed=feed,emit_changes=feed is not None)
    rows=[json.loads(line) for line in out.getvalue().splitlines()]
    if count!=len(requests) or count!=len(rows):
        raise RuntimeError("benchmark stream omitted receipts")
    return rows


def _check(rows,oracle):
    for row in rows:
        seq=row["receipt"]["sequence"]
        if row["bridge_checkpoint"]!=oracle["checkpoints"][seq]:
            raise RuntimeError("benchmark stream differs from full replay oracle")


def benchmark_case(case):
    frozen,requests,tail=_workload(case)
    n,waves,density,revisions,advances=CASES[case]
    with TemporaryDirectory(prefix="sociolab-observation-benchmark-") as tmp:
        root=Path(tmp)
        path=root/"store"
        key=root/"cache.key"
        with os.fdopen(os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as handle:
            handle.write(os.urandom(32))
        initial,init=_measure(lambda:store.initialize_observation_store(path,frozen))
        feed=_BenchmarkFeed()
        def live():
            try:
                return _stream(path,requests,key,feed=feed)
            finally:
                feed.drain()
        rows,live_stats=_measure(live)
        if feed.delivered!=[r["change_event"] for r in rows] or any(
                r["receipt"]["status"]!="APPLIED" for r in rows):
            raise RuntimeError("benchmark live consumer differs from committed event stream")
        # The writer returned without executing structural algorithms.
        # Analyze the exact committed head as a separate operation.
        analyzed,analysis_stats=_measure(lambda:analysis.analyze_observation_store(path))
        if (analyzed["cursor"]!=rows[-1]["change_event"]["cursor"] or
                analyzed["endpoint_hash"]!=rows[-1]["receipt"]["timeline"]["result_hash"]):
            raise RuntimeError("benchmark analysis is not bound to the live commit")
        clean,clean_stats=_measure(lambda:_stream(path,[requests[-1]],key))
        if clean[0]["recovery"]["receipt_checkpoints_replayed"]!=0:
            raise RuntimeError("benchmark clean restart unexpectedly replayed history")
        def append_tail():
            out=io.StringIO()
            count=store.consume_observation_stream(path,_source(tail),out)
            if count!=len(tail):
                raise RuntimeError("benchmark receipt tail incomplete")
            return [json.loads(line) for line in out.getvalue().splitlines()]
        tail_rows,tail_stats=_measure(append_tail)
        recovered,recovery_stats=_measure(lambda:_stream(path,tail,key))
        recovery=recovered[0]["recovery"]
        if recovery["receipt_checkpoints_replayed"]!=len(tail):
            raise RuntimeError("benchmark tail recovery did not use saved checkpoint")
        oracle,oracle_stats=_measure(lambda:bridge.replay_observation_journal_bridge(path))
        _check(rows+clean+recovered,oracle)
        if (any(row["receipt"]["status"]!="DUPLICATE" or
                    row["receipt"]["checkpoint_hash"]!=saved["checkpoint_hash"]
                    for row,saved in zip(recovered,tail_rows)) or
                oracle["head_checkpoint_hash"]!=tail_rows[-1]["checkpoint_hash"]):
            raise RuntimeError("benchmark recovery did not preserve authoritative receipt")
        page,page_stats=_measure(lambda:changes.read_observation_changes(path,limit=changes.MAX_CAPACITY))
        events=page["events"]
        if (len(events)!=len(requests)+len(tail)+1 or page["has_more"] or
                events[1:len(rows)+1]!=feed.delivered or
                events[-1]["cursor"]["checkpoint_hash"]!=oracle["head_checkpoint_hash"] or
                events[0]["cursor"]["checkpoint_hash"]!=initial["checkpoint_hash"]):
            raise RuntimeError("benchmark offline event history differs from live events")
        for i,event in enumerate(events):
            if event["cursor"]["sequence"]!=i or (i and event["previous_cursor"]!=events[i-1]["cursor"]):
                raise RuntimeError("benchmark event history is not contiguous")
        final=oracle["checkpoints"][-1]
        relation_packets=[req["packet"]["measurements"] for req in requests+tail
            if req["packet"] is not None and req["packet"]["stream"]=="relation"]
        source_storage={"relation_packets":len(relation_packets),
            "relation_measurement_bytes":sum(len(json.dumps(rows,separators=(",",":"),
                allow_nan=False).encode("utf-8")) for rows in relation_packets),
            "known_runs":sum(len(row["known"]) for rows in relation_packets for row in rows),
            "positive_indices":sum(len(row["positive"]) for rows in relation_packets for row in rows)}
        if (final["waves"][-1]["known_dyad_count"]!=0 or
                final["waves"][-1]["known_behavior_count"]!=0 or
                final["waves"][-1]["complete"] or
                recovered[0]["work"]["snapshot_materializations"]<1):
            raise RuntimeError("benchmark tail did not invalidate the affected point")
        return {"case":case,"configuration":{"actors":n,"waves":waves,"graph":density,
                "predeadline_revisions":revisions,"clock_only_advances":advances,
                "uncheckpointed_tail":len(tail),"live_requests":len(requests),
                "dyad_universe_per_wave":n*(n-1),
                "observed_dyads_per_wave":3*n if density=="sparse-partial" else n*(n-1)},
            "correctness":{"all_live_and_retry_bridge_rows_match_full_replay":True,
                "all_live_events_match_offline_events":True,"analysis_bound_to_live_commit":True,
                "consumer_events":len(feed.delivered),
                "event_count":len(events),"head_sequence":oracle["head_sequence"],
                "head_checkpoint_hash":oracle["head_checkpoint_hash"],
                "network_state_hash":final["network_state_hash"],
                "behavior_journal_hash":final["behavior_journal_hash"],
                "live_edge_counts":[w["edge_count"] for w in rows[-1]["bridge_checkpoint"]["waves"]],
                "live_known_dyad_counts":[w["known_dyad_count"] for w in rows[-1]["bridge_checkpoint"]["waves"]],
                "live_known_zero_counts":[w["explicit_zero_dyad_count"] for w in rows[-1]["bridge_checkpoint"]["waves"]],
                "live_endpoint_counts":[c["relation"]["transition_counts"]
                    for c in rows[-1]["receipt"]["timeline"]["adjacent_changes"]],
                "live_structure_summaries":[wave["network_structure"]
                    for wave in analyzed["timeline"]["waves"]],
                "live_adjacent_structure_summaries":[c["structure"]
                    for c in analyzed["timeline"]["adjacent_changes"]],
                "final_adjacent_tracking_reasons":[row["transition"]["views"][0]["comparison_reason"]
                    for row in oracle["adjacent_point_tracking"]],
                "final_source_time_probes":[{"probe":row["probe"],
                    "edge_count":row["snapshot"]["edge_count"],
                    "complete":row["snapshot"]["complete"]} for row in oracle["source_time_probes"]],
                "final_edge_counts":[w["edge_count"] for w in final["waves"]],
                "final_known_dyad_counts":[w["known_dyad_count"] for w in final["waves"]],
                "final_known_behavior_counts":[w["known_behavior_count"] for w in final["waves"]]},
            "live_joint_degree_behavior":[pair["joint_degree_behavior"]
                for pair in analyzed["timeline"]["adjacent_changes"]],
            "live_joint_community_behavior":[pair["joint_community_behavior"]
                for pair in analyzed["timeline"]["adjacent_changes"]],
            "work":{"live":rows[-1]["work"],"clean_restart":clean[0]["work"],
                "tail_restart":recovered[0]["work"],"recovery":recovery},
            "storage":{"receipt_files":len(list(path.glob("[0-9]*.json"))),
                "receipt_bytes":sum(p.stat().st_size for p in path.glob("[0-9]*.json")),
                "checkpoint_bytes":(path/store.STREAM_CACHE).stat().st_size,**source_storage},
            "timing":{"initialize":init,"live":live_stats,"explicit_analysis":analysis_stats,"clean_restart":clean_stats,
                "authoritative_tail_append":tail_stats,"authenticated_tail_restart":recovery_stats,
                "full_bridge_replay":oracle_stats,"offline_change_page":page_stats}}


def benchmark(cases,repeat=1):
    if not cases or len(set(cases))!=len(cases) or any(c not in CASES for c in cases):
        raise ValueError("select distinct predefined benchmark cases")
    if type(repeat) is not int or not 1<=repeat<=3:
        raise ValueError("repeat must be between one and three")
    rows=[]
    for case in cases:
        expected=None
        for i in range(repeat):
            row=benchmark_case(case)
            if expected is not None and row["correctness"]!=expected:
                raise RuntimeError("repeated benchmark produced different correctness evidence")
            expected=row["correctness"]
            row["repetition"]=i+1
            rows.append(row)
    report={"schema":SCHEMA,"runtime":{"python":platform.python_version(),
            "platform":platform.platform(),"machine":platform.machine(),
            "logical_cpus":os.cpu_count(),
            "packages":{name:version(name) for name in ("networkx","numpy","pandas")},
            "process_peak_rss_raw":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "process_peak_rss_unit":"bytes" if platform.system()=="Darwin" else "KiB"},
        "timing_unit":"nanoseconds","timing_calls_are_inclusive_and_overlap":True,
        "instrumented_single_process_with_one_live_consumer":True,
        "hardware_or_throughput_sla_qualified":False,"synthetic_only":True,
        "rows":rows}
    report["result_hash"]=_digest(report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case",choices=tuple(CASES),action="append",
        help="repeat to select specific cases; default runs all predefined cases")
    parser.add_argument("--repeat",type=int,default=1)
    args=parser.parse_args()
    print(json.dumps(benchmark(args.case or list(CASES),args.repeat),
        sort_keys=True,allow_nan=False,indent=2))


if __name__=="__main__":
    main()
