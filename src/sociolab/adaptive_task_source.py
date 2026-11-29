"""Pre-admission scalar audit for the corrected adaptive-network task archive.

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

SCHEMA="sociolab.adaptive-task-source-review.v1"
REPORT="sociolab.adaptive-task-scalar-audit.v1"
DOI="10.7910/DVN/EOYZKH"
VERSION="7.1"
ROUND_FILE="all_studies_round_data.tab"
FILES=(ROUND_FILE,"metadata.json","codebook.xml","entry_roster.json","authorization.txt")
ROUNDS=20
ROLES=("study","condition","group","actor","round","truth","final_estimate")
MEASURES=("truth","final_estimate")
MAX_SOURCE_BYTES=32*1024*1024
MAX_EVIDENCE_BYTES=4*1024*1024
MAX_ROWS=100_000
MAX_COLUMNS=128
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
    _fields(review,"schema doi version file_id files fields arm numeric","adaptive task review")
    if (review["schema"]!=SCHEMA or review["doi"]!=DOI or review["version"]!=VERSION or
            type(review["file_id"]) is not str or not re.fullmatch(r"[1-9][0-9]{0,19}",review["file_id"])):
        raise ValueError("review must declare the corrected Dataverse candidate version and file ID")
    files=review["files"]
    if type(files) is not dict or set(files)!=set(FILES):
        raise ValueError("exact local source and review evidence package required")
    payloads={}
    for name in FILES:
        ref=files[name]
        _fields(ref,"sha256 bytes","file fingerprint")
        if (type(ref["sha256"]) is not str or not _SHA.fullmatch(ref["sha256"]) or
                type(ref["bytes"]) is not int or ref["bytes"]<1):
            raise ValueError("invalid source file fingerprint")
        raw=_read(root/name,MAX_SOURCE_BYTES if name==ROUND_FILE else MAX_EVIDENCE_BYTES)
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


def _mapped_rows(raw,review,rosters):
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
        if not set(fields.values())<=set(header):
            raise ValueError("reviewed task field mapping does not match source header")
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
            rows[(group,actor,int(round_text))].append(tuple(
                _measurement(selected[role],policies[role]) for role in MEASURES))
    except csv.Error as error:
        raise ValueError("malformed task tabular source") from error
    return len(header),dict(totals),rows


def _coverage(rosters,rows):
    reports=[]
    complete_all=set(rosters)
    for round_index in range(1,ROUNDS+1):
        counts=Counter(planned_actor_slots=sum(map(len,rosters.values())),
            missing_actor_slots=0,duplicate_actor_slots=0,unique_actor_slots=0,
            truth_known_slots=0,truth_missing_slots=0,truth_invalid_slots=0,
            final_estimate_known_slots=0,final_estimate_missing_slots=0,
            final_estimate_invalid_slots=0,paired_scalar_slots=0,
            conflicting_truth_groups=0,complete_scalar_groups=0)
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
                (truth_state,truth),(estimate_state,_)=items[0]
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
                else:
                    complete_all.discard(gid)
        reports.append({"round":round_index,**counts})
    return reports,len(complete_all)


def adaptive_task_source_report(directory):
    """Audit only reviewed scalar mapping and declared entry roster coverage.

    Package evidence is bound by bytes, not externally authenticated. The
    catalogue, actual field semantics, peer data, entry eligibility and study
    governance still require independent review. Never returns admitted.
    """
    root=Path(directory)
    review=read_study_json(root/"review.json")
    payloads=_bound_files(root,review)
    rosters=_rosters(payloads["entry_roster.json"])
    columns,totals,rows=_mapped_rows(payloads[ROUND_FILE],review,rosters)
    coverage,complete_all=_coverage(rosters,rows)
    result={"schema":REPORT,"source_doi":DOI,"declared_version":VERSION,
        "declared_file_id":review["file_id"],"review_hash":_digest(review),
        "file_fingerprints":review["files"],
        "catalogue_shape":{"variables":34,"observations":28460},
        "supplied_shape":{"variables":columns,"observations":totals["total_rows"]},
        "catalogue_shape_matches":columns==34 and totals["total_rows"]==28460,
        "row_counts":totals,"declared_entry_groups":len(rosters),
        "declared_entry_actor_slots":sum(map(len,rosters.values())),
        "round_coverage":coverage,
        "scalar_complete_groups_all_rounds":complete_all,
        "source_identity_independently_verified":False,
        "column_semantics_independently_verified":False,
        "entry_roster_independently_verified":False,
        "authorization_verified":False,"peer_exposure_coverage":None,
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
