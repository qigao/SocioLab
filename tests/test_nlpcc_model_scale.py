"""Model-scale comparison contracts; actual pinned GGUF execution is a separate gate."""
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sociolab import nlpcc_model_scale as nm
from sociolab import nlpcc_implicit as ni
from sociolab import nlpcc_reasoning as nr
from sociolab import nlpcc_stance as ns
from sociolab.semantic_llm import LocalLlamaSemanticProvider, _digest, _model_profile

ROOT=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"


def seal(value,key):
    value[key]=_digest({k:v for k,v in value.items() if k!=key})


def fixture():
    return [{"target":"fictional topic "+str(i%2),"text":"fictional message "+label+" "+str(i),
        "reference":label} for label in ns.LABELS for i in range(12)]


class ModelScaleTests(unittest.TestCase):
    def setUp(self):
        for module in (ns,ni,nm):
            p=patch.object(module,"PER_LABEL",2)
            p.start()
            self.addCleanup(p.stop)
        self.rows=fixture()
        self.archives=self._archives()

    def _patch(self,module,**kwargs):
        p=patch.multiple(module,**kwargs)
        p.start()
        self.addCleanup(p.stop)

    def _archives(self):
        plan,selected=ns.freeze_diagnostic(self.rows)
        report={"plan":plan,"metrics":ns.score_predictions(
            [r["reference"] for r in selected],["NONE"]*len(selected))}
        seal(report,"result_hash")
        stance={"schema":"sociolab.nlpcc-stance-native-run.v1",
            "head_sha":nr.ORIGINAL_HEAD,"run_id":nr.ORIGINAL_RUN,"report":report}
        self._patch(nr,ORIGINAL_PLAN_HASH=plan["plan_hash"],ORIGINAL_RESULT_HASH=report["result_hash"])
        plan,_=nr.freeze_comparison(self.rows,stance)
        report={"plan":plan,"native_execution_gate":{"off":True,"on":True}}
        seal(report,"result_hash")
        reasoning={"schema":"sociolab.nlpcc-reasoning-native-run.v1",
            "head_sha":ni.REASONING_HEAD,"run_id":ni.REASONING_RUN,"report":report}
        self._patch(ni,REASONING_RESULT=report["result_hash"])
        plan,_=ni.freeze_prompt_comparison(self.rows,stance,reasoning)
        report={"plan":plan,"native_execution_gate":{"baseline":True,"implicit":True}}
        seal(report,"result_hash")
        implicit={"schema":"sociolab.nlpcc-implicit-native-run.v1",
            "head_sha":nm.IMPLICIT_HEAD,"run_id":nm.IMPLICIT_RUN,"report":report}
        self._patch(nm,IMPLICIT_RESULT=report["result_hash"])
        return stance,reasoning,implicit

    def test_actual_implicit_report_fingerprint_and_adverse_result(self):
        with (ROOT/"native-run-1-nlpcc-implicit.json").open(encoding="utf-8") as stream:
            a=json.load(stream)
        self.assertEqual(a["head_sha"],nm.IMPLICIT_HEAD)
        self.assertEqual(a["run_id"],nm.IMPLICIT_RUN)
        r=a["report"]
        nr._check_hash(r,"result_hash")
        nr._check_hash(r["plan"],"plan_hash")
        for name,expected in (("baseline",35),("implicit",32)):
            nr._check_hash(r["variants"][name],"mode_result_hash")
            self.assertEqual(r["variants"][name]["metrics"]["exact_matches"],expected)
        self.assertEqual(r["paired"]["totals"]["baseline_only_correct"],5)
        self.assertEqual(r["paired"]["totals"]["implicit_only_correct"],2)

    def test_third_sample_disjoint_from_both_prior_samples(self):
        plan,selected=nm.freeze_model_comparison(self.rows,*self.archives)
        _,first=nr.freeze_comparison(self.rows,self.archives[0])
        _,second=ni.freeze_prompt_comparison(self.rows,*self.archives[:2])
        prior={ni._normalize(r["text"]) for r in first+second}
        self.assertEqual(len(prior),12)
        self.assertEqual(plan["prior_case_count"],12)
        self.assertEqual(plan["prior_normalized_text_overlap"],0)
        self.assertFalse(prior&{ni._normalize(r["text"]) for r in selected})
        self.assertEqual(plan["sample_counts"],dict.fromkeys(ns.LABELS,2))
        self.assertEqual(nm.freeze_model_comparison(list(reversed(self.rows)),*self.archives),
            (plan,selected))
        self.assertFalse(plan["pretraining_contamination_excluded"])
        self.assertNotIn("fictional message",json.dumps(plan))

    def test_archive_replay_and_full_quota_required(self):
        modified=deepcopy(self.archives[2])
        modified["report"]["native_execution_gate"]["implicit"]=False
        seal(modified["report"],"result_hash")
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            nm.freeze_model_comparison(self.rows,*self.archives[:2],modified)
        with patch.object(nm,"PER_LABEL",100),self.assertRaisesRegex(ValueError,"insufficient isolated"):
            nm.freeze_model_comparison(self.rows,*self.archives)

    def test_explicit_model_pins_and_only_request_alias_changes(self):
        self.assertEqual(ns.MODEL_KEY,"qwen3-8b")
        a,b=(nm._model(key) for key in nm.MODELS)
        self.assertEqual(a["filename"],"Qwen3-8B-Q4_K_M.gguf")
        self.assertEqual(b["filename"],"Qwen3-14B-Q4_K_M.gguf")
        self.assertEqual(b["sha256"],"500a8806e85ee9c83f3ae08420295592451379b4f8cf2d0f41c15dffeb6b81f0")
        self.assertEqual(b["url"],"https://huggingface.co/Qwen/Qwen3-14B-GGUF/resolve/530227a7d994db8eca5ab5ced2fb692b614357fd/Qwen3-14B-Q4_K_M.gguf")
        small,large=(nm._request(self.rows[0],key) for key in nm.MODELS)
        self.assertEqual(small,ns._request(self.rows[0]))
        self.assertEqual(large["model"],"sociolab-qwen3-14b")
        large["model"]=small["model"]
        self.assertEqual(small,large)
        with self.assertRaises(ValueError):
            nm._model("qwen3-4b")

    def test_model_provider_mismatch_rejected(self):
        p=LocalLlamaSemanticProvider.__new__(LocalLlamaSemanticProvider)
        p.model_key="qwen3-8b"
        p.reasoning_mode="off"
        _,selected=nm.freeze_model_comparison(self.rows,*self.archives)
        with self.assertRaisesRegex(ValueError,"reasoning-mode provider"):
            nr._run_mode(selected,"off",p,model_key="qwen3-14b")

    def test_sequential_models_and_complete_aggregate_scoring(self):
        opened=[]
        @contextmanager
        def open_provider(key):
            opened.append(("open",key))
            p=LocalLlamaSemanticProvider.__new__(LocalLlamaSemanticProvider)
            p.model_key=key
            p.reasoning_mode="off"
            model,digest,alias=_model_profile(key)
            p.identity={"model_id":model,"model_sha256":digest,"model_alias":alias}
            def complete(request):
                self.assertEqual(request["model"],alias)
                self.assertFalse(request["chat_template_kwargs"]["enable_thinking"])
                self.assertEqual(request["messages"][0]["content"],ns.SYSTEM)
                self.assertEqual(set(json.loads(request["messages"][1]["content"])),{"target","text"})
                if key=="qwen3-14b":
                    return '{"stance":"NONE"}',"length",{"reasoning_present":False,"final_content_present":True}
                return '{"stance":"NONE"}',"stop",{"reasoning_present":False,"final_content_present":True}
            with patch.object(p,"complete_with_metadata",side_effect=complete) as mocked:
                yield p
                self.assertEqual(mocked.call_count,6)
            opened.append(("close",key))
        r=nm.run_model_comparison(self.rows,*self.archives,open_provider)
        self.assertEqual(opened,[("open","qwen3-8b"),("close","qwen3-8b"),
            ("open","qwen3-14b"),("close","qwen3-14b")])
        self.assertTrue(r["native_execution_gate"]["qwen3-8b"])
        self.assertFalse(r["native_execution_gate"]["qwen3-14b"])
        self.assertEqual(r["models"]["qwen3-14b"]["metrics"]["case_count"],6)
        self.assertEqual(r["models"]["qwen3-14b"]["metrics"]["incomplete_output_count"],6)
        self.assertEqual(r["paired"]["totals"]["8b_only_correct"],2)
        self.assertEqual(r["paired"]["totals"]["14b_only_correct"],0)
        self.assertEqual(r["paired"]["net_additional_correct"],-2)
        self.assertFalse(r["default_profile_changed"])
        self.assertFalse(r["network_mutated"])
        self.assertNotIn("fictional message",json.dumps(r))

    def test_staged_model_download_and_cleanup(self):
        calls=[]
        @contextmanager
        def local(server,path,port,mode,*,model_key):
            self.assertTrue(Path(path).is_file())
            self.assertEqual(mode,"off")
            calls.append((model_key,path))
            yield model_key
        def curl(args,check):
            self.assertTrue(check)
            self.assertEqual(args[0],"curl")
            self.assertEqual(args[-2],"-o")
            Path(args[-1]).write_bytes(b"fixture")
        with TemporaryDirectory() as d,patch.object(nm.subprocess,"run",side_effect=curl) as mock, \
                patch.object(nr,"local_provider",side_effect=local):
            for key in nm.MODELS:
                with nm.staged_provider("/server",18081,key,d) as provider:
                    self.assertEqual(provider,key)
                    self.assertTrue(Path(calls[-1][1]).exists())
                self.assertFalse(Path(calls[-1][1]).exists())
            self.assertEqual(mock.call_count,2)
            self.assertEqual(list(Path(d).iterdir()),[])
