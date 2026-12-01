"""Incremental point/window evidence for the owned fictional society.

This is a derived index, never a second graph resolver. Only current
effective changes and current-tick events feed the existing temporal
snapshot implementation; complete receipt provenance remains unchanged.
"""
from copy import deepcopy
from itertools import groupby
from . import agent_population as population
from .snapshots import (_TemporalView,_materialize_from_temporal,_snapshot_prefix,
    validate_view_spec)

# This index is scoped to the fictional producer's append-only contract,
# not imported, corrected, interval-based external observation journals.
_STATE_LAYERS={"cooperation":False,"trust":True}
_POINT_KINDS={"entity.observed","membership.changed","actor.attribute.observed",
    "relation.changed","activity.observed","activity.opportunity.observed",
    "participation.observed","interaction.observed","content.observed",
    "speech_act.observed","institution.decision.observed","society.context.observed",
    "society.environment.observed","collective.proposal.observed","collective.response.observed",
    "collective.motion.observed","collective.vote.observed","collective.motion.executed",
    "collective.strategy.advised"}


def _latest(index,key,row):
    prior=index.get(key,())
    # Retain every assertion at the latest effective instant, including
    # zero-valued relations and competing simultaneous evidence. The
    # canonical temporal resolver still adjudicates conflicts.
    index[key]=(*prior,row) if prior and prior[-1]["occurred_at"]==row["occurred_at"] else (row,)


def _append(index,key,value):
    index[key]=(*index.get(key,()),value)


class SocietyState:
    def __init__(self):
        self._records=()
        self.tick=-1
        self.known=set()
        self.active=set()
        self.membership={}
        self.relations={}
        self.coverage={}
        self.behavior={}
        self.goals={}
        self.history={}
        self.attributes={}
        self.by_tick={}
        self.speech=()
        self.speech_roots={}
        self.current_speech=()
        self._expected_bodies=set()
        self.transition=None
        self.points=()
        self._bound_bodies={}
        self._bound_count=0
        self._messages={}

    def fork(self):
        # Dictionary values are immutable tuples/owned record dictionaries.
        # Mutations replace entries; no historical event is changed.
        other=SocietyState()
        other._records=self._records
        other.tick=self.tick
        other.known=set(self.known)
        other.active=set(self.active)
        for key in ("membership","relations","coverage","behavior","goals",
                "history","attributes","by_tick","_bound_bodies","_messages","speech_roots"):
            setattr(other,key,dict(getattr(self,key)))
        other.speech=self.speech
        other.current_speech=self.current_speech
        other._expected_bodies=set(self._expected_bodies)
        other.transition=self.transition
        other.points=self.points
        other._bound_count=self._bound_count
        return other

    def _apply(self,at,rows,layers):
        from .agent_society import BEHAVIOR,GOAL,_speech_entries
        transition=population.boundary(self.known,self.active,rows,at,layers)
        population.apply_roster(self.known,self.active,rows)
        population.require_active_actions(rows,self.active)
        content={}
        for row in rows:
            k,p=row["kind"],row["payload"]
            if k=="coverage.observed":
                if (p["population"]!=population.POPULATION or p["layer"] not in layers or
                        row["valid_interval"]!=[at,None]):
                    raise ValueError("fictional society coverage must begin at its committed tick")
                _append(self.coverage,p["layer"],row)
                continue
            if k not in _POINT_KINDS or row["valid_interval"] is not None:
                raise ValueError("fictional society requires owned point events and open-ended coverage")
            if k=="membership.changed":
                if p["population"]!=population.POPULATION:
                    raise ValueError("fictional society membership must use its own population")
                _latest(self.membership,p["actor"],row)
            elif k=="relation.changed":
                layer=p["layer"]
                if layer not in _STATE_LAYERS or p["directed"]!=_STATE_LAYERS[layer]:
                    raise ValueError("a relation layer cannot silently change direction")
                a,b=p["source"],p["target"]
                if not p["directed"] and b<a:
                    a,b=b,a
                _latest(self.relations,(layer,a,b),row)
            elif k=="actor.attribute.observed":
                _append(self.attributes,p["actor"],row)
                if p["name"]==BEHAVIOR:
                    self.behavior[p["actor"]]=p["value"]
                elif p["name"]==GOAL:
                    self.goals[p["actor"]]=p["value"]
            elif k=="participation.observed":
                _append(self.history,p["actor"],row)
            elif k=="interaction.observed":
                for actor in (p["actor"],p["target"]):
                    _append(self.history,actor,row)
            elif k=="content.observed":
                content[row["record_id"]]=p
        # Joining speech/content/interaction is local to a closed round;
        # historical reply references are validated by EventDataset.
        entries=_speech_entries(rows,self.speech_roots)
        self.current_speech=tuple(entries)
        self._expected_bodies.update(e["content_hash"] for e in entries)
        self.speech=(*self.speech,*((e,content[e["content_record_id"]]["content_ref"]) for e in entries))
        self.by_tick[at]=tuple(rows)
        self.points=tuple(rows)
        self.transition=transition
        self.tick=at

    def refresh(self,records,tick,layers):
        records=tuple(records)
        if records[:len(self._records)]!=self._records or tick<self.tick:
            raise ValueError("society state requires the exact append-only journal prefix")
        if not records or records[-1]["occurred_at"]!=tick:
            raise ValueError("society state requires a closed current tick")
        tail=records[len(self._records):]
        if not tail:
            return self
        expected=self.tick+1
        staged=self.fork()
        owned_tail=deepcopy(tail)
        for at,batch in groupby(owned_tail,key=lambda r:r["occurred_at"]):
            rows=list(batch)
            if at!=expected or any(r["operation"]!="assert" or r["supersedes"] is not None for r in rows):
                raise ValueError("society state requires consecutive append-only rounds")
            staged._apply(at,rows,layers)
            expected+=1
        if expected!=tick+1:
            raise ValueError("society state tick does not match event suffix")
        staged._records=(*self._records,*owned_tail)
        return staged

    def snapshots(self,dataset,views,cutoff,records):
        # Complete provenance/hash metadata is constructed once and shared
        # across all six independently materialized network layers.
        prefix=_snapshot_prefix(dataset,records,cutoff)
        entities={a:"person" for a in self.known}
        membership=[r for rows in self.membership.values() for r in rows]
        result=[]
        for spec in views:
            view=validate_view_spec(spec,dataset.clock)
            layer=view["layer"]
            selected=[*membership,*self.coverage.get(layer,())]
            if view["mode"]=="state":
                selected.extend(r for (name,_,_),rows in self.relations.items()
                    if name==layer for r in rows)
            elif view["mode"]=="participation":
                selected.extend(r for r in self.points if r["kind"] in ("activity.observed","participation.observed"))
            else:
                selected.extend(r for r in self.points if r["kind"]=="interaction.observed")
            temporal=_TemporalView(dataset,view,cutoff,_point=(selected,entities))
            result.append(_materialize_from_temporal(dataset,view,temporal,cutoff,prefix))
        return result

    def actor_history(self,actor):
        return deepcopy(list(self.history.get(actor,()))),deepcopy(list(self.attributes.get(actor,())))

    def recent(self,start):
        return [r for at in range(max(0,start),self.tick+1) for r in self.by_tick[at]]

    def message_memory(self,bodies,actors):
        """Validate newly bound content once; retained content must not change."""
        from .agent_society import _text,_message_hash,MAX_MESSAGE_BYTES
        if type(bodies) is not dict:
            raise ValueError("fictional message bodies require a content-addressed mapping")
        expected=self._expected_bodies
        if not expected<=set(bodies):
            raise ValueError("missing committed message body")
        if set(bodies)!=expected:
            raise ValueError("message bodies must exactly match committed content")
        if any(bodies[k]!=v for k,v in self._bound_bodies.items()):
            raise ValueError("committed message body differs from exact content binding")
        bound=dict(self._bound_bodies)
        messages=dict(self._messages)
        for entry,ref in self.speech[self._bound_count:]:
            key=entry["content_hash"]
            body=_text(bodies[key],"message",MAX_MESSAGE_BYTES)
            if (ref!=key or (key not in bound and _message_hash(body)!=key) or
                    entry["length"]!={"unicode_codepoint":len(body),"utf8_byte":len(body.encode("utf-8"))}):
                raise ValueError("committed message body differs from exact content binding")
            bound[key]=body
            for actor in (entry["sender"],entry["target"]):
                _append(messages,actor,{**entry,"text":body})
        self._bound_bodies=bound
        self._messages=messages
        self._bound_count=len(self.speech)
        return {a:deepcopy(list(messages.get(a,()))) for a in actors}
