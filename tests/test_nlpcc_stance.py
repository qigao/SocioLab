"""NLPCC stance benchmark contracts; native model inference is a separate CI step."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sociolab import nlpcc_stance as ns
from sociolab.semantic_llm import LocalLlamaSemanticProvider, _model_profile


def rows():
    return [{"target":"fictional topic "+str(i),"text":"fictional message "+label+" "+str(i),
        "reference":label} for label in ns.LABELS for i in range(4)]


class NLPCCStanceTests(unittest.TestCase):
    def test_csv_exact_source_fields_and_reference_classes(self):
        data = ('target,text,stance\n"甲方案","我支持甲方案",FAVOR\n'
                '"乙方案","我反对乙方案",AGAINST\n'
                '"甲方案","正在开会",NONE\n').encode()
        records = ns._decode_csv(data)
        self.assertEqual([r["reference"] for r in records],["FAVOR","AGAINST","NONE"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"source.csv"
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError,"byte size"):
                ns.load_reference(path)
            with patch.multiple(ns,SOURCE_BYTES=len(data),SOURCE_SHA256=sha256(data).hexdigest(),SOURCE_ROWS=3):
                self.assertEqual(ns.load_reference(path),records)
                with patch.object(ns,"SOURCE_SHA256","0"*64),self.assertRaisesRegex(ValueError,"SHA-256"):
                    ns.load_reference(path)

    def test_bad_reference_rows_fail_instead_of_mapping_unknown_labels(self):
        for data in (b"target,text,stance\na,b,\n",b"target,text,stance\na,b,0\n",
                     b"target,text,stance\na,,FAVOR\n",
                     b"target,text,stance\na,b,FAVOR,extra\n",
                     b"target,target,text,stance\na,a,b,NONE\n",
                     b"target,text\na,b\n"):
            with self.subTest(data=data),self.assertRaises(ValueError):
                ns._decode_csv(data)

    def test_fixed_balanced_sample_deduplicates_and_excludes_ambiguous_text(self):
        data = rows()
        data += [deepcopy(data[0]),{**data[1],"reference":"FAVOR"},
                 {**data[2],"target":"different topic"}]
        with patch.object(ns,"PER_LABEL",2):
            plan,selected = ns.freeze_diagnostic(data)
            reversed_plan,reversed_selected = ns.freeze_diagnostic(list(reversed(data)))
        self.assertEqual(plan,reversed_plan)
        self.assertEqual(selected,reversed_selected)
        self.assertEqual(plan["exact_duplicate_rows_collapsed"],1)
        self.assertEqual(plan["excluded"]["ambiguous_exact_text_rows"],4)
        self.assertEqual(plan["sample_counts"],{"AGAINST":2,"FAVOR":2,"NONE":2})
        self.assertEqual(len({r["text"] for r in selected}),6)
        self.assertFalse(plan["pretraining_contamination_excluded"])
        self.assertNotIn("fictional message",json.dumps(plan))
        self.assertNotIn("fictional topic",json.dumps(plan))

    def test_oversize_and_insufficient_sample_do_not_shrink_quota(self):
        data = rows()
        data[0]["text"] = "中"*3000
        with patch.object(ns,"PER_LABEL",4),self.assertRaisesRegex(ValueError,"insufficient"):
            ns.freeze_diagnostic(data)
        with patch.object(ns,"PER_LABEL",3):
            plan,_ = ns.freeze_diagnostic(data)
        self.assertEqual(plan["excluded"]["oversize_unique_pairs"],1)
        self.assertEqual(plan["sample_counts"]["AGAINST"],3)

    def test_model_request_contains_only_text_and_target(self):
        row = {"target":"甲方案","text":"PRIVATE TEXT","reference":"AGAINST"}
        request = ns._request(row)
        self.assertEqual(json.loads(request["messages"][1]["content"]),
            {"target":"甲方案","text":"PRIVATE TEXT"})
        self.assertNotIn("reference",request["messages"][1]["content"])
        self.assertEqual(ns._request({**row,"reference":"FAVOR"}),request)
        self.assertFalse(request["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(request["model"],"sociolab-qwen3-8b")

    def test_completion_contract_and_failure_classes(self):
        for label in ns.OUTPUTS:
            self.assertEqual(ns.classify_completion(json.dumps({"stance":label}),"stop"),label)
        for raw in ('{"stance":"FAVOR","extra":1}','{"stance":"FAVOR","stance":"NONE"}',
                    '{"stance":true}','{"stance":1}','{"stance":"UNKNOWN"}',
                    'prefix {"stance":"FAVOR"}','{}','[]',''):
            with self.subTest(raw=raw):
                self.assertEqual(ns.classify_completion(raw,"stop"),"INVALID_OUTPUT")
        self.assertEqual(ns.classify_completion('{"stance":"FAVOR"}',"length"),"INCOMPLETE_OUTPUT")

    def test_all_selected_cases_remain_in_metrics_denominator(self):
        report = ns.score_predictions(
            ["AGAINST","AGAINST","FAVOR","FAVOR","NONE","NONE"],
            ["AGAINST","UNRESOLVED","NONE","FAVOR","INVALID_OUTPUT","INCOMPLETE_OUTPUT"])
        self.assertEqual(report["case_count"],6)
        self.assertEqual(report["exact_matches"],2)
        self.assertEqual(report["accuracy"],1/3)
        self.assertEqual(report["resolved_count"],3)
        self.assertEqual(report["unresolved_count"],1)
        self.assertEqual(report["invalid_output_count"],1)
        self.assertEqual(report["incomplete_output_count"],1)
        self.assertAlmostEqual(report["macro_f1"],4/9)
        self.assertEqual(report["per_class"]["NONE"]["recall"],0)
        with self.assertRaises(ValueError):
            ns.score_predictions(["NONE"],[])
        with self.assertRaises(ValueError):
            ns.score_predictions(["NONE"],["invented"])

    def test_mock_boundary_report_contains_no_raw_or_individual_rows(self):
        provider = LocalLlamaSemanticProvider.__new__(LocalLlamaSemanticProvider)
        provider.model_key = ns.MODEL_KEY
        provider.reasoning_mode = ns.REASONING_MODE
        model,sha,alias = _model_profile(ns.MODEL_KEY)
        provider.identity = {"model_id":model,"model_sha256":sha,"model_alias":alias}
        def complete(request):
            self.assertEqual(set(json.loads(request["messages"][1]["content"])),{"target","text"})
            return '{"stance":"NONE"}',"stop",{"reasoning_present":False,"final_content_present":True}
        with patch.object(ns,"PER_LABEL",2),patch.object(provider,"complete_with_metadata",side_effect=complete) as mocked:
            report = ns.run_diagnostic(rows(),provider)
        self.assertEqual(mocked.call_count,6)
        self.assertEqual(report["metrics"]["exact_matches"],2)
        self.assertEqual(report["telemetry"]["completion_count"],6)
        self.assertFalse(report["individual_predictions_exported"])
        self.assertFalse(report["network_mutated"])
        self.assertNotIn("fictional message",json.dumps(report))
        self.assertNotIn("fictional topic",json.dumps(report))
        provider.reasoning_mode = "on"
        with self.assertRaisesRegex(ValueError,"pinned local"):
            ns.run_diagnostic(rows(),provider)
