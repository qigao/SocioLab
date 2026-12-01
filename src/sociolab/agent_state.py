"""Incremental point/window evidence for the owned fictional society.

This is a derived index, never a second graph resolver. Only current
effective changes and current-tick events feed the existing temporal
snapshot implementation; complete receipt provenance remains unchanged.
"""
from copy import deepcopy
from itertools import groupby
from . import agent_population as population
from .agent_messages import BodyArchive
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
        self._journal=None
        self._cutoff=0
        self.tick=-1
        self.known=set()
        self.active=set()
        self.membership={}
        self.relations={}
        self.coverage={}
        self.behavior={}
        self.goals={}
        self.current_speech=()
        self.transition=None
        self.points=()
        self._bound_archive=None
        self._bound_cutoff=0

    def fork(self):
        # Dictionary values are immutable tuples/owned record dictionaries.
        # Mutations replace entries; no historical event is changed.
        other=SocietyState()
        other._journal=self._journal
        other._cutoff=self._cutoff
        other.tick=self.tick
        other.known=set(self.known)
        other.active=set(self.active)
        for key in ("membership","relations","coverage","behavior","goals"):
            setattr(other,key,dict(getattr(self,key)))
        other.current_speech=self.current_speech
        other.transition=self.transition
        other.points=self.points
        other._bound_archive=self._bound_archive
        other._bound_cutoff=self._bound_cutoff
        return other

    def _apply(self,at,rows,layers):
        from .agent_society import BEHAVIOR,GOAL,_speech_entries
        transition=population.boundary(self.known,self.active,rows,at,layers)
        population.apply_roster(self.known,self.active,rows)
        population.require_active_actions(rows,self.active)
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
                if p["name"]==BEHAVIOR:
                    self.behavior[p["actor"]]=p["value"]
                elif p["name"]==GOAL:
                    self.goals[p["actor"]]=p["value"]
        # Joining speech/content/interaction is local to a closed round;
        # historical reply references are validated by EventDataset.
        entries=_speech_entries(rows)
        self.current_speech=tuple(entries)
        self.points=tuple(rows)
        self.transition=transition
        self.tick=at

    def refresh(self,dataset,tick,layers,cutoff):
        if (self._journal is not None and not dataset._extends(self._journal) or
                cutoff<self._cutoff or tick<self.tick):
            raise ValueError("society state requires the exact append-only journal prefix")
        if not cutoff or dataset._receipt_at(cutoff)["occurred_at"]!=tick:
            raise ValueError("society state requires a closed current tick")
        if cutoff==self._cutoff:
            return self
        expected=self.tick+1
        staged=self.fork()
        tail=dataset._iter_receipt_range(self._cutoff,cutoff)
        for at,batch in groupby(tail,key=lambda r:r["occurred_at"]):
            rows=list(batch)
            if at!=expected or any(r["operation"]!="assert" or r["supersedes"] is not None for r in rows):
                raise ValueError("society state requires consecutive append-only rounds")
            staged._apply(at,rows,layers)
            expected+=1
        if expected!=tick+1:
            raise ValueError("society state tick does not match event suffix")
        staged._journal=dataset
        staged._cutoff=cutoff
        return staged

    def snapshots(self,dataset,views,cutoff):
        # Share an immutable receipt-prefix reference across all layers;
        # graph consumers need not materialize the provenance history.
        prefix=_snapshot_prefix(dataset,None,cutoff)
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

    def actor_history(self,actor,start=0):
        history,attributes=[],[]
        for row in self._journal._iter_actor_receipts(actor,start,self._cutoff):
            (attributes if row["kind"]=="actor.attribute.observed" else history).append(row)
        return history,attributes

    def recent(self,start):
        return list(self._journal._iter_tick_receipts(max(0,start),self.tick,self._cutoff))

    def validate_messages(self,bodies):
        """Validate exact bindings without retaining a second body/message history.

        Owned immutable body cutoffs only need new content validation.
        Direct caller dictionaries are independent, mutable inputs and must
        be admitted again; never reuse a cached result for those inputs.
        """
        from .agent_society import _text,_message_hash,MAX_MESSAGE_BYTES
        owned=isinstance(bodies,BodyArchive)
        if not owned and type(bodies) is not dict:
            raise ValueError("fictional message bodies require a content-addressed mapping")
        after=self._bound_cutoff if owned and bodies.extends(self._bound_archive) else 0
        for payload in self._journal._iter_message_contents(after,self._cutoff):
            key=payload["content_hash"]
            if key not in bodies:
                raise ValueError("missing committed message body")
            body=_text(bodies[key],"message",MAX_MESSAGE_BYTES)
            if (payload["content_ref"]!=key or (not owned and _message_hash(body)!=key) or
                    payload["length"]!={"unicode_codepoint":len(body),"utf8_byte":len(body.encode("utf-8"))}):
                raise ValueError("committed message body differs from exact content binding")
        if len(bodies)!=self._journal._message_body_count(self._cutoff):
            raise ValueError("message bodies must exactly match committed content")
        if owned:
            self._bound_archive=bodies
            self._bound_cutoff=self._cutoff

    def message_contacts(self,actor):
        return self._journal._message_contacts(actor,self._cutoff)

    def received_message(self,actor,record_id):
        from .agent_society import _speech_entries
        for rows in self._journal._iter_speech_receipts(actor,0,self._cutoff,record_id):
            entry=_speech_entries(rows)[0]
            if entry["target"]==actor:
                return entry
        return None

    def messages(self,bodies,actor,start):
        from .agent_society import _speech_entries
        result=[]
        for rows in self._journal._iter_speech_receipts(actor,start,self._cutoff):
            entry=_speech_entries(rows)[0]
            result.append({**entry,"text":bodies[entry["content_hash"]]})
        return result

    def message_memory(self,bodies,actors,start=0):
        self.validate_messages(bodies)
        return {a:self.messages(bodies,a,start) for a in actors}
