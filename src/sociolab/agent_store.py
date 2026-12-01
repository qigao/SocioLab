"""Incremental transactional persistence for the fictional society.

The SQLite store is the sole durable run state. Each closed tick inserts
its receipt suffix, new content-addressed message bodies, and decision
evidence in one transaction. A journal export contains public events only.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
import sqlite3

from ._json import unique_object
from .events import EventDataset, load_event_dataset
from .snapshots import content_hash

DATABASE="society.sqlite3"
SCHEMA_VERSION=2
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
    evidence_chain_hash TEXT NOT NULL,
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
        start=previous._receipt_count
        prior=db.execute("SELECT journal_hash FROM commits WHERE receipt_cutoff=?",(start,)).fetchone()
        if previous._header()!=header or start>cutoff or prior!=(previous.content_hash,):
            raise ValueError("society store no longer extends observed journal prefix")
        if start==cutoff:
            if previous.content_hash!=anchor:
                raise ValueError("society store head changed without an appended round")
            return previous
    # Only receive new public event rows when following an established head.
    tail=db.execute("SELECT receipt,tick,record FROM events WHERE receipt>? ORDER BY receipt",(start,))
    for receipt,at,raw in tail:
        record=_decode(raw)
        if receipt!=start+len(records)+1 or record["ingest_seq"]!=receipt or record["occurred_at"]!=at:
            raise ValueError("society store receipt index differs from event")
        records.append(record)
    if start+len(records)!=cutoff or not records or records[-1]["occurred_at"]!=tick:
        raise ValueError("society store has an incomplete or uncommitted event suffix")
    journal=(EventDataset.from_mapping({**header,"records":records}) if previous is None
             else previous._extend_receipts(records))
    if journal.content_hash!=anchor:
        raise ValueError("society store journal hash mismatch")
    return journal


def _evidence_anchor(previous,tick,cutoff,journal_hash,header,round_,bodies):
    """One domain-separated private commit digest; independent of earlier bytes."""
    return content_hash({"schema":"sociolab.society-store-evidence.v2",
        "previous":previous,"tick":tick,"receipt_cutoff":cutoff,
        "journal_hash":journal_hash,"header":header,"round":round_,"bodies":bodies})


def _validate_bodies(bodies):
    for key,body in bodies.items():
        if type(body) is not str or key!="sha256:"+sha256(body.encode("utf-8")).hexdigest():
            raise ValueError("society store private message content hash mismatch")


def _load(db):
    head=_head(db)
    journal=_journal(db,head)
    tick,_,anchor=head
    evidence=_decode(db.execute("SELECT evidence_header FROM run WHERE id=1").fetchone()[0])
    rounds=[]
    bodies={}
    body_rows=db.execute("SELECT content_hash,first_tick,body FROM message_bodies ORDER BY first_tick,content_hash")
    introductions=groupby(body_rows,key=lambda row:row[1])
    introduction=next(introductions,None)
    anchors=db.execute("SELECT tick,receipt_cutoff,journal_hash,evidence_chain_hash,round_evidence "
        "FROM commits ORDER BY tick")
    batches=groupby(journal._iter_receipts_after(),key=lambda row:row["occurred_at"])
    previous=0
    chain=None
    previous_journal_hash=None
    expected=0
    for at,cutoff,digest,stored_chain,raw in anchors:
        batch=next(batches,None)
        if (at!=expected or batch is None or batch[0]!=at or
                previous+sum(1 for _ in batch[1])!=cutoff):
            raise ValueError("society store commit index is not an exact closed round")
        new_bodies={}
        if introduction is not None:
            if introduction[0]<at or introduction[0]==0:
                raise ValueError("society store message body has no committed introduction")
            if introduction[0]==at:
                new_bodies={key:body for key,_,body in introduction[1]}
                _validate_bodies(new_bodies)
                introduction=next(introductions,None)
                bodies.update(new_bodies)
        if at==0:
            if digest!=evidence["initial_journal_hash"] or raw is not None:
                raise ValueError("society store initialization anchor mismatch")
            round_=None
        else:
            round_=_decode(raw)
            if (round_["tick"]!=at or round_["journal_hash"]!=digest or
                    round_["decision_audit"]["previous_journal_hash"]!=previous_journal_hash):
                raise ValueError("society store round evidence anchor mismatch")
            rounds.append(round_)
        chain=_evidence_anchor(chain,at,cutoff,digest,evidence if at==0 else None,
            round_,new_bodies)
        if chain!=stored_chain:
            raise ValueError("society store private evidence hash mismatch")
        previous=cutoff
        previous_journal_hash=digest
        expected+=1
    if expected!=tick+1 or next(batches,None) is not None:
        raise ValueError("society store commit sequence is incomplete")
    if introduction is not None:
        raise ValueError("society store message body has no committed introduction")
    evidence.update(journal_hash=anchor,rounds=rounds,bodies=bodies)
    evidence["evidence_hash"]=content_hash(evidence)
    return journal,evidence,chain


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
        journal,evidence,_=_load(db)
        return journal,evidence


def load_society_journal(path):
    """Consume a live run store or a standalone exported event journal."""
    path=Path(path)
    if path.suffix==".sqlite3":
        return read_journal(path)
    return load_event_dataset(path)


class _Store:
    def __init__(self,db,checkpoint,chain):
        self.db=db
        self.checkpoint=checkpoint
        self._journal=None if checkpoint is None else checkpoint[0]
        self._tick=-1 if checkpoint is None else len(checkpoint[1]["rounds"])
        self._body_keys=set() if checkpoint is None else set(checkpoint[1]["bodies"])
        self._chain=chain

    def append(self,journal,delta):
        """Publish one new private evidence delta with its exact public suffix."""
        if type(delta) is not dict or set(delta)!={"tick","header","round","bodies"}:
            raise ValueError("society store requires a private commit delta")
        tick,header,round_,bodies=(delta[k] for k in ("tick","header","round","bodies"))
        if type(tick) is not int or tick!=self._tick+1 or type(bodies) is not dict:
            raise ValueError("society store requires the next closed tick")
        if self._journal is None:
            if header is None or round_ is not None or bodies or header["initial_journal_hash"]!=journal.content_hash:
                raise ValueError("society store requires exact initialization")
            tail=journal.records
        else:
            tail=journal._receipts_after(self._journal)
            if (header is not None or type(round_) is not dict or round_["tick"]!=tick or
                    round_["journal_hash"]!=journal.content_hash or
                    round_["decision_audit"]["previous_journal_hash"]!=self._journal.content_hash or
                    self._body_keys.intersection(bodies)):
                raise ValueError("society store append must extend exact committed evidence")
        if not tail or any(r["occurred_at"]!=tick for r in tail):
            raise ValueError("society store requires one complete anchored round")
        _validate_bodies(bodies)
        chain=_evidence_anchor(self._chain,tick,journal._receipt_count,journal.content_hash,header,round_,bodies)
        round_json=None if tick==0 else _json(round_)
        with self.db:
            if tick==0:
                self.db.execute("INSERT INTO run VALUES(1,?,?)",(_json(journal._header()),_json(header)))
            self.db.execute("INSERT INTO commits VALUES(?,?,?,?,?)",
                (tick,journal._receipt_count,journal.content_hash,chain,round_json))
            self.db.executemany("INSERT INTO events VALUES(?,?,?)",
                ((r["ingest_seq"],tick,_json(r)) for r in tail))
            self.db.executemany("INSERT INTO message_bodies VALUES(?,?,?)",
                ((key,tick,body) for key,body in sorted(bodies.items())))
        self._journal=journal
        self._tick=tick
        self._chain=chain
        self._body_keys.update(bodies)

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
                chain=None
            else:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN")
                with db:
                    journal,evidence,chain=_load(db)
                    checkpoint=(journal,evidence)
            yield _Store(db,checkpoint,chain)
