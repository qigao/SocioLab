"""Exact-time selection over one admitted fixed-roster journal.

The journal owns record IDs, fact heads and entities. This index owns only
point buckets, referencing the admitted records rather than duplicating them.
"""
from .observation_protocol import _time
from .observation_journal_bridge import _key, POPULATION, LAYER


class _PointFactIndex:
    def __init__(self,journal,points):
        self.journal=journal
        self.points=frozenset(points)
        self.by_point={point:{kind:{} for kind in journal._kinds} for point in self.points}
        self.count=0
        self.advance()

    def advance(self):
        """Index the owner's newly admitted tail and return its dirty points."""
        records=self.journal._value["records"]
        dirty=set()
        for record in records[self.count:]:
            kind=record["kind"]
            # Immutable initial roster declarations were admitted by the owner.
            if kind=="entity.observed":
                continue
            prior=self.journal._by_id.get(record["supersedes"])
            if prior is not None and any(prior[k]!=record[k] for k in
                    ("occurred_at","valid_interval")):
                raise RuntimeError("indexed fact changed point scope")
            point=_time(record["occurred_at"])
            interval=record["valid_interval"]
            if (point not in self.points or
                    (kind in {"relation.observed","actor.attribute.observed"} and interval is not None) or
                    (kind in {"membership.observed","coverage.observed"} and
                     (interval is None or interval[1] is None or
                      _time(interval[0])!=point or _time(interval[1])!=point+1))):
                raise RuntimeError("point index requires exact declared point scope")
            bucket=self.by_point[point][kind]
            key=_key(record)
            if record["operation"]=="assert":
                payload=record["payload"]
                if kind=="relation.observed" and (payload["layer"]!=LAYER or not payload["directed"]):
                    raise RuntimeError("point index requires fixed directed relation layer")
                if kind=="membership.observed" and payload["population"]!=POPULATION:
                    raise RuntimeError("point index requires fixed population")
                if kind=="coverage.observed" and (payload["population"]!=POPULATION or
                        payload["layer"]!=LAYER):
                    raise RuntimeError("point index requires fixed coverage scope")
                bucket[key]=record
            elif prior["operation"]=="assert":
                del bucket[key]
            dirty.add(point)
        self.count=len(records)
        return dirty

    def records_at(self,point,kind=None):
        buckets=self.by_point[point]
        records=(buckets[kind].values() if kind is not None else
            (record for bucket in buckets.values() for record in bucket.values()))
        return tuple(sorted(records,key=lambda r:r["ingest_seq"]))
