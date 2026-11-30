"""Check and retain the committed trace of a real pinned local-model run.

Invoked after the existing workflow starts the actual llama-server and
executes society run. No scripted completions, scores or required social
outcome. All valid autonomous decisions (including declining) are allowed.
"""
import json
from pathlib import Path
import sys

from sociolab import agent_llm,agent_society
from sociolab._json import unique_object
from sociolab.agent_observer import SocietyObserver
from sociolab.events import load_event_dataset
from sociolab.snapshots import content_hash

MODEL_SHA256="7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique_object)


def require(condition,message):
    if not condition:
        raise ValueError(message)


def verify(directory):
    directory=Path(directory)
    journal=load_event_dataset(directory/"society.json")
    private=read(directory/"private-run.json")
    config=read(Path("examples/agent-society/local-llm.community.json"))
    require(private["schema"]==agent_llm.RUN and private["configuration"]==config,
        "real run configuration mismatch")
    require(private["provider"]["model_alias"]=="sociolab-qwen3-4b" and
        private["provider"]["model_file_sha256"]==MODEL_SHA256,"pinned model identity mismatch")
    require(private["journal_hash"]==journal.content_hash and
        private["evidence_hash"]==content_hash({k:v for k,v in private.items() if k!="evidence_hash"}),
        "private evidence does not bind the exact committed journal")
    observed=SocietyObserver().refresh(journal)
    frames=observed["frames"]
    rounds=private["rounds"]
    count=config["rounds"]
    require(len(rounds)==count and len(frames)==count+1,"not all declared rounds completed")
    people=sorted(config["personal_agents"])
    orgs=sorted(config["social_agents"])
    expected_subjects=[("social",org) for org in orgs]+[("personal",actor) for actor in people]
    agent_society._message_memory(journal,private["bodies"],people)
    receipts=[]
    for tick,row in enumerate(rounds,1):
        frame=frames[tick]
        audit=row["decision_audit"]
        traces=row["inference_traces"]
        require(row["tick"]==audit["tick"]==tick and
            row["journal_hash"]==audit["journal_hash"]==frame["journal_hash"] and
            audit["previous_journal_hash"]==frames[tick-1]["journal_hash"],
            "committed round chain mismatch")
        require(row["round_evidence_hash"]==content_hash(
            {k:v for k,v in row.items() if k!="round_evidence_hash"}),"round evidence hash mismatch")
        require(audit["decision_hash"]==content_hash(
            {k:v for k,v in audit.items() if k not in ("decision_hash","journal_hash")}),
            "action resolution audit mismatch")
        require(all(e["evidence_ref"]==audit["decision_hash"] for e in frame["events"]),
            "committed event does not bind its round audit")
        require([(t["role"],t["subject"]) for t in traces]==expected_subjects,
            "missing or duplicate local inference decisions")
        for trace in traces:
            require(trace["tick"]==tick and trace["provider"]==private["provider"] and
                trace["finish_reason"]=="stop","local decision identity mismatch")
            usage=trace["reported_usage"]
            require(usage.get("prompt_tokens",0)>0 and usage.get("completion_tokens",0)>0,
                "real runtime did not report positive inference token counts")
            for field in ("request_hash","response_hash","decision_hash"):
                value=trace[field]
                require(type(value) is str and len(value)==71 and value.startswith("sha256:"),
                    "missing inference evidence fingerprint")
            receipts.append(usage)
        decisions=frame["institution_decisions"]
        require([d["organizer"] for d in decisions]==orgs,
            "missing or duplicate observed institutional decisions")
        require([{k:v for k,v in d.items() if k!="evidence_record_id"} for d in decisions]==audit["institution_decisions"],
            "institutional decisions do not bind committed records")
        require(audit["public_context"]==config["public_agenda"][tick-1] and
            (frame["public_context"]["description"] if frame["public_context"] is not None else None)==audit["public_context"],
            "public agenda does not bind the committed round")
        for p in frame["institutional"]:
            require(0<=p["resource_used"]<=p["resource_budget"] and
                len(p["attended"])<=p["capacity"],"committed institutional limits violated")
    summary={"scope":"PINNED_REAL_LOCAL_LLM_FICTIONAL_SOCIETY",
        "provider":private["provider"],"configuration_hash":content_hash(config),
        "journal_hash":journal.content_hash,"evidence_hash":private["evidence_hash"],
        "observation_hash":observed["report_hash"],"completed_rounds":count,
        "completed_decisions":len(receipts),
        "prompt_tokens_reported":sum(u["prompt_tokens"] for u in receipts),
        "completion_tokens_reported":sum(u["completion_tokens"] for u in receipts),
        "cooperation_edges":[len(f["graphs"]["relation"]["edges"]) for f in frames],
        "component_counts":[len(f["phenomena"]["state"]["components"]) for f in frames],
        "communication_edges":[len(f["graphs"]["communication"]["edges"]) for f in frames],
        "individual_behavior":{a:[next(p["behavior"] for p in f["personal"] if p["actor"]==a)
            for f in frames] for a in people},
        "held_activities":[sum(p["status"]=="held" for p in f["institutional"]) for f in frames],
        "offered_activities":[sum(d["action"]=="offer" for d in f["institution_decisions"]) for f in frames],
        "declined_institutions":[sum(d["action"]=="decline" for d in f["institution_decisions"]) for f in frames],
        "memory_ticks":config["memory_ticks"],"public_agenda":config["public_agenda"],
        "delivered_messages":[len(r["decision_audit"]["delivered_messages"]) for r in rounds],
        "blocked_messages":[len(r["decision_audit"]["blocked_messages"]) for r in rounds],
        "model_evaluation_required":False,"causal_effect_identified":False}
    summary["summary_hash"]=content_hash(summary)
    (directory/"observed.json").write_text(json.dumps(observed,ensure_ascii=False,
        sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    (directory/"native-summary.json").write_text(json.dumps(summary,ensure_ascii=False,
        sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print("AGENT_REAL_LLM_SOCIETY_JSON="+json.dumps(summary,ensure_ascii=False,sort_keys=True),flush=True)


if __name__=="__main__":
    verify(sys.argv[1])
