"""Explicit synthetic cross-store alignment of selected committed observations.

No source identity inference, clock guessing, new store or individual output.
Offline and live consumers share point capture and aggregate calculations.
Live readers use the existing service head and immutable committed files.
"""
from copy import deepcopy
import os
from pathlib import Path
import stat

from . import observation_store as receipts
from . import observation_protocol as op
from . import observation_timeline as timeline
from .observation_changes import CURSOR, _cursor
from .events import parse_time
from .semantic_llm import _digest
from .semantic_panel import (verify_semantic_panel, _aligned_source_layer_series,
    _change_directions, _paired_direction_table)
from .tracking_store import _locked_store
from .observation_service import call_observation_service

BINDING="sociolab.synthetic-cross-store-binding.v1"
REPORT="sociolab.synthetic-cross-store-analysis.v1"


def _clock_alignment(dataset,clock):
    if dataset.clock["kind"]=="utc":
        op._fields(clock,"kind","UTC clock binding")
        if clock["kind"]!="utc":
            raise ValueError("UTC journal requires explicit UTC alignment")
        def aligned(value):
            return parse_time(value,dataset.clock)
    else:
        op._fields(clock,"kind run_id epoch_utc tick_seconds","tick clock binding")
        if (clock["kind"]!="ticks" or clock["run_id"]!=dataset.clock["run_id"] or
                type(clock["tick_seconds"]) is not int or clock["tick_seconds"]<=0):
            raise ValueError("explicit matching tick clock and positive seconds per tick required")
        epoch=op._time(clock["epoch_utc"])
        def aligned(value):
            return epoch+parse_time(value,dataset.clock)*clock["tick_seconds"]*1000000
    return aligned


def _bind(dataset,plan,frozen,binding):
    op._fields(binding,"schema protocol_hash plan_hash actor_map clock wave_map state_directions",
        "cross-store binding")
    if (binding["schema"]!=BINDING or binding["protocol_hash"]!=frozen["protocol_hash"] or
            binding["plan_hash"]!=plan["plan_hash"]):
        raise ValueError("binding must identify the exact frozen protocol and semantic plan")
    protocol=frozen["protocol"]
    actors=protocol["actors"]
    mapping=binding["actor_map"]
    if (type(mapping) is not dict or set(mapping)!=set(actors) or
            any(type(a) is not str for a in mapping.values()) or
            sorted(mapping.values())!=plan["settings"]["actors"]):
        raise ValueError("explicit bijection between both complete frozen actor rosters required")
    aligned=_clock_alignment(dataset,binding["clock"])
    state_directions=binding["state_directions"]
    if (type(state_directions) is not dict or set(state_directions)!={"cooperation","trust"} or
            any(type(v) is not bool for v in state_directions.values())):
        raise ValueError("explicit cooperation and trust direction required")
    schedule=plan["schedule"]
    wave_map=binding["wave_map"]
    planned={w["wave_id"]:w for w in protocol["waves"]}
    if (type(wave_map) is not dict or set(wave_map)!={w["wave_id"] for w in schedule} or
            any(type(v) is not str or v not in planned for v in wave_map.values())):
        raise ValueError("explicit mapping of every semantic planned wave required")
    points=[planned[wave_map[slot["wave_id"]]] for slot in schedule]
    for i,(slot,point) in enumerate(zip(schedule,points)):
        if i and point["time_index"]!=points[i-1]["time_index"]+1:
            raise ValueError("mapped observation points must be consecutive and ordered")
        if aligned(slot["start"])!=op._time(point["observed_at"]):
            raise ValueError("mapped observation point must equal aligned window start")
        if max(aligned(slot["end"]),op._time(point["receipt_deadline"]))>op._time(slot["as_of"]):
            raise ValueError("window end and observation closure must precede common availability")
    return protocol,points,[plan["settings"]["actors"].index(mapping[a]) for a in actors]


def _selected_sequences(cursors,maximum,minimum):
    if type(cursors) is not list or not minimum<=len(cursors)<=maximum:
        raise ValueError("one exact observation cursor per issued semantic wave required")
    wanted={}
    last=-1
    for i,cursor in enumerate(cursors):
        op._fields(cursor,"schema protocol_hash sequence checkpoint_hash","observation cursor")
        seq=cursor["sequence"]
        if (cursor["schema"]!=CURSOR or type(seq) is not int or
                not last<seq<=receipts.MAX_REQUESTS):
            raise ValueError("selected observation cursor sequences must strictly increase")
        wanted[seq]=i
        last=seq
    return wanted


def _capture_point(state,protocol,point,available_by,expected):
    head=state["head"]
    cursor=_cursor(head,state["frozen"]["protocol_hash"])
    if cursor!=expected:
        raise ValueError("selected cursor does not identify an exact replayed commit")
    as_of=head["timeline"]["as_of"]
    if op._time(as_of)>op._time(available_by):
        raise ValueError("selected observation receipt exceeds common availability")
    wid=point["wave_id"]
    coverage=next(w for w in head["timeline"]["preflight"]["waves"] if w["wave_id"]==wid)
    if not coverage["receipt_window_closed"]:
        raise ValueError("selected observation cursor precedes mapped wave closure")
    relation=timeline._relation_wave(cursor["protocol_hash"],point,protocol["actors"],
        state["active"].get((wid,"relation")))
    behavior=timeline._behavior_values(state["active"].get((wid,"behavior")),len(protocol["actors"]))
    metadata={"observation_wave_id":wid,"observed_at":point["observed_at"],
        "observation_as_of":as_of,"cursor":cursor,
        "stream_coverage":deepcopy(coverage["stream_coverage"]),
        "actor_status_disagreement_count":coverage["actor_status_disagreement_count"]}
    return relation,behavior,metadata


def _cross_period(before,after,old_values,values,positions,old_wave,wave,contiguous):
    old_relation,old_behavior,old_meta=before
    relation,behavior,meta=after
    conflict=bool(old_meta["actor_status_disagreement_count"] or meta["actor_status_disagreement_count"])
    if conflict:
        left={name:[None]*len(positions) for name in
            ("r5_ordinal_behavior","r5_incoming_degree","r5_outgoing_degree")}
    else:
        incoming,outgoing=timeline._incident_partner_changes(old_relation,relation)
        def degree(changes):
            return _change_directions([None if p is None else p[1] for p in changes],
                [None if p is None else p[0] for p in changes])
        left={"r5_ordinal_behavior":_change_directions(old_behavior,behavior),
            "r5_incoming_degree":degree(incoming),"r5_outgoing_degree":degree(outgoing)}
    right={name:_change_directions([old_values[name][p] for p in positions],
        [row[p] for p in positions]) for name,row in values.items()}
    return {"from_wave_id":old_wave["wave_id"],"to_wave_id":wave["wave_id"],
        "contiguous_windows":contiguous,
        "r5_status":"NOT_RUN_ACTOR_STATUS_DISAGREEMENT" if conflict else "MEASURED_ENDPOINT_DIRECTIONS",
        "tables":[_paired_direction_table(a,b,av,bv)
            for a,av in left.items() for b,bv in right.items()]}


def _alignment_report(dataset,plan,saved,binding,positions,selected,current,withdrawn,*,cache=None):
    issued=saved["waves"]
    result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "binding_hash":_digest(binding),"plan_hash":plan["plan_hash"],"panel_hash":saved["panel_hash"],
        "protocol_hash":current["protocol_hash"],"checked_observation_head":current,
        "actor_count":len(positions),"pending_wave_ids":saved["pending_wave_ids"],
        "status":"WITHHELD" if withdrawn else "OK" if issued else "PENDING",
        "reason":"withdrawal_requires_governance_review" if withdrawn else None,
        "state_directions":dict(binding["state_directions"]),
        "source_layer_result_hash":None,"waves":[],"adjacent_changes":[],
        "identity_and_clock_authority":"CALLER_DECLARED_NOT_EXTERNALLY_VERIFIED",
        "external_availability_attested":False,
        "expression_scope":"SELECTED_CANDIDATES_NOT_POPULATION_COMPLETE",
        "observations_admitted":False,"future_prediction":False,
        "causal_effect_identified":False,"public_release_safe":False}
    if not withdrawn:
        source,series=_aligned_source_layer_series(dataset,plan,saved,
            state_directions=binding["state_directions"],cache=cache)
        result["source_layer_result_hash"]=source["result_hash"]
        for i,wave in enumerate(issued):
            result["waves"].append({**selected[i][2],
                "semantic_wave_id":wave["wave_id"],"semantic_wave_hash":wave["wave_hash"],
                "semantic_as_of":wave["as_of"],"semantic_window":deepcopy(wave["window"]),
                "journal_cutoff":wave["journal_cutoff"],"observation_cutoff":wave["observation_cutoff"],
                "semantic_measurements":source["waves"][i]["measurements"]})
        for i in range(1,len(issued)):
            def compute():
                return _cross_period(selected[i-1],selected[i],series[i-1],series[i],
                    positions,issued[i-1],issued[i],source["adjacent_changes"][i-1]["contiguous_windows"])
            signature=(result["binding_hash"],selected[i-1][2]["cursor"],selected[i][2]["cursor"],
                issued[i-1]["wave_hash"],issued[i]["wave_hash"])
            result["adjacent_changes"].append(compute() if cache is None else cache.remember(
                ("cross_period",issued[i-1]["wave_id"],issued[i]["wave_id"]),signature,compute))
    result["result_hash"]=_digest(result)
    return result


def _replay_alignment(path,dataset,plan,issued,binding,cursors,*,issuance_cursor=None):
    """One exact stopped-store replay for analysis and private forecast features."""
    wanted=_selected_sequences(cursors,len(issued),len(issued))
    selected={}
    protocol=points=positions=issuance=None
    if issuance_cursor is not None:
        _selected_sequences([issuance_cursor],1,1)
        if cursors and issuance_cursor["sequence"]<cursors[-1]["sequence"]:
            raise ValueError("issuance head precedes selected observation cursor")
    def capture(state):
        nonlocal protocol,points,positions,issuance
        head=state["head"]
        seq=head["sequence"]
        if seq==0:
            protocol,points,positions=_bind(dataset,plan,state["frozen"],binding)
        if seq in wanted:
            i=wanted[seq]
            selected[i]=_capture_point(state,protocol,points[i],plan["schedule"][i]["as_of"],cursors[i])
        if issuance_cursor is not None and seq==issuance_cursor["sequence"]:
            if issuance_cursor!=_cursor(head,state["frozen"]["protocol_hash"]):
                raise ValueError("issuance head does not identify an exact replayed commit")
            issuance=(deepcopy(issuance_cursor),head["timeline"]["as_of"])
    with _locked_store(path) as root:
        state,_=receipts._load(root,visitor=capture,cache=timeline._TimelineCache())
    if len(selected)!=len(issued):
        raise ValueError("selected observation cursor not found in replayed history")
    current=_cursor(state["head"],state["frozen"]["protocol_hash"])
    if issuance_cursor is None:
        issuance=(current,state["head"]["timeline"]["as_of"])
    elif issuance is None:
        raise ValueError("issuance head not found in replayed history")
    return selected,positions,current,state["withdrawal"],issuance


def analyze_cross_store_alignment(path,dataset,store,plan,panel,*,binding,cursors):
    """Verify the complete stopped store and selected declared prefixes."""
    saved=verify_semantic_panel(dataset,store,plan,panel)
    selected,positions,current,withdrawn,_=_replay_alignment(
        path,dataset,plan,saved["waves"],binding,cursors)
    return _alignment_report(dataset,plan,saved,binding,positions,selected,current,withdrawn)


def _forecast_point_series(path,dataset,plan,saved,binding,cursors,measure,*,issuance_cursor=None):
    """Private exact point values in semantic roster order; no new public raw API."""
    selected,positions,_,withdrawn,issuance=_replay_alignment(path,dataset,plan,
        saved["waves"],binding,cursors,issuance_cursor=issuance_cursor)
    return _point_series(selected,positions,saved,binding,cursors,measure,withdrawn,issuance)


def _point_values(point,positions,measure):
    relation,behavior,metadata=point
    if metadata["actor_status_disagreement_count"]:
        values=[None]*len(positions)
    elif measure=="ordinal_behavior":
        values=behavior
    else:
        # Arithmetic reference with identical known masks; never impute unknowns.
        zero=timeline._EndpointWave(relation.time_index,relation.source_revision,
            tuple((known,0) for known,_ in relation.masks))
        incoming,outgoing=timeline._incident_partner_changes(zero,relation)
        pairs=incoming if measure=="incoming_degree" else outgoing
        values=[None if pair is None else pair[0] for pair in pairs]
    row=[None]*len(positions)
    for j,position in enumerate(positions):
        row[position]=values[j]
    return row


def _point_series(selected,positions,saved,binding,cursors,measure,withdrawn,issuance,*,cache=None):
    """Single feature arithmetic for stopped and sampled live histories."""
    if withdrawn:
        raise ValueError("R5 withdrawal requires governance review before forecast or scoring")
    series=[]
    for i,wave in enumerate(saved["waves"]):
        def compute():
            return _point_values(selected[i],positions,measure)
        signature=(selected[i][2]["cursor"],measure)
        series.append(compute() if cache is None else cache.remember(
            ("forecast_point_wave",wave["wave_id"]),signature,compute))
    evidence={"binding_hash":_digest(binding),"measure":measure,
        "cursors":deepcopy(cursors),"issuance_head":deepcopy(issuance[0]),
        "issuance_as_of":issuance[1],"selected_point_metadata_hash":_digest(
            [selected[i][2] for i in range(len(saved["waves"]))]),
        "feature_series_hash":_digest(series)}
    return evidence,series


class _LiveObservationReader:
    """One same-account sampled-head reader for closed-point consumers.

    Retain only the verified receipt prefix and explicitly selected points.
    Capture callbacks define the consumer's frozen point mapping, not access.
    """
    def __init__(self,path,address,*,tls_config=None):
        self._root=Path(path).absolute()
        info=self._root.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or
                stat.S_IMODE(info.st_mode)&0o077):
            raise ValueError("live alignment requires a private owned observation directory")
        self._identity=(info.st_dev,info.st_ino)
        self._address=address
        self._tls_config=deepcopy(tls_config)
        self._state=None
        self._commits={}
        self._selected={}
        self._cursors=[]
        self._replay_cache=timeline._TimelineCache()
        self._analysis_cache=timeline._TimelineCache()

    def _sample_head(self):
        """Sample the authorized service and verify the owned source identity."""
        receipt=call_observation_service(self._address,"head",{},tls_config=self._tls_config)["receipt"]
        return self._checked_head(receipt)

    def _checked_head(self,receipt):
        seq=receipt["sequence"]
        if type(seq) is not int or not 0<=seq<=receipts.MAX_REQUESTS:
            raise ValueError("invalid live observation head sequence")
        head_cursor={"schema":CURSOR,**{k:receipt[k] for k in
            ("protocol_hash","sequence","checkpoint_hash")}}
        info=self._root.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or
                stat.S_IMODE(info.st_mode)&0o077 or (info.st_dev,info.st_ino)!=self._identity):
            raise ValueError("live observation directory identity or ownership changed")
        return receipt,head_cursor

    def _read_points(self,wanted,cursors,bind,capture_point,*,sample=None,visit=None):
        if cursors[:len(self._cursors)]!=self._cursors:
            raise ValueError("previously pinned observation cursors cannot change")
        receipt,head_cursor=self._sample_head() if sample is None else sample
        seq=head_cursor["sequence"]
        state=self._state
        old_seq=-1 if state is None else state["head"]["sequence"]
        if seq<old_seq:
            raise ValueError("live observation head moved backwards")
        selected=dict(self._selected)
        commits=dict(self._commits)
        bound=None
        def capture(current):
            nonlocal bound
            if visit is not None:
                visit(current)
            head=current["head"]
            at=head["sequence"]
            commits[at]=(_cursor(head,current["frozen"]["protocol_hash"]),head["timeline"]["as_of"])
            if bound is None:
                bound=bind(current)
            i=wanted.get(at)
            if i is not None and i not in selected:
                selected[i]=capture_point(current,bound,i,cursors[i])
        if state is not None:
            capture(state)
        for at,i in wanted.items():
            if at<old_seq and i not in selected:
                raise ValueError("historical cursor must be pinned before consumer advances past it")
            if at>seq:
                raise ValueError("selected cursor exceeds sampled observation head")
        paths=[self._root/f"{i:08d}.json" for i in range(seq+1)]
        for path in paths[old_seq+1:]:
            info=path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or
                    stat.S_IMODE(info.st_mode)&0o077):
                raise ValueError("live receipt must be a private owned regular file")
        if seq>old_seq:
            state,_=receipts._replay_paths(paths,visitor=capture,cache=self._replay_cache,
                state=state,start=old_seq+1)
        if (head_cursor!=_cursor(state["head"],state["frozen"]["protocol_hash"]) or
                receipt!=receipts._receipt(state,state["head"],"INSPECTED")):
            raise ValueError("sampled observation head differs from local exact replay")
        if len(selected)!=len(cursors):
            raise ValueError("selected observation cursor not found in replayed history")
        if state["withdrawal"]:
            self._analysis_cache.entries.clear()
            selected={i:(None,None,point[2]) for i,point in selected.items()}
        self._state=state
        self._commits=commits
        self._selected=selected
        self._cursors=deepcopy(cursors)
        return bound,head_cursor


class CrossStoreAlignmentConsumer(_LiveObservationReader):
    """Single-threaded, same-account live consumer; no writer or remote raw API.

    Explicit pins may precede semantic issuance. After a commit has been passed,
    an unpinned historical cursor cannot be selected without starting a new
    consumer. The sampled authorized head, not the filesystem's newest name,
    bounds each replay. Protected immutable store files are an operator trust
    boundary; this is not a second cross-store transaction or live guarantee.
    """
    def __init__(self,path,address,plan,binding,*,tls_config=None):
        super().__init__(path,address,tls_config=tls_config)
        self._plan=deepcopy(plan)
        self._binding=deepcopy(binding)
        self._panel=None

    def refresh(self,dataset,store,panel,*,cursors):
        """Catch up through one sampled service head and join issued waves."""
        saved=verify_semantic_panel(dataset,store,self._plan,panel,_cache=self._analysis_cache)
        positions,current=self._advance(dataset,saved,cursors)
        return deepcopy(_alignment_report(dataset,self._plan,saved,self._binding,positions,
            self._selected,current,self._state["withdrawal"],cache=self._analysis_cache))

    def _forecast_series(self,dataset,saved,cursors,measure,*,issuance_cursor=None):
        # Both paths receive verified semantic waves from forecast history.
        _selected_sequences(cursors,len(saved["waves"]),len(saved["waves"]))
        if issuance_cursor is not None:
            _selected_sequences([issuance_cursor],1,1)
            if issuance_cursor["sequence"]<cursors[-1]["sequence"]:
                raise ValueError("issuance head precedes selected observation cursor")
        positions,current=self._advance(dataset,saved,cursors,historical=issuance_cursor is not None)
        if self._state["withdrawal"]:
            raise ValueError("R5 withdrawal requires governance review before forecast or scoring")
        expected=current if issuance_cursor is None else issuance_cursor
        issuance=self._commits.get(expected["sequence"])
        if issuance is None or issuance[0]!=expected:
            raise ValueError("issuance head does not identify an exact replayed commit")
        return _point_series(self._selected,positions,saved,self._binding,cursors,measure,
            self._state["withdrawal"],issuance,cache=self._analysis_cache)

    def _advance(self,dataset,saved,cursors,*,historical=False):
        """Verify one committed head and retain the selected point prefix."""
        plan,binding=self._plan,self._binding
        if historical:
            # An older scored origin must be an exact prefix; retain later
            # issued waves and pins when sampling the current governance head.
            if self._panel is not None and len(saved["waves"])<len(self._panel["waves"]):
                previous=self._panel
                if (previous["waves"][:len(saved["waves"])]!=saved["waves"] or
                        previous["receipts"][:len(saved["receipts"])]!=saved["receipts"]):
                    raise ValueError("previously issued semantic waves cannot change")
                saved=previous
            if len(cursors)<len(self._cursors):
                if self._cursors[:len(cursors)]!=cursors:
                    raise ValueError("previously pinned observation cursors cannot change")
                cursors=self._cursors
        issued=saved["waves"]
        wanted=_selected_sequences(cursors,len(plan["schedule"]),len(issued))
        if self._panel is not None:
            previous=self._panel
            if (saved["receipts"][:len(previous["receipts"])]!=previous["receipts"] or
                    issued[:len(previous["waves"])]!=previous["waves"]):
                raise ValueError("previously issued semantic waves cannot change")
        def bind(current):
            return _bind(dataset,plan,current["frozen"],binding)
        def capture(current,bound,i,cursor):
            protocol,points,_=bound
            return _capture_point(current,protocol,points[i],plan["schedule"][i]["as_of"],cursor)
        (_,_,positions),head_cursor=self._read_points(wanted,cursors,bind,capture)
        self._panel=saved
        return positions,head_cursor
