"""Actual private RPC latency workloads with an isolated analysis process.

Reuse the native workload generator, store, socket client and exact analysis
engine. Timings are client-observed wall time, not server CPU time or an SLA.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from time import monotonic, perf_counter_ns, sleep

from . import observation_benchmark as bench
from . import observation_changes as changes
from . import observation_store as store
from . import observation_service as service
from .semantic_llm import _digest

SCHEMA="sociolab.observation-service-benchmark.v1"
CASES=("baseline","actor-250","actor-1000","actor-1000-partial")
SUBSCRIBERS=2
DEADLINE_SECONDS=120


def _timed(call,method,params):
    started=perf_counter_ns()
    value=call(method,params)
    return value,perf_counter_ns()-started


def _ready(child,call):
    deadline=monotonic()+DEADLINE_SECONDS
    while monotonic()<deadline and child.poll() is None:
        try:
            return call("head",{})
        except (FileNotFoundError,ConnectionRefusedError):
            sleep(.01)
    raise RuntimeError("benchmark service did not become ready")


def _wait_analysis(call,cursor):
    deadline=monotonic()+DEADLINE_SECONDS
    timeouts=0
    while monotonic()<deadline:
        try:
            return call("analysis",{"cursor":cursor,"wait_ms":service.MAX_WAIT_MS}),timeouts
        except service.ObservationServiceError as error:
            if error.code!="TIMEOUT":
                raise
            timeouts+=1
    raise TimeoutError("benchmark committed analysis did not complete")


def _consume(call,cursor,count,ready,stop):
    delivered=[]
    deadline=monotonic()+DEADLINE_SECONDS
    ready.wait(timeout=15)
    while len(delivered)<count and not stop.is_set() and monotonic()<deadline:
        try:
            event=call("next",{"cursor":cursor,"wait_ms":service.MAX_WAIT_MS})
        except service.ObservationServiceError as error:
            if error.code!="TIMEOUT":
                raise
            continue
        observed_at=perf_counter_ns()
        if event["previous_cursor"]!=cursor:
            raise RuntimeError("service subscriber missed an exact committed cursor")
        delivered.append((event,observed_at))
        cursor=event["cursor"]
    if len(delivered)!=count:
        raise RuntimeError("service subscriber did not receive all committed events")
    return delivered


def benchmark_service_case(case):
    frozen,requests,tail=bench._workload(case)
    n,waves,density,_,_=bench.CASES[case]
    with TemporaryDirectory(prefix="sl-rpc-") as tmp:
        root=Path(tmp)
        path=root/"store"
        address=root/"rpc.sock"
        key=root/"key"
        with os.fdopen(os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as handle:
            handle.write(os.urandom(32))
        store.initialize_observation_store(path,frozen)
        def call(method,params):
            return service.call_observation_service(address,method,params)
        started=perf_counter_ns()
        child=subprocess.Popen([sys.executable,"-m","sociolab","observation","serve",
            str(path),str(address),"--checkpoint-key",str(key)],
            stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            head=_ready(child,call)
            startup_ns=perf_counter_ns()-started
            initial=call("changes",{"after":None,"limit":1})["head_cursor"]
            warmed_started=perf_counter_ns()
            initial_analysis,warm_timeouts=_wait_analysis(call,initial)
            warm_ns=perf_counter_ns()-warmed_started
            if initial_analysis["cursor"]!=initial or head["receipt"]["sequence"]!=0:
                raise RuntimeError("service benchmark initial cursor differs")
            ready=Barrier(SUBSCRIBERS+1)
            stop=Event()
            submitted={}
            acknowledgements=[]
            ack_times=[]
            rows=[]
            with ThreadPoolExecutor(max_workers=SUBSCRIBERS) as consumers:
                futures=[consumers.submit(_consume,call,initial,len(requests)+len(tail),
                    ready,stop) for _ in range(SUBSCRIBERS)]
                try:
                    ready.wait(timeout=15)
                    live_started=perf_counter_ns()
                    for req in requests:
                        tick=perf_counter_ns()
                        row=call("submit",{"request":req})
                        elapsed=perf_counter_ns()-tick
                        if row["receipt"]["status"]!="APPLIED":
                            raise RuntimeError("service benchmark omitted new commit")
                        event=row["change_event"]
                        submitted[event["cursor"]["sequence"]]=tick
                        rows.append(row)
                        ack_times.append(elapsed)
                    live_ns=perf_counter_ns()-live_started
                    live_cursor=rows[-1]["change_event"]["cursor"]
                    analyze_started=perf_counter_ns()
                    analyzed,analysis_timeouts=_wait_analysis(call,live_cursor)
                    analysis_wait_ns=perf_counter_ns()-analyze_started
                    if (analyzed["cursor"]!=live_cursor or
                            analyzed["endpoint_hash"]!=rows[-1]["receipt"]["timeline"]["result_hash"]):
                        raise RuntimeError("service analysis differs from committed endpoint")
                    for req in tail:
                        tick=perf_counter_ns()
                        row=call("submit",{"request":req})
                        elapsed=perf_counter_ns()-tick
                        if row["receipt"]["status"]!="APPLIED":
                            raise RuntimeError("service benchmark omitted tail commit")
                        submitted[row["change_event"]["cursor"]["sequence"]]=tick
                        rows.append(row)
                        acknowledgements.append(elapsed)
                    latest=rows[-1]["change_event"]["cursor"]
                    retry,retry_ns=_timed(call,"submit",{"request":requests[0]})
                    if retry["receipt"]["status"]!="DUPLICATE" or retry["change_event"] is not None:
                        raise RuntimeError("service benchmark retry emitted a new event")
                    received=[future.result(timeout=DEADLINE_SECONDS) for future in futures]
                finally:
                    stop.set()
            events=[row["change_event"] for row in rows]
            if any([event for event,_ in delivery]!=events for delivery in received):
                raise RuntimeError("service subscriber stream differs from actual receipts")
            delivery_ns=[observed_at-submitted[event["cursor"]["sequence"]]
                for delivery in received for event,observed_at in delivery]
            if any(sample<0 for sample in delivery_ns):
                raise RuntimeError("service benchmark observed an impossible delivery ordering")
            current,head_ns=_timed(call,"head",{})
            page,page_ns=_timed(call,"changes",{"after":initial,"limit":changes.MAX_CAPACITY})
            if (page["events"]!=events or page["head_cursor"]!=latest or page["has_more"] or
                    current["receipt"]["checkpoint_hash"]!=latest["checkpoint_hash"]):
                raise RuntimeError("service benchmark retained page or head differs")
            final_started=perf_counter_ns()
            final,final_timeouts=_wait_analysis(call,latest)
            final_analysis_wait_ns=perf_counter_ns()-final_started
            if final["cursor"]!=latest or final["endpoint_hash"]!=current["receipt"]["timeline"]["result_hash"]:
                raise RuntimeError("service benchmark final analysis differs from head")
            shutdown_started=perf_counter_ns()
            if call("shutdown",{})!={"status":"STOPPING"}:
                raise RuntimeError("service benchmark shutdown rejected")
            _,stderr=child.communicate(timeout=DEADLINE_SECONDS)
            shutdown_ns=perf_counter_ns()-shutdown_started
            if child.returncode!=0 or address.exists():
                raise RuntimeError("service benchmark failed to close: "+stderr.decode("utf-8",errors="replace"))
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.communicate(timeout=15)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate()
        offline_started=perf_counter_ns()
        offline=changes.read_observation_changes(path,after=initial,limit=changes.MAX_CAPACITY)
        offline_ns=perf_counter_ns()-offline_started
        if offline!=page:
            raise RuntimeError("service benchmark offline page differs from committed event stream")
        live=rows[len(requests)-1]["bridge_checkpoint"]
        last=rows[-1]["bridge_checkpoint"]
        receipt_bytes=sum(file.stat().st_size for file in path.glob("[0-9]*.json"))
        return {"case":case,"configuration":{"actors":n,"waves":waves,"graph":density,
                "live_requests":len(requests),"tail_requests":len(tail),"subscribers":SUBSCRIBERS},
            "correctness":{"live_and_offline_events_equal":True,"analysis_bound_to_live_commit":True,
                "all_subscribers_received_all_events":True,"final_checkpoint_hash":latest["checkpoint_hash"],
                "final_network_state_hash":last["network_state_hash"],
                "final_behavior_journal_hash":last["behavior_journal_hash"],
                "live_edge_counts":[wave["edge_count"] for wave in live["waves"]],
                "live_known_dyad_counts":[wave["known_dyad_count"] for wave in live["waves"]],
                "live_structure_summaries":[wave["network_structure"] for wave in analyzed["timeline"]["waves"]],
                "live_adjacent_structure_summaries":[pair["structure"] for pair in analyzed["timeline"]["adjacent_changes"]],
                "receipt_bytes":receipt_bytes,"receipt_files":len(events)+1},
            "timing":{"startup_ns":startup_ns,"initial_analysis_wait_ns":warm_ns,
                "live_wall_ns":live_ns,"live_submit_ack_ns":bench._summarize(ack_times),
                "tail_submit_ack_ns":bench._summarize(acknowledgements),
                "submit_start_to_event_received_ns":bench._summarize(delivery_ns),
                "live_analysis_wait_ns":analysis_wait_ns,"final_analysis_wait_ns":final_analysis_wait_ns,
                "retry_ns":retry_ns,"head_ns":head_ns,"change_page_ns":page_ns,
                "shutdown_ns":shutdown_ns,"offline_page_ns":offline_ns,
                "analysis_wait_timeouts":warm_timeouts+analysis_timeouts+final_timeouts},
            "checkpoint_bytes":(path/store.STREAM_CACHE).stat().st_size}


def main():
    report={"schema":SCHEMA,"synthetic_only":True,"hardware_or_throughput_sla_qualified":False,
        "transport":"AF_UNIX","analysis_execution":"spawned_process",
        "timing_unit":"nanoseconds","runtime":{"python":platform.python_version(),
            "platform":platform.platform(),"logical_cpus":os.cpu_count()},
        "rows":[benchmark_service_case(case) for case in CASES]}
    report["result_hash"]=_digest(report)
    print(json.dumps(report,sort_keys=True,allow_nan=False,indent=2))


if __name__=="__main__":
    main()
