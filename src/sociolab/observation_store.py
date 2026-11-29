"""Local append-only receipt versions for synthetic observation packets.

Reuse the existing POSIX single-writer and immutable atomic-file commit
primitives. Only the initial protocol and one request per checkpoint are
retained; replay reconstructs current packet versions and aggregate reports.
"""
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import stat

from . import observation_protocol as op
from .observation_timeline import _endpoint_timeline
from .semantic_llm import _digest
from .tracking_store import (_locked_store, _publish, _fsync_directory, _write_receipt,
    _FINAL, _PENDING, MAX_LINE_CHARACTERS)
from ._json import unique_object

CHECKPOINT="sociolab.observation-store-checkpoint.v4"
REQUEST="sociolab.observation-store-request.v2"
RECEIPT="sociolab.observation-store-receipt.v3"
MAX_REQUESTS=1024
STREAM_CACHE=".observation-stream-cache.json"
OPERATIONS=("submit","revise","retract","advance")


def _private_root(root):
    if stat.S_IMODE(root.stat().st_mode)&0o077:
        raise ValueError("observation store directory must be private (no group/other permissions)")


def _checkpoint(sequence,previous,frozen,request,report,slots,withdrawal):
    value={"schema":CHECKPOINT,"sequence":sequence,"previous_checkpoint_hash":previous,
        "frozen":deepcopy(frozen),"request":deepcopy(request),"timeline":report,
        "slots":slots,"withdrawal_seen":withdrawal}
    value["content_hash"]=_digest(value)
    return value


def _report(state,at,*,cache=None):
    frozen=state["frozen"]
    protocol,spec=op._replay(frozen)
    instant=op._time(at)
    if not op._time(protocol["registered_at"])<=instant<op._time(protocol["retention_until"]):
        raise ValueError("observation store instant outside declared retention window")
    return _endpoint_timeline(frozen,protocol,spec,instant,state["active"],state["withdrawal"],at,cache=cache)


def _slots(state):
    rows=[]
    for key in sorted(state["heads"]):
        active=state["active"].get(key)
        rows.append({"wave_id":key[0],"stream":key[1],"version_count":state["counts"][key],
            "status":"ACTIVE" if active is not None else "RETRACTED",
            "active_packet_hash":None if active is None else active["hash"],
            "latest_version_hash":state["heads"][key]})
    return rows


def _initial(frozen,*,cache=None):
    protocol,_=op._replay(frozen)
    if protocol["origin"]!="synthetic":
        raise ValueError("receipt store currently admits synthetic protocols only")
    state={"frozen":deepcopy(frozen),"active":{},"heads":{},"counts":{},
        "source_revisions":set(),"withdrawal":False,"requests":{}}
    report=_report(state,protocol["registered_at"],cache=cache)
    checkpoint=_checkpoint(0,None,state["frozen"],None,report,[],False)
    state["head"]=checkpoint
    return state


def _request_fields(request):
    op._fields(request,"schema request_id operation at packet predecessor review_ref","observation store request")
    if request["schema"]!=REQUEST:
        raise ValueError("unsupported observation store request schema")
    op._id(request["request_id"],"request ID")
    if request["operation"] not in OPERATIONS:
        raise ValueError("unsupported observation store operation")
    op._time(request["at"])
    kind=request["operation"]
    if kind in ("submit","revise"):
        if type(request["packet"]) is not dict or request["packet"].get("received_at","missing") is not None:
            raise ValueError("packet must have null receipt time; store assigns request time")
    elif request["packet"] is not None:
        raise ValueError("operation requires a null packet")
    if kind in ("revise","retract"):
        if type(request["predecessor"]) is not str:
            raise ValueError("revision or retraction requires exact active predecessor hash")
        ref=request["review_ref"]
        if type(ref) is not str or not ref.startswith("synthetic-review:") or len(ref)<=len("synthetic-review:"):
            raise ValueError("explicit synthetic review reference required")
        op._text(ref,"review reference")
    elif request["predecessor"] is not None or request["review_ref"] is not None:
        raise ValueError("submit and advance require null predecessor and review reference")


def _next(state,request,*,cache=None):
    _request_fields(request)
    rid=request["request_id"]
    if rid in state["requests"]:
        raise ValueError("committed request ID cannot be appended again")
    head=state["head"]
    if head["sequence"]>=MAX_REQUESTS:
        raise ValueError("observation store request budget exceeded")
    at=request["at"]
    if op._time(at)<=op._time(head["timeline"]["as_of"]):
        raise ValueError("receipt/advance instant must strictly increase")
    protocol,spec=op._replay(state["frozen"])
    instant=op._time(at)
    if instant>=op._time(protocol["retention_until"]):
        raise ValueError("observation store instant outside declared retention window")
    out={**state,"active":dict(state["active"]),"heads":dict(state["heads"]),
        "counts":dict(state["counts"]),"source_revisions":set(state["source_revisions"]),
        "requests":dict(state["requests"])}
    kind=request["operation"]
    predecessor=request["predecessor"]
    key=None
    if kind in ("revise","retract"):
        matches=[k for k,p in state["active"].items() if p["hash"]==predecessor]
        if len(matches)!=1:
            raise ValueError("predecessor is not an exact current active packet")
        key=matches[0]
    if kind in ("submit","revise"):
        raw=deepcopy(request["packet"])
        raw["received_at"]=at
        packet=op._packet(raw,protocol,spec,state["frozen"]["protocol_hash"],instant)
        slot=(raw["wave_id"],raw["stream"])
        if kind=="submit":
            if slot in state["heads"]:
                raise ValueError("wave stream already has a receipt history")
            key=slot
        elif slot!=key:
            raise ValueError("replacement packet must keep its predecessor wave and stream")
        revision=(raw["source_system"],raw["source_revision"])
        if revision in state["source_revisions"]:
            raise ValueError("source revision already used in receipt history")
        out["source_revisions"].add(revision)
        out["active"][key]=packet
        out["heads"][key]=packet["hash"]
        out["counts"][key]=out["counts"].get(key,0)+1
        out["withdrawal"]|="WITHDRAWN" in raw["actor_status"]
    elif kind=="retract":
        del out["active"][key]
        out["heads"][key]=_digest({"retracted":predecessor,"request":request})
        out["counts"][key]+=1
    report=_report(out,at,cache=cache)
    checkpoint=_checkpoint(head["sequence"]+1,head["content_hash"],None,request,report,
        _slots(out),out["withdrawal"])
    out["head"]=checkpoint
    out["requests"][rid]={"request_hash":_digest(request),"sequence":checkpoint["sequence"],
        "checkpoint_hash":checkpoint["content_hash"]}
    return out


def _paths(root):
    _private_root(root)
    paths=[]
    for path in root.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError("observation store entries must be regular nonsymlink files")
        if _FINAL.fullmatch(path.name):
            paths.append(path)
        elif path.name not in {".writer.lock",STREAM_CACHE} and not _PENDING.fullmatch(path.name):
            raise ValueError("unexpected observation store filename")
    paths.sort()
    if not paths or len(paths)>MAX_REQUESTS+1:
        raise ValueError("observation store must have a bounded initial checkpoint and history")
    return paths


def _read_checkpoint(path,i):
    if path.name!=f"{i:08d}.json":
        raise ValueError("observation checkpoint sequence has a gap")
    saved=op.read_study_json(path)
    op._fields(saved,"schema sequence previous_checkpoint_hash frozen request timeline slots withdrawal_seen content_hash",
        "observation checkpoint")
    if saved["schema"]!=CHECKPOINT or type(saved["sequence"]) is not int or saved["sequence"]!=i:
        raise ValueError("invalid observation checkpoint sequence or schema")
    if saved["content_hash"]!=_digest({k:v for k,v in saved.items() if k!="content_hash"}):
        raise ValueError("observation checkpoint digest mismatch")
    return saved


def _replay_paths(paths,*,sequence=None,visitor=None,cache=None,state=None,start=0):
    selected=None
    for i in range(start,len(paths)):
        saved=_read_checkpoint(paths[i],i)
        state=_initial(saved["frozen"],cache=cache) if i==0 else _next(state,saved["request"],cache=cache)
        if state["head"]!=saved:
            raise ValueError("observation checkpoint differs from exact receipt replay")
        if visitor is not None:
            visitor(state)
        if i==sequence:
            selected=saved
    if sequence is not None and selected is None:
        raise ValueError("requested observation checkpoint not found")
    return state,selected if sequence is not None else state["head"]


def _load(root,*,sequence=None,visitor=None,cache=None):
    if sequence is not None and (type(sequence) is not int or sequence<0):
        raise ValueError("checkpoint sequence must be a nonnegative integer")
    return _replay_paths(_paths(root),sequence=sequence,visitor=visitor,cache=cache)


def _receipt(state,checkpoint,status):
    request=checkpoint["request"]
    timeline=checkpoint["timeline"]
    return {"schema":RECEIPT,"status":status,"sequence":checkpoint["sequence"],
        "head_sequence":state["head"]["sequence"],"checkpoint_hash":checkpoint["content_hash"],
        "previous_checkpoint_hash":checkpoint["previous_checkpoint_hash"],
        "protocol_hash":state["frozen"]["protocol_hash"],"as_of":timeline["as_of"],
        "request_id":None if request is None else request["request_id"],
        "operation":"initialize" if request is None else request["operation"],
        "superseded_packet_hash":None if request is None else request["predecessor"],
        "timeline":deepcopy(timeline),"slots":deepcopy(checkpoint["slots"]),
        "withdrawal_seen":checkpoint["withdrawal_seen"],
        "receipt_times_authenticated":False,"historical_reports_rewritten":False,
        "review_authority_verified":False,"observations_admitted":False,
        "contains_raw_measurements":False,"public_release_safe":False}


def initialize_observation_store(path,frozen):
    state=_initial(frozen)
    with _locked_store(path,create=True) as root:
        _private_root(root)
        _publish(root,state["head"])
        _fsync_directory(root.parent)
    return _receipt(state,state["head"],"INITIALIZED")


def inspect_observation_store(path,*,sequence=None):
    """Replay all commits and return the requested historical/current summary."""
    with _locked_store(path) as root:
        state,checkpoint=_load(root,sequence=sequence)
    return _receipt(state,checkpoint,"INSPECTED")


class ObservationRequestRejected(ValueError):
    """Input rejection before any projection mutation or durable publication."""


def _commit(root,state,request,*,cache=None,prepare=None):
    try:
        _request_fields(request)
    except ValueError as error:
        raise ObservationRequestRejected(str(error)) from error
    known=state["requests"].get(request["request_id"])
    if known is not None:
        if known["request_hash"]!=_digest(request):
            raise ObservationRequestRejected("request ID reused with different content")
        saved=op.read_study_json(root/f"{known['sequence']:08d}.json")
        if saved["content_hash"]!=known["checkpoint_hash"]:
            raise ValueError("duplicate request checkpoint binding mismatch")
        return state,_receipt(state,saved,"DUPLICATE")
    try:
        next_state=_next(state,request,cache=cache)
    except ValueError as error:
        raise ObservationRequestRejected(str(error)) from error
    if prepare is not None:
        prepare(next_state)
    _publish(root,next_state["head"])
    return next_state,_receipt(next_state,next_state["head"],"APPLIED")


class _Writer:
    """The sole serialized commit owner; callers serialize access."""

    def __init__(self,root,state,projection,cache,recovery,feed,worker,emit_changes):
        self.root=root
        self.state=state
        self.projection=projection
        self.cache=cache
        self.recovery=recovery
        self.feed=feed
        self.worker=worker
        self.emit_changes=emit_changes

    def submit(self,request):
        if self.worker is not None:
            self.worker._raise_failure()
        visitor=None if self.projection is None else self.projection.visit
        self.state,receipt=_commit(self.root,self.state,request,cache=self.cache,prepare=visitor)
        event=None
        if receipt["status"]=="APPLIED":
            if self.worker is not None:
                self.worker._offer(self.state)
            if self.feed is not None:
                event=self.feed._publish(self.state["head"],self.projection.rows[-1])
            if self.recovery is not None:
                self.recovery.committed(self.root,self.state)
        result=receipt if self.projection is None else self.projection.receipt(receipt)
        if self.emit_changes:
            result["change_event"]=event
            result["result_hash"]=_digest({k:v for k,v in result.items() if k!="result_hash"})
        return result

    def head(self):
        receipt=_receipt(self.state,self.state["head"],"INSPECTED")
        return receipt if self.projection is None else self.projection.receipt(receipt)


@contextmanager
def _writer_session(path,*,projection=None,cache=None,recovery=None,feed=None,
                    worker=None,emit_changes=False):
    """Hold the existing exclusive lock for one writer lifetime."""
    completed=False
    analysis_started=False
    try:
        with _locked_store(path) as root:
            visitor=None if projection is None else projection.visit
            if recovery is None:
                state,_=_load(root,visitor=visitor,cache=cache)
            else:
                state=recovery.load(root)
            if worker is not None:
                worker._start(state)
                analysis_started=True
            if feed is not None:
                feed._start(root,projection)
            writer=_Writer(root,state,projection,cache,recovery,feed,worker,emit_changes)
            yield writer
            if recovery is not None:
                recovery.finish(root,writer.state)
            completed=True
    finally:
        if feed is not None:
            feed._close()
        if analysis_started:
            worker._close(drain=completed)
            if completed:
                worker._raise_failure()


def _decode_request(line):
    def invalid(_):
        raise ValueError("nonfinite request JSON number")
    return json.loads(line,object_pairs_hook=unique_object,parse_constant=invalid)


def _consume(writer,source,output):
    processed=0
    while True:
        line=source.readline(MAX_LINE_CHARACTERS+1)
        if not line:
            return processed
        processed+=1
        if len(line)>MAX_LINE_CHARACTERS:
            raise ValueError("observation request exceeds line budget")
        try:
            request=_decode_request(line)
            result=writer.submit(request)
        except ValueError as error:
            raise ValueError(f"observation input line {processed}: {error}") from error
        _write_receipt(output,result)


def consume_observation_stream(path,source,output):
    """Commit one local receipt/control per JSONL line; stop on invalid input."""
    with _writer_session(path) as writer:
        return _consume(writer,source,output)
