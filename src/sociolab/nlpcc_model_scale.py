"""Paired Qwen3 model-scale diagnostic on a third disjoint public NLPCC sample."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from copy import deepcopy
import csv
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import nlpcc_stance as ns
from . import nlpcc_reasoning as nr
from . import nlpcc_implicit as ni
from ._json import unique_object
from .semantic_llm import _digest, _model_profile

MODELS = ("qwen3-8b","qwen3-14b")
MODEL_REVISIONS = {"qwen3-8b":"6a569868d07d3bd59e8b97fb001bf8c0b254bb20",
    "qwen3-14b":"530227a7d994db8eca5ab5ced2fb692b614357fd"}
SEED = "nlpcc-model-scale-disjoint-v1:20261129"
PER_LABEL = 20
IMPLICIT_HEAD = "97188636b98c59d3c20e8c62ecce881a1aabb074"
IMPLICIT_RUN = 46199917330
IMPLICIT_RESULT = "sha256:ad35691a2b3b3f4aafb41019368907d0d0a9082caf7518fba898ec758813f2d2"


def _model(model_key):
    if model_key not in MODELS:
        raise ValueError("unknown frozen comparison model")
    model_id,digest,alias = _model_profile(model_key)
    filename = model_id.split("/")[-1].replace("-GGUF","-Q4_K_M.gguf")
    revision = MODEL_REVISIONS[model_key]
    return {"model_id":model_id,"sha256":digest,"alias":alias,
        "revision":revision,"filename":filename,
        "url":"https://huggingface.co/"+model_id+"/resolve/"+revision+"/"+filename}


def _request(row,model_key):
    request = deepcopy(ns._request(row))
    request["model"] = _model(model_key)["alias"]
    return request


def _verify_implicit(archive,plan):
    if (type(archive) is not dict or archive.get("schema") != "sociolab.nlpcc-implicit-native-run.v1" or
            archive.get("head_sha") != IMPLICIT_HEAD or archive.get("run_id") != IMPLICIT_RUN):
        raise ValueError("original native implicit archive required")
    report = archive["report"]
    nr._check_hash(report,"result_hash")
    nr._check_hash(report["plan"],"plan_hash")
    if (report["result_hash"] != IMPLICIT_RESULT or report["plan"] != plan or
            not all(report["native_execution_gate"].values())):
        raise ValueError("original implicit experiment identity mismatch")
    return report


def freeze_model_comparison(rows, stance_archive, reasoning_archive, implicit_archive):
    first_plan,first = nr.freeze_comparison(rows,stance_archive)
    second_plan,second = ni.freeze_prompt_comparison(rows,stance_archive,reasoning_archive)
    prior = _verify_implicit(implicit_archive,second_plan)
    prior_texts = {ni._normalize(row["text"]) for row in first+second}
    if {ni._normalize(row["text"]) for row in first}&{ni._normalize(row["text"]) for row in second}:
        raise ValueError("historical diagnostic overlap")
    groups,pools = defaultdict(list),defaultdict(list)
    for row in rows:
        groups[ni._normalize(row["text"])].append(row)
    excluded,collapsed = Counter(),0
    for text,group in groups.items():
        if not text:
            excluded["normalized_blank_rows"] += len(group)
            continue
        if text in prior_texts:
            excluded["prior_diagnostic_normalized_text_rows"] += len(group)
            continue
        if len({(row["target"],row["reference"]) for row in group})!=1:
            excluded["conflicting_normalized_text_rows"] += len(group)
            continue
        row = min(group,key=lambda r:r["text"])
        collapsed += len(group)-1
        if len(ns._payload(row).encode("utf-8")) > ns.MAX_INPUT_BYTES:
            excluded["oversize_unique_groups"] += 1
            continue
        pools[row["reference"]].append(row)
    selected = []
    for label in ns.LABELS:
        pool = sorted(pools[label],key=lambda r:(_digest([SEED,r["target"],r["text"]]),
            r["target"],r["text"]))
        if len(pool)<PER_LABEL:
            raise ValueError("insufficient isolated references for fixed model comparison")
        selected.extend(pool[:PER_LABEL])
    selected.sort(key=lambda r:(_digest([SEED,"order",r["target"],r["text"]]),r["target"],r["text"]))
    texts = {ni._normalize(row["text"]) for row in selected}
    if len(texts)!=len(selected) or texts&prior_texts:
        raise ValueError("normalized sample isolation violated")
    plan = {"schema":"sociolab.nlpcc-model-comparison-plan.v1",
        "source":first_plan["source"],"source_rows":len(rows),
        "historical_plan_hashes":[first_plan["plan_hash"],second_plan["plan_hash"]],
        "historical_implicit_result_hash":prior["result_hash"],
        "prior_case_count":len(first)+len(second),"prior_normalized_text_overlap":0,
        "normalization":"NFKC_COLLAPSED_WHITESPACE_GROUPING_ONLY",
        "excluded":dict(sorted(excluded.items())),"duplicate_rows_collapsed":collapsed,
        "eligible_group_counts":{k:len(pools[k]) for k in ns.LABELS},
        "sample_counts":{k:PER_LABEL for k in ns.LABELS},"seed":SEED,
        "selection_hash":_digest(selected),"models":{key:_model(key) for key in MODELS},
        "execution_order":list(MODELS),"execution_policy":"SEQUENTIAL_FRESH_LOCAL_CPU_SERVERS",
        "ordered_request_hashes":{key:_digest([_digest(_request(row,key)) for row in selected])
            for key in MODELS},
        "prompt_hash":_digest(ns.SYSTEM),"schema_hash":_digest(ns.SCHEMA),
        "runtime":first_plan["runtime"],"reasoning_mode":"off","max_tokens":first_plan["max_tokens"],
        "sample_scope":"THIRD_DISJOINT_PUBLIC_TRAINING_RELEASE_DIAGNOSTIC",
        "pretraining_contamination_excluded":False,"semantic_paraphrase_overlap_excluded":False,
        "primary_metric":"macro_f1_all_selected_cases","qualification_status":"NOT_ESTABLISHED"}
    plan["plan_hash"] = _digest(plan)
    return plan,selected


def _paired(references, small, large):
    counts = nr.paired_counts(references,small,large)
    def rename(row):
        return {("8b_only_correct" if k=="off_only_correct" else
            "14b_only_correct" if k=="on_only_correct" else k):v for k,v in row.items()}
    return {**counts,"totals":rename(counts["totals"]),
        "by_reference_class":{k:rename(v) for k,v in counts["by_reference_class"].items()},
        "pairing_scope":"SAME_NEW_CASES_QWEN3_8B_AND_14B"}


def run_model_comparison(rows, stance_archive, reasoning_archive, implicit_archive, open_provider):
    plan,selected = freeze_model_comparison(rows,stance_archive,reasoning_archive,implicit_archive)
    results,predictions = {},{}
    for key in MODELS:
        with open_provider(key) as provider:
            results[key],predictions[key] = nr._run_mode(selected,"off",provider,model_key=key,
                request_builder=lambda row,mode:_request(row,key))
    small,large = (results[key]["metrics"] for key in MODELS)
    result = {"schema":"sociolab.nlpcc-model-comparison.v1","plan":plan,
        "models":results,"paired":_paired([r["reference"] for r in selected],
            predictions[MODELS[0]],predictions[MODELS[1]]),
        "14b_minus_8b":{"accuracy":large["accuracy"]-small["accuracy"],
            "macro_f1":large["macro_f1"]-small["macro_f1"],
            "class_recall":{k:large["per_class"][k]["recall"]-small["per_class"][k]["recall"]
                for k in ns.LABELS},
            "class_precision":{k:large["per_class"][k]["precision"]-small["per_class"][k]["precision"]
                for k in ns.LABELS}},
        "native_execution_gate":{key:results[key]["metrics"]["resolved_count"]>0 and
            results[key]["telemetry"]["reasoning_present_count"]==0 for key in MODELS},
        "raw_records_exported":False,"individual_predictions_exported":False,
        "reasoning_text_exported":False,"default_profile_changed":False,
        "semantic_annotation_created":False,"network_mutated":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["result_hash"] = _digest(result)
    return result


@contextmanager
def staged_provider(server,port,model_key,download_root):
    """Download one pinned model at a time, then free disk before the next."""
    model = _model(model_key)
    with TemporaryDirectory(prefix=model_key+"-",dir=download_root) as folder:
        path = str(Path(folder)/model["filename"])
        subprocess.run(["curl","--fail","--location","--silent","--show-error",
            "--retry","3","--connect-timeout","30","--max-time","1800",
            "--max-filesize","11000000000",model["url"],"-o",path],check=True)
        # The existing provider verifies the whole GGUF SHA-256 before
        # launching the fresh CPU server. No fallback to a different model.
        with nr.local_provider(server,path,port,"off",model_key=model_key) as provider:
            yield provider


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("stance_archive")
    parser.add_argument("reasoning_archive")
    parser.add_argument("implicit_archive")
    parser.add_argument("--server",required=True)
    parser.add_argument("--download-root",required=True)
    parser.add_argument("--port",required=True,type=int)
    args = parser.parse_args()
    try:
        if not Path(args.server).is_absolute() or not Path(args.server).is_file():
            raise ValueError("explicit absolute local server path required")
        if not Path(args.download_root).is_absolute() or not Path(args.download_root).is_dir():
            raise ValueError("explicit absolute download directory required")
        rows = ns.load_reference(args.csv)
        archives = []
        for path in (args.stance_archive,args.reasoning_archive,args.implicit_archive):
            with Path(path).open("r",encoding="utf-8") as stream:
                archives.append(json.load(stream,object_pairs_hook=unique_object))
        plan,_ = freeze_model_comparison(rows,*archives)
        print("NLPCC_MODEL_SCALE_PLAN_JSON="+json.dumps(plan,ensure_ascii=False,sort_keys=True),flush=True)
        result = run_model_comparison(rows,*archives,lambda key:staged_provider(
            args.server,args.port,key,args.download_root))
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,csv.Error,RecursionError,subprocess.SubprocessError) as error:
        parser.exit(2,"NLPCC model comparison rejected: "+type(error).__name__+"\n")
    print("NLPCC_MODEL_SCALE_COMPARISON_JSON="+json.dumps(result,ensure_ascii=False,sort_keys=True),flush=True)
    if not all(result["native_execution_gate"].values()):
        parser.exit(2,"NLPCC model comparison did not satisfy native execution gate\n")


if __name__=="__main__":
    main()
