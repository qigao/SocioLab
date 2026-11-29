"""Independent-study artifact and measurement tests; authored reviewers only."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from sociolab import semantic_study as ss
from sociolab import semantic_actions as sa
from sociolab.semantic_llm import _digest
from sociolab.events import ingest_records
from test_semantic_admission import audit_args, report, decision, ARCHIVE
from test_semantic_actions import action, raw

METHODS=[{"kind":"human","id":"fictional-reviewer-1","version":"1"},
         {"kind":"human","id":"fictional-reviewer-2","version":"1"}]
ROOT=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"


def case(args, cid, partition="test"):
    dataset,context,_,data,people,topics,*_=args
    return {"case_id":cid,"partition":partition,"source_group":"session-"+cid,
        "rights_ref":"fictional:authorized-research-fixture","topic_families":{k:cid+"-"+k for k in topics},
        "dataset":dataset,"context":context,"original_bytes":data,"people":people,"topics":topics}


def freeze(cases,**changes):
    return ss.freeze_action_study(cases,**{**{"reviewers":METHODS,
        "model_key":"qwen3-8b","reasoning_mode":"off"},**changes})


def seal(value,key):
    value[key]=_digest({k:v for k,v in value.items() if k!=key})


class SemanticStudyTests(unittest.TestCase):
    def setUp(self):
        self.dev=audit_args(prior="这是开发阶段的讨论。",target="我愿意一起做。",case_id="dev-fixture")
        self.positive=audit_args(case_id="reported-and-own-study")
        self.negative=audit_args(prior="今天先签到。",target="收到。",case_id="negative-study")
        self.cases=[case(self.dev,"dev","development"),case(self.positive,"positive"),
            case(self.negative,"negative")]
        self.plan=freeze(self.cases)
        self.own=action()
        self.other=action("A3","disagreement","T2","T2","REPORTED","小陈反对乙方案")
        self.full=decision([self.own,self.other])
        self.none=decision([],"NO_IN_SCOPE_ACTION")

    def model(self,args,candidate,status="VALID_UNQUALIFIED_CANDIDATES",finish="stop"):
        _,context,frozen,_,_,_,request,binding,_=args
        return report(context,frozen,request,binding,candidate,status,finish)

    def references(self,first=None,second=None):
        bundles=[]
        for method,choices in zip(METHODS,(first,second)):
            p=ss.build_review_packet(self.cases,self.plan,reviewer_id=method["id"])
            decisions={"positive":self.full,"negative":self.none}
            if choices is not None:
                decisions.update(choices)
            bundles.append(ss.seal_review_bundle(self.cases,self.plan,p,
                [{"case_id":cid,"decision":d} for cid,d in decisions.items()]))
        return bundles

    def models(self,positive=None,negative=None):
        return ss.seal_model_bundle(self.cases,self.plan,[
            {"case_id":"positive","report":self.model(self.positive,self.full) if positive is None else positive},
            {"case_id":"negative","report":self.model(self.negative,self.none) if negative is None else negative}])

    def evaluate(self,reviews=None,models=None):
        return ss.evaluate_action_study(self.cases,self.plan,
            review_bundles=self.references() if reviews is None else reviews,
            model_bundle=self.models() if models is None else models)

    def test_original_model_scale_archive_replays(self):
        from sociolab.semantic_admission import _checked_digest
        a=json.loads((ROOT/"native-run-1-nlpcc-model-scale.json").read_text(encoding="utf-8"))
        self.assertEqual(a["head_sha"],"41af556582fec1da0a6abb28a21b86da8dbbece3")
        self.assertEqual(a["run_id"],46201897789)
        r=a["report"]
        _checked_digest(r,"result_hash")
        _checked_digest(r["plan"],"plan_hash")
        self.assertEqual(r["models"]["qwen3-8b"]["metrics"]["exact_matches"],38)
        self.assertEqual(r["models"]["qwen3-14b"]["metrics"]["exact_matches"],39)

    def test_plan_replay_and_blind_private_review_packets(self):
        self.assertEqual(freeze(list(reversed(self.cases))),self.plan)
        p1,p2=[ss.build_review_packet(self.cases,self.plan,reviewer_id=m["id"]) for m in METHODS]
        self.assertEqual(p1["cases"],p2["cases"])
        self.assertNotEqual(p1["packet_hash"],p2["packet_hash"])
        self.assertEqual([r["case_id"] for r in p1["cases"]],["negative","positive"])
        self.assertFalse(p1["model_predictions_included"])
        self.assertTrue(p1["contains_private_source_text"])
        self.assertNotIn("model_input",json.dumps(p1))
        self.assertNotIn("model_id",json.dumps(p1))
        self.assertNotIn("我支持",json.dumps(self.plan,ensure_ascii=False))
        self.assertIn("我支持",json.dumps(p1,ensure_ascii=False))
        with self.assertRaisesRegex(ValueError,"frozen plan"):
            ss.build_review_packet(self.cases,self.plan,reviewer_id="unknown")

    def test_cross_partition_groups_and_duplicate_targets_rejected(self):
        for patch in ({"source_group":self.cases[0]["source_group"]},
                      {"topic_families":deepcopy(self.cases[0]["topic_families"])}):
            cases=[self.cases[0],{**self.cases[1],**patch}]
            with self.subTest(patch=patch),self.assertRaisesRegex(ValueError,"cross-partition"):
                freeze(cases)
        duplicate=case(self.positive,"duplicate")
        with self.assertRaisesRegex(ValueError,"duplicate"):
            freeze(self.cases+[duplicate])
        reused=audit_args(prior="这是开发阶段的讨论。",target="请先等一下。",case_id="overlap")
        with self.assertRaisesRegex(ValueError,"cross-partition"):
            freeze([self.cases[0],case(reused,"overlap")])

    def test_exact_context_bytes_and_review_coverage(self):
        altered=[*self.cases]
        altered[1]={**altered[1],"original_bytes":{**altered[1]["original_bytes"],"c2":b"changed"}}
        with self.assertRaises(ValueError):
            freeze(altered)
        p=ss.build_review_packet(self.cases,self.plan,reviewer_id=METHODS[0]["id"])
        with self.assertRaisesRegex(ValueError,"complete planned"):
            ss.seal_review_bundle(self.cases,self.plan,p,[{"case_id":"positive","decision":self.full}])
        forged=deepcopy(p)
        forged["cases"][0]["input"]["messages"][-1]["text"]="forged"
        seal(forged,"packet_hash")
        with self.assertRaisesRegex(ValueError,"packet does not replay"):
            ss.seal_review_bundle(self.cases,self.plan,forged,[])
        with self.assertRaisesRegex(ValueError,"distinct human"):
            freeze(self.cases,reviewers=[METHODS[0],METHODS[0]])

    def test_perfect_aggregate_and_no_action_is_not_a_false_negative(self):
        before=[c["dataset"].content_hash for c in self.cases]
        r=self.evaluate()
        self.assertEqual(r["test_case_count"],2)
        self.assertEqual(r["reference_coverage"],1)
        self.assertEqual(r["agreed_case_exact_matches"],2)
        self.assertEqual(r["agreed_case_semantic_matches"],2)
        self.assertEqual(r["candidate_emission_metrics_agreed_cases"]["full_event"],
            {"reference_count":2,"predicted_count":2,"matched_count":2,"precision":1.0,"recall":1.0,"f1":1.0})
        self.assertEqual(r["full_event_metrics_by_action"]["support"]["matched_count"],1)
        self.assertIsNone(r["full_event_metrics_by_action"]["threat"]["f1"])
        self.assertFalse(r["network_mutated"])
        self.assertEqual(r["observation_status"],"NOT_ADMITTED")
        self.assertNotIn("fictional-reviewer",json.dumps(r))
        self.assertNotIn("我支持",json.dumps(r,ensure_ascii=False))
        self.assertEqual(before,[c["dataset"].content_hash for c in self.cases])

    def test_semantic_and_exact_evidence_metrics_remain_distinct(self):
        # Shorten a valid unique target quote without changing any semantic field.
        changed={**self.own,"evidence":[{"message":"M2","quote":"支持甲方案"}]}
        predicted=self.model(self.positive,decision([changed,self.other]))
        r=self.evaluate(models=self.models(positive=predicted))
        metrics=r["candidate_emission_metrics_agreed_cases"]
        self.assertEqual(metrics["semantic_tuple"]["matched_count"],2)
        self.assertEqual(metrics["full_event"]["matched_count"],1)
        self.assertEqual(r["agreed_case_semantic_matches"],2)
        self.assertEqual(r["agreed_case_exact_matches"],1)
        self.assertEqual(r["full_event_metrics_by_action"]["support"]["recall"],0)

    def test_unagreed_and_unresolved_references_report_coverage_not_gold(self):
        r=self.evaluate(reviews=self.references(second={"positive":decision([self.own]),
            "negative":decision([],"UNRESOLVED")}))
        self.assertEqual(r["reference_status_counts"],{"exact_agreement":0,"disagreement":1,"unresolved":1})
        self.assertEqual(r["reference_coverage"],0)
        self.assertIsNone(r["exact_case_rate_among_agreed"])
        self.assertIsNone(r["candidate_emission_metrics_agreed_cases"]["full_event"]["f1"])
        self.assertEqual(r["reviewer_action_overlap_all_cases"]["full_event"]["matched_count"],1)
        self.assertEqual(r["test_case_count"],2)

    def test_partial_and_invalid_model_results_not_correct_empty_cases(self):
        partial=self.model(self.positive,decision([self.own],"UNRESOLVED"))
        invalid=self.model(self.negative,None,"INVALID_MODEL_OUTPUT")
        r=self.evaluate(models=self.models(positive=partial,negative=invalid))
        self.assertEqual(r["agreed_case_exact_matches"],0)
        self.assertEqual(r["agreed_case_resolved_model_count"],0)
        self.assertEqual(r["model_status_counts_all_test_cases"],{"INVALID_MODEL_OUTPUT":1,"UNRESOLVED":1})
        self.assertEqual(r["candidate_emission_metrics_agreed_cases"]["full_event"]["recall"],0.5)

    def test_sealed_review_and_model_bindings_cannot_be_rehashed_away(self):
        refs=self.references()
        refs[0]["references"][1]["reference"]["actions"][0]["evidence"][0]["content_revision"]="wrong"
        seal(refs[0],"bundle_hash")
        with self.assertRaises(ValueError):
            self.evaluate(reviews=refs)
        refs=self.references()
        with self.assertRaisesRegex(ValueError,"distinct frozen"):
            self.evaluate(reviews=[refs[0],refs[0]])
        m=self.models()
        m["reports"][1]["report"]["request_hash"]="wrong"
        seal(m["reports"][1]["report"],"result_hash")
        seal(m,"bundle_hash")
        with self.assertRaisesRegex(ValueError,"exact input"):
            self.evaluate(models=m)

    def test_actual_archived_multi_action_model_report(self):
        a=audit_args(target="小陈反对乙方案，我支持甲方案。",case_id="reported-and-own")
        cases=[self.cases[0],case(a,"real-replay")]
        plan=freeze(cases)
        bundles=[]
        for method in METHODS:
            p=ss.build_review_packet(cases,plan,reviewer_id=method["id"])
            bundles.append(ss.seal_review_bundle(cases,plan,p,
                [{"case_id":"real-replay","decision":self.full}]))
        archive=json.loads(ARCHIVE.read_text(encoding="utf-8"))
        actual=next(row["result"] for row in archive["rows"] if row["case_id"]=="reported-and-own")
        model=ss.seal_model_bundle(cases,plan,[{"case_id":"real-replay","report":actual}])
        r=ss.evaluate_action_study(cases,plan,review_bundles=bundles,model_bundle=model)
        self.assertEqual(r["agreed_case_exact_matches"],1)
        self.assertEqual(r["candidate_emission_metrics_agreed_cases"]["full_event"]["matched_count"],2)
        self.assertEqual(r["qualification_status"],"NOT_ESTABLISHED")

    def test_actual_model_entrypoint_keeps_references_out_of_request(self):
        from unittest.mock import patch
        from sociolab.semantic_llm import LocalLlamaSemanticProvider, _model_profile, RUNTIME
        provider=LocalLlamaSemanticProvider.__new__(LocalLlamaSemanticProvider)
        provider.model_key="qwen3-8b"
        provider.reasoning_mode="off"
        mid,digest,alias=_model_profile(provider.model_key)
        provider.identity={"model_id":mid,"model_sha256":digest,"model_alias":alias,
            "runtime":RUNTIME,"reasoning_mode":"off"}
        def complete(request):
            data=json.loads(request["messages"][1]["content"])
            self.assertEqual(set(data),{"people","topics","target_message","target_speaker","messages"})
            self.assertNotIn("fictional-reviewer",json.dumps(request))
            self.assertNotIn("reference",data)
            target=data["messages"][-1]["text"]
            candidate=self.none if target=="收到。" else self.full
            return json.dumps(candidate,ensure_ascii=False),"stop",{"reasoning_present":False}
        with patch.object(provider,"complete_with_metadata",side_effect=complete) as mocked:
            model=ss.run_study_model(self.cases,self.plan,provider)
        self.assertEqual(mocked.call_count,2)
        self.assertEqual(self.evaluate(models=model)["agreed_case_exact_matches"],2)

    def test_progressive_fields_and_multiset_matching_do_not_double_count(self):
        changed={**self.own,"modality":"CONDITIONAL"}
        predicted=self.model(self.positive,decision([changed,self.other]))
        r=self.evaluate(models=self.models(positive=predicted))
        m=r["candidate_emission_metrics_agreed_cases"]
        self.assertEqual(m["action"]["matched_count"],2)
        self.assertEqual(m["polarity"]["matched_count"],2)
        self.assertEqual(m["semantic_tuple"]["matched_count"],1)
        self.assertEqual(m["full_event"]["matched_count"],1)
        # Two differently evidenced support candidates cannot both match a
        # single reference support event even at the coarser action level.
        duplicate={**self.own,"evidence":[{"message":"M2","quote":"支持甲方案"}]}
        predicted=self.model(self.positive,decision([self.own,duplicate,self.other]))
        r=self.evaluate(models=self.models(positive=predicted))
        self.assertEqual(r["candidate_emission_metrics_agreed_cases"]["action"]["predicted_count"],3)
        self.assertEqual(r["candidate_emission_metrics_agreed_cases"]["action"]["matched_count"],2)
        self.assertEqual(r["candidate_emission_metrics_agreed_cases"]["action"]["precision"],2/3)
