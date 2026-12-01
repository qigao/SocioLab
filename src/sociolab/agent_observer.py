"""Synchronized, read-only replay of committed fictional society rounds.

A consumer caches only derived observation frames. The EventDataset is the
single source of truth; no policies, model fitting or forecast scores run.
"""
from hashlib import sha256
from itertools import combinations,groupby
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from weakref import finalize

import networkx as nx

from . import agent_society as society
from .changes import _edge_changes
from .events import EventDataset,_canonical_json

SCHEMA="sociolab.agent-society-observation.v18"
MAX_TICKS=256
FRAME_PAGE_SIZE=16
LAYERS=("relation","trust","communication","conflict","interactions","participation")


def _graph(snapshot,actors):
    if snapshot is None:
        return {"persons":actors,"activities":[],"edges":[],"directed":False,
            "snapshot_hash":None,"coverage_complete":None,"status":"NO_WINDOW"}
    data=snapshot.to_dict()
    return {"persons":data["persons"],"activities":data["activities"],
        "edges":data["edges"],"directed":data["directed"],"snapshot_hash":snapshot.content_hash,
        "coverage_complete":snapshot.coverage_complete,"status":"OBSERVED"}


def _organization_transitions(current,previous,personal,behavior_changes):
    before=previous["organization_network"]
    after=current["organization_network"]
    changes=[]
    # Compare public committed states rather than infer ties from a
    # proposed action, textual similarity, or model output.
    def diff(kind,old,new):
        for key in sorted(set(old)|set(new)):
            if old.get(key)!=new.get(key):
                changes.append({"kind":kind,"identity":key,
                    "before":old.get(key),"after":new.get(key)})
    diff("organization_status",{n["id"]:n["status"] for n in before["nodes"]},
        {n["id"]:n["status"] for n in after["nodes"]})
    diff("organization_strategy",{n["id"]:n["strategy"] for n in before["nodes"] if n["strategy"] is not None},
        {n["id"]:n["strategy"] for n in after["nodes"] if n["strategy"] is not None})
    for kind,key,id_field,fields in (
        ("agreement","agreements","offer_record_id",("status","source","target","resource_transferred")),
        ("stance","stances","declaration_record_id",("status","source","target","relation")),
        ("alliance","alliances","offer_record_id",("status","members")),
        ("joint_activity","joint_activities","offer_record_id",("status","attended","resource_used"))):
        diff(kind,{a[id_field]:{k:a[k] for k in fields} for a in before[key]},
            {a[id_field]:{k:a[k] for k in fields} for a in after[key]})
    def admissions(frame):
        return {r["record_id"]:{"organization":g["proposal_record_id"],
            "candidate":r["candidate"],"kind":r["kind"],"status":r["status"],
            "decision_record_id":r["decision_record_id"]}
            for g in frame["collectives"] for r in g["admission_requests"]}
    diff("membership_request",admissions(previous),admissions(current))
    memberships=lambda n:{(v["person"],v["organization"]) for v in n["memberships"]}
    old_members,new_members=memberships(before),memberships(after)
    member_changes=[{"person":p,"organization":g,"change":"joined"} for p,g in sorted(new_members-old_members)]
    member_changes.extend({"person":p,"organization":g,"change":"left"} for p,g in sorted(old_members-new_members))
    # Co-occurrence of behavior changes and actual affiliation changes is
    # a research candidate, not an attributed effect.
    by_person={p["actor"]:p for p in behavior_changes}
    joint=[{"actor":m["person"],"organization":m["organization"],"membership_change":m["change"],
        "behavior":by_person[m["person"]]} for m in member_changes if m["person"] in by_person]
    old_limits=previous["environment"]
    new_limits=current["environment"]
    a=old_limits["institution_limits"] if old_limits is not None else {}
    b=new_limits["institution_limits"] if new_limits is not None else {}
    environment_changes=[{"organizer":key,"before":a.get(key),"after":b.get(key)}
        for key in sorted(set(a)|set(b)) if a.get(key)!=b.get(key)]
    return {"organization_changes":changes,"organization_membership_changes":member_changes,
        "simultaneous_membership_behavior_changes":joint,"environment_changes":environment_changes}


def _phenomena(graph,personal,previous,observed):
    """Describe observable changes; no ranking, causal attribution or forecast."""
    components=sorted(sorted(group) for group in nx.connected_components(graph))
    bridges=sorted(sorted(edge) for edge in nx.bridges(graph))
    articulation=sorted(nx.articulation_points(graph))
    isolates=sorted(nx.isolates(graph))
    values=[p["behavior"] for p in personal]
    distance=sum(abs(a-b) for a,b in combinations(values,2))
    pairs=len(values)*(len(values)-1)//2
    state={"components":components,"bridges":bridges,"articulation_points":articulation,
        "isolated_actors":isolates,
        "behavior_distribution":[{"level":level,"count":values.count(level)} for level in range(5)],
        "behavior_pairwise_absolute_distance":{"sum":distance,"pair_count":pairs}}
    transitions=None
    if previous is not None:
        old=previous["phenomena"]["state"]
        before=[set(group) for group in old["components"]]
        after=[set(group) for group in components]
        splits=[{"before":sorted(group),"after":[sorted(g) for g in after if group&g]}
            for group in before if sum(bool(group&g) for g in after)>1]
        merges=[{"before":[sorted(g) for g in before if group&g],"after":sorted(group)}
            for group in after if sum(bool(group&g) for g in before)>1]
        old_by_actor={p["actor"]:p for p in previous["personal"]}
        joint=[]
        behavior_changes=[]
        for p in personal:
            if p["actor"] not in old_by_actor:
                continue
            prior=old_by_actor[p["actor"]]
            db=p["behavior"]-prior["behavior"]
            dd=p["cooperation_degree"]-prior["cooperation_degree"]
            if db:
                behavior_changes.append({"actor":p["actor"],"before":prior["behavior"],"after":p["behavior"]})
            if db and dd:
                joint.append({"actor":p["actor"],"behavior_delta":db,"degree_delta":dd})
        old_measure=old["behavior_pairwise_absolute_distance"]
        # Compare mean absolute differences rather than raw sums when the
        # number of observed pairs changes.
        old_distance=old_measure["sum"]*pairs
        current_distance=distance*old_measure["pair_count"]
        transitions={"component_splits":splits,"component_merges":merges,
            "articulation_gained":sorted(set(articulation)-set(old["articulation_points"])),
            "articulation_lost":sorted(set(old["articulation_points"])-set(articulation)),
            "isolated_gained":sorted(set(isolates)-set(old["isolated_actors"])),
            "isolated_lost":sorted(set(old["isolated_actors"])-set(isolates)),
            "behavior_changes":behavior_changes,"simultaneous_behavior_degree_changes":joint,
            "behavior_dispersion_direction":"DECREASED" if current_distance<old_distance else
                "INCREASED" if current_distance>old_distance else "UNCHANGED",
            "population_changes":([observed["population_transition"]]
                if observed["population_transition"] is not None else [])}
        transitions.update(_organization_transitions(observed,previous,personal,behavior_changes))
    return {"state":state,"transitions":transitions,
        "component_meaning":"CONNECTED_COMPONENT_NOT_INFERRED_SOCIAL_COMMUNITY",
        "joint_change_meaning":"SAME_TICK_COOCCURRENCE_NOT_CAUSAL_ATTRIBUTION"}


def _frame(dataset,tick,records,previous,replay):
    observed=replay.observe(dataset,tick)
    actors=list(observed["relation"].persons)
    if previous is not None and observed["population_transition"] is None and actors!=[p["actor"] for p in previous["personal"]]:
        raise ValueError("population changed without an explicit closed boundary")
    # Source rounds are atomic in the society owner. A partial imported
    # tail is not a closed observation of every personal agent.
    states={key:[] for key in (society.BEHAVIOR,society.GOAL)}
    for r in records:
        if r["kind"]=="actor.attribute.observed" and r["payload"]["name"] in states:
            states[r["payload"]["name"]].append(r["payload"]["actor"])
    if any(sorted(values)!=actors for values in states.values()):
        raise ValueError("society observer requires a complete committed personal state at every tick")
    decisions=observed["institution_decisions"]
    offers=observed["institutional"]
    if tick and (len({d["organizer"] for d in decisions})!=len(decisions) or
            sorted((d["organizer"],d["activity"]) for d in decisions if d["action"]=="offer")!=
            sorted((o["organizer"],o["activity"]) for o in offers)):
        raise ValueError("society observer requires one decision per participating institution and exact offered activities")
    graphs={key:_graph(observed[key],actors) for key in LAYERS}
    current=graphs["relation"]
    if not current["coverage_complete"] or not graphs["trust"]["coverage_complete"]:
        raise ValueError("fictional society relationship observation is incomplete")
    changes=None if previous is None else _edge_changes(
        previous["graphs"]["relation"]["edges"],current["edges"],directed=False)
    trust_changes=None if previous is None else _edge_changes(
        previous["graphs"]["trust"]["edges"],graphs["trust"]["edges"],directed=True)
    degree={actor:0 for actor in actors}
    for edge in current["edges"]:
        degree[edge["source"]]+=1
        degree[edge["target"]]+=1
    personal=[{"actor":a,"behavior":observed["behavior"][a],"goal":observed["goals"][a],
        "cooperation_degree":degree[a]} for a in actors]
    return {"tick":tick,"journal_hash":dataset.content_hash,"receipt_cutoff":dataset._receipt_count,
        "graphs":graphs,"relation_changes":changes,"trust_changes":trust_changes,"personal":personal,
        "speech_acts":observed["speech_acts"],"collectives":observed["collectives"],
        "organization_network":observed["organization_network"],
        "phenomena":_phenomena(observed["relation"].to_graph(),personal,previous,observed),
        "institutional":offers,"institution_decisions":decisions,"public_context":observed["public_context"],
        "environment":observed["environment"],"population_transition":observed["population_transition"],
        "events":[{"record_id":r["record_id"],"kind":r["kind"],"receipt":r["ingest_seq"],
            "evidence_ref":r["source"]["evidence_ref"],"payload":r["payload"]}
            for r in records]}


def _close_frames(db,directory):
    try:
        db.close()
    finally:
        directory.cleanup()


def _metadata(dataset_id,journal_hash):
    return {"schema":SCHEMA,"profile":"PRIVATE_FICTIONAL_SOCIETY_OBSERVATION",
        "dataset_id":dataset_id,"journal_hash":journal_hash,
        "message_bodies_exported":False,"future_prediction":False,
        "causal_effect_identified":False}


def _report_prefix(dataset_id):
    # Sorted canonical report JSON puts frames after these two fields.
    header={"causal_effect_identified":False,"dataset_id":dataset_id}
    return sha256((_canonical_json(header)[:-1]+',"frames":[').encode("utf-8"))


def _report_digest(prefix,dataset_id,journal_hash):
    suffix=_metadata(dataset_id,journal_hash)
    del suffix["causal_effect_identified"],suffix["dataset_id"]
    digest=prefix.copy()
    digest.update(('],'+_canonical_json(suffix)[1:]).encode("utf-8"))
    return "sha256:"+digest.hexdigest()


class SocietyObserver:
    """Append-only frame admission and bounded read-only observation access.

    Only the public event journal is authoritative. The private temporary
    frame file is a disposable derived index, never a policy input authority.
    A refresh commits its entire newly admitted suffix or none of it.
    """
    def __init__(self):
        self._dataset=None
        self._count=0
        self._hash_prefix=None
        self._replay=society.SocietyReplay()
        directory=TemporaryDirectory(prefix="sociolab-frames-")
        self._db=sqlite3.connect(str(Path(directory.name)/"frames.sqlite3"),check_same_thread=False)
        self._cleanup=finalize(self,_close_frames,self._db,directory)
        self._db.execute("PRAGMA cache_size=-2048")
        self._db.execute("""CREATE TABLE frames (
            tick INTEGER PRIMARY KEY,
            journal_hash TEXT NOT NULL,
            report_hash TEXT NOT NULL,
            value TEXT NOT NULL
        )""")

    @property
    def frame_count(self):
        return self._count

    def page(self,start,limit=FRAME_PAGE_SIZE):
        """Read at most one page of detached committed frame values."""
        if (type(start) is not int or not 0<=start<=self._count or
                type(limit) is not int or not 1<=limit<=FRAME_PAGE_SIZE):
            raise ValueError("frame page requires a committed start and bounded limit")
        return [json.loads(raw) for raw, in self._db.execute(
            "SELECT value FROM frames WHERE tick>=? AND tick<? ORDER BY tick LIMIT ?",
            (start,self._count,limit))]

    def iter_frames(self,start=0,stop=None):
        end=self._count if stop is None else stop
        if (type(start) is not int or type(end) is not int or
                not 0<=start<=end<=self._count):
            raise ValueError("frame range must identify committed ticks")
        for first in range(start,end,FRAME_PAGE_SIZE):
            yield from self.page(first,min(FRAME_PAGE_SIZE,end-first))

    def head(self,count=None):
        """Return exact prefix metadata without loading any frame payload."""
        count=self._count if count is None else count
        if type(count) is not int or not 1<=count<=self._count:
            raise ValueError("report head must identify an initialized frame prefix")
        journal_hash,report_hash=self._db.execute(
            "SELECT journal_hash,report_hash FROM frames WHERE tick=?",(count-1,)).fetchone()
        return {**_metadata(self._dataset.dataset_id,journal_hash),"report_hash":report_hash}

    def report(self,count=None):
        """Explicit full (or prefix) observation export; not a live polling path."""
        count=self._count if count is None else count
        return {**self.head(count),"frames":list(self.iter_frames(0,count))}

    def refresh(self,dataset):
        if (not isinstance(dataset,EventDataset) or dataset.origin!="simulation_export" or
                dataset.source_revision!=society.REVISION or dataset.clock["kind"]!="ticks"):
            raise ValueError("society observer requires an admitted current fictional society journal")
        if not dataset._receipt_count:
            raise ValueError("society observer requires initialized actors")
        prior_count=0
        if self._dataset is not None:
            prior_count=self._dataset._receipt_count
            if not dataset._extends(self._dataset):
                raise ValueError("previously observed journal prefix cannot change")
            if dataset._receipt_count==prior_count:
                return self
        expected=self._count
        prior=self.page(expected-1,1)[0] if expected else None
        replay=self._replay.fork()
        cutoff=prior_count
        prefix=self._dataset
        if prefix is None and dataset._receipt_at(dataset._receipt_count)["occurred_at"]!=0:
            prefix=EventDataset.from_mapping({**dataset._header(),"records":[]})
        hash_prefix=self._hash_prefix.copy() if self._hash_prefix is not None else _report_prefix(dataset.dataset_id)
        # Keep only one previous frame and one new frame. SQLite stages
        # every new row until all closed rounds have passed admission.
        with self._db:
            for tick,items in groupby(dataset._iter_receipt_range(prior_count,dataset._receipt_count),
                    key=lambda r:r["occurred_at"]):
                batch=list(items)
                if tick!=expected or tick>=MAX_TICKS:
                    raise ValueError("society observer requires consecutive closed ticks within the replay budget")
                if any(r["operation"]!="assert" or r["supersedes"] is not None for r in batch):
                    raise ValueError("fictional society rounds require append-only realized assertions")
                cutoff+=len(batch)
                prefix=dataset if cutoff==dataset._receipt_count else prefix._extend_receipts(batch)
                frame=_frame(prefix,tick,batch,prior,replay)
                raw=_canonical_json(frame)
                if expected:
                    hash_prefix.update(b",")
                hash_prefix.update(raw.encode("utf-8"))
                digest=_report_digest(hash_prefix,dataset.dataset_id,frame["journal_hash"])
                self._db.execute("INSERT INTO frames VALUES(?,?,?,?)",
                    (tick,frame["journal_hash"],digest,raw))
                prior=frame
                expected+=1
        self._count=expected
        self._hash_prefix=hash_prefix
        self._dataset=dataset
        self._replay=replay
        return self
