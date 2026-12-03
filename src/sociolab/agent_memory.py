"""Bounded, evidence-addressed recall over committed fictional experience.

The index is derived, not another authority or a model-generated memory.
Recent context stays separate. Historical recall never grants new contact,
membership, voting or resource authority.
"""
from copy import deepcopy
from itertools import groupby
import json
import re

from .snapshots import content_hash

MAX_ITEMS=12
MAX_BYTES=8192
POLICY="sociolab.agent-recall.v1"


def validate_budget(budget):
    if (type(budget) is not dict or set(budget)!={"max_items","max_bytes"} or
            type(budget["max_items"]) is not int or not 0<=budget["max_items"]<=MAX_ITEMS or
            type(budget["max_bytes"]) is not int or not 0<=budget["max_bytes"]<=MAX_BYTES or
            (budget["max_items"]==0)!=(budget["max_bytes"]==0)):
        raise ValueError("memory recall requires bounded item and byte budgets, both zero to disable")


def _tokens(value):
    # Unicode words and Han character bigrams support basic multilingual
    # lexical recall without an embedding model or another dependency.
    words=set()
    for word in re.findall(r"[^\W_]+",value.casefold()):
        if len(word)>1:
            words.add(word)
        for han in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]+",word):
            words.update(han[i:i+2] for i in range(len(han)-1))
    return words


def _size(value):
    return len(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8"))


class RecallIndex:
    def __init__(self):
        self._records=[]
        self._by_id={}
        self._items={}
        self._last_value={}
        self._speech_roots={}

    def _add(self,scope,subject,row,kind,data,refs=(),related=(),text=()):
        item={"kind":kind,"tick":row["occurred_at"],"record_ids":[row["record_id"],*refs],
            "data":deepcopy(data)}
        ids=set(related)-{subject}
        words=set().union(*(_tokens(v) for v in text if type(v) is str))
        self._items.setdefault((scope,subject),[]).append((item,ids,words,row["ingest_seq"]))

    def refresh(self,journal,bodies):
        """Index only the newly committed receipt suffix; rebuild on resume."""
        from .agent_society import _speech_entries
        records=journal.records
        if records[:len(self._records)]!=tuple(self._records):
            raise ValueError("memory index requires the exact append-only journal prefix")
        tail=records[len(self._records):]
        for _,rows in groupby(tail,key=lambda r:r["occurred_at"]):
            batch=list(rows)
            for row in batch:
                self._by_id[row["record_id"]]=row
            descriptions={r["payload"]["activity"]:r for r in batch if r["kind"]=="activity.observed"}
            offers={r["payload"]["activity"]:r for r in batch if r["kind"]=="activity.opportunity.observed"}
            attendance={}
            for row in batch:
                p=row["payload"]
                if row["kind"]=="participation.observed" and p["status"]=="attended":
                    attendance[p["activity"]]=attendance.get(p["activity"],0)+1
            def activity(key):
                desc=descriptions[key]
                offer=offers[key]
                return {**desc["payload"],"organizer":offer["payload"]["organizer"]},(
                    desc["record_id"],offer["record_id"])
            for row in batch:
                k,p=row["kind"],row["payload"]
                if k=="actor.attribute.observed":
                    key=(p["actor"],p["name"])
                    if key not in self._last_value or self._last_value[key]!=p["value"]:
                        self._last_value[key]=p["value"]
                        self._add("personal",p["actor"],row,k,p,text=(p["name"],p["value"]))
                elif k=="participation.observed":
                    details,refs=activity(p["activity"])
                    self._add("personal",p["actor"],row,k,{**p,"activity_context":details},refs,
                        (details["organizer"],), (details["activity_type"],p["status"]))
                elif k=="interaction.observed" and p["action"] not in ("utterance","reply"):
                    for actor in (p["actor"],p["target"]):
                        self._add("personal",actor,row,k,p,related=(p["actor"],p["target"]),
                            text=(p["topic"],p["action"]))
                elif k=="relation.changed":
                    # Declared directed trust is the source's own memory.
                    owners=(p["source"],) if p["directed"] else (p["source"],p["target"])
                    for actor in owners:
                        self._add("personal",actor,row,k,p,related=(p["source"],p["target"]),
                            text=(p["layer"],))
                elif k=="collective.proposal.observed":
                    group=row["record_id"]
                    for actor in (p["proposer"],*p["invitees"]):
                        self._add("personal",actor,row,k,p,related=(group,p["proposer"],*p["invitees"]),
                            text=(p["name"],p["charter"]))
                    self._add("organization",group,row,k,p,text=(p["name"],p["charter"]))
                elif k=="collective.response.observed":
                    group=p["proposal_record_id"]
                    self._add("personal",p["actor"],row,k,p,related=(group,),text=(p["response"],))
                    self._add("organization",group,row,k,p,related=(p["actor"],),text=(p["response"],))
                elif k=="collective.motion.observed":
                    group=p["proposal_record_id"]
                    terms=p["terms"]
                    words=[p["kind"],*(v for v in terms.values() if type(v) is str)]
                    peers=[v for key,v in terms.items() if key in ("counterparty","candidate") and type(v) is str]
                    peers.extend(terms.get("counterparties",[]))
                    self._add("organization",group,row,k,p,related=peers,text=words)
                    if p["proposer"] is not None:
                        self._add("personal",p["proposer"],row,k,p,related=(group,*peers),text=words)
                elif k=="collective.vote.observed":
                    motion=self._by_id[p["motion_record_id"]]
                    group=motion["payload"]["proposal_record_id"]
                    self._add("personal",p["actor"],row,k,p,(motion["record_id"],),(group,),
                        (motion["payload"]["kind"],))
                elif k=="collective.strategy.advised":
                    recommendation=p["recommendation"]
                    if recommendation is not None:
                        self._add("organization",p["proposal_record_id"],row,k,p,
                            text=tuple(recommendation.values()))
                elif k=="collective.motion.executed":
                    motion=self._by_id[p["motion_record_id"]]
                    group=motion["payload"]["proposal_record_id"]
                    details,refs=activity(p["activity"])
                    self._add("organization",group,row,k,{**p,"activity_context":details,
                        "attendee_count":attendance.get(p["activity"],0)},(motion["record_id"],*refs),
                        text=(details["activity_type"],details["status"]))
                elif k=="institution.decision.observed" and not p["organizer"].startswith("@collective:"):
                    data=dict(p)
                    refs=()
                    words=(p["action"],)
                    if p["activity"] is not None:
                        details,refs=activity(p["activity"])
                        data.update(activity_context=details,attendee_count=attendance.get(p["activity"],0))
                        words+=(details["activity_type"],details["status"])
                    self._add("social",p["organizer"],row,k,data,refs,text=words)
            # Actual content bytes enter only endpoint-owned memory.
            for message in _speech_entries(batch,self._speech_roots):
                row=self._by_id[message["speech_act_record_id"]]
                value={**message,"text":bodies[message["content_hash"]]}
                for actor in (message["sender"],message["target"]):
                    self._add("personal",actor,row,"message",value,
                        (message["content_record_id"],message["interaction_record_id"]),
                        (message["sender"],message["target"]),
                        (message["topic"],value["text"]))
            self._records.extend(batch)

    def select(self,scope,subject,start,budget,*,texts=(),related=()):
        """Return only older scoped observations, with explicit retrieval budget.

        Match exact related identities or overlapping lexical terms, then
        prefer the strongest match and newest receipt. Unmatched history
        is not injected. Oversized items are excluded whole, never rewritten.
        """
        terms=set().union(*(_tokens(t) for t in texts if type(t) is str))
        peers=set(related)-{subject}
        candidates=[]
        for item,ids,words,receipt in self._items.get((scope,subject),[]):
            if item["tick"]>=start:
                continue
            match=len(ids&peers)*2+len(words&terms)
            if match:
                candidates.append((-match,-receipt,item))
        candidates.sort(key=lambda row:row[:2])
        selected=[]
        for _,_,item in candidates:
            if len(selected)==budget["max_items"]:
                break
            if _size([*selected,item])<=budget["max_bytes"]:
                selected.append(item)
        value={"policy":POLICY,"older_than_tick":start,"candidate_count":len(candidates),
            "selected_count":len(selected),"omitted_count":len(candidates)-len(selected),
            "item_bytes":_size(selected) if selected else 0,"budget":dict(budget),"items":deepcopy(selected)}
        trace={"policy":POLICY,"older_than_tick":start,"query_hash":content_hash({
            "terms":sorted(terms),"related":sorted(peers)}),
            "record_ids":[r for item in selected for r in item["record_ids"]],
            "archive_hash":content_hash(value),"selected_count":len(selected)}
        return value,trace


def personal_query(view):
    groups=view["collectives"]
    return {"texts":[view["goal"],view["public_context"],
        *(o["activity_type"] for o in view["opportunities"]),
        *(g["charter"] for g in groups)],
        "related":[*view["contacts"],*view["trust"],
            *(g["proposal_record_id"] for g in groups),
            *(a for o in view["opportunities"] for a in o["invited"])]}
