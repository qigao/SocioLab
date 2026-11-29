"""Private collection protocol and aggregate preflight for longitudinal research.

No participant identity resolution, consent verification, observation admission,
network mutation or model fitting. Unknown observations are never zero-filled.
"""
from copy import deepcopy
import json
from pathlib import Path
import re

from ._json import unique_object
from .events import parse_time
from .panels import LongitudinalPanel
from .coevolution_input import CoevolutionSpec, validate_coevolution_input
from .semantic_llm import _digest

PROTOCOL="sociolab.longitudinal-observation-protocol.v1"
FROZEN="sociolab.frozen-observation-protocol.v1"
PACKET="sociolab.observation-wave-packet.v1"
REPORT="sociolab.longitudinal-observation-preflight.v1"
UTC={"kind":"utc"}
STREAMS=("relation","behavior")
STATES=("PRESENT","ABSENT","UNKNOWN","WITHDRAWN")
MAX_JSON_BYTES=64*1024*1024
MAX_ACTORS=200
MAX_WAVES=20


def read_study_json(path):
    with Path(path).open("rb") as stream:
        raw=stream.read(MAX_JSON_BYTES+1)
    if len(raw)>MAX_JSON_BYTES:
        raise ValueError("study JSON exceeds byte budget")
    def invalid(_):
        raise ValueError("nonfinite study JSON number")
    return json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object,parse_constant=invalid)


def _fields(value,fields,label):
    if type(value) is not dict or set(value)!=set(fields.split()):
        raise ValueError("invalid "+label+" fields")


def _text(value,label,maximum=512):
    if type(value) is not str or not value.strip() or value.strip()!=value or len(value)>maximum:
        raise ValueError("invalid "+label)
    value.encode("utf-8")


def _id(value,label):
    if type(value) is not str or not re.fullmatch(r"[a-z][a-z0-9_-]{0,79}",value):
        raise ValueError("invalid "+label)


def _time(value):
    return parse_time(value,UTC)


def _protocol(value):
    _fields(value,"schema study_id origin source_reference registered_at actors population_definition "
        "purpose authorization retention_until relation behavior waves","observation protocol")
    if value["schema"]!=PROTOCOL:
        raise ValueError("unsupported observation protocol schema")
    _id(value["study_id"],"study ID")
    origin=value["origin"]
    if origin=="synthetic":
        if value["source_reference"] is not None:
            raise ValueError("synthetic protocol cannot claim external source")
    elif origin=="external_observation":
        if type(value["source_reference"]) is not str or not re.fullmatch(r"https://[^\s]+",value["source_reference"]):
            raise ValueError("external observation requires an HTTPS source reference")
    else:
        raise ValueError("unsupported observation origin")
    registered=_time(value["registered_at"])
    retention=_time(value["retention_until"])
    if retention<=registered:
        raise ValueError("retention deadline must follow registration")
    actors=value["actors"]
    if type(actors) is not list or not 2<=len(actors)<=MAX_ACTORS:
        raise ValueError("fixed cohort requires 2 to 200 pseudonymous actors")
    if any(type(a) is not str or not re.fullmatch(r"p-[a-f0-9]{16}",a) for a in actors):
        raise ValueError("study requires opaque study-local actor tokens")
    if actors!=sorted(set(actors)):
        raise ValueError("actor tokens must be unique and sorted")
    _text(value["population_definition"],"population definition")
    _text(value["purpose"],"research purpose")
    authority=value["authorization"]
    _fields(authority,"status decision_ref decision_at scope","authorization declaration")
    expected="SYNTHETIC_ONLY" if origin=="synthetic" else "RESEARCH_USE_DECLARED"
    if authority["status"]!=expected or authority["scope"]!="VOLUNTARY_ADULT_NON_SENSITIVE_TASK_RESEARCH":
        raise ValueError("explicit matching research-use declaration required")
    _text(authority["decision_ref"],"authorization reference")
    if _time(authority["decision_at"])>registered:
        raise ValueError("authorization declaration must precede protocol registration")
    relation,behavior=(value[k] for k in STREAMS)
    _fields(relation,"source_system instrument_revision definition","relation definition")
    _fields(behavior,"source_system instrument_revision definition specification","behavior definition")
    for instrument in (relation,behavior):
        _id(instrument["source_system"],"source system")
        _text(instrument["instrument_revision"],"instrument revision")
        _text(instrument["definition"],"instrument definition")
    if relation["source_system"]==behavior["source_system"]:
        raise ValueError("relation and behavior must use distinct declared sources")
    spec=CoevolutionSpec.from_mapping(behavior["specification"])
    waves=value["waves"]
    if type(waves) is not list or not 4<=len(waves)<=MAX_WAVES:
        raise ValueError("four to twenty planned waves required")
    prior_at,prior_deadline,gap=None,None,None
    names=set()
    for i,wave in enumerate(waves):
        _fields(wave,"wave_id time_index observed_at receipt_deadline","planned wave")
        _id(wave["wave_id"],"wave ID")
        if wave["wave_id"] in names or type(wave["time_index"]) is not int or wave["time_index"]!=i:
            raise ValueError("distinct wave IDs and consecutive indices required")
        names.add(wave["wave_id"])
        at,deadline=(_time(wave[k]) for k in ("observed_at","receipt_deadline"))
        if not registered<at<=deadline<retention:
            raise ValueError("wave must follow registration and precede retention deadline")
        if prior_at is not None:
            step=at-prior_at
            if step<=0 or prior_deadline>=at:
                raise ValueError("wave observation times and receipt windows must be ordered")
            if gap is not None and gap!=step:
                raise ValueError("equal source-time gaps required by this profile")
            gap=step
        prior_at,prior_deadline=at,deadline
    return deepcopy(value),spec


def freeze_observation_protocol(value):
    normalized,_=_protocol(value)
    result={"schema":FROZEN,"protocol":normalized,
        "qualification_status":"NOT_ESTABLISHED",
        "authorization_verified":False,"registration_timestamp_authenticated":False}
    result["protocol_hash"]=_digest(result)
    return result


def _replay(frozen):
    _fields(frozen,"schema protocol qualification_status authorization_verified "
        "registration_timestamp_authenticated protocol_hash","frozen protocol")
    rebuilt=freeze_observation_protocol(frozen["protocol"])
    if rebuilt!=frozen:
        raise ValueError("observation protocol does not replay exactly")
    return _protocol(frozen["protocol"])


def observation_packet_template(frozen,*,stream,wave_id):
    """Return a private blank instrument; null receipt/revision prevent admission."""
    protocol,_=_replay(frozen)
    if type(stream) is not str or stream not in STREAMS:
        raise ValueError("unknown observation stream")
    wave=next((w for w in protocol["waves"] if w["wave_id"]==wave_id),None)
    if wave is None:
        raise ValueError("packet wave was not planned")
    n=len(protocol["actors"])
    definition=protocol[stream]
    return {"schema":PACKET,"protocol_hash":frozen["protocol_hash"],
        "stream":stream,"wave_id":wave_id,"source_system":definition["source_system"],
        "instrument_revision":definition["instrument_revision"],"observed_at":wave["observed_at"],
        "received_at":None,"source_revision":None,"actor_order":protocol["actors"],
        "actor_status":["UNKNOWN"]*n,
        "measurements":[[None]*n for _ in range(n)] if stream=="relation" else [None]*n}


def _packet(value,protocol,spec,protocol_hash,as_of):
    _fields(value,"schema protocol_hash stream wave_id source_system instrument_revision "
        "observed_at received_at source_revision actor_order actor_status measurements","observation packet")
    if value["schema"]!=PACKET or value["protocol_hash"]!=protocol_hash:
        raise ValueError("packet protocol binding mismatch")
    stream=value["stream"]
    if type(stream) is not str or stream not in STREAMS:
        raise ValueError("unknown observation stream")
    wave=next((w for w in protocol["waves"] if w["wave_id"]==value["wave_id"]),None)
    if wave is None:
        raise ValueError("packet wave was not planned")
    definition=protocol[stream]
    if any(value[k]!=definition[k] for k in ("source_system","instrument_revision")):
        raise ValueError("packet source or instrument revision mismatch")
    at,received=_time(value["observed_at"]),_time(value["received_at"])
    if at!=_time(wave["observed_at"]) or not at<=received<=as_of:
        raise ValueError("packet observation/receipt time is outside available declared source time")
    _text(value["source_revision"],"packet source revision")
    n=len(protocol["actors"])
    if value["actor_order"]!=protocol["actors"]:
        raise ValueError("packet actor order must match the frozen roster")
    states=value["actor_status"]
    if type(states) is not list or len(states)!=n or any(type(s) is not str or s not in STATES for s in states):
        raise ValueError("explicit actor status for every fixed roster position required")
    measurements=value["measurements"]
    if type(measurements) is not list or len(measurements)!=n:
        raise ValueError("measurement rows must match exact frozen actor order")
    if stream=="relation":
        for i,row in enumerate(measurements):
            if type(row) is not list or len(row)!=n:
                raise ValueError("relation matrix must be square on the full frozen roster")
            for j,x in enumerate(row):
                if i==j or states[i]!="PRESENT" or states[j]!="PRESENT":
                    if x is not None:
                        raise ValueError("self or nonpresent-actor relation cells must be unknown")
                elif x is not None and (type(x) is not int or x not in (0,1)):
                    raise ValueError("relation state must be exact zero, one or null")
    else:
        for i,x in enumerate(measurements):
            if states[i]!="PRESENT" and x is not None:
                raise ValueError("nonpresent actor behavior must be unknown")
            if x is not None and (type(x) is not int or not spec.minimum<=x<=spec.maximum):
                raise ValueError("behavior must be an exact declared ordinal level or null")
    return {"hash":_digest(value),"data":deepcopy(value),
        "on_time":received<=_time(wave["receipt_deadline"])}


def _counts(packet,n,stream):
    size=n*(n-1) if stream=="relation" else n
    if packet is None or not packet["on_time"]:
        return {"status":"MISSING" if packet is None else "LATE",
            "packet_hash":None if packet is None else packet["hash"],
            "present_actors":None,"known":0,"unknown":size,
            "observed_positive":None,"observed_zero":None}
    row=packet["data"]
    raw=row["measurements"]
    values=[x for i,r in enumerate(raw) for j,x in enumerate(r) if i!=j] if stream=="relation" else raw
    known=sum(x is not None for x in values)
    return {"status":"ON_TIME","packet_hash":packet["hash"],
        "present_actors":row["actor_status"].count("PRESENT"),"known":known,"unknown":size-known,
        "observed_positive":sum(x==1 for x in values) if stream=="relation" else None,
        "observed_zero":sum(x==0 for x in values) if stream=="relation" else None}


def _collect_packets(frozen,packets,as_of):
    """Validate and select the same receipt set for all observation consumers."""
    protocol,spec=_replay(frozen)
    instant=_time(as_of)
    if instant<_time(protocol["registered_at"]) or instant>=_time(protocol["retention_until"]):
        raise ValueError("preflight is outside the declared retention window")
    if type(packets) is not list or len(packets)>2*len(protocol["waves"]):
        raise ValueError("at most one packet per planned wave and stream required")
    selected={}
    revisions=set()
    withdrawal=False
    for raw in packets:
        packet=_packet(raw,protocol,spec,frozen["protocol_hash"],instant)
        key=(raw["wave_id"],raw["stream"])
        revision=(raw["source_system"],raw["source_revision"])
        if key in selected or revision in revisions:
            raise ValueError("ambiguous duplicate wave stream or source revision")
        selected[key]=packet
        revisions.add(revision)
        withdrawal|="WITHDRAWN" in raw["actor_status"]
    return protocol,spec,instant,selected,withdrawal


def preflight_observations(frozen,packets,*,as_of):
    """Check a private packet set and emit coverage counts, never raw observations."""
    protocol,spec,instant,selected,withdrawal=_collect_packets(frozen,packets,as_of)
    return _preflight(frozen,protocol,spec,instant,selected,withdrawal,as_of)


def _preflight(frozen,protocol,spec,instant,selected,withdrawal,as_of):
    n=len(protocol["actors"])
    reports,complete_waves=[],[]
    blockers=set()
    for wave in protocol["waves"]:
        wid=wave["wave_id"]
        available={s:selected.get((wid,s)) for s in STREAMS}
        counts={s:_counts(available[s],n,s) for s in STREAMS}
        closed=instant>=_time(wave["receipt_deadline"])
        both=all(p is not None and p["on_time"] for p in available.values())
        mismatch=None
        if both:
            mismatch=sum(a!=b for a,b in zip(available["relation"]["data"]["actor_status"],
                available["behavior"]["data"]["actor_status"]))
        complete=closed and both and mismatch==0 and all(
            counts[s]["present_actors"]==n and counts[s]["unknown"]==0 for s in STREAMS)
        if not closed:
            status="PENDING"
            blockers.add("PLANNED_WAVE_NOT_CLOSED")
        elif not complete:
            status="INCOMPLETE"
            blockers.add("INCOMPLETE_WAVE")
        else:
            status="COMPLETE"
        if mismatch:
            blockers.add("ACTOR_STATUS_DISAGREEMENT")
        reports.append({"wave_id":wid,"time_index":wave["time_index"],"status":status,
            "receipt_window_closed":closed,"stream_coverage":counts,"actor_status_disagreement_count":mismatch})
        if complete:
            matrix=available["relation"]["data"]["measurements"]
            values=available["behavior"]["data"]["measurements"]
            actors=protocol["actors"]
            complete_waves.append({"time_index":wave["time_index"],
                "source_revision":_digest([available[s]["hash"] for s in STREAMS]),
                "network_complete":True,"edges":[[a,b] for i,a in enumerate(actors)
                    for j,b in enumerate(actors) if matrix[i][j]==1],
                "behavior":dict(zip(actors,values))})
    if withdrawal:
        blockers.add("WITHDRAWAL_REQUIRES_RESEARCH_GOVERNANCE_REVIEW")
    candidate_hash=None
    if not blockers:
        all_values=[x for w in complete_waves for x in w["behavior"].values()]
        if min(all_values)!=spec.minimum or max(all_values)!=spec.maximum:
            blockers.add("DECLARED_ORDINAL_ENDPOINTS_NOT_OBSERVED")
        # The original upstream adapter infers undirectedness if all
        # waves are symmetric. Do not convert the declared directed model.
        edge_sets=[{tuple(edge) for edge in w["edges"]} for w in complete_waves]
        if all(all((v,u) in edges for u,v in edges) for edges in edge_sets):
            blockers.add("SYMMETRIC_WAVES_UNSUPPORTED_BY_DIRECTED_PROFILE")
        if not blockers:
            panel=LongitudinalPanel.from_mapping({"schema":"sociolab.longitudinal.v1",
                "dataset_id":protocol["study_id"],"origin":protocol["origin"],
                "source_reference":protocol["source_reference"],"actors":protocol["actors"],
                "relation":"directed_observed_social_tie","behavior_variable":spec.behavior_variable,
                "waves":complete_waves})
            validate_coevolution_input(panel,spec)
            candidate_hash=panel.content_hash
    result={"schema":REPORT,"protocol_hash":frozen["protocol_hash"],"origin":protocol["origin"],
        "as_of":as_of,"planned_actor_count":n,"planned_wave_count":len(protocol["waves"]),
        "complete_wave_count":len(complete_waves),"waves":reports,
        "structural_status":"READY_FOR_SEPARATE_REVIEW" if not blockers else "NOT_READY",
        "blockers":sorted(blockers),"candidate_panel_hash":candidate_hash,
        "authorization_verified":False,"participant_consent_verified":False,
        "source_independence_verified":False,"timestamps_authenticated":False,
        "observations_admitted":False,"empirical_model_qualified":False,"model_fitted":False,
        "causal_effect_identified":False,"forecast_validated":False,"graph_mutated":False,
        "raw_measurements_exported":False,"actor_tokens_exported":False,
        "public_release_safe":False}
    result["result_hash"]=_digest(result)
    return result
