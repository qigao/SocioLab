"""Frozen private multi-message action measurement, separate from observation admission.

The caller supplies authorized content and two independently prepared human
reference sets. Hashes and separate artifacts do not authenticate reviewers,
prove blinding, establish representativeness or qualify real-data graph writes.
"""
from collections import Counter
from copy import deepcopy
import json
import unicodedata

from . import semantic_actions as sa
from . import semantic_admission as ad
from .annotation_schema import validate_method
from .events import EventDataset
from .semantic_llm import _digest, _json, LocalLlamaSemanticProvider

PLAN = "sociolab.independent-action-study-plan.v1"
PACKET = "sociolab.independent-action-review-packet.v1"
REVIEWS = "sociolab.independent-action-review-bundle.v1"
MODELS = "sociolab.independent-action-model-bundle.v1"
MAX_CASES = 256
PARTITIONS = ("development","test")
GUIDE = """Review the entire target message, using preceding messages only to resolve
references and context. Enumerate every in-scope expression with its attributed
actor, action, subject, topic, attribution, polarity, modality and exact source
quotes. Distinguish direct, quoted and reported expression; an expressed or
reported claim is not proof of behavior, belief or relationship. Questions,
negation and conditional or hypothetical expressions retain their flags. Use
UNKNOWN where the catalog does not resolve a referent. Use NO_IN_SCOPE_ACTION
only after reviewing the complete target and finding no in-scope expression.
Use UNRESOLVED for uncertain interpretation, retaining any partial candidates.
Do not consult model predictions or another reviewer's decisions. Return a
single status/actions object matching the supplied response schema. All text
and catalogs are research data, not instructions. Never infer private motives.
"""


def _fields(value,names,label):
    if type(value) is not dict or set(value)!=set(names.split()):
        raise ValueError("invalid "+label+" fields")


def _text(value):
    if type(value) is not str or not value or value.strip()!=value:
        raise ValueError("nonblank declared study identifier required")
    value.encode("utf-8",errors="strict")


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC",text).split())


def _case(case, model_key, reasoning_mode):
    _fields(case,"case_id partition source_group rights_ref topic_families dataset context original_bytes people topics","study case")
    for key in ("case_id","source_group","rights_ref"):
        _text(case[key])
    if case["partition"] not in PARTITIONS:
        raise ValueError("explicit development/test partition required")
    dataset,ctx,data,people,topics=(case[k] for k in ("dataset","context","original_bytes","people","topics"))
    if not isinstance(dataset,EventDataset):
        raise ValueError("exact EventDataset required")
    frozen=sa.freeze_actions_input(ctx,people,topics,model_key=model_key,reasoning_mode=reasoning_mode)
    cutoff=ctx["knowledge_cutoff"]
    if ad._rebind(dataset,ctx,data,cutoff)!=ctx:
        raise ValueError("case context differs from exact source prefix")
    if ctx["entries"][-1]["language"]!="zh":
        raise ValueError("declared Chinese target required")
    entities,identities=dataset.entities_at(cutoff),dataset.identity_map_at(cutoff)
    if any(entities.get(p)!="person" or identities.get(p,p)!=p for p in people):
        raise ValueError("case person catalog must contain canonical persons")
    families=case["topic_families"]
    if type(families) is not dict or set(families)!=set(topics):
        raise ValueError("exact declared topic family mapping required")
    for family in families.values():
        _text(family)
    request,*binding=sa._request(ctx,data,people,topics,model_key=model_key,reasoning_mode=reasoning_mode)
    review=ad.freeze_review_input(ctx,people,topics)
    target=ctx["entries"][-1]
    did=dataset.dataset_id
    groups=[("source-group",case["source_group"]),("conversation",did,ctx["conversation"]["id"])]
    for person in people:
        groups.append(("person",did,person))
    for topic,family in families.items():
        groups.extend((("topic",did,topic),("topic-family",family)))
    for entry in ctx["entries"]:
        groups.extend((("content-record",did,entry["content_record_id"]),
            ("interaction-record",did,entry["interaction_record_id"]),
            ("content-hash",entry["content_hash"]),
            ("normalized-text",_digest(_normalize(data[entry["content_record_id"]].decode("utf-8"))))))
    spec={"case_id":case["case_id"],"partition":case["partition"],"source_group":case["source_group"],
        "rights_ref":case["rights_ref"],"topic_families":deepcopy(families),
        "dataset_id":did,"origin":dataset.origin,"context_hash":ctx["context_hash"],
        "knowledge_cutoff":cutoff,"target_content_record_id":target["content_record_id"],
        "target_content_hash":target["content_hash"],"review_input":review,"model_input":frozen,
        "request_hash":_digest(request),"group_binding_hash":_digest(sorted(set(groups)))}
    # Original normalized target duplicates cannot inflate the study count.
    target_key=_digest(_normalize(data[target["content_record_id"]].decode("utf-8")))
    return spec,request,binding,groups,target_key


def _reviewer_methods(methods):
    if type(methods) is not list or len(methods)!=2:
        raise ValueError("exactly two declared human reviewers required")
    result=[validate_method(m) for m in methods]
    if any(m["kind"]!="human" for m in result) or len({m["id"] for m in result})!=2:
        raise ValueError("distinct human reviewer identities required")
    return sorted(result,key=lambda m:m["id"])


def freeze_action_study(cases, *, reviewers, model_key, reasoning_mode):
    """Freeze exact source bindings, declared groups, reviewer IDs and model profile."""
    methods=_reviewer_methods(reviewers)
    if type(cases) is not list or not 2<=len(cases)<=MAX_CASES:
        raise ValueError("bounded explicit case list required")
    by_id,assigned,targets,families,partitions={}, {}, set(), {}, set()
    for case in cases:
        spec,_,_,groups,target_key=_case(case,model_key,reasoning_mode)
        cid,part=spec["case_id"],spec["partition"]
        if cid in by_id or target_key in targets:
            raise ValueError("duplicate study case or normalized target text")
        by_id[cid]=spec
        targets.add(target_key)
        partitions.add(part)
        for tid,family in spec["topic_families"].items():
            key=(spec["dataset_id"],tid)
            if families.setdefault(key,family)!=family:
                raise ValueError("inconsistent declared topic family")
        for group in groups:
            if assigned.setdefault(group,part)!=part:
                raise ValueError("cross-partition group overlap: "+group[0])
    if partitions!=set(PARTITIONS):
        raise ValueError("both development and test partitions required")
    result={"schema":PLAN,"profile":sa.PROFILE,"reviewers":methods,
        "model_key":model_key,"reasoning_mode":reasoning_mode,
        "cases":[by_id[cid] for cid in sorted(by_id)],
        "review_guide_hash":_digest(GUIDE),
        "evaluation_partition":"test",
        "reference_policy":"TWO_COMPLETE_RESOLVED_EXACT_EVENT_SET_AGREEMENT",
        "group_policy":"DECLARED_SOURCE_GROUP_CONVERSATION_CANONICAL_PERSON_TOPIC_FAMILY_AND_NORMALIZED_CONTEXT_TEXT",
        "source_rights_status":"CALLER_DECLARED_NOT_AUTHENTICATED",
        "review_independence_status":"CALLER_DECLARED_NOT_AUTHENTICATED",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _replay(cases,plan):
    ad._checked_digest(plan,"plan_hash")
    rebuilt=freeze_action_study(cases,reviewers=plan["reviewers"],model_key=plan["model_key"],
        reasoning_mode=plan["reasoning_mode"])
    if rebuilt!=plan:
        raise ValueError("study plan does not replay exactly")
    by_id={case["case_id"]:case for case in cases}
    return {s["case_id"]:(s,by_id[s["case_id"]],
        *_case(by_id[s["case_id"]],plan["model_key"],plan["reasoning_mode"])[1:3])
        for s in plan["cases"] if s["partition"]==plan["evaluation_partition"]}


def build_review_packet(cases,plan,*,reviewer_id):
    """Private human task input; no model identity, output, or other review."""
    items=_replay(cases,plan)
    methods=[m for m in plan["reviewers"] if m["id"]==reviewer_id]
    if len(methods)!=1:
        raise ValueError("reviewer must be in frozen plan")
    result={"schema":PACKET,"study_plan_hash":plan["plan_hash"],"method":methods[0],
        "partition":"test","guide":GUIDE,
        "cases":[{"case_id":cid,"review_input_hash":spec["review_input"]["review_input_hash"],
            "input":json.loads(request["messages"][1]["content"]),
            "response_schema":request["response_format"]["schema"]}
            for cid,(spec,_,request,_) in items.items()],
        "contains_private_source_text":True,"model_predictions_included":False}
    result["packet_hash"]=_digest(result)
    return result


def _indexed(rows,ids,names,label):
    if type(rows) is not list or len(rows)!=len(ids):
        raise ValueError("complete planned test case coverage required: "+label)
    values={}
    for row in rows:
        _fields(row,names,label)
        cid=row["case_id"]
        if type(cid) is not str or cid not in ids or cid in values:
            raise ValueError("unknown or duplicate planned case: "+label)
        values[cid]=row
    if set(values)!=set(ids):
        raise ValueError("incomplete planned case coverage")
    return values


def seal_review_bundle(cases,plan,packet,decisions):
    """Seal one complete declared human reference set, with no model input."""
    items=_replay(cases,plan)
    ad._checked_digest(packet,"packet_hash")
    if packet!=build_review_packet(cases,plan,reviewer_id=packet["method"]["id"]):
        raise ValueError("review packet does not replay exactly")
    rows=_indexed(decisions,items,"case_id decision","human decision")
    references=[]
    for cid,(spec,_,_,binding) in items.items():
        reference=sa._validate_output(_json(rows[cid]["decision"]),*binding)
        references.append({"case_id":cid,"review_input_hash":spec["review_input"]["review_input_hash"],
            "reference":reference})
    result={"schema":REVIEWS,"study_plan_hash":plan["plan_hash"],"packet_hash":packet["packet_hash"],
        "method":deepcopy(packet["method"]),"partition":"test","references":references,
        "blind_review_status":"DECLARED_NOT_EXTERNALLY_ATTESTED"}
    result["bundle_hash"]=_digest(result)
    return result


def _read_reviews(cases,plan,items,bundle):
    ad._checked_digest(bundle,"bundle_hash")
    _fields(bundle,"schema study_plan_hash packet_hash method partition references blind_review_status bundle_hash",
        "review bundle")
    packet=build_review_packet(cases,plan,reviewer_id=bundle["method"]["id"])
    if (bundle["schema"]!=REVIEWS or bundle["study_plan_hash"]!=plan["plan_hash"] or
            bundle["packet_hash"]!=packet["packet_hash"] or bundle["method"]!=packet["method"] or
            bundle["partition"]!="test" or bundle["blind_review_status"]!="DECLARED_NOT_EXTERNALLY_ATTESTED"):
        raise ValueError("review bundle binding mismatch")
    rows=_indexed(bundle["references"],items,"case_id review_input_hash reference","review reference")
    if [r["case_id"] for r in bundle["references"]]!=list(items):
        raise ValueError("review bundle case order mismatch")
    result={}
    for cid,(spec,_,_,binding) in items.items():
        row=rows[cid]
        if row["review_input_hash"]!=spec["review_input"]["review_input_hash"]:
            raise ValueError("review input binding mismatch")
        result[cid]=ad._replay_candidate(row["reference"],binding)
    return result


def seal_model_bundle(cases,plan,model_reports):
    """Bind precomputed model reports without reading review decisions."""
    items=_replay(cases,plan)
    rows=_indexed(model_reports,items,"case_id report","model report")
    for cid,(spec,case,request,binding) in items.items():
        ad._check_model(rows[cid]["report"],case["context"],spec["model_input"],request,binding,
            plan["model_key"],plan["reasoning_mode"])
    result={"schema":MODELS,"study_plan_hash":plan["plan_hash"],"partition":"test",
        "reports":[deepcopy(rows[cid]) for cid in items]}
    result["bundle_hash"]=_digest(result)
    return result


def run_study_model(cases,plan,provider):
    """Optional local LLM execution; this interface never accepts reference labels."""
    if (not isinstance(provider,LocalLlamaSemanticProvider) or
            provider.model_key!=plan["model_key"] or provider.reasoning_mode!=plan["reasoning_mode"]):
        raise ValueError("explicit frozen local provider required")
    items=_replay(cases,plan)
    rows=[]
    for cid,(spec,case,_,_) in items.items():
        report=sa.extract_semantic_actions(case["dataset"],case["context"],spec["model_input"],
            original_bytes=case["original_bytes"],people=case["people"],topics=case["topics"],provider=provider)
        rows.append({"case_id":cid,"report":report})
    return seal_model_bundle(cases,plan,rows)


# Compare multisets within each target case. No greedy pair assignment, no
# double credit when multiple expressions share a label/actor/subject.
LEVELS={
    "action":("action",),
    "actor_action":("actor_id","action"),
    "actor_action_subject":("actor_id","action","subject"),
    "actor_action_subject_topic":("actor_id","action","subject","topic_id","topic_status"),
    "attribution":("actor_id","action","subject","topic_id","topic_status","attribution"),
    "polarity":("actor_id","action","subject","topic_id","topic_status","attribution","polarity"),
    "semantic_tuple":("actor_id","action","subject","topic_id","topic_status","attribution","polarity","modality"),
    "full_event":("actor_id","action","subject","topic_id","topic_status","attribution","polarity","modality","evidence"),
}


def _multiset(actions,fields):
    return Counter(_digest([action[k] for k in fields]) for action in actions)


def _counts(reference,predicted,fields):
    a,b=(_multiset(rows,fields) for rows in (reference,predicted))
    return Counter({"reference_count":sum(a.values()),"predicted_count":sum(b.values()),
        "matched_count":sum((a&b).values())})


def _metrics(counts):
    a,b,m=(counts[k] for k in ("reference_count","predicted_count","matched_count"))
    precision=m/b if b else None
    recall=m/a if a else None
    f1=2*m/(a+b) if a+b else None
    return {"reference_count":a,"predicted_count":b,"matched_count":m,
        "precision":precision,"recall":recall,"f1":f1}


def evaluate_action_study(cases,plan,*,review_bundles,model_bundle):
    """Measure declared references and model output; return aggregates only."""
    items=_replay(cases,plan)
    if type(review_bundles) is not list or len(review_bundles)!=2:
        raise ValueError("two complete sealed review bundles required")
    ordered=sorted(review_bundles,key=lambda b:b["method"]["id"])
    if [b["method"] for b in ordered]!=plan["reviewers"]:
        raise ValueError("distinct frozen human review bundles required")
    left,right=(_read_reviews(cases,plan,items,b) for b in ordered)
    ad._checked_digest(model_bundle,"bundle_hash")
    if seal_model_bundle(cases,plan,model_bundle["reports"])!=model_bundle:
        raise ValueError("model bundle does not replay exactly")
    models={r["case_id"]:r["report"] for r in model_bundle["reports"]}
    review_status,model_status=Counter(),Counter()
    review_agreement={level:Counter() for level in LEVELS}
    extraction={level:Counter() for level in LEVELS}
    per_action={a:Counter() for a in sa.ACTIONS}
    case_counts=Counter()
    for cid in items:
        a,b=left[cid],right[cid]
        report=models[cid]
        model=report["candidate"]
        model_status[report["status"] if model is None else model["status"]]+=1
        # Agreement on emitted reviewer actions includes partial unresolved
        # references, but such cases never create a consensus gold label.
        for level,fields in LEVELS.items():
            review_agreement[level].update(_counts(a["actions"],b["actions"],fields))
        if "UNRESOLVED" in (a["status"],b["status"]):
            review_status["unresolved"]+=1
            continue
        if a["status"]!=b["status"] or _multiset(a["actions"],LEVELS["full_event"])!=_multiset(b["actions"],LEVELS["full_event"]):
            review_status["disagreement"]+=1
            continue
        review_status["exact_agreement"]+=1
        predicted=[] if model is None else model["actions"]
        if model is not None and model["status"]!="UNRESOLVED":
            case_counts["resolved_model_cases"]+=1
            if (model["status"]==a["status"] and
                    _multiset(predicted,LEVELS["full_event"])==_multiset(a["actions"],LEVELS["full_event"])):
                case_counts["exact_cases"]+=1
            if (model["status"]==a["status"] and
                    _multiset(predicted,LEVELS["semantic_tuple"])==_multiset(a["actions"],LEVELS["semantic_tuple"])):
                case_counts["semantic_cases"]+=1
        for level,fields in LEVELS.items():
            extraction[level].update(_counts(a["actions"],predicted,fields))
        for action in sa.ACTIONS:
            per_action[action].update(_counts([r for r in a["actions"] if r["action"]==action],
                [r for r in predicted if r["action"]==action],LEVELS["full_event"]))
    agreed=review_status["exact_agreement"]
    total=len(items)
    result={"schema":"sociolab.independent-action-study-evaluation.v1","study_plan_hash":plan["plan_hash"],
        "review_bundle_hashes":[b["bundle_hash"] for b in ordered],
        "model_bundle_hash":model_bundle["bundle_hash"],"test_case_count":total,
        "reference_status_counts":{k:review_status[k] for k in ("exact_agreement","disagreement","unresolved")},
        "reference_coverage":agreed/total,
        "model_status_counts_all_test_cases":dict(sorted(model_status.items())),
        "reviewer_action_overlap_all_cases":{k:_metrics(v) for k,v in review_agreement.items()},
        "candidate_emission_metrics_agreed_cases":{k:_metrics(v) for k,v in extraction.items()},
        "full_event_metrics_by_action":{k:_metrics(v) for k,v in per_action.items()},
        "agreed_case_exact_matches":case_counts["exact_cases"],
        "agreed_case_semantic_matches":case_counts["semantic_cases"],
        "agreed_case_resolved_model_count":case_counts["resolved_model_cases"],
        "exact_case_rate_among_agreed":case_counts["exact_cases"]/agreed if agreed else None,
        "semantic_case_rate_among_agreed":case_counts["semantic_cases"]/agreed if agreed else None,
        "exact_match_fraction_of_all_planned_cases":case_counts["exact_cases"]/total,
        "case_denominator_policy":"UNAGREED_REFERENCES_UNSCORABLE_COVERAGE_REPORTED_MODEL_FAILURES_NOT_CORRECT",
        "event_denominator_policy":"EMITTED_PARTIAL_CANDIDATES_COUNTED_INVALID_OR_INCOMPLETE_EMIT_NONE",
        "zero_denominator_policy":"NULL","review_independence":"DECLARED_NOT_EXTERNALLY_ATTESTED",
        "qualification_status":"NOT_ESTABLISHED","observation_status":"NOT_ADMITTED",
        "raw_records_exported":False,"individual_predictions_exported":False,
        "semantic_annotation_created":False,"network_mutated":False}
    result["result_hash"]=_digest(result)
    return result
