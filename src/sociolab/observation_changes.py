"""Private aggregate change events over verified synthetic receipt checkpoints.

The live feed is owned by the existing single writer. Slow subscribers are
explicitly disconnected, not allowed to stall commits or silently lose events.
"""
from copy import deepcopy
from threading import Condition

from . import observation_journal_bridge as bridge
from . import observation_store as store
from .semantic_llm import _digest
from .tracking_store import _locked_store

EVENT="sociolab.observation-change-event.v2"
CURSOR="sociolab.observation-change-cursor.v1"
PAGE="sociolab.observation-change-page.v2"
MAX_SUBSCRIBERS=16
MAX_CAPACITY=bridge.MAX_CHECKPOINTS


def _cursor(checkpoint,protocol_hash):
    return {"schema":CURSOR,"protocol_hash":protocol_hash,
        "sequence":checkpoint["sequence"],"checkpoint_hash":checkpoint["content_hash"]}


def _after(events,cursor):
    if cursor is None:
        return 0
    if (type(cursor) is not dict or set(cursor)!={"schema","protocol_hash","sequence","checkpoint_hash"}
            or cursor["schema"]!=CURSOR or type(cursor["sequence"]) is not int
            or not 0<=cursor["sequence"]<len(events)
            or cursor!=events[cursor["sequence"]]["cursor"]):
        raise ValueError("change cursor does not identify an exact committed checkpoint")
    return cursor["sequence"]+1


def _wave_states(checkpoint,row):
    timeline=checkpoint["timeline"]
    by_id={w["wave_id"]:w for w in timeline["waves"]}
    views={v["view_id"]:v for v in row["waves"]}
    result={}
    for wave in timeline["preflight"]["waves"]:
        wid=wave["wave_id"]
        view=views[wid]
        closed=by_id.get(wid)
        result[wid]={"source_time":view["source_time"],
            "receipt_window_closed":wave["receipt_window_closed"],
            "observation_status":wave["status"],
            "projection_complete":view["complete"],
            "eligible_person_count":view["registered_person_count"],
            "unknown_membership_count":view["unknown_membership_count"],
            "edge_count":view["edge_count"],
            "known_dyad_count":view["known_dyad_count"],
            "explicit_zero_dyad_count":view["explicit_zero_dyad_count"],
            "known_behavior_count":view["known_behavior_count"],
            "graph_fingerprint":view["graph_fingerprint"],
            "coverage_fingerprint":view["coverage_fingerprint"],
            "coverage_actor_counts":view["coverage_actor_counts"],
            "actor_status_disagreement_count":wave["actor_status_disagreement_count"],
            "relation_receipt":wave["stream_coverage"]["relation"],
            "behavior_receipt":wave["stream_coverage"]["behavior"],
            "behavior_distribution":None if closed is None else closed["behavior"]}
    return result


def _pair_states(checkpoint):
    return {(p["from_wave_id"],p["to_wave_id"]):p
        for p in checkpoint["timeline"]["adjacent_changes"]}


def _coverage_signature(wave):
    # Packet identity is evidence, not observation coverage itself.
    return {key:value for key,value in wave.items() if key!="packet_hash"}


def _event(checkpoint,row,previous=None,previous_row=None):
    protocol_hash=checkpoint["timeline"]["protocol_hash"]
    cursor=_cursor(checkpoint,protocol_hash)
    if (row["receipt_sequence"]!=cursor["sequence"] or
            row["receipt_checkpoint_hash"]!=cursor["checkpoint_hash"]):
        raise ValueError("change event projection is not bound to committed receipt")
    if previous is not None and (checkpoint["sequence"]!=previous["sequence"]+1 or
            checkpoint["previous_checkpoint_hash"]!=previous["content_hash"] or
            previous["timeline"]["protocol_hash"]!=protocol_hash):
        raise ValueError("change event receipt ancestry differs")
    old={} if previous is None else _wave_states(previous,previous_row)
    new=_wave_states(checkpoint,row)
    transition=row["tracking_transition"]
    transitions={} if transition is None else {v["view_id"]:v for v in transition["views"]}
    changes=[]
    for wid,after in new.items():
        before=old.get(wid)
        tr=transitions.get(wid)
        if before is None:
            flags=None
        else:
            flags={"observed_graph_changed":before["graph_fingerprint"]!=after["graph_fingerprint"],
                "population_changed":bool(tr and tr["population_changed"]),
                "projection_coverage_changed":before["coverage_fingerprint"]!=after["coverage_fingerprint"],
                "receipt_coverage_changed":any(_coverage_signature(before[k])!=_coverage_signature(after[k])
                    for k in ("relation_receipt","behavior_receipt")) or
                    before["actor_status_disagreement_count"]!=after["actor_status_disagreement_count"],
                "receipt_window_changed":before["receipt_window_closed"]!=after["receipt_window_closed"],
                "evidence_changed":bool(tr and tr["evidence_changed"]) or any(
                    before[k]["packet_hash"]!=after[k]["packet_hash"]
                    for k in ("relation_receipt","behavior_receipt")),
                "behavior_distribution_changed":before["behavior_distribution"]!=after["behavior_distribution"]}
        if before!=after or (flags is not None and any(flags.values())):
            changes.append({"wave_id":wid,"before":before,"after":after,"flags":flags,
                "same_point_comparison":None if tr is None else {
                    "status":tr["comparison_status"],"reason":tr["comparison_reason"],
                    "aggregate":tr["aggregate_comparison"]}})
    old_pairs={} if previous is None else _pair_states(previous)
    new_pairs=_pair_states(checkpoint)
    adjacent=[{"from_wave_id":a,"to_wave_id":b,"before":old_pairs.get((a,b)),
        "after":new_pairs.get((a,b))} for a,b in sorted(old_pairs.keys()|new_pairs.keys())
        if old_pairs.get((a,b))!=new_pairs.get((a,b))]
    result={"schema":EVENT,"cursor":cursor,
        "previous_cursor":None if previous is None else _cursor(previous,protocol_hash),
        "kind":"INITIALIZED" if previous is None else "OBSERVATION_COMMITTED",
        "operation":row["operation"],"as_of":row["as_of"],
        "withdrawal_seen":row["withdrawal_seen"],
        "withdrawal_changed":bool(row["withdrawal_seen"] and
            (previous_row is None or not previous_row["withdrawal_seen"])),
        "analysis_status":checkpoint["timeline"]["analysis_status"],
        "network_state_hash":row["network_state_hash"],
        "behavior_journal_hash":row["behavior_journal_hash"],
        "wave_changes":changes,"adjacent_changes":adjacent,
        "meaning":"RECEIPT_KNOWLEDGE_CHANGE_NOT_CONTINUOUS_SOCIAL_EVENT",
        "aggregate_only":True,"raw_journals_exported":False,"actor_tokens_exported":False,
        "public_release_safe":False,"causal_effect_identified":False}
    result["event_hash"]=_digest(result)
    return deepcopy(result)


def _history(root,projection):
    # The writer has already verified the entire authoritative prefix (or
    # authenticated its byte manifest). Bind retained aggregate rows to it.
    events=[]
    previous=previous_row=None
    paths=store._paths(root)
    if len(paths)!=len(projection.rows):
        raise ValueError("change feed receipt and projection lengths differ")
    for i,path in enumerate(paths):
        saved=store._read_checkpoint(path,i)
        row=projection.rows[i]
        events.append(_event(saved,row,previous,previous_row))
        previous,previous_row=saved,row
    return events,previous,previous_row


def _page(events,after,limit):
    if type(limit) is not int or not 1<=limit<=MAX_CAPACITY:
        raise ValueError("change page limit outside supported bounds")
    start=_after(events,after)
    page=list(events[start:start+limit])
    result={"schema":PAGE,"events":page,"next_cursor":page[-1]["cursor"] if page else after,
        "head_cursor":events[-1]["cursor"],"has_more":start+len(page)<len(events),
        "public_release_safe":False}
    result["result_hash"]=_digest(result)
    return result



def read_observation_changes(path,*,after=None,limit=16):
    """Read a verified bounded page while the local writer is not active."""
    from .observation_stream import _IncrementalProjection
    from .observation_timeline import _TimelineCache
    projection=_IncrementalProjection(_TimelineCache())
    with _locked_store(path) as root:
        store._load(root,visitor=projection.visit,cache=projection.cache)
        events,_,_=_history(root,projection)
    return _page(events,after,limit)


class SubscriptionOverrun(RuntimeError):
    """The subscriber must resume from its last durably consumed cursor."""
    def __init__(self,cursor):
        super().__init__("change subscription overrun; reconnect with last durably consumed cursor")
        self.last_delivered_cursor=deepcopy(cursor)


class _Subscription:
    def __init__(self,feed,index,capacity):
        self._feed=feed
        self._index=index
        self._capacity=capacity
        self._overrun=False
        self._closed=False
        self._last=feed._events[index-1]["cursor"] if index else None

    @property
    def last_delivered_cursor(self):
        with self._feed._condition:
            return deepcopy(self._last)

    def get(self,timeout=None):
        feed=self._feed
        with feed._condition:
            if not feed._condition.wait_for(lambda:self._closed or self._overrun or
                    self._index<len(feed._events) or feed._closed,timeout):
                raise TimeoutError("no committed observation change before timeout")
            if self._overrun:
                raise SubscriptionOverrun(self._last)
            if self._closed or self._index==len(feed._events):
                return None
            event=feed._events[self._index]
            self._index+=1
            self._last=event["cursor"]
        return deepcopy(event)

    def close(self):
        with self._feed._condition:
            self._closed=True
            self._feed._subscribers.discard(self)
            self._feed._condition.notify_all()

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.close()


class ObservationChangeFeed:
    """Single-use in-process live feed attached to one observation stream.

    Consumers wait independently on a condition; no subscriber I/O or
    callbacks run on the writer. The bounded retained events are shared.
    """
    def __init__(self):
        self._condition=Condition()
        self._events=[]
        self._subscribers=set()
        self._started=False
        self._closed=False
        self._previous=None
        self._previous_row=None

    def wait_ready(self,timeout=None):
        with self._condition:
            self._condition.wait_for(lambda:self._started or self._closed,timeout)
            return self._started

    def require_cursor(self,cursor):
        with self._condition:
            if not self._started or cursor is None:
                raise ValueError("exact committed change cursor required")
            _after(self._events,cursor)

    def resource_status(self):
        """Sample actual retained event and subscriber occupancy."""
        with self._condition:
            return {"retained_events":len(self._events),"event_limit":MAX_CAPACITY,
                "latest_sequence":self._events[-1]["cursor"]["sequence"] if self._events else None,
                "subscribers":len(self._subscribers),"subscriber_limit":MAX_SUBSCRIBERS,
                "closed":self._closed}

    def page(self,*,after=None,limit=16):
        """Read a retained committed page without replaying or locking the store."""
        with self._condition:
            if not self._started:
                raise ValueError("change feed has not started")
            events=tuple(self._events)
        return deepcopy(_page(events,after,limit))

    def subscribe(self,*,after=None,capacity=16):
        if type(capacity) is not int or not 1<=capacity<=MAX_CAPACITY:
            raise ValueError("subscription capacity outside supported bounds")
        with self._condition:
            if not self._started or self._closed:
                raise ValueError("change feed is not accepting subscribers")
            if len(self._subscribers)>=MAX_SUBSCRIBERS:
                raise ValueError("change subscriber budget exceeded")
            index=len(self._events) if after is None else _after(self._events,after)
            if len(self._events)-index>capacity:
                raise ValueError("subscription backlog exceeds capacity; catch up before subscribing")
            subscriber=_Subscription(self,index,capacity)
            self._subscribers.add(subscriber)
            return subscriber

    def _start(self,root,projection):
        events,previous,previous_row=_history(root,projection)
        with self._condition:
            if self._started or self._closed:
                raise ValueError("observation change feed is single-use")
            self._events=events
            self._previous=previous
            self._previous_row=previous_row
            self._started=True
            self._condition.notify_all()

    def _publish(self,checkpoint,row):
        event=_event(checkpoint,row,self._previous,self._previous_row)
        with self._condition:
            if not self._started or self._closed or len(self._events)>=MAX_CAPACITY:
                raise RuntimeError("change feed cannot publish committed checkpoint")
            if event["cursor"]["sequence"]!=len(self._events):
                raise RuntimeError("change feed sequence is not contiguous")
            self._events.append(event)
            self._previous=checkpoint
            self._previous_row=row
            for subscriber in tuple(self._subscribers):
                if len(self._events)-subscriber._index>subscriber._capacity:
                    subscriber._overrun=True
                    self._subscribers.discard(subscriber)
            self._condition.notify_all()
        return deepcopy(event)

    def _close(self):
        with self._condition:
            self._closed=True
            self._condition.notify_all()
