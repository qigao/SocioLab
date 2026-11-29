"""Durable bounded operational audit for a mutually authenticated listener.

Each listener lifetime owns a new private file. Intents precede dispatch,
outcomes follow dispatch, and neither records source measurements or errors
containing untrusted text. The hash chain is not an authenticated signature.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from threading import Lock
from uuid import uuid4

from .semantic_llm import _digest
from .tracking_store import _fsync_directory

SCHEMA="sociolab.observation-operation-audit.v1"
MAX_AUDIT_REQUESTS=32768
MAX_AUDIT_BYTES=128*1024*1024
MAX_AUDIT_RECORD_BYTES=256*1024
MAX_ARCHIVE_FILES=1024


def _record_bytes(record):
    return json.dumps(record,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")+b"\n"


class _Audit:
    def __init__(self,path,store_path,policy_hash,head):
        self.path=Path(path).absolute()
        self.store_path=Path(store_path).resolve()
        self.policy_hash=policy_hash
        self.head={"sequence":head["sequence"],"checkpoint_hash":head["content_hash"],
            "protocol_hash":head["timeline"]["protocol_hash"]}
        self.lock=Lock()
        self.sequence=0
        self.requests=0
        self.previous=None
        self.failed=False
        self.open_requests=set()

    def __enter__(self):
        info=self.path.parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or
                stat.S_IMODE(info.st_mode)&0o077):
            raise ValueError("audit directory must be private, owned and nonsymlink")
        if self.path.resolve().is_relative_to(self.store_path):
            raise ValueError("operation audit must be outside the observation store")
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        self.stream=os.fdopen(fd,"wb")
        try:
            self._append("START",policy_hash=self.policy_hash,head=self.head)
            _fsync_directory(self.path.parent)
        except BaseException:
            self.stream.close()
            raise
        return self

    def _append(self,kind,**fields):
        record={"schema":SCHEMA,"sequence":self.sequence,
            "previous_hash":self.previous,"kind":kind,
            "operational_time":datetime.now(timezone.utc).isoformat(),**fields}
        record["record_hash"]=_digest(record)
        raw=_record_bytes(record)
        try:
            self.stream.write(raw)
            self.stream.flush()
            os.fsync(self.stream.fileno())
        except BaseException:
            self.failed=True
            raise
        self.sequence+=1
        self.previous=record["record_hash"]
        return record["sequence"]

    def resource_status(self):
        with self.lock:
            if self.failed:
                raise OSError("operation audit has failed")
            return {"records":self.sequence,"intents":self.requests,
                "intent_limit":MAX_AUDIT_REQUESTS,
                "remaining_intent_budget":MAX_AUDIT_REQUESTS-self.requests,
                "incomplete_intents":len(self.open_requests)}

    def begin(self,principal,method):
        with self.lock:
            if self.failed:
                raise OSError("operation audit has failed")
            if self.requests>=MAX_AUDIT_REQUESTS:
                raise OSError("operation audit request budget exhausted; explicit new listener required")
            ticket=self._append("INTENT",principal=principal,method=method)
            self.requests+=1
            self.open_requests.add(ticket)
            return ticket

    def finish(self,ticket,response):
        # Only trusted response fields are retained. The result is the
        # dispatcher outcome, not proof the client received the response.
        result=response.get("result")
        cursor=None
        receipt_status=None
        if result is not None:
            if "receipt" in result:
                receipt=result["receipt"]
                receipt_status=receipt["status"]
                cursor={k:receipt[k] for k in ("sequence","checkpoint_hash","protocol_hash")}
            elif "cursor" in result or "head_cursor" in result:
                value=result.get("cursor",result.get("head_cursor"))
                cursor={k:value[k] for k in ("sequence","checkpoint_hash","protocol_hash")}
        with self.lock:
            if self.failed:
                raise OSError("operation audit has failed")
            self._append("OUTCOME",intent=ticket,status=response["status"],
                error_code=None if result is not None else response["error"]["code"],
                receipt_status=receipt_status,cursor=cursor)
            self.open_requests.remove(ticket)

    def __exit__(self,kind,value,traceback):
        try:
            if not self.failed:
                self._append("STOP",status="FAILED" if kind is not None else "CLOSED",
                    incomplete_intents=sorted(self.open_requests))
        finally:
            self.stream.close()


def read_operation_audit(path):
    """Read one stopped private audit, verifying its complete recorded prefix.

    A missing STOP is evidence of an incomplete lifetime, not proof of rollback.
    Partial records, inconsistent chains and changing files are rejected.
    """
    records=[]
    digest=sha256()
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        info=os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or
                stat.S_IMODE(info.st_mode)&0o077):
            raise ValueError("operation audit must be a private owned regular file")
        if not 0<info.st_size<=MAX_AUDIT_BYTES:
            raise ValueError("operation audit byte budget exceeded or empty")
        size=0
        while True:
            raw=stream.readline(MAX_AUDIT_RECORD_BYTES+1)
            if not raw:
                break
            size+=len(raw)
            if (size>info.st_size or len(raw)>MAX_AUDIT_RECORD_BYTES or
                    len(records)>=2*MAX_AUDIT_REQUESTS+2 or not raw.endswith(b"\n")):
                raise ValueError("audit record budget or incomplete frame")
            try:
                record=json.loads(raw)
                canonical=_record_bytes(record)
            except (ValueError,RecursionError) as error:
                raise ValueError("invalid audit JSON record") from error
            if type(record) is not dict or canonical!=raw:
                raise ValueError("audit record is not canonical")
            records.append(record)
            digest.update(raw)
        after=os.fstat(stream.fileno())
        if (size!=info.st_size or after.st_size!=info.st_size or
                after.st_mtime_ns!=info.st_mtime_ns or after.st_ctime_ns!=info.st_ctime_ns):
            raise ValueError("operation audit changed while reading")
    if not records or records[0].get("kind")!="START":
        raise ValueError("audit does not begin with START")
    common={"schema","sequence","previous_hash","kind","operational_time","record_hash"}
    fields={"START":{"policy_hash","head"},"INTENT":{"principal","method"},
        "OUTCOME":{"intent","status","error_code","receipt_status","cursor"},
        "STOP":{"status","incomplete_intents"}}
    previous=None
    intents={}
    outcomes={}
    for i,record in enumerate(records):
        kind=record.get("kind")
        if (type(kind) is not str or kind not in fields or
                set(record)!=common|fields[kind]):
            raise ValueError("unexpected audit record fields")
        if (record["schema"]!=SCHEMA or type(record["sequence"]) is not int or
                record["sequence"]!=i or record["previous_hash"]!=previous or
                record["record_hash"]!=_digest({k:v for k,v in record.items() if k!="record_hash"})):
            raise ValueError("audit record sequence or hash chain differs")
        previous=record["record_hash"]
        if kind=="START":
            if i!=0:
                raise ValueError("unexpected audit START")
        elif kind=="INTENT":
            if len(intents)>=MAX_AUDIT_REQUESTS:
                raise ValueError("audit intent budget exceeded")
            intents[i]=record
        elif kind=="OUTCOME":
            ticket=record["intent"]
            if type(ticket) is not int or ticket not in intents or ticket in outcomes:
                raise ValueError("audit outcome has no unique preceding intent")
            outcomes[ticket]=record
        elif (i!=len(records)-1 or record["status"] not in ("CLOSED","FAILED") or
                record["incomplete_intents"]!=sorted(intents.keys()-outcomes.keys())):
            raise ValueError("audit STOP or incomplete intent summary differs")
    final=records[-1]
    summary={"schema":"sociolab.observation-operation-audit-inspection.v1",
        "status":final["status"] if final["kind"]=="STOP" else "NO_STOP",
        "records":len(records),"intents":len(intents),"outcomes":len(outcomes),
        "incomplete_intents":len(intents)-len(outcomes),
        "remaining_intent_budget":MAX_AUDIT_REQUESTS-len(intents),
        "final_record_hash":final["record_hash"],"bytes":size,
        "file_sha256":digest.hexdigest(),
        "chain_verified":True,"externally_authenticated":False}
    return records,intents,outcomes,summary


def inspect_operation_audit(path,*,expected_sha256=None):
    """Return aggregate evidence; optionally compare an independently kept digest."""
    _,_,_,summary=read_operation_audit(path)
    if expected_sha256 is not None:
        if (type(expected_sha256) is not str or len(expected_sha256)!=64 or
                any(ch not in "0123456789abcdef" for ch in expected_sha256)):
            raise ValueError("expected audit SHA-256 must be 64 lowercase hexadecimal characters")
        if summary["file_sha256"]!=expected_sha256:
            raise ValueError("audit file SHA-256 differs from expected digest")
    return summary


def archive_operation_audit(path,destination,*,max_archive_bytes):
    """Publish one verified stopped audit without overwriting or deleting input.

    The caller must stop the source owner first. A verified NO_STOP prefix is
    retained as incomplete, not repaired. The dedicated archive directory is
    owned and protected; its advisory lock serializes this command's publishers.
    """
    import fcntl
    if type(max_archive_bytes) is not int or max_archive_bytes<=0:
        raise ValueError("explicit positive archive byte budget required")
    records,_,_,summary=read_operation_audit(path)
    target=Path(destination).absolute()
    if target.suffix!=".jsonl" or target.name.startswith("."):
        raise ValueError("archive destination must be a visible .jsonl filename")
    directory=os.open(target.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        info=os.fstat(directory)
        if info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)&0o077:
            raise ValueError("archive directory must be private and owned")
        try:
            fcntl.flock(directory,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("audit archive directory is already in use") from error
        # Count every retained private regular file, including any interrupted
        # staging file. Do not silently skip entries or invent retention policy.
        count=0
        used=0
        with os.scandir(directory) as entries:
            for entry in entries:
                item=entry.stat(follow_symlinks=False)
                if (not stat.S_ISREG(item.st_mode) or item.st_uid!=os.geteuid() or
                        stat.S_IMODE(item.st_mode)&0o077):
                    raise ValueError("archive entries must be private owned regular files")
                if entry.name==target.name:
                    raise FileExistsError("audit archive destination already exists")
                count+=1
                used+=item.st_size
                if count>=MAX_ARCHIVE_FILES or used+summary["bytes"]>max_archive_bytes:
                    raise ValueError("audit archive retention budget exceeded")
        if used+summary["bytes"]>max_archive_bytes:
            raise ValueError("audit archive retention budget exceeded")
        pending=".pending-"+uuid4().hex+".jsonl"
        fd=os.open(pending,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,dir_fd=directory)
        try:
            with os.fdopen(fd,"wb") as stream:
                # The shared reader already required these canonical bytes
                # exactly. No unverified second read of the source pathname.
                for record in records:
                    stream.write(_record_bytes(record))
                stream.flush()
                os.fsync(stream.fileno())
            os.link(pending,target.name,src_dir_fd=directory,dst_dir_fd=directory,
                follow_symlinks=False)
        finally:
            os.unlink(pending,dir_fd=directory)
        os.fsync(directory)
        return {"schema":"sociolab.observation-audit-archive.v1",
            "audit":summary,"archive_files":count+1,
            "archive_bytes":used+summary["bytes"],
            "archive_byte_limit":max_archive_bytes,"archive_file_limit":MAX_ARCHIVE_FILES}
    finally:
        os.close(directory)
