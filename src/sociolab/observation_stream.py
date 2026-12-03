"""Bounded, single-writer synthetic observation stream with exact replay parity.

Only the internally generated bridge point profile is admitted to this cache.
The original receipt files remain authoritative; restart reconstructs the cache.
"""
from contextlib import contextmanager
from copy import deepcopy

from . import observation_journal_bridge as bridge
from . import observation_store as store
from . import observation_timeline as timeline
from . import network_tracking as tracking
from . import snapshots
from .events import EventDataset, ingest_records, _FixedRosterJournal
from .semantic_llm import _digest
from .observation_protocol import _time
from .observation_point_index import _PointFactIndex
from .relation_blocks import KIND

SCHEMA="sociolab.observation-tracking-stream-receipt.v2"
POINT_KINDS={KIND,"membership.observed","coverage.observed"}


def _bind_prefix(value,cutoff,prefix):
    """Bind one owned view to the common journal prefix; no history copy."""
    metadata,history=prefix
    return {**value,"dataset":metadata,"knowledge_cutoff":cutoff,
        "provenance":{**value["provenance"],"record_history":history}}


def _rebind(view,cutoff,prefix):
    # The exact-point index proves that no selected fact of this view was
    # affected. Reuse its immutable payload and fingerprints, changing only
    # the canonical provenance and hash.
    value=_bind_prefix(view["snapshot"],cutoff,prefix)
    value.pop("content_hash")
    value["content_hash"]=snapshots.content_hash(value)
    return {**view,"snapshot":value}


class _IncrementalProjection(bridge._Projection):
    def __init__(self,cache):
        super().__init__()
        self.cache=cache
        self.materializations=0
        self.rebindings=0
        self.point_records_selected=0
        self.index_lookups=0
        self.network_index=None
        self.behavior_index=None
        self._network_admission=None
        self._behavior_admission=None
        self.recovery=None

    def visit(self,state):
        initial=self.network_state is None
        if initial:
            self._points={_time(w["observed_at"]) for w in state["frozen"]["protocol"]["waves"]}
        super().visit(state)
        if initial:
            self.materializations+=len(self.network_state["views"])

    def _initialize_network(self,dataset,registration):
        result=super()._initialize_network(dataset,registration)
        self._network_admission=_FixedRosterJournal(dataset,POINT_KINDS)
        self.network_index=_PointFactIndex(self._network_admission,self._points)
        first=result["views"][0]["snapshot"]
        prefix=first["dataset"],first["provenance"]["record_history"]
        for view in result["views"]:
            view["snapshot"]=_bind_prefix(view["snapshot"],result["knowledge_cutoff"],prefix)
        return result

    def _load_network(self):
        # This EventDataset is immutable and was admitted by the original
        # importer; no serialized caller state is accepted on this path.
        return self._network_admission.dataset

    def _batches(self,n,b,network,behavior,checkpoint):
        if self.network_state is None:
            return (bridge._batch_from_heads({},network,checkpoint),
                bridge._batch_from_heads({},behavior,checkpoint))
        return (bridge._batch_from_heads(self._network_admission._latest,network,checkpoint),
            bridge._batch_from_heads(self._behavior_admission._latest,behavior,checkpoint))

    def _ingest_behavior(self,dataset,batch,at):
        if not batch:
            return dataset
        if self._behavior_admission is None:
            updated=ingest_records(dataset,batch,received_at=at)
            self._behavior_admission=_FixedRosterJournal(updated,{"actor.attribute.observed"})
            self.behavior_index=_PointFactIndex(self._behavior_admission,self._points)
        else:
            updated=self._behavior_admission.append(batch,received_at=at)
            self.behavior_index.advance()
        return updated

    def _verify(self,state):
        def lookup(kind,at):
            index=self.network_index if kind==KIND else self.behavior_index
            self.index_lookups+=1
            return index.records_at(at,kind)
        return bridge._verify_projection(state,self.network_state,self.behavior,lookup=lookup)

    def _apply_network(self,dataset,batch,at):
        # The journal owner admits the tail; the point index only selects
        # its affected source times.
        before=self.network_state
        if not batch:
            return {"state":before,"transition":tracking._transition(before,before)}
        updated=self._network_admission.append(batch,received_at=at)
        if updated is dataset:
            return {"state":before,"transition":tracking._transition(before,before)}
        dirty=self.network_index.advance()
        records=updated.records
        registered=before["registration"]
        # Bind the original full-prefix hashes/history once for all views.
        prefix=snapshots._snapshot_prefix(updated,records,len(records))
        views=[]
        for old,declared in zip(before["views"],registered["views"]):
            point=_time(declared["view"]["at"])
            if point in dirty:
                selected=self.network_index.records_at(point)
                self.point_records_selected+=len(selected)
                snap=snapshots._materialize_indexed_point(updated,declared["view"],len(records),
                    selected,self._network_admission._entities,prefix)
                value=_bind_prefix(snap.to_dict(),len(records),prefix)
                views.append({"view_id":declared["view_id"],"snapshot":value,
                    "fingerprints":tracking._fingerprints(snap)})
                self.materializations+=1
            else:
                views.append(_rebind(old,len(records),prefix))
                self.rebindings+=1
        after=tracking._state(updated,deepcopy(registered),views,before["sequence"]+1,before["content_hash"])
        return {"state":after,"transition":tracking._transition(before,after)}

    def checkpoint_state(self):
        """Persist the journal once, without repeated per-view prefix fields."""
        views=[]
        for view in self.network_state["views"]:
            snapshot={key:value for key,value in view["snapshot"].items()
                if key not in {"dataset","knowledge_cutoff"}}
            snapshot["provenance"]={"selected_records":snapshot["provenance"]["selected_records"]}
            views.append({**view,"snapshot":snapshot})
        return {**self.network_state,"views":views}

    def restore(self,state,network_state,behavior,rows):
        """Restore only a checkpoint authenticated by the private recovery owner."""
        protocol=state["frozen"]["protocol"]
        bridge._limits(protocol)
        sequence=state["head"]["sequence"]
        if (not 0<=sequence<bridge.MAX_CHECKPOINTS or len(rows)!=sequence+1 or
                any(row["receipt_sequence"]!=i for i,row in enumerate(rows))):
            raise ValueError("invalid cached projection sequence")
        self._points={_time(w["observed_at"]) for w in protocol["waves"]}
        network=EventDataset.from_mapping(network_state["dataset"])
        behavior=EventDataset.from_mapping(behavior)
        records=network.records
        prefix=snapshots._snapshot_prefix(network,records,len(records))
        views=[]
        for view in network_state["views"]:
            value=view["snapshot"]
            if (set(value["provenance"])!={"selected_records"} or
                    "dataset" in value or "knowledge_cutoff" in value):
                raise ValueError("checkpoint must use compact snapshot provenance")
            views.append({**view,"snapshot":_bind_prefix(value,len(records),prefix)})
        network_state={**network_state,"views":views}
        if network_state["content_hash"]!=snapshots.content_hash(
                {k:v for k,v in network_state.items() if k!="content_hash"}):
            raise ValueError("cached network state digest mismatch")
        tail=rows[-1]
        if (tail["receipt_checkpoint_hash"]!=state["head"]["content_hash"] or
                tail["network_state_hash"]!=network_state["content_hash"] or
                tail["behavior_journal_hash"]!=behavior.content_hash or
                tail["network_knowledge_cutoff"]!=len(network.records) or
                tail["behavior_knowledge_cutoff"]!=len(behavior.records) or
                len(network.records)+len(behavior.records)>bridge.MAX_DERIVED_RECORDS):
            raise ValueError("cached projection does not bind its receipt and journals")
        # Restoration is the external serialized boundary, even though
        # the caller already authenticated the cache. Admit each snapshot
        # and its fingerprints once before using owned values.
        for view in network_state["views"]:
            snapshot=snapshots.NetworkSnapshot.from_mapping(view["snapshot"])
            if tracking._fingerprints(snapshot)!=view["fingerprints"]:
                raise ValueError("cached snapshot fingerprints differ")
        self.network_state=network_state
        self._network_admission=_FixedRosterJournal(network,POINT_KINDS)
        self._behavior_admission=_FixedRosterJournal(behavior,{"actor.attribute.observed"})
        self.behavior=behavior
        self.rows=rows
        self.last=state
        self.network_index=_PointFactIndex(self._network_admission,self._points)
        self.behavior_index=_PointFactIndex(self._behavior_admission,self._points)
        if (set(self._network_admission._entities)!=set(protocol["actors"]) or
                self._network_admission._entities!=self._behavior_admission._entities):
            raise ValueError("checkpoint roster differs from frozen protocol")
        if self._verify(state)!=tail["waves"]:
            raise ValueError("cached projection differs from current source packet verification")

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
                "timeline_cache_misses":self.cache.misses,
                "network_records_indexed":self.network_index.count,
                "behavior_records_indexed":self.behavior_index.count,
                "dirty_point_records_selected":self.point_records_selected,
                "point_verification_lookups":self.index_lookups},
            "raw_journals_exported":False,"actor_tokens_exported":False,
            "automatic_wall_clock_tracking":False,"public_release_safe":False}
        if self.recovery is not None:
            result["recovery"]=deepcopy(self.recovery)
        result["result_hash"]=_digest(result)
        return result


@contextmanager
def _tracking_writer(path,*,checkpoint_key=None,checkpoint_every=8,
        change_feed=None,emit_changes=False,analysis_worker=None):
    """Own one incremental projection for either transport."""
    if emit_changes and change_feed is None:
        from .observation_changes import ObservationChangeFeed
        change_feed=ObservationChangeFeed()
    cache=timeline._TimelineCache()
    projection=_IncrementalProjection(cache)
    recovery=None
    if checkpoint_key is not None:
        from .observation_checkpoint import _Recovery
        recovery=_Recovery(projection,checkpoint_key,checkpoint_every)
    elif checkpoint_every!=8:
        raise ValueError("checkpoint interval requires a checkpoint key")
    with store._writer_session(path,projection=projection,cache=cache,recovery=recovery,
            feed=change_feed,emit_changes=emit_changes,worker=analysis_worker) as writer:
        yield writer


def consume_observation_tracking_stream(path,source,output,*,checkpoint_key=None,checkpoint_every=8,
        change_feed=None,emit_changes=False,analysis_worker=None):
    """Commit JSONL using the single incremental receipt writer."""
    with _tracking_writer(path,checkpoint_key=checkpoint_key,
            checkpoint_every=checkpoint_every,change_feed=change_feed,
            emit_changes=emit_changes,analysis_worker=analysis_worker) as writer:
        return store._consume(writer,source,output)
