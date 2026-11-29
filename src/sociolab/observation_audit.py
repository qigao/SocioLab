"""Durable bounded operational audit for a mutually authenticated listener.

Each listener lifetime owns a new private file. Intents precede dispatch,
outcomes follow dispatch, and neither records source measurements or errors
containing untrusted text. The hash chain is not an authenticated signature.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
from threading import Lock

from .semantic_llm import _digest
from .tracking_store import _fsync_directory

SCHEMA="sociolab.observation-operation-audit.v1"
MAX_AUDIT_REQUESTS=32768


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
        raw=json.dumps(record,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")+b"\n"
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


def _verify_closed_records(records):
    """Verify the chain and intent/outcome pairing of a completed listener.

    Shared native acceptance check for the actual retained audit records,
    not a signature verifier or reconstruction of an interrupted log.
    """
    if (not 2<=len(records)<=2*MAX_AUDIT_REQUESTS+2 or
            records[0]["kind"]!="START" or records[-1]["kind"]!="STOP"):
        raise ValueError("audit does not have a bounded completed lifetime")
    previous=None
    intents={}
    outcomes={}
    for i,record in enumerate(records):
        if (record["schema"]!=SCHEMA or type(record["sequence"]) is not int or
                record["sequence"]!=i or record["previous_hash"]!=previous or
                record["record_hash"]!=_digest({k:v for k,v in record.items() if k!="record_hash"})):
            raise ValueError("audit record sequence or hash chain differs")
        previous=record["record_hash"]
        if 0<i<len(records)-1:
            if record["kind"]=="INTENT":
                intents[i]=record
            elif record["kind"]=="OUTCOME":
                ticket=record["intent"]
                if type(ticket) is not int or ticket not in intents or ticket in outcomes:
                    raise ValueError("audit outcome has no unique preceding intent")
                outcomes[ticket]=record
            else:
                raise ValueError("unexpected audit record in listener lifetime")
    if (len(intents)>MAX_AUDIT_REQUESTS or
            records[-1]["incomplete_intents"]!=sorted(intents.keys()-outcomes.keys())):
        raise ValueError("audit intent budget or incomplete intent summary differs")
    return intents,outcomes
