"""Owned effective-head and exact-time indexes for the synthetic bridge.

Only accepted journal tails enter this index; the original importer remains
authoritative. Root insertion order is preserved for canonical retractions.
No general interval, identity mapping, or arbitrary cached state admission.
"""
from .observation_protocol import _time
from .observation_journal_bridge import _key, POPULATION, LAYER


class _PointFactIndex:
    def __init__(self,points,kinds):
        self.points=frozenset(points)
        self.kinds=frozenset(kinds)
        self.heads={}
        self.entities={}
        self.by_point={point:{kind:{} for kind in self.kinds} for point in self.points}
        self.count=0
        self.sealed=False

    def seal(self):
        self.sealed=True

    def append(self,tail):
        """Advance by the exact accepted tail and return dirty source instants."""
        dirty=set()
        for record in tail:
            if record["ingest_seq"]!=self.count+1:
                raise RuntimeError("point index requires contiguous accepted tail")
            key=_key(record)
            prior=self.heads.get(key)
            if record["supersedes"]!=(None if prior is None else prior["record_id"]):
                raise RuntimeError("point index requires exact current fact head")
            kind=record["kind"]
            operation=record["operation"]
            if operation not in ("assert","retract") or (operation=="retract" and prior is None):
                raise RuntimeError("invalid indexed fact operation")
            if prior is not None and any(prior[k]!=record[k] for k in
                    ("kind","occurred_at","valid_interval")):
                raise RuntimeError("indexed fact changed point scope")
            if kind=="entity.observed":
                if self.sealed or prior is not None or operation!="assert":
                    raise RuntimeError("point index roster is immutable")
                payload=record["payload"]
                actor=payload["entity_id"]
                if payload["entity_type"]!="person" or actor in self.entities:
                    raise RuntimeError("point index requires unique person roster")
                self.entities[actor]="person"
            else:
                point=_time(record["occurred_at"])
                interval=record["valid_interval"]
                if (kind not in self.kinds or point not in self.points or
                        (kind in {"relation.observed","actor.attribute.observed"} and interval is not None) or
                        (kind in {"membership.observed","coverage.observed"} and
                         (interval is None or interval[1] is None or
                          _time(interval[0])!=point or _time(interval[1])!=point+1))):
                    raise RuntimeError("point index requires exact declared point scope")
                if operation=="assert":
                    payload=record["payload"]
                    if kind=="relation.observed" and (payload["layer"]!=LAYER or not payload["directed"]):
                        raise RuntimeError("point index requires fixed directed relation layer")
                    if kind=="membership.observed" and payload["population"]!=POPULATION:
                        raise RuntimeError("point index requires fixed population")
                    if kind=="coverage.observed" and (payload["population"]!=POPULATION or
                            payload["layer"]!=LAYER):
                        raise RuntimeError("point index requires fixed coverage scope")
                    self.by_point[point][kind][key]=record
                else:
                    self.by_point[point][kind].pop(key,None)
                dirty.add(point)
            self.heads[key]=record
            self.count+=1
        return dirty

    def records_at(self,point,kind=None):
        buckets=self.by_point[point]
        records=(buckets[kind].values() if kind is not None else
            (record for bucket in buckets.values() for record in bucket.values()))
        return tuple(sorted(records,key=lambda r:r["ingest_seq"]))
