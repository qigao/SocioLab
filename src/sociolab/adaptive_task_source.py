"""Pre-admission scalar and stage-qualified peer audit for the adaptive task archive.

This reader consumes a reviewer-supplied *local* evidence package. It does not
infer the Dataverse column mapping, verify a consent decision, infer peers,
export participants, or admit external data to a predictor.
"""
from collections import Counter, defaultdict
import csv
import json
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re

from ._json import unique_object
from .observation_protocol import _fields, _text, read_study_json
from .semantic_llm import _digest
from .adaptive_task_metadata import (DOI, VERSION, ROUND_FILE, MAX_EVIDENCE_BYTES,
    MAX_COLUMNS, MAX_ROWS, inspect_metadata)

SCHEMA="sociolab.adaptive-task-source-review.v3"
REPORT="sociolab.adaptive-task-source-audit.v3"
FILES=(ROUND_FILE,"metadata.json","codebook.xml","entry_roster.json","authorization.txt")
PEER_FILE="peer_rows.json"
PEER_STAGES=("CURRENT_ROUND_EXPOSURE","NEXT_ROUND_SELECTION")
MAX_PEERS=3
ROUNDS=20
ROLES=("study","condition","group","actor","round","truth","final_estimate")
MEASURES=("truth","final_estimate")
MAX_SOURCE_BYTES=32*1024*1024
MAX_GROUPS=200
MAX_ACTORS_PER_GROUP=200
_SHA=re.compile(r"sha256:[a-f0-9]{64}\Z")


def _read(path,maximum):
    with path.open("rb") as stream:
        raw=stream.read(maximum+1)
    if not raw or len(raw)>maximum:
        raise ValueError("source evidence file is empty or exceeds its byte budget")
    return raw


def _hash(raw):
    return "sha256:"+sha256(raw).hexdigest()


def _bound_files(root,review):
    _fields(review,"schema doi version file_id files fields arm numeric peer_review","adaptive task review")
    if (review["schema"]!=SCHEMA or review["doi"]!=DOI or review["version"]!=VERSION or
            type(review["file_id"]) is not str or not re.fullmatch(r"[1-9][0-9]{0,19}",review["file_id"])):
        raise ValueError("review must declare the corrected Dataverse candidate version and file ID")
    peer=review["peer_review"]
    if peer is not None:
        _fields(peer,"stage source_columns definition_ref","peer stage review")
        if peer["stage"] not in PEER_STAGES:
            raise ValueError("explicit current exposure or next selection stage required")
        columns=peer["source_columns"]
        if type(columns) is not list or not 1<=len(columns)<=MAX_COLUMNS:
            raise ValueError("reviewed peer source columns required")
        for name in columns:
            _text(name,"peer source column",128)
        if len(columns)!=len(set(columns)):
            raise ValueError("distinct peer source columns required")
        _text(peer["definition_ref"],"peer stage source definition")
    required=FILES if peer is None else (*FILES,PEER_FILE)
    files=review["files"]
    if type(files) is not dict or set(files)!=set(required):
        raise ValueError("exact local source and review evidence package required")
    payloads={}
    for name in required:
        ref=files[name]
        _fields(ref,"sha256 bytes","file fingerprint")
        if (type(ref["sha256"]) is not str or not _SHA.fullmatch(ref["sha256"]) or
                type(ref["bytes"]) is not int or ref["bytes"]<1):
            raise ValueError("invalid source file fingerprint")
        raw=_read(root/name,MAX_SOURCE_BYTES if name in (ROUND_FILE,PEER_FILE) else MAX_EVIDENCE_BYTES)
        if len(raw)!=ref["bytes"] or _hash(raw)!=ref["sha256"]:
            raise ValueError("reviewed source or evidence file fingerprint mismatch")
        payloads[name]=raw
    return payloads


def _number(value):
    if (type(value) is not str or not 1<=len(value)<=64 or
            not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",value)):
        raise ValueError("invalid decimal task measurement")
    try:
        result=Decimal(value)
    except InvalidOperation as error:
        raise ValueError("invalid decimal task measurement") from error
    if not result.is_finite():
        raise ValueError("invalid decimal task measurement")
    return result


def _measurement_policy(review):
    _fields(review["numeric"],"truth final_estimate","task measurement policy")
    policies={}
    for role in MEASURES:
        spec=review["numeric"][role]
        _fields(spec,"unit minimum maximum missing_tokens","numeric source field")
        _text(spec["unit"],"declared measurement unit",128)
        lo,hi=_number(spec["minimum"]),_number(spec["maximum"])
        tokens=spec["missing_tokens"]
        if (lo>=hi or type(tokens) is not list or len(tokens)>16 or
                any(type(t) is not str or len(t)>64 for t in tokens) or
                len(tokens)!=len(set(tokens))):
            raise ValueError("invalid task measurement bounds or missing encoding")
        policies[role]=(lo,hi,set(tokens))
    if review["numeric"]["truth"]["unit"]!=review["numeric"]["final_estimate"]["unit"]:
        raise ValueError("truth and final estimate must use the same declared unit")
    return policies


def _measurement(value,policy):
    lo,hi,tokens=policy
    if value in tokens:
        return "missing",None
    try:
        number=_number(value)
    except ValueError:
        return "invalid",None
    if not lo<=number<=hi:
        return "invalid",None
    return "known",number


def _rosters(raw):
    # This is an explicit review extract from entry evidence, not a claim
    # that all observed round IDs form the original eligible cohort.
    value=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object)
    _fields(value,"groups","entry roster evidence extract")
    groups=value["groups"]
    if type(groups) is not list or not 1<=len(groups)<=MAX_GROUPS:
        raise ValueError("entry roster group budget exceeded")
    rosters={}
    for group in groups:
        _fields(group,"group actors","entry group")
        gid,actors=group["group"],group["actors"]
        _text(gid,"entry group key",128)
        if (gid in rosters or type(actors) is not list or
                not 2<=len(actors)<=MAX_ACTORS_PER_GROUP):
            raise ValueError("invalid entry group or roster size")
        for actor in actors:
            _text(actor,"entry actor key",128)
        if len(set(actors))!=len(actors):
            raise ValueError("duplicate entry actor key within group")
        rosters[gid]=set(actors)
    return rosters


def _mapped_rows(raw,review,rosters,ddi_columns):
    fields=review["fields"]
    _fields(fields," ".join(ROLES),"reviewed task field mapping")
    for value in fields.values():
        _text(value,"reviewed column name",128)
    if len(set(fields.values()))!=len(ROLES):
        raise ValueError("task roles must identify distinct source columns")
    arm=review["arm"]
    _fields(arm,"study condition","reviewed Study 1 dynamic arm selectors")
    for value in arm.values():
        _text(value,"reviewed arm selector",128)
    policies=_measurement_policy(review)
    reader=csv.reader(StringIO(raw.decode("utf-8-sig"),newline=""),delimiter="\t",strict=True)
    rows=defaultdict(list)
    totals=Counter(total_rows=0,selected_rows=0,unselected_rows=0,
        outside_entry_groups=0,outside_entry_actors=0)
    try:
        header=next(reader,None)
        if (not header or not len(ROLES)<=len(header)<=MAX_COLUMNS or
                any(not name for name in header) or len(set(header))!=len(header)):
            raise ValueError("invalid or duplicate task source header")
        if set(header)!=ddi_columns:
            raise ValueError("source header does not match DDI variable inventory")
        if not set(fields.values())<=set(header):
            raise ValueError("reviewed task field mapping does not match source header")
        peer=review["peer_review"]
        if peer is not None and (not set(peer["source_columns"])<=set(header) or
                not set(peer["source_columns"])-set(fields.values())):
            raise ValueError("reviewed peer source columns do not match distinct source evidence")
        indexes={role:header.index(column) for role,column in fields.items()}
        for row in reader:
            totals["total_rows"]+=1
            if totals["total_rows"]>MAX_ROWS or len(row)!=len(header):
                raise ValueError("task source row budget or field count mismatch")
            selected={role:row[index] for role,index in indexes.items()}
            if any(selected[role]!=arm[role] for role in ("study","condition")):
                totals["unselected_rows"]+=1
                continue
            totals["selected_rows"]+=1
            group,actor,round_text=(selected[k] for k in ("group","actor","round"))
            _text(group,"selected group key",128)
            _text(actor,"selected actor key",128)
            if not re.fullmatch(r"[1-9]|1[0-9]|20",round_text):
                raise ValueError("selected task round must be an integer from 1 to 20")
            if group not in rosters:
                totals["outside_entry_groups"]+=1
                continue
            if actor not in rosters[group]:
                totals["outside_entry_actors"]+=1
                continue
            rows[(group,actor,int(round_text))].append((totals["total_rows"],tuple(
                _measurement(selected[role],policies[role]) for role in MEASURES)))
    except csv.Error as error:
        raise ValueError("malformed task tabular source") from error
    return len(header),dict(totals),rows


def _coverage(rosters,rows):
    reports=[]
    complete_rounds=[]
    complete_all=set(rosters)
    for round_index in range(1,ROUNDS+1):
        counts=Counter(planned_actor_slots=sum(map(len,rosters.values())),
            missing_actor_slots=0,duplicate_actor_slots=0,unique_actor_slots=0,
            truth_known_slots=0,truth_missing_slots=0,truth_invalid_slots=0,
            final_estimate_known_slots=0,final_estimate_missing_slots=0,
            final_estimate_invalid_slots=0,paired_scalar_slots=0,
            conflicting_truth_groups=0,complete_scalar_groups=0)
        complete=set()
        for gid,actors in rosters.items():
            known_truth=set()
            paired=0
            for actor in actors:
                items=rows.get((gid,actor,round_index),[])
                if len(items)==0:
                    counts["missing_actor_slots"]+=1
                    continue
                if len(items)>1:
                    counts["duplicate_actor_slots"]+=1
                    continue
                counts["unique_actor_slots"]+=1
                _,((truth_state,truth),(estimate_state,_))=items[0]
                counts["truth_"+truth_state+"_slots"]+=1
                counts["final_estimate_"+estimate_state+"_slots"]+=1
                if truth_state=="known":
                    known_truth.add(truth)
                    paired+=estimate_state=="known"
            if len(known_truth)>1:
                counts["conflicting_truth_groups"]+=1
                complete_all.discard(gid)
            else:
                counts["paired_scalar_slots"]+=paired
                if paired==len(actors):
                    counts["complete_scalar_groups"]+=1
                    complete.add(gid)
                else:
                    complete_all.discard(gid)
        reports.append({"round":round_index,**counts})
        complete_rounds.append(complete)
    return reports,len(complete_all),complete_rounds


def _peer_coverage(raw,peer,rosters,rows,scalar_complete):
    """Audit reviewed row-linked lists, not a guessed raw Dataverse decoder."""
    source_rows={index:key for key,items in rows.items() for index,_ in items}
    value=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object)
    _fields(value,"rows","peer evidence extract")
    records=value["rows"]
    if type(records) is not list or len(records)>MAX_ROWS:
        raise ValueError("peer evidence row budget exceeded")
    extracted={}
    for record in records:
        _fields(record,"source_row status peers","reviewed peer row")
        index,status,peers=(record[k] for k in ("source_row","status","peers"))
        if type(index) is not int or index not in source_rows or index in extracted:
            raise ValueError("peer extract must bind a distinct selected entry source row")
        gid,actor,_=source_rows[index]
        if status=="UNKNOWN":
            if peers is not None:
                raise ValueError("unknown peer observation requires null peers")
        elif status in ("COMPLETE","PARTIAL"):
            if type(peers) is not list or len(peers)>MAX_PEERS:
                raise ValueError("peer list exceeds declared three-choice budget")
            for key in peers:
                _text(key,"reviewed peer actor key",128)
            if (len(peers)!=len(set(peers)) or actor in peers or
                    not set(peers)<=rosters[gid]):
                raise ValueError("invalid duplicate, self or group-external peer choice")
        else:
            raise ValueError("unsupported peer observation status")
        extracted[index]=(status,peers)
    next_selection=peer["stage"]=="NEXT_ROUND_SELECTION"
    complete_all=set(rosters)
    reports=[]
    planned=sum(map(len,rosters.values()))
    for target in range(1,ROUNDS+1):
        source_round=target-1 if next_selection else target
        counts=Counter(planned_actor_slots=planned,stage_unavailable_slots=0,
            missing_source_row_slots=0,duplicate_source_row_slots=0,
            missing_peer_extract_slots=0,unknown_peer_slots=0,partial_peer_slots=0,
            complete_peer_slots=0,known_empty_complete_slots=0,
            known_positive_peer_choices=0,complete_peer_groups=0,
            scalar_and_peer_complete_groups=0)
        complete=set()
        if source_round==0:
            counts["stage_unavailable_slots"]=planned
            complete_all.clear()
        else:
            for gid,actors in rosters.items():
                group_complete=True
                for actor in actors:
                    items=rows.get((gid,actor,source_round),[])
                    if not items:
                        counts["missing_source_row_slots"]+=1
                    elif len(items)>1:
                        counts["duplicate_source_row_slots"]+=1
                    elif items[0][0] not in extracted:
                        counts["missing_peer_extract_slots"]+=1
                    else:
                        status,peers=extracted[items[0][0]]
                        counts[status.lower()+"_peer_slots"]+=1
                        if peers is not None:
                            counts["known_positive_peer_choices"]+=len(peers)
                        if status=="COMPLETE":
                            counts["known_empty_complete_slots"]+=not peers
                            continue
                    group_complete=False
                if group_complete:
                    complete.add(gid)
            counts["complete_peer_groups"]=len(complete)
            counts["scalar_and_peer_complete_groups"]=len(complete&scalar_complete[target-1])
            complete_all.intersection_update(complete)
        reports.append({"target_round":target,"source_round":source_round or None,**counts})
    return {"stage":peer["stage"],
        "meaning":("DECLARED_NEXT_ROUND_SELECTION_NOT_REALIZED_EXPOSURE" if next_selection
            else "DECLARED_CURRENT_ROUND_EXPOSURE_NOT_INDEPENDENTLY_VERIFIED"),
        "reviewed_extract_row_count":len(extracted),
        "out_of_schedule_extract_rows":sum(next_selection and source_rows[index][2]==ROUNDS
            for index in extracted),
        "complete_peer_groups_all_target_rounds":len(complete_all),
        "rounds":reports}


def adaptive_task_source_report(directory):
    """Audit reviewed scalar mapping, entry roster and optional peer-stage extract.

    Package evidence is bound by bytes, not externally authenticated. The
    catalogue, actual field semantics, peer data, entry eligibility and study
    governance still require independent review. Never returns admitted.
    """
    root=Path(directory)
    review=read_study_json(root/"review.json")
    payloads=_bound_files(root,review)
    metadata,ddi_columns=inspect_metadata(payloads["metadata.json"],payloads["codebook.xml"],
        expected_file_id=review["file_id"])
    rosters=_rosters(payloads["entry_roster.json"])
    columns,totals,rows=_mapped_rows(payloads[ROUND_FILE],review,rosters,ddi_columns)
    coverage,complete_all,scalar_complete=_coverage(rosters,rows)
    peer=review["peer_review"]
    network=None if peer is None else _peer_coverage(payloads[PEER_FILE],peer,rosters,rows,scalar_complete)
    result={"schema":REPORT,"source_doi":DOI,"declared_version":VERSION,
        "declared_file_id":review["file_id"],"review_hash":_digest(review),
        "file_fingerprints":review["files"],
        "catalogue_shape":{"variables":34,"observations":28460},
        "supplied_shape":{"variables":columns,"observations":totals["total_rows"]},
        "catalogue_shape_matches":columns==34 and totals["total_rows"]==28460,
        "metadata_correspondence":metadata,
        "source_shape_matches_ddi":metadata["ddi_shape"]=={
            "variables":columns,"observations":totals["total_rows"]},
        "row_counts":totals,"declared_entry_groups":len(rosters),
        "declared_entry_actor_slots":sum(map(len,rosters.values())),
        "round_coverage":coverage,
        "scalar_complete_groups_all_rounds":complete_all,
        "source_identity_independently_verified":False,
        "column_semantics_independently_verified":False,
        "entry_roster_independently_verified":False,
        "authorization_verified":False,"peer_encoding_independently_verified":False,
        "peer_review_status":"NOT_REVIEWED" if peer is None else "DECLARED_EXTRACT_AUDITED",
        "peer_exposure_coverage":network if peer is not None and peer["stage"]==PEER_STAGES[0] else None,
        "peer_selection_coverage":network if peer is not None and peer["stage"]==PEER_STAGES[1] else None,
        "receipt_availability_verified":False,
        "status":"NOT_ADMITTED","empirical_admitted":False,
        "forecast_run":False,"actor_records_exported":False,
        "public_release_safe":False,
        "blockers":["exact_external_version_and_mapping_review_required",
            "adult_eligibility_consent_and_entry_roster_review_required",
            "peer_selection_encoding_and_stage_availability_unverified",
            "retrospective_outcome_independence_and_missingness_policy_unqualified"]}
    result["result_hash"]=_digest(result)
    return result
