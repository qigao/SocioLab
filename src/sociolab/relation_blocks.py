"""Canonical compact directed binary point observations.

Known target runs are half-open actor-index ranges; positive targets are
sparse sorted indices inside those runs. Every other dyad is unknown.
"""
from itertools import groupby

KIND="relation.block.observed"
MAX_ACTORS=200


def pack_rows(matrix):
    """Encode an already validated dense source packet at its admission boundary."""
    rows=[]
    for row in matrix:
        known=[]
        for present,items in groupby(enumerate(row),key=lambda item:item[1] is not None):
            if present:
                start,_=next(items)
                end=start+1
                for j,_ in items:
                    end=j+1
                known.append([start,end])
        rows.append({"known":known,"positive":[j for j,x in enumerate(row) if x==1]})
    return rows


def known_mask(row):
    mask=0
    for start,end in row["known"]:
        mask|=(1<<end)-(1<<start)
    return mask


def validate_rows(rows,n):
    if type(rows) is not list or len(rows)!=n:
        raise ValueError("relation block requires one row per actor")
    for i,row in enumerate(rows):
        if type(row) is not dict or set(row)!={"known","positive"}:
            raise ValueError("relation block row requires known runs and positive indices")
        runs,positive=row["known"],row["positive"]
        if type(runs) is not list or type(positive) is not list or len(runs)>n or len(positive)>n:
            raise ValueError("relation block row exceeds declared actor scope")
        previous=-1
        for run in runs:
            if (type(run) is not list or len(run)!=2 or
                    any(type(x) is not int for x in run)):
                raise ValueError("known run must be an exact integer pair")
            start,end=run
            if not previous<start<end<=n or start<0 or start<=i<end:
                raise ValueError("known runs must be sorted, nonadjacent, bounded and exclude self dyads")
            previous=end
        mask=known_mask(row)
        previous=-1
        for j in positive:
            if type(j) is not int or not previous<j<n or not (mask & (1<<j)):
                raise ValueError("positive targets must be unique sorted known indices")
            previous=j


def counts(payload):
    rows=payload["rows"]
    return (sum(end-start for row in rows for start,end in row["known"]),
            sum(len(row["positive"]) for row in rows))
