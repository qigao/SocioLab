"""Incremental transactional persistence for the fictional society.

The SQLite store is the sole durable run state. Each closed tick inserts
its receipt suffix, new content-addressed message bodies, and decision
evidence in one transaction. A journal export contains public events only.
"""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3

from ._json import unique_object
from .events import EventDataset, load_event_dataset
from .snapshots import content_hash

DATABASE="society.sqlite3"
SCHEMA_VERSION=1
_DDL="""
CREATE TABLE run (
    id INTEGER PRIMARY KEY CHECK (id=1),
    journal_header TEXT NOT NULL,
    evidence_header TEXT NOT NULL
);
CREATE TABLE commits (
    tick INTEGER PRIMARY KEY CHECK (tick>=0),
    receipt_cutoff INTEGER NOT NULL UNIQUE CHECK (receipt_cutoff>0),
    journal_hash TEXT NOT NULL,
    evidence_hash TEXT NOT NULL,
    round_evidence TEXT,
    CHECK ((tick=0 AND round_evidence IS NULL) OR
           (tick>0 AND round_evidence IS NOT NULL))
);
CREATE TABLE events (
    receipt INTEGER PRIMARY KEY CHECK (receipt>0),
    tick INTEGER NOT NULL REFERENCES commits(tick),
    record TEXT NOT NULL
);
CREATE TABLE message_bodies (
    content_hash TEXT PRIMARY KEY,
    first_tick INTEGER NOT NULL REFERENCES commits(tick),
    body TEXT NOT NULL
);
"""


def _json(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False)


def _decode(value):
    return json.loads(value,object_pairs_hook=unique_object)


@contextmanager
def _writer_lock(directory):
    """Hold the run lease across inference as well as the commit."""
    with (directory/".writer.lock").open("a+b") as lock:
        if os.name=="nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def _head(db):
    if db.execute("PRAGMA user_version").fetchone()[0]!=SCHEMA_VERSION:
        raise ValueError("unsupported society store schema")
    head=db.execute("SELECT tick,receipt_cutoff,journal_hash "
        "FROM commits ORDER BY tick DESC LIMIT 1").fetchone()
    if head is None:
        raise ValueError("society store has no closed initialization")
    return head


def _journal(db,head,previous=None):
    tick,cutoff,anchor=head
    header=_decode(db.execute("SELECT journal_header FROM run WHERE id=1").fetchone()[0])
    records=[]
    start=0
    if previous is not None:
        value=previous.to_dict()
        records=value.pop("records")
        start=len(records)
        prior=db.execute("SELECT journal_hash FROM commits WHERE receipt_cutoff=?",(start,)).fetchone()
        if value!=header or start>cutoff or prior!=(previous.content_hash,):
            raise ValueError("society store no longer extends observed journal prefix")
        if start==cutoff:
            if previous.content_hash!=anchor:
                raise ValueError("society store head changed without an appended round")
            return previous
    # Only receive new public event rows when following an established head.
    tail=db.execute("SELECT receipt,tick,record FROM events WHERE receipt>? ORDER BY receipt",(start,))
    for receipt,at,raw in tail:
        record=_decode(raw)
        if receipt!=len(records)+1 or record["ingest_seq"]!=receipt or record["occurred_at"]!=at:
            raise ValueError("society store receipt index differs from event")
        records.append(record)
    if len(records)!=cutoff or records[-1]["occurred_at"]!=tick:
        raise ValueError("society store has an incomplete or uncommitted event suffix")
    journal=EventDataset.from_mapping({**header,"records":records})
    if journal.content_hash!=anchor:
        raise ValueError("society store journal hash mismatch")
    return journal


def _load(db):
    head=_head(db)
    journal=_journal(db,head)
    tick,_,anchor=head
    evidence_hash=db.execute("SELECT evidence_hash FROM commits WHERE tick=?",(tick,)).fetchone()[0]
    evidence=_decode(db.execute("SELECT evidence_header FROM run WHERE id=1").fetchone()[0])
    rounds=[]
    anchors=db.execute("SELECT tick,receipt_cutoff,journal_hash,round_evidence "
        "FROM commits ORDER BY tick").fetchall()
    if len(anchors)!=tick+1:
        raise ValueError("society store commit sequence is incomplete")
    previous=0
    records=journal.records
    for expected,(at,cutoff,digest,raw) in enumerate(anchors):
        if (at!=expected or not previous<cutoff<=len(records) or records[cutoff-1]["occurred_at"]!=at
                or any(r["occurred_at"]!=at for r in records[previous:cutoff])):
            raise ValueError("society store commit index is not an exact closed round")
        if at==0:
            if digest!=evidence["initial_journal_hash"] or raw is not None:
                raise ValueError("society store initialization anchor mismatch")
        else:
            round_=_decode(raw)
            if round_["tick"]!=at or round_["journal_hash"]!=digest:
                raise ValueError("society store round evidence anchor mismatch")
            rounds.append(round_)
        previous=cutoff
    bodies={key:body for key,body in db.execute("SELECT content_hash,body FROM message_bodies ORDER BY content_hash")}
    evidence.update(journal_hash=anchor,rounds=rounds,bodies=bodies)
    if content_hash(evidence)!=evidence_hash:
        raise ValueError("society store private evidence hash mismatch")
    evidence["evidence_hash"]=evidence_hash
    return journal,evidence


@contextmanager
def _reader(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        with db:
            yield db


def read_journal(path,previous=None):
    """Read an atomically committed public journal, never private columns."""
    with _reader(path) as db:
        return _journal(db,_head(db),previous)


def load(directory):
    """Restore the entire retained run; caller verifies the society replay."""
    with _reader(Path(directory)/DATABASE) as db:
        return _load(db)


def load_society_journal(path):
    """Consume a live run store or a standalone exported event journal."""
    path=Path(path)
    if path.suffix==".sqlite3":
        return read_journal(path)
    return load_event_dataset(path)


class _Store:
    def __init__(self,db,checkpoint):
        self.db=db
        self.checkpoint=checkpoint

    def append(self,journal,evidence):
        value=journal.to_dict()
        records=value.pop("records")
        tick=len(evidence["rounds"])
        header={k:v for k,v in evidence.items()
            if k not in {"journal_hash","rounds","bodies","evidence_hash"}}
        if self.checkpoint is None:
            if tick!=0 or not records or any(r["occurred_at"]!=0 for r in records):
                raise ValueError("society store requires exact initialization")
            start=0
            prior_bodies={}
        else:
            old,prior=self.checkpoint
            if journal.content_hash==old.content_hash:
                if evidence!=prior:
                    raise ValueError("unchanged store head has changed evidence")
                return
            before=old.to_dict()
            prefix=before.pop("records")
            start=len(prefix)
            prior_bodies=prior["bodies"]
            if (value!=before or records[:start]!=prefix or tick!=len(prior["rounds"])+1 or
                    evidence["rounds"][:-1]!=prior["rounds"] or
                    header!={k:v for k,v in prior.items()
                        if k not in {"journal_hash","rounds","bodies","evidence_hash"}} or
                    any(evidence["bodies"].get(k)!=v for k,v in prior_bodies.items())):
                raise ValueError("society store append must extend exact committed evidence")
        tail=records[start:]
        if (not tail or any(r["occurred_at"]!=tick for r in tail) or
                evidence["journal_hash"]!=journal.content_hash or
                content_hash({k:v for k,v in evidence.items() if k!="evidence_hash"})!=evidence["evidence_hash"]):
            raise ValueError("society store requires one complete anchored round")
        round_json=None if tick==0 else _json(evidence["rounds"][-1])
        with self.db:
            if tick==0:
                self.db.execute("INSERT INTO run VALUES(1,?,?)",(_json(value),_json(header)))
            self.db.execute("INSERT INTO commits VALUES(?,?,?,?,?)",
                (tick,len(records),journal.content_hash,evidence["evidence_hash"],round_json))
            self.db.executemany("INSERT INTO events VALUES(?,?,?)",
                ((r["ingest_seq"],tick,_json(r)) for r in tail))
            self.db.executemany("INSERT INTO message_bodies VALUES(?,?,?)",
                ((key,tick,body) for key,body in sorted(evidence["bodies"].items()) if key not in prior_bodies))
        self.checkpoint=(journal,evidence)


@contextmanager
def writer(directory,*,resume):
    directory=Path(directory)
    with _writer_lock(directory):
        path=directory/DATABASE
        if not resume:
            # Restrict the private database from its first creation.
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            os.close(fd)
        mode="rw"
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode="+mode,uri=True)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            if not resume:
                if db.execute("PRAGMA journal_mode=WAL").fetchone()[0]!="wal":
                    raise ValueError("society store requires WAL mode")
                db.execute("PRAGMA synchronous=FULL")
                db.executescript("BEGIN;"+_DDL+f"PRAGMA user_version={SCHEMA_VERSION};COMMIT;")
                checkpoint=None
            else:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN")
                with db:
                    checkpoint=_load(db)
            yield _Store(db,checkpoint)
