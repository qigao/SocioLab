"""Single-writer, atomic private society checkpoints and a public projection.

The checkpoint is authoritative. The observer's journal file is only a
projection; a process interruption between the two replacements is repaired
by publishing the verified committed checkpoint, never by rerunning decisions.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile

from ._json import unique_object
from .events import EventDataset, load_event_dataset
from .snapshots import content_hash

SCHEMA="sociolab.society-checkpoint.v1"
CHECKPOINT="checkpoint.json"
JOURNAL="society.json"


@contextmanager
def writer(directory):
    """OS-owned nonblocking lock; process termination releases the lock."""
    with (directory/".writer.lock").open("a+b") as lock:
        if os.name=="nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def _replace(path,value):
    # Exclusive same-directory temporary file; a killed process's
    # temporary files are never interpreted as a committed state.
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,
            prefix="."+path.name+".",delete=False) as stream:
        staging=Path(stream.name)
        try:
            json.dump(value,stream,ensure_ascii=False,sort_keys=True,allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            staging.unlink()
            raise
    try:
        os.replace(staging,path)
    finally:
        if staging.exists():
            staging.unlink()


def pack(journal,evidence):
    value={"schema":SCHEMA,"journal":journal.to_dict(),"evidence":evidence}
    value["checkpoint_hash"]=content_hash(value)
    return value


def load(directory):
    with (directory/CHECKPOINT).open(encoding="utf-8") as stream:
        value=json.load(stream,object_pairs_hook=unique_object)
    if (type(value) is not dict or set(value)!={"schema","journal","evidence","checkpoint_hash"} or
            value["schema"]!=SCHEMA or value["checkpoint_hash"]!=content_hash(
                {k:v for k,v in value.items() if k!="checkpoint_hash"})):
        raise ValueError("invalid society checkpoint integrity")
    journal=EventDataset.from_mapping(value["journal"])
    return journal,value["evidence"]


def publish(directory,journal,evidence):
    _replace(directory/CHECKPOINT,pack(journal,evidence))
    _replace(directory/JOURNAL,journal.to_dict())


def synchronize_projection(directory,journal,evidence):
    path=directory/JOURNAL
    if path.exists():
        existing=load_event_dataset(path)
        if existing.content_hash==journal.content_hash:
            return
        expected=journal.to_dict()
        actual=existing.to_dict()
        rows=actual.pop("records")
        prefix=expected.pop("records")
        anchors={r["journal_hash"] for r in evidence["rounds"]}
        anchors.add(evidence["initial_journal_hash"])
        if (actual!=expected or rows!=prefix[:len(rows)] or
                existing.content_hash not in anchors):
            raise ValueError("published journal is not a closed checkpoint prefix")
    _replace(path,journal.to_dict())
