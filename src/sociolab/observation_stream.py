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
from .events import EventDataset, ingest_records, _FixedRosterJournal
from .semantic_llm import _digest
from .observation_protocol import _time
from .observation_point_index import _PointFactIndex

SCHEMA="sociolab.observation-tracking-stream-receipt.v1"
POINT_KINDS={"relation.observed","membership.observed","coverage.observed"}


def _rebind(view,cutoff,prefix):
    # The selected graph and evidence are unchanged at this point, but the
    # original snapshot format binds the ENTIRE receipt prefix, not just
    # selected records. Rebind that provenance without reconstructing edges.
    value=deepcopy(view["snapshot"])
    value.pop("content_hash")
    metadata,history=prefix
    value["dataset"]=metadata
    value["knowledge_cutoff"]=cutoff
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
            points={_time(w["observed_at"]) for w in state["frozen"]["protocol"]["waves"]}
            self.network_index=_PointFactIndex(points,POINT_KINDS)
            self.behavior_index=_PointFactIndex(points,{"actor.attribute.observed"})
        super().visit(state)
        if initial:
            self.materializations+=len(self.network_state["views"])

    def _initialize_network(self,dataset,registration):
        result=super()._initialize_network(dataset,registration)
        self._network_admission=_FixedRosterJournal(dataset,POINT_KINDS)
        return result

    def _load_network(self):
        # This EventDataset is immutable and was admitted by the original
        # importer; no serialized caller state is accepted on this path.
        if self._network_admission is None:
            raise RuntimeError("owned network journal is not initialized")
        return self._network_admission.dataset

    def _batches(self,n,b,network,behavior,checkpoint):
        return (bridge._batch_from_heads(self.network_index.heads,network,checkpoint),
            bridge._batch_from_heads(self.behavior_index.heads,behavior,checkpoint))

    def _ingest_behavior(self,dataset,batch,at):
        if not batch:
            return dataset
        if self._behavior_admission is None:
            updated=ingest_records(dataset,batch,received_at=at)
            self._behavior_admission=_FixedRosterJournal(updated,{"actor.attribute.observed"})
        else:
            updated=self._behavior_admission.append(batch,received_at=at)
        self.behavior_index.append(updated.records[self.behavior_index.count:])
        return updated

    def _verify(self,state):
        if not self.network_index.sealed:
            # First checkpoint has only the immutable entity roster.
            self.network_index.append(self.network_state["dataset"]["records"])
            self.network_index.seal()
            self.behavior_index.seal()
        if self.network_index.count!=self.network_state["knowledge_cutoff"]:
            raise RuntimeError("point index and network receipt cutoff differ")
        if set(self.network_index.entities)!=set(state["frozen"]["protocol"]["actors"]) or (
                self.network_index.entities!=self.behavior_index.entities):
            raise RuntimeError("point index and frozen roster differ")
        def lookup(kind,at):
            index=self.network_index if kind=="relation.observed" else self.behavior_index
            self.index_lookups+=1
            return index.records_at(at,kind)
        return bridge._verify_projection(state,self.network_state,self.behavior,lookup=lookup,_owned=True)

    def _apply_network(self,dataset,batch,at):
        # No arbitrary serialized index or state is accepted. The original
        # importer validates each appended journal before indexing its tail.
        before=self.network_state
        if self.network_index.count!=before["knowledge_cutoff"]:
            raise RuntimeError("point index and tracker cutoff differ")
        if not batch:
            return {"state":before,"transition":tracking._transition(before,before,_owned=True)}
        updated=self._network_admission.append(batch,received_at=at)
        records=updated.records
        tail=records[self.network_index.count:]
        dirty=self.network_index.append(tail)
        if not tail:
            return {"state":before,"transition":tracking._transition(before,before,_owned=True)}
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
                    selected,self.network_index.entities,prefix)
                views.append({"view_id":declared["view_id"],"snapshot":snap.to_dict(),
                    "fingerprints":tracking._fingerprints(snap)})
                self.materializations+=1
            else:
                views.append(_rebind(old,len(records),prefix))
                self.rebindings+=1
        after=tracking._state(updated,deepcopy(registered),views,before["sequence"]+1,before["content_hash"])
        return {"state":after,"transition":tracking._transition(before,after,_owned=True)}

    def restore(self,state,network_state,behavior,rows):
        """Restore only a checkpoint authenticated by the private recovery owner."""
        protocol=state["frozen"]["protocol"]
        bridge._limits(protocol)
        sequence=state["head"]["sequence"]
        if (not 0<=sequence<bridge.MAX_CHECKPOINTS or len(rows)!=sequence+1 or
                any(row["receipt_sequence"]!=i for i,row in enumerate(rows))):
            raise ValueError("invalid cached projection sequence")
        points={_time(w["observed_at"]) for w in protocol["waves"]}
        network=EventDataset.from_mapping(network_state["dataset"])
        behavior=EventDataset.from_mapping(behavior)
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
        self.network_index=_PointFactIndex(points,POINT_KINDS)
        self.behavior_index=_PointFactIndex(points,{"actor.attribute.observed"})
        for dataset,index in ((network,self.network_index),(behavior,self.behavior_index)):
            # The canonical initial roster precedes all point facts.
            records=dataset.records
            n=len(protocol["actors"])
            index.append(records[:n])
            index.seal()
            index.append(records[n:])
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


def consume_observation_tracking_stream(path,source,output,*,checkpoint_key=None,checkpoint_every=8,
        change_feed=None,emit_changes=False):
    """Replay once, then emit one aggregate receipt per committed JSONL line.

    One process owns the original store lock until EOF. Prepare derived state
    before publication; acknowledge only after the authoritative store commit.
    Without a checkpoint key the original full-replay mode is unchanged.
    Optional authenticated private checkpoints accelerate process recovery;
    the numbered receipt files remain authoritative.
    """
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
    return store.consume_observation_stream(path,source,output,
        _projection=projection,_timeline_cache=cache,_recovery=recovery,
        _feed=change_feed,_emit_changes=emit_changes)
