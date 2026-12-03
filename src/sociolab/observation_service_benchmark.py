"""Actual IPC and mTLS RPC workloads with an isolated analysis process.

Reuse the native workload generator, store, socket client and exact analysis
engine. Timings are client-observed wall time, not server CPU time or an SLA.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Lock, local
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch

from . import observation_benchmark as bench
from . import observation_audit as audit
from . import observation_changes as changes
from . import observation_store as store
from . import observation_service as service
from .semantic_llm import _digest

SCHEMA="sociolab.observation-service-benchmark.v5"
TLS_PHASES=("client_context_ns","tcp_connect_ns","tls_handshake_ns")
CASES=("baseline","actor-250","actor-1000","actor-1000-partial")
SUBSCRIBERS=2
DEADLINE_SECONDS=120


class _RPCMeasurements:
    """Observe the production client in this benchmark process only.

    Each complete RPC has one thread-local sample. Failed startup connection
    attempts have no RPC outcome and are excluded from these distributions.
    No patch crosses into the separately launched real service process.
    """
    def __init__(self,clients):
        self.clients=clients
        self.local=local()
        self.lock=Lock()
        self.calls=Counter()
        self.samples=defaultdict(lambda:defaultdict(list))
        self.stack=ExitStack()

    def __enter__(self):
        if self.clients is not None:
            def measured(name,original):
                def call(*args,**kwargs):
                    started=perf_counter_ns()
                    result=original(*args,**kwargs)
                    self.local.phases[name]=perf_counter_ns()-started
                    if name=="tls_handshake_ns" and result.version()!="TLSv1.3":
                        raise RuntimeError("benchmark negotiated an unexpected TLS version")
                    return result
                return call
            self.stack.enter_context(patch.object(service,"_client_tls",
                measured("client_context_ns",service._client_tls)))
            self.stack.enter_context(patch.object(socket,"create_connection",
                measured("tcp_connect_ns",socket.create_connection)))
            self.stack.enter_context(patch.object(ssl.SSLContext,"wrap_socket",
                measured("tls_handshake_ns",ssl.SSLContext.wrap_socket)))
        return self

    def __exit__(self,*args):
        return self.stack.__exit__(*args)

    def _record(self,method,code):
        phases=self.local.phases
        if self.clients is not None and set(phases)!=set(TLS_PHASES):
            raise RuntimeError("completed TLS call lacks a full transport sample")
        with self.lock:
            self.calls[method,code]+=1
            for name,elapsed in phases.items():
                self.samples[method][name].append(elapsed)

    def call(self,address,method,params):
        self.local.phases={}
        config=None if self.clients is None else self.clients[method]
        try:
            result=service.call_observation_service(address,method,params,tls_config=config)
        except service.ObservationServiceError as error:
            self._record(method,error.code)
            raise
        self._record(method,"OK")
        return result

    def timing(self):
        return {method:{phase:bench._summarize(samples) for phase,samples in sorted(values.items())}
                for method,values in sorted(self.samples.items())}

    def counts(self):
        return {method:{code:count for (m,code),count in sorted(self.calls.items()) if m==method}
                for method in sorted({m for m,_ in self.calls})}


def _audit_summary(path,meter,initial,rows,retry):
    records,intents,outcomes,summary=audit.read_operation_audit(path)
    if (records[0]["head"]!={k:initial[k] for k in ("sequence","checkpoint_hash","protocol_hash")} or
            records[-1]["kind"]!="STOP" or records[-1]["status"]!="CLOSED" or records[-1]["incomplete_intents"] or
            path.stat().st_mode&0o777!=0o600):
        raise RuntimeError("benchmark TLS audit lacks the exact completed private listener lifetime")
    principals={method:sha256(ssl.PEM_cert_to_DER_cert(Path(config["certificate"]).read_text())).hexdigest()
                for method,config in meter.clients.items()}
    counts=Counter()
    submissions=[]
    for ticket,outcome in outcomes.items():
        intent=intents[ticket]
        method=intent["method"]
        if intent["principal"]!=principals[method]:
            raise RuntimeError("audit principal differs from the actual RPC credential")
        code="OK" if outcome["status"]=="OK" else outcome["error_code"]
        counts[method,code]+=1
        if method=="submit":
            submissions.append((outcome["receipt_status"],outcome["cursor"]))
    if counts!=meter.calls:
        raise RuntimeError("durable audit outcomes differ from completed client RPCs")
    expected=[(r["receipt"]["status"],{k:r["receipt"][k] for k in
               ("sequence","checkpoint_hash","protocol_hash")}) for r in [*rows,retry]]
    if submissions!=expected:
        raise RuntimeError("audit submit outcomes differ from actual committed receipts and retry")
    return {"records":len(records),"intents":len(intents),"outcomes":len(outcomes),
        "bytes":summary["bytes"],"final_record_hash":summary["final_record_hash"],
        "chain_verified":True,"all_client_outcomes_matched":True,"submit_receipts_matched":True}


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


def benchmark_service_case(case,*,tls_server=None,tls_clients=None):
    frozen,requests,tail=bench._workload(case)
    n,waves,density,_,_=bench.CASES[case]
    with TemporaryDirectory(prefix="sl-rpc-") as tmp, _RPCMeasurements(tls_clients) as meter:
        root=Path(tmp)
        path=root/"store"
        address=root/"rpc.sock"
        audit_path=None
        extra=[]
        if tls_server is not None:
            # Deliberate loopback only. No production endpoint or credentials.
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
                probe.bind(("127.0.0.1",0))
                address=f"127.0.0.1:{probe.getsockname()[1]}"
            audit_path=root/"operations.jsonl"
            config=root/"tls-server.json"
            config.write_text(json.dumps({**tls_server,"audit_file":str(audit_path)}))
            extra=["--tls-config",str(config)]
        key=root/"key"
        with os.fdopen(os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as handle:
            handle.write(os.urandom(32))
        store.initialize_observation_store(path,frozen)
        def call(method,params):
            return meter.call(address,method,params)
        started=perf_counter_ns()
        child=subprocess.Popen([sys.executable,"-m","sociolab","observation","serve",
            str(path),str(address),"--checkpoint-key",str(key),*extra],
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
            # Sample health after the final result and subscriber drain,
            # outside the original submission and analysis timing windows.
            health,health_ns=_timed(call,"health",{})
            if (health["schema"]!=service.HEALTH or health["status"]!="RUNNING" or
                    health["transport"]!=("IPC" if tls_server is None else "MTLS") or
                    health["feed"]["latest_sequence"]!=latest["sequence"] or
                    health["feed"]["retained_events"]!=len(events)+1 or
                    health["feed"]["subscribers"]!=0 or
                    health["analysis"]["latest_sequence"]!=latest["sequence"] or
                    not health["analysis"]["result_ready"] or
                    health["analysis"]["running_sequence"] is not None or
                    health["analysis"]["pending_sequence"] is not None or
                    health["long_polls"]["in_use"]!=0):
                raise RuntimeError("service benchmark health differs from drained committed head")
            if tls_server is None:
                if health["audit"] is not None:
                    raise RuntimeError("private IPC benchmark reported a TLS audit")
            else:
                # All preceding client calls returned after durable outcomes;
                # the health sample includes its own intent, not its outcome.
                count=sum(meter.calls.values())
                if health["audit"]!={"records":2*count,"intents":count,
                        "intent_limit":audit.MAX_AUDIT_REQUESTS,
                        "remaining_intent_budget":audit.MAX_AUDIT_REQUESTS-count,
                        "incomplete_intents":1}:
                    raise RuntimeError("service benchmark health audit budget differs from actual calls")
            shutdown_started=perf_counter_ns()
            if call("shutdown",{})!={"status":"STOPPING"}:
                raise RuntimeError("service benchmark shutdown rejected")
            _,stderr=child.communicate(timeout=DEADLINE_SECONDS)
            shutdown_ns=perf_counter_ns()-shutdown_started
            if child.returncode!=0 or (audit_path is None and address.exists()):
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
        audit_summary=None if audit_path is None else _audit_summary(audit_path,meter,initial,rows,retry)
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
                "live_joint_degree_behavior":[pair["joint_degree_behavior"]
                    for pair in analyzed["timeline"]["adjacent_changes"]],
                "live_joint_community_behavior":[pair["joint_community_behavior"]
                    for pair in analyzed["timeline"]["adjacent_changes"]],
                "receipt_bytes":receipt_bytes,"receipt_files":len(events)+1,
                "event_hashes":[event["event_hash"] for event in events],
                "live_analysis_hash":analyzed["result_hash"],"final_analysis_hash":final["result_hash"]},
            "timing":{"startup_ns":startup_ns,"initial_analysis_wait_ns":warm_ns,
                "live_wall_ns":live_ns,"live_submit_ack_ns":bench._summarize(ack_times),
                "tail_submit_ack_ns":bench._summarize(acknowledgements),
                "submit_start_to_event_received_ns":bench._summarize(delivery_ns),
                "live_analysis_wait_ns":analysis_wait_ns,"final_analysis_wait_ns":final_analysis_wait_ns,
                "retry_ns":retry_ns,"head_ns":head_ns,"change_page_ns":page_ns,
                "health_ns":health_ns,"shutdown_ns":shutdown_ns,"offline_page_ns":offline_ns,
                "analysis_wait_timeouts":warm_timeouts+analysis_timeouts+final_timeouts,
                "rpc_outcomes":meter.counts(),"tls_phases_by_method":meter.timing()},
            "audit":audit_summary,
            "checkpoint_bytes":(path/store.STREAM_CACHE).stat().st_size}


def benchmark_service(*,tls_server=None,tls_clients=None):
    if (tls_server is None)!=(tls_clients is None):
        raise ValueError("TLS benchmark requires explicit server and per-method client credentials")
    if tls_clients is not None and set(tls_clients)!=service.METHODS:
        raise ValueError("TLS benchmark requires credentials for every RPC method")
    report={"schema":SCHEMA,"synthetic_only":True,"hardware_or_throughput_sla_qualified":False,
        "transport":"AF_UNIX" if tls_server is None else "mTLS_TCP_LOOPBACK",
        "analysis_execution":"spawned_process",
        "timing_unit":"nanoseconds","runtime":{"python":platform.python_version(),
            "platform":platform.platform(),"logical_cpus":os.cpu_count(),"openssl":ssl.OPENSSL_VERSION},
        "rows":[benchmark_service_case(case,tls_server=tls_server,tls_clients=tls_clients) for case in CASES]}
    report["result_hash"]=_digest(report)
    return report


def main():
    print(json.dumps(benchmark_service(),sort_keys=True,allow_nan=False,indent=2))


if __name__=="__main__":
    main()
