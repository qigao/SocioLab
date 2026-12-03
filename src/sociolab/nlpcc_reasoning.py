"""Paired reasoning-mode comparison on the original locked NLPCC diagnostic.

Run the same text/target cases with the same pinned model, prompt and schema.
Individual predictions are used only in process memory for paired counts.
"""
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from . import nlpcc_stance as ns
from ._json import unique_object
from .semantic_llm import LocalLlamaSemanticProvider, _digest, _reasoning_settings

MODES = ("off", "on")
ORIGINAL_PLAN_HASH = "sha256:de0637dffb656a0670e81fe9eaede65dc9d1deaef70eb39f26ae7223cec664c7"
ORIGINAL_RESULT_HASH = "sha256:47b969c14bdb0239f2447440e10861c709ece007186be24219f2b9b52f5816d9"
ORIGINAL_HEAD = "5edd02a4b34d0a7e09ea1f78e87602a4ed8e10eb"
ORIGINAL_RUN = 46165307840
TOKEN_FIELDS = ("prompt_tokens", "completion_tokens", "total_tokens", "reasoning_tokens")


def _check_hash(value, field):
    if type(value) is not dict or value.get(field) != _digest({k:v for k,v in value.items() if k!=field}):
        raise ValueError("archived diagnostic digest mismatch")


def _mode_request(row, mode):
    if mode not in MODES:
        raise ValueError("explicit controlled reasoning mode required")
    request = deepcopy(ns._request(row))
    tokens, thinking = _reasoning_settings(mode)
    if tokens != request["max_tokens"]:
        raise ValueError("reasoning comparison must preserve the output token cap")
    request["chat_template_kwargs"]["enable_thinking"] = thinking
    return request


def freeze_comparison(rows, archive):
    """Verify original sample/prompt/request plan before defining the paired study."""
    if (type(archive) is not dict or archive.get("schema") != "sociolab.nlpcc-stance-native-run.v1" or
            archive.get("head_sha") != ORIGINAL_HEAD or archive.get("run_id") != ORIGINAL_RUN):
        raise ValueError("original native diagnostic archive required")
    original = archive["report"]
    _check_hash(original, "result_hash")
    _check_hash(original["plan"], "plan_hash")
    if original["result_hash"] != ORIGINAL_RESULT_HASH or original["plan"]["plan_hash"] != ORIGINAL_PLAN_HASH:
        raise ValueError("original diagnostic identity mismatch")
    baseline, selected = ns.freeze_diagnostic(rows)
    if baseline != original["plan"]:
        raise ValueError("current diagnostic does not reproduce original frozen sample and requests")
    hashes = {}
    for mode in MODES:
        hashes[mode] = _digest([_digest(_mode_request(r,mode)) for r in selected])
    if hashes["off"] != baseline["ordered_request_hash"]:
        raise ValueError("nonthinking request changed")
    plan = {"schema":"sociolab.nlpcc-reasoning-comparison-plan.v1",
        "original_plan_hash":baseline["plan_hash"],"original_result_hash":original["result_hash"],
        "selection_hash":baseline["selection_hash"],"source":baseline["source"],
        "sample_counts":baseline["sample_counts"],"modes":list(MODES),
        "model_id":baseline["model_id"],"model_sha256":baseline["model_sha256"],
        "runtime":baseline["runtime"],"prompt_hash":baseline["prompt_hash"],
        "schema_hash":baseline["schema_hash"],"ordered_request_hashes":hashes,
        "max_tokens":_reasoning_settings("off")[0],
        "reasoning_budget_tokens":baseline["reasoning_budget_tokens"],
        "execution_policy":"SEQUENTIAL_FRESH_LOCAL_SERVERS_OFF_THEN_ON",
        "sample_scope":baseline["sample_scope"],
        "pretraining_contamination_excluded":False}
    plan["plan_hash"] = _digest(plan)
    return plan,selected


def paired_counts(references, off, on):
    # Reuse the existing full-denominator validation for both modes.
    ns.score_predictions(references,off)
    ns.score_predictions(references,on)
    fields = ("both_correct","off_only_correct","on_only_correct","both_incorrect",
              "unchanged_prediction","changed_prediction")
    by_reference = {label:dict.fromkeys(fields,0) for label in ns.LABELS}
    transitions = {a:{b:0 for b in (*ns.OUTPUTS,*ns.ERRORS)} for a in (*ns.OUTPUTS,*ns.ERRORS)}
    for ref,a,b in zip(references,off,on):
        row = by_reference[ref]
        key = ("both_correct" if a==ref and b==ref else "off_only_correct" if a==ref
               else "on_only_correct" if b==ref else "both_incorrect")
        row[key] += 1
        row["unchanged_prediction" if a==b else "changed_prediction"] += 1
        transitions[a][b] += 1
    totals = {field:sum(row[field] for row in by_reference.values()) for field in fields}
    return {"totals":totals,"by_reference_class":by_reference,
        "prediction_transition_counts":transitions,
        "net_additional_correct":totals["on_only_correct"]-totals["off_only_correct"],
        "pairing_scope":"SAME_SELECTED_CASES_CURRENT_OFF_AND_ON_RUNS",
        "statistical_significance_claimed":False}


def _run_mode(selected, mode, provider, *, request_builder=_mode_request, model_key=ns.MODEL_KEY):
    if (not isinstance(provider,LocalLlamaSemanticProvider) or provider.model_key!=model_key or
            provider.reasoning_mode!=mode):
        raise ValueError("explicit pinned local reasoning-mode provider required")
    predictions,counts,token_sums,token_coverage = [],Counter(),Counter(),Counter()
    started = monotonic()
    for row in selected:
        raw,finish,telemetry = provider.complete_with_metadata(request_builder(row,mode))
        predictions.append(ns.classify_completion(raw,finish))
        counts["completion_count"] += 1
        counts["reasoning_present_count"] += int(telemetry["reasoning_present"])
        counts["final_content_present_count"] += int(telemetry["final_content_present"])
        for key in TOKEN_FIELDS:
            if key in telemetry:
                token_coverage[key] += 1
                token_sums[key] += telemetry[key]
    report = {"mode":mode,"provider":provider.identity,
        "metrics":ns.score_predictions([row["reference"] for row in selected],predictions),
        "telemetry":dict(sorted(counts.items())),
        "reported_token_totals":{key:token_sums[key] if token_coverage[key] else None for key in TOKEN_FIELDS},
        "token_reporting_case_counts":{key:token_coverage[key] for key in TOKEN_FIELDS},
        "completion_elapsed_seconds":round(monotonic()-started,6)}
    report["mode_result_hash"] = _digest(report)
    return report,predictions


def run_comparison(rows, archive, open_provider):
    plan,selected = freeze_comparison(rows,archive)
    reports,predictions = {},{}
    for mode in MODES:
        with open_provider(mode) as provider:
            reports[mode],predictions[mode] = _run_mode(selected,mode,provider)
    off,on = reports["off"]["metrics"],reports["on"]["metrics"]
    original = archive["report"]["metrics"]
    result = {"schema":"sociolab.nlpcc-reasoning-comparison.v1","plan":plan,
        "modes":reports,"paired":paired_counts([r["reference"] for r in selected],
            predictions["off"],predictions["on"]),
        "historical_off_comparison":{"original_exact_matches":original["exact_matches"],
            "current_exact_matches":off["exact_matches"],"aggregate_metrics_equal":off==original,
            "historical_individual_predictions_available":False},
        "on_minus_off":{"accuracy":on["accuracy"]-off["accuracy"],
            "macro_f1":on["macro_f1"]-off["macro_f1"],
            "class_recall":{label:on["per_class"][label]["recall"]-off["per_class"][label]["recall"]
                for label in ns.LABELS}},
        "native_execution_gate":{"off_resolved":off["resolved_count"]>0,
            "on_resolved":on["resolved_count"]>0,
            "off_no_reasoning":reports["off"]["telemetry"]["reasoning_present_count"]==0,
            "on_reasoning_observed":reports["on"]["telemetry"]["reasoning_present_count"]>0},
        "qualification_status":"NOT_ESTABLISHED","raw_records_exported":False,
        "individual_predictions_exported":False,"reasoning_text_exported":False,
        "semantic_annotation_created":False,"network_mutated":False}
    result["result_hash"] = _digest(result)
    return result


def _await_health(process,port):
    deadline = monotonic()+180
    while monotonic()<deadline:
        if process.poll() is not None:
            raise RuntimeError("local reasoning server exited before readiness")
        conn = HTTPConnection("127.0.0.1",port,timeout=5)
        try:
            conn.request("GET","/health")
            response = conn.getresponse()
            response.read(65537)
            if response.status==200:
                return
        except OSError:
            pass  # readiness polling only; no inference retries
        finally:
            conn.close()
        sleep(2)
    raise RuntimeError("local reasoning server readiness deadline exceeded")


@contextmanager
def local_provider(server, model_file, port, mode, *, model_key=ns.MODEL_KEY):
    """Fresh identical CPU server per mode; keep runtime logs private and temporary."""
    provider = LocalLlamaSemanticProvider(port,model_file,model_key=model_key,reasoning_mode=mode)
    with TemporaryDirectory(prefix="nlpcc-reasoning-private-") as folder:
        with (Path(folder)/"server.log").open("wb") as log:
            process = subprocess.Popen([server,"-m",model_file,"--alias",provider.identity["model_alias"],
                "--host","127.0.0.1","--port",str(port),"-c","8192","-np","1","-t","4","-ngl","0",
                "--no-context-shift","--jinja","--reasoning",mode,"--reasoning-format","deepseek",
                "--reasoning-budget",str(ns.CONTROLLED_REASONING_BUDGET)],
                stdout=log,stderr=subprocess.STDOUT)
            try:
                _await_health(process,port)
                yield provider
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("archive")
    parser.add_argument("--server",required=True)
    parser.add_argument("--model-file",required=True)
    parser.add_argument("--port",required=True,type=int)
    args = parser.parse_args()
    try:
        if not Path(args.server).is_absolute() or not Path(args.server).is_file():
            raise ValueError("explicit absolute local server path required")
        rows = ns.load_reference(args.csv)
        with Path(args.archive).open("r",encoding="utf-8") as stream:
            archive = json.load(stream,object_pairs_hook=unique_object)
        plan,_ = freeze_comparison(rows,archive)
        print("NLPCC_REASONING_PLAN_JSON="+json.dumps(plan,ensure_ascii=False,sort_keys=True),flush=True)
        result = run_comparison(rows,archive,
            lambda mode:local_provider(args.server,args.model_file,args.port,mode))
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,RecursionError) as error:
        parser.exit(2,"NLPCC reasoning comparison rejected: "+type(error).__name__+"\n")
    print("NLPCC_REASONING_COMPARISON_JSON="+json.dumps(result,ensure_ascii=False,sort_keys=True),flush=True)
    if not all(result["native_execution_gate"].values()):
        parser.exit(2,"NLPCC reasoning comparison did not satisfy native execution gate\n")


if __name__=="__main__":
    main()
