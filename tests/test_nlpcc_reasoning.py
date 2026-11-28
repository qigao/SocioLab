"""Frozen-plan replay and paired aggregate reasoning comparison contracts."""
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from sociolab import nlpcc_reasoning as nr
from sociolab import nlpcc_stance as ns
from sociolab.semantic_llm import LocalLlamaSemanticProvider, _digest, _model_profile
from test_nlpcc_stance import rows

ARCHIVE = Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-nlpcc-stance.json"


def seal(value,key):
    value[key] = _digest({k:v for k,v in value.items() if k!=key})


def make_archive():
    plan,selected = ns.freeze_diagnostic(rows())
    metrics = ns.score_predictions([r["reference"] for r in selected],["NONE"]*len(selected))
    report = {"plan":plan,"metrics":metrics}
    seal(report,"result_hash")
    return {"schema":"sociolab.nlpcc-stance-native-run.v1","head_sha":nr.ORIGINAL_HEAD,
        "run_id":nr.ORIGINAL_RUN,"report":report}


class ReasoningComparisonTests(unittest.TestCase):
    def setUp(self):
        self.quota = patch.object(ns,"PER_LABEL",2)
        self.quota.start()
        self.addCleanup(self.quota.stop)
        self.archive = make_archive()
        identity = patch.multiple(nr,
            ORIGINAL_PLAN_HASH=self.archive["report"]["plan"]["plan_hash"],
            ORIGINAL_RESULT_HASH=self.archive["report"]["result_hash"])
        identity.start()
        self.addCleanup(identity.stop)

    def test_actual_historical_archive_fingerprint(self):
        with ARCHIVE.open("r",encoding="utf-8") as stream:
            archive = json.load(stream)
        report = archive["report"]
        nr._check_hash(report,"result_hash")
        nr._check_hash(report["plan"],"plan_hash")
        self.assertEqual(archive["head_sha"],nr.ORIGINAL_HEAD)
        self.assertEqual(archive["run_id"],nr.ORIGINAL_RUN)
        self.assertEqual(report["metrics"]["case_count"],30)
        self.assertEqual(report["metrics"]["exact_matches"],19)
        self.assertEqual(report["metrics"]["per_class"]["FAVOR"]["recall"],0.3)
        self.assertEqual(report["plan"]["model_sha256"],_model_profile(ns.MODEL_KEY)[1])

    def test_frozen_sample_and_off_requests_replay_identically(self):
        plan,selected = nr.freeze_comparison(rows(),self.archive)
        self.assertEqual(plan["selection_hash"],self.archive["report"]["plan"]["selection_hash"])
        self.assertEqual(plan["ordered_request_hashes"]["off"],self.archive["report"]["plan"]["ordered_request_hash"])
        self.assertNotEqual(plan["ordered_request_hashes"]["on"],plan["ordered_request_hashes"]["off"])
        self.assertEqual(plan["max_tokens"],1536)
        self.assertEqual(len(selected),6)
        self.assertEqual(nr.freeze_comparison(list(reversed(rows())),self.archive),(plan,selected))
        self.assertNotIn("fictional message",json.dumps(plan))

    def test_only_enable_thinking_changes_in_each_request(self):
        for row in rows():
            off,on = (nr._mode_request(row,mode) for mode in nr.MODES)
            self.assertEqual(off,ns._request(row))
            self.assertFalse(off["chat_template_kwargs"]["enable_thinking"])
            self.assertTrue(on["chat_template_kwargs"]["enable_thinking"])
            on["chat_template_kwargs"]["enable_thinking"] = False
            self.assertEqual(off,on)
        with self.assertRaises(ValueError):
            nr._mode_request(rows()[0],"legacy")

    def test_changed_source_and_archived_plan_rejected(self):
        data=rows()
        _,selected = ns.freeze_diagnostic(data)
        next(r for r in data if r == selected[0])["text"]="changed original text"
        with self.assertRaisesRegex(ValueError,"reproduce original"):
            nr.freeze_comparison(data,self.archive)
        broken=deepcopy(self.archive)
        broken["report"]["metrics"]["exact_matches"]=99
        with self.assertRaisesRegex(ValueError,"digest"):
            nr.freeze_comparison(rows(),broken)
        seal(broken["report"],"result_hash")
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            nr.freeze_comparison(rows(),broken)

    def test_paired_counts_include_errors_and_abstentions(self):
        refs=["AGAINST","AGAINST","FAVOR","FAVOR","NONE","NONE"]
        off=["AGAINST","AGAINST","NONE","INVALID_OUTPUT","NONE","UNRESOLVED"]
        on=["AGAINST","NONE","FAVOR","INCOMPLETE_OUTPUT","NONE","NONE"]
        report=nr.paired_counts(refs,off,on)
        self.assertEqual(report["totals"],{"both_correct":2,"off_only_correct":1,
            "on_only_correct":2,"both_incorrect":1,"unchanged_prediction":2,"changed_prediction":4})
        self.assertEqual(report["net_additional_correct"],1)
        self.assertEqual(report["by_reference_class"]["FAVOR"]["on_only_correct"],1)
        self.assertEqual(report["prediction_transition_counts"]["INVALID_OUTPUT"]["INCOMPLETE_OUTPUT"],1)
        with self.assertRaises(ValueError):
            nr.paired_counts(refs,off,on[:-1])

    def test_sequential_mock_transport_and_aggregate_only_report(self):
        openings=[]
        @contextmanager
        def open_provider(mode):
            openings.append(("open",mode))
            provider=LocalLlamaSemanticProvider.__new__(LocalLlamaSemanticProvider)
            provider.model_key=ns.MODEL_KEY
            provider.reasoning_mode=mode
            model,sha,alias=_model_profile(ns.MODEL_KEY)
            provider.identity={"model_id":model,"model_sha256":sha,"model_alias":alias,
                "reasoning_mode":mode}
            def complete(request):
                payload=json.loads(request["messages"][1]["content"])
                self.assertEqual(set(payload),{"text","target"})
                self.assertIs(request["chat_template_kwargs"]["enable_thinking"],mode=="on")
                return '{"stance":"NONE"}',"stop",{"reasoning_present":mode=="on",
                    "final_content_present":True,"prompt_tokens":20,"completion_tokens":3}
            with patch.object(provider,"complete_with_metadata",side_effect=complete) as mocked:
                yield provider
                self.assertEqual(mocked.call_count,6)
            openings.append(("close",mode))
        report=nr.run_comparison(rows(),self.archive,open_provider)
        self.assertEqual(openings,[("open","off"),("close","off"),("open","on"),("close","on")])
        self.assertTrue(all(report["native_execution_gate"].values()))
        self.assertTrue(report["historical_off_comparison"]["aggregate_metrics_equal"])
        self.assertEqual(report["paired"]["totals"]["unchanged_prediction"],6)
        self.assertEqual(report["paired"]["net_additional_correct"],0)
        self.assertEqual(report["modes"]["on"]["reported_token_totals"]["completion_tokens"],18)
        self.assertIsNone(report["modes"]["on"]["reported_token_totals"]["reasoning_tokens"])
        self.assertEqual(report["modes"]["on"]["token_reporting_case_counts"]["reasoning_tokens"],0)
        self.assertFalse(report["individual_predictions_exported"])
        self.assertNotIn("fictional message",json.dumps(report))
        self.assertFalse(report["network_mutated"])

    def test_provider_mode_mismatch_rejected(self):
        provider=LocalLlamaSemanticProvider.__new__(LocalLlamaSemanticProvider)
        provider.model_key=ns.MODEL_KEY
        provider.reasoning_mode="off"
        _,selected=nr.freeze_comparison(rows(),self.archive)
        with self.assertRaisesRegex(ValueError,"reasoning-mode provider"):
            nr._run_mode(selected,"on",provider)
