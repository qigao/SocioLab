"""Bounded, single-writer synthetic observation stream with exact replay parity.

Only the internally generated bridge point profile is admitted to this cache.
The original receipt files remain authoritative; restart reconstructs the cache.
"""
from copy import deepcopy

from . import observation_journal_bridge as bridge
from . import observation_store as store
from . import observation_timeline as timeline
from . import network_tracking as tracking
from . import snapshots
from .events import ingest_records
from .semantic_llm import _digest
from .observation_protocol import _time

SCHEMA="sociolab.observation-tracking-stream-receipt.v1"
POINT_KINDS={"relation.observed","membership.observed","coverage.observed"}


def _rebind(view,dataset,records,history,dataset_hash,records_hash):
    # The selected graph and evidence are unchanged at this point, but the
    # original snapshot format binds the ENTIRE receipt prefix, not just
    # selected records. Rebind that provenance without reconstructing edges.
    value=deepcopy(view["snapshot"])
    value.pop("content_hash")
    value["dataset"]["content_hash"]=dataset_hash
    value["dataset"]["known_records_hash"]=records_hash
    value["knowledge_cutoff"]=len(records)
    value["provenance"]["record_history"]=history
    snapshot=snapshots.NetworkSnapshot.create(value)
    return {"view_id":view["view_id"],"snapshot":snapshot.to_dict(),
        "fingerprints":tracking._fingerprints(snapshot)}


class _IncrementalProjection(bridge._Projection):
    def __init__(self,cache):
        super().__init__()
        self.cache=cache
        self.materializations=0
        self.rebindings=0

    def visit(self,state):
        initial=self.network_state is None
        super().visit(state)
        if initial:
            self.materializations+=len(self.network_state["views"])

    def _apply_network(self,dataset,batch,at):
        # No arbitrary serialized state is accepted here. The only caller
        # is the owned bridge, starting from the original tracker.
        before=self.network_state
        if not batch:
            return {"state":before,"transition":tracking._transition(before,before)}
        updated=ingest_records(dataset,batch,received_at=at)
        old_records=dataset.records
        records=updated.records
        tail=records[len(old_records):]
        prior={r["record_id"]:r for r in old_records}
        registered=before["registration"]
        points={_time(v["view"]["at"]) for v in registered["views"]}
        dirty=set()
        for record in tail:
            # Only point-local records from the derived bridge are safe to
            # reuse. Guard both sides of a supersession, not only its new body.
            point=_time(record["occurred_at"])
            interval=record["valid_interval"]
            if (record["kind"] not in POINT_KINDS or point not in points or
                    (record["kind"]=="relation.observed" and interval is not None) or
                    (record["kind"]!="relation.observed" and
                     (interval is None or _time(interval[0])!=point or
                      _time(interval[1])!=point+1))):
                raise RuntimeError("incremental bridge requires immutable roster and exact point facts")
            if record["supersedes"] is not None:
                predecessor=prior[record["supersedes"]]
                if (predecessor["kind"]!=record["kind"] or
                        predecessor["occurred_at"]!=record["occurred_at"] or
                        predecessor["valid_interval"]!=interval):
                    raise RuntimeError("incremental bridge predecessor changed point scope")
            dirty.add(point)
            prior[record["record_id"]]=record
        if not tail:
            return {"state":before,"transition":tracking._transition(before,before)}
        # Build the canonical provenance once for all untouched views.
        history=[{"record_id":r["record_id"],"fact_id":r["fact_id"],
            "source_system":r["source"]["system"],"operation":r["operation"],
            "supersedes":r["supersedes"],"kind":r["kind"],"ingest_seq":r["ingest_seq"]}
            for r in records]
        dataset_hash=snapshots.content_hash(updated.to_dict())
        records_hash=snapshots.content_hash(list(records))
        views=[]
        for old,declared in zip(before["views"],registered["views"]):
            if _time(declared["view"]["at"]) in dirty:
                snap=snapshots.materialize_snapshot(updated,declared["view"],
                    knowledge_cutoff=len(records))
                views.append({"view_id":declared["view_id"],"snapshot":snap.to_dict(),
                    "fingerprints":tracking._fingerprints(snap)})
                self.materializations+=1
            else:
                views.append(_rebind(old,updated,records,history,dataset_hash,records_hash))
                self.rebindings+=1
        after=tracking._state(updated,deepcopy(registered),views,before["sequence"]+1,before["content_hash"])
        return {"state":after,"transition":tracking._transition(before,after)}

    def receipt(self,receipt):
        # A duplicate returns its original derived checkpoint; the receipt
        # separately records the current authoritative head.
        row=self.rows[receipt["sequence"]]
        if row["receipt_checkpoint_hash"]!=receipt["checkpoint_hash"]:
            raise RuntimeError("stream receipt differs from cached checkpoint")
        result={"schema":SCHEMA,"receipt":receipt,"bridge_checkpoint":deepcopy(row),
            "work":{"snapshot_materializations":self.materializations,
                "snapshot_provenance_rebindings":self.rebindings,
                "timeline_cache_hits":self.cache.hits,
                "timeline_cache_misses":self.cache.misses},
            "raw_journals_exported":False,"actor_tokens_exported":False,
            "automatic_wall_clock_tracking":False,"public_release_safe":False}
        result["result_hash"]=_digest(result)
        return result


def consume_observation_tracking_stream(path,source,output):
    """Replay once, then emit one aggregate receipt per committed JSONL line.

    One process owns the original store lock until EOF. Prepare derived state
    before publication; acknowledge only after the authoritative store commit.
    No second persistent journal or cache is written. Failures terminate the
    session; the next invocation reconstructs from the original store.
    """
    cache=timeline._TimelineCache()
    projection=_IncrementalProjection(cache)
    return store.consume_observation_stream(path,source,output,
        _projection=projection,_timeline_cache=cache)
