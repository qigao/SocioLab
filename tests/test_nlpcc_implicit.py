"""Disjoint public diagnostic and controlled prompt comparison contracts."""
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from sociolab import nlpcc_implicit as ni
from sociolab import nlpcc_reasoning as nr
from sociolab import nlpcc_stance as ns
from sociolab.semantic_llm import LocalLlamaSemanticProvider, _digest, _model_profile

ROOT = Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"


def rows():
    return [{"target":"fictional topic "+str(i%2),
             "text":"fictional message "+label+" "+str(i),"reference":label}
            for label in ns.LABELS for i in range(8)]


def seal(value,key):
    value[key] = _digest({k:v for k,v in value.items() if k!=key})


class ImplicitPromptTests(unittest.TestCase):
    def setUp(self):
        self.quota=patch.multiple(ns,PER_LABEL=2)
        self.quota.start()
        self.addCleanup(self.quota.stop)
        self.new_quota=patch.object(ni,"PER_LABEL",2)
        self.new_quota.start()
        self.addCleanup(self.new_quota.stop)
        self.data=rows()
        self._archives()

    def _archives(self):
        plan,selected=ns.freeze_diagnostic(self.data)
        report={"plan":plan,"metrics":ns.score_predictions(
            [r["reference"] for r in selected],["NONE"]*len(selected))}
        seal(report,"result_hash")
        self.stance={"schema":"sociolab.nlpcc-stance-native-run.v1",
            "head_sha":nr.ORIGINAL_HEAD,"run_id":nr.ORIGINAL_RUN,"report":report}
        old_patch=patch.multiple(nr,ORIGINAL_PLAN_HASH=plan["plan_hash"],
            ORIGINAL_RESULT_HASH=report["result_hash"])
        old_patch.start()
        self.addCleanup(old_patch.stop)
        prior,_=nr.freeze_comparison(self.data,self.stance)
        report={"plan":prior,"native_execution_gate":{"off":True,"on":True}}
        seal(report,"result_hash")
        self.reasoning={"schema":"sociolab.nlpcc-reasoning-native-run.v1",
            "head_sha":ni.REASONING_HEAD,"run_id":ni.REASONING_RUN,"report":report}
        new_patch=patch.object(ni,"REASONING_RESULT",report["result_hash"])
        new_patch.start()
        self.addCleanup(new_patch.stop)

    def test_real_archived_reasoning_report_digest(self):
        with (ROOT/"native-run-1-nlpcc-reasoning.json").open(encoding="utf-8") as f:
            archived=json.load(f)
        self.assertEqual(archived["head_sha"],ni.REASONING_HEAD)
        self.assertEqual(archived["run_id"],ni.REASONING_RUN)
        r=archived["report"]
        nr._check_hash(r,"result_hash")
        nr._check_hash(r["plan"],"plan_hash")
        for mode in nr.MODES:
            nr._check_hash(r["modes"][mode],"mode_result_hash")
            self.assertEqual(r["modes"][mode]["metrics"]["exact_matches"],19)
            self.assertEqual(r["modes"][mode]["metrics"]["per_class"]["FAVOR"]["recall"],0.3)
        self.assertEqual(r["paired"]["totals"]["off_only_correct"],3)
        self.assertEqual(r["paired"]["totals"]["on_only_correct"],3)

    def test_fixed_disjoint_sample_and_reordered_source(self):
        plan,selected=ni.freeze_prompt_comparison(self.data,self.stance,self.reasoning)
        _,old=ns.freeze_diagnostic(self.data)
        self.assertEqual(plan["sample_counts"],dict.fromkeys(ns.LABELS,2))
        self.assertEqual(plan["previous_case_count"],6)
        self.assertEqual(plan["prior_normalized_text_overlap"],0)
        self.assertFalse({ni._normalize(r["text"]) for r in old}&
            {ni._normalize(r["text"]) for r in selected})
        self.assertEqual(ni.freeze_prompt_comparison(list(reversed(self.data)),
            self.stance,self.reasoning),(plan,selected))
        self.assertFalse(plan["pretraining_contamination_excluded"])
        self.assertFalse(plan["semantic_paraphrase_overlap_excluded"])
        self.assertNotIn("fictional message",json.dumps(plan))

    def test_normalized_duplicate_and_conflict_rules(self):
        # Keep the previous plan replay valid while exercising a source
        # containing compatibility characters and whitespace variants.
        self.data.extend([
            {"target":"topic","text":"Ａ   example","reference":"FAVOR"},
            {"target":"topic","text":"A example","reference":"AGAINST"},
            {"target":"topic","text":"Ｂ   example","reference":"NONE"},
            {"target":"topic","text":"B example","reference":"NONE"}])
        self._archives()
        with patch.object(ni,"PER_LABEL",1):
            plan,selected=ni.freeze_prompt_comparison(self.data,self.stance,self.reasoning)
        _,old=ns.freeze_diagnostic(self.data)
        old_keys={ni._normalize(r["text"]) for r in old}
        self.assertNotIn("A example",{ni._normalize(r["text"]) for r in selected})
        self.assertFalse(old_keys&{ni._normalize(r["text"]) for r in selected})
        self.assertEqual(ni._normalize("Ａ   example"),"A example")
        if "A example" not in old_keys:
            self.assertEqual(plan["excluded"]["conflicting_normalized_text_rows"],2)
        if "B example" not in old_keys:
            self.assertEqual(plan["duplicate_rows_collapsed"],1)

    def test_quota_is_not_silently_shrunk(self):
        with patch.object(ni,"PER_LABEL",100),self.assertRaisesRegex(ValueError,"insufficient"):
            ni.freeze_prompt_comparison(self.data,self.stance,self.reasoning)

    def test_request_only_changes_system_prompt(self):
        row=self.data[0]
        baseline=ni._request(row,"baseline")
        implicit=ni._request(row,"implicit")
        self.assertEqual(baseline,ns._request(row))
        self.assertNotEqual(baseline["messages"][0]["content"],implicit["messages"][0]["content"])
        self.assertFalse(implicit["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(json.loads(implicit["messages"][1]["content"]),
            {"target":row["target"],"text":row["text"]})
        self.assertEqual(implicit,ni._request({**row,"reference":"NONE"},"implicit"))
        implicit["messages"][0]["content"]=baseline["messages"][0]["content"]
        self.assertEqual(baseline,implicit)
        with self.assertRaises(ValueError):
            ni._request(row,"unregistered")

    def test_archive_identity_and_original_selection_are_enforced(self):
        forged=deepcopy(self.reasoning)
        forged["report"]["native_execution_gate"]["on"]=False
        seal(forged["report"],"result_hash")
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            ni.freeze_prompt_comparison(self.data,self.stance,forged)
        changed=deepcopy(self.data)
        _,old=ns.freeze_diagnostic(changed)
        next(r for r in changed if r==old[0])["text"]="different selected input"
        with self.assertRaisesRegex(ValueError,"reproduce original"):
            ni.freeze_prompt_comparison(changed,self.stance,self.reasoning)

    def test_paired_error_counts_are_not_dropped(self):
        result=ni._paired(["FAVOR","FAVOR","NONE","AGAINST"],
            ["NONE","FAVOR","NONE","INVALID_OUTPUT"],
            ["FAVOR","UNRESOLVED","NONE","INCOMPLETE_OUTPUT"])
        self.assertEqual(result["totals"]["baseline_only_correct"],1)
        self.assertEqual(result["totals"]["implicit_only_correct"],1)
        self.assertEqual(result["totals"]["both_correct"],1)
        self.assertEqual(result["totals"]["both_incorrect"],1)
        self.assertEqual(result["net_additional_correct"],0)
        self.assertEqual(result["prediction_transition_counts"]["INVALID_OUTPUT"]["INCOMPLETE_OUTPUT"],1)

    def test_sequential_mock_reports_only_aggregate_results(self):
        opened=[]
        @contextmanager
        def open_provider(mode):
            opened.append(mode)
            variant=ni.VARIANTS[len(opened)-1]
            provider=LocalLlamaSemanticProvider.__new__(LocalLlamaSemanticProvider)
            provider.model_key=ns.MODEL_KEY
            provider.reasoning_mode=mode
            model,sha,alias=_model_profile(ns.MODEL_KEY)
            provider.identity={"model_id":model,"model_sha256":sha,"model_alias":alias}
            def complete(request):
                self.assertEqual(request["messages"][0]["content"],
                    ns.SYSTEM if variant=="baseline" else ni.IMPLICIT_SYSTEM)
                self.assertEqual(set(json.loads(request["messages"][1]["content"])),{"target","text"})
                return '{"stance":"NONE"}',"stop",{"reasoning_present":False,
                    "final_content_present":True,"completion_tokens":8}
            with patch.object(provider,"complete_with_metadata",side_effect=complete) as mock:
                yield provider
                self.assertEqual(mock.call_count,6)
        result=ni.run_prompt_comparison(self.data,self.stance,self.reasoning,open_provider)
        self.assertEqual(opened,["off","off"])
        self.assertTrue(all(result["native_execution_gate"].values()))
        self.assertEqual(result["variants"]["baseline"]["metrics"]["exact_matches"],2)
        self.assertEqual(result["paired"]["totals"]["unchanged_prediction"],6)
        self.assertEqual(result["variants"]["implicit"]["reported_token_totals"]["completion_tokens"],48)
        self.assertEqual(result["implicit_minus_baseline"]["macro_f1"],0)
        self.assertFalse(result["default_profile_changed"])
        self.assertFalse(result["network_mutated"])
        self.assertNotIn("fictional message",json.dumps(result))
