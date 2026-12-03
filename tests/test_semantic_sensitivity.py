"""Actual NetworkX sensitivity on two authored alternatives, never real reviews."""
from copy import deepcopy
import unittest

from sociolab import semantic_sensitivity as sn
from sociolab import semantic_study as ss
from sociolab.events import EventDataset, ingest_records
from sociolab.semantic_llm import _digest
from test_semantic_admission import audit_args, decision
from test_semantic_actions import raw, action
from test_semantic_observations import bind_args, content_payload, T1, T2
from test_semantic_study import case, freeze, METHODS


ACTORS=["A","B","C","D"]
PEOPLE={a:"人物"+a for a in ACTORS}
TOPICS={"alpha":"甲方案"}
WINDOWS=[{"wave_id":f"w{i+1}","start":4*i,"end":4*(i+1)} for i in range(4)]
SETTINGS={"actors":ACTORS,"actions":["support"],"seed":0,"resolution":1.0,
    "max_nodes":20,"max_edges":20}
# Case id, source time, speaker, addressee, exact target text.
MESSAGES=[
    ("ab-early",1,"A","B","我支持小乙的做法。"),
    ("bc-early",2,"B","C","我赞同小丙的处理。"),
    ("topic",3,"C","A","我支持甲方案。"),
    ("bc-late",4,"B","C","我也支持小丙的办法。"),
    ("ab-late",5,"A","B","我仍然支持小乙的方案。"),
    ("reported",6,"D","A","小乙说他支持小丙。"),
    ("conditional",7,"D","A","如果甲方案通过，我就支持它。"),
    ("unresolved",8,"C","D","这个还得看他的意见。"),
    ("empty",12,"A","C","收到消息。"),
]


def make_action(actor,subject,quote,*,topic="NONE",attribution="DIRECT",modality="ASSERTED"):
    a=action(actor="A"+str(ACTORS.index(actor)+1),subject=subject,topic=topic,
        attribution=attribution,quote=quote)
    a["modality"]=modality
    a["evidence"]=[{"message":"M1","quote":quote}]
    return a


def fixture():
    empty=EventDataset.from_mapping({"schema":"sociolab.events.v1",
        "dataset_id":"sensitivity-test-journal","origin":"synthetic",
        "source_revision":"1","clock":{"kind":"ticks","run_id":"sensitivity"},"records":[]})
    batch=[raw("person-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"},0) for a in ACTORS]
    for cid,at,actor,target,text in MESSAGES:
        iid,content_id="i-"+cid,"c-"+cid
        data=text.encode()
        batch += [raw(iid,"interaction.observed",{"actor":actor,"target":target,
            "action":"utterance","topic":"meeting"},at),
            raw(content_id,"content.observed",content_payload(iid,data),at)]
    dataset=ingest_records(empty,batch,received_at=T1)
    dev=audit_args(prior="开发用讨论，今天先签到。",target="先确认测试环境。",case_id="sensitivity-development")
    cases=[case(dev,"development","development")]
    for cid,at,actor,target,text in MESSAGES:
        iid,content_id="i-"+cid,"c-"+cid
        args=bind_args(dataset,{content_id:text.encode()},PEOPLE,TOPICS,content_id,[],[iid],"session-"+cid)
        row=case(args,cid)
        row["source_group"]="single-synthetic-network"
        row["topic_families"]={"alpha":"sensitivity-alpha-family"}
        cases.append(row)
    plan=freeze(cases)
    text={row[0]:row[-1] for row in MESSAGES}
    no=decision([],"NO_IN_SCOPE_ACTION")
    by_case={
        "ab-early":decision([make_action("A","A2",text["ab-early"])]),
        "bc-early":decision([make_action("B","A3",text["bc-early"])]),
        "topic":decision([make_action("C","T1",text["topic"],topic="T1")]),
        "bc-late":no,
        "ab-late":decision([make_action("A","A2",text["ab-late"])]),
        "reported":decision([make_action("B","A3",text["reported"],attribution="REPORTED")]),
        "conditional":decision([make_action("D","T1",text["conditional"],topic="T1",modality="CONDITIONAL")]),
        "unresolved":decision([],"UNRESOLVED"),
        "empty":no}
    alternative={**by_case,"bc-early":no,
        "bc-late":decision([make_action("B","A3",text["bc-late"])]),
        "unresolved":decision([make_action("C","A4",text["unresolved"])])}
    reviews=[]
    for method,refs in zip(METHODS,(by_case,alternative)):
        packet=ss.build_review_packet(cases,plan,reviewer_id=method["id"])
        reviews.append(ss.seal_review_bundle(cases,plan,packet,
            [{"case_id":cid,"decision":d} for cid,d in refs.items()]))
    return dataset,cases,plan,reviews


class SemanticSensitivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset,cls.cases,cls.study,cls.reviews=fixture()

    def freeze(self,**changes):
        return sn.freeze_review_sensitivity(self.dataset,self.cases,self.study,self.reviews,
            **{**{"as_of":T2,"windows":WINDOWS,"settings":SETTINGS},**changes})

    def evaluate(self,plan=None):
        return sn.evaluate_review_sensitivity(self.dataset,self.cases,self.study,self.reviews,
            self.freeze() if plan is None else plan)

    def test_actual_centrality_and_opposite_temporal_directions(self):
        result=self.evaluate()
        first,second=result["waves"][:2]
        s=first["sensitivity"]["support"]["person_person"]
        self.assertEqual(s["edge_count_range"],{"minimum":1,"maximum":2})
        self.assertEqual(s["centrality_ranges"]["B"]["unweighted_betweenness"]["minimum"],0.0)
        self.assertAlmostEqual(s["centrality_ranges"]["B"]["unweighted_betweenness"]["maximum"],1/6)
        self.assertEqual(s["key_person_stability"]["unweighted_betweenness"],
            {"review_a":["B"],"review_b":[],"same_top_set":False})
        self.assertFalse(s["same_partition"])
        self.assertGreater(s["changed_comembership_pair_count"],0)
        self.assertEqual(second["sensitivity"]["support"]["person_person"]["edge_count_range"],
            {"minimum":1,"maximum":2})
        change=result["adjacent_wave_changes"][0]
        self.assertEqual(change["status"],"OK")
        self.assertEqual(change["actions"]["support"]["edge_count"],
            {"scenario_deltas":{"review_a":-1,"review_b":1},
             "delta_range":{"minimum":-1,"maximum":1},"same_direction":False})
        bc=next(e for e in change["typed_edge_changes"] if e["actor"]=="B" and e["target"]=="C")
        self.assertEqual(bc["scenario_deltas"],{"review_a":-1,"review_b":1})
        self.assertFalse(bc["same_direction"])
        self.assertEqual(set(change["actions"]["support"]["community_lineage"]),set(sn.SCENARIOS))
        self.assertFalse(result["causal_effect_identified"])

    def test_shared_edges_and_topic_layer_not_person_projection(self):
        first=self.evaluate()["waves"][0]
        edges=first["typed_edge_comparison"]
        ab=next(e for e in edges if e["actor"]=="A" and e["target"]=="B")
        bc=next(e for e in edges if e["actor"]=="B" and e["target"]=="C")
        topic=next(e for e in edges if e["layer"]=="PERSON_TOPIC")
        self.assertEqual(ab["presence"],"BOTH_SCENARIOS")
        self.assertEqual(ab["count_range"],{"minimum":1,"maximum":1})
        self.assertEqual(bc["presence"],"ONE_SCENARIO_ONLY")
        self.assertEqual(topic["target"],"alpha")
        self.assertEqual(topic["actor"],"C")
        self.assertEqual(first["sensitivity"]["support"]["person_topic_count_ranges"]["C"],
            {"distinct_selected_topics":{"minimum":1,"maximum":1},
             "selected_expression_count":{"minimum":1,"maximum":1}})
        a,b=first["scenarios"].values()
        self.assertEqual(len(a["expression"]["events"]),3)
        self.assertEqual(len(b["expression"]["events"]),2)
        self.assertEqual(len({e["event_id"] for e in a["expression"]["events"]}&
            {e["event_id"] for e in b["expression"]["events"]}),2)
        self.assertEqual(first["sensitivity"]["support"]["person_topic_projection"],"NOT_REQUESTED")

    def test_reported_and_conditional_candidates_never_create_edges(self):
        second=self.evaluate()["waves"][1]
        for scenario in second["scenarios"].values():
            self.assertEqual(scenario["excluded_candidate_counts"],{
                "REVIEWED_NONASSERTED_OR_UNRESOLVED_MODALITY":1,
                "REVIEWED_REPORTED_OR_QUOTED_CLAIM":1})
            self.assertTrue(all(e["layer"]=="PERSON_PERSON" for e in scenario["expression"]["edges"]))
            self.assertFalse(any(e["actor_id"]=="D" for e in scenario["expression"]["events"]))

    def test_unresolved_common_scope_and_resolved_empty_are_distinct(self):
        result=self.evaluate()
        third,fourth=result["waves"][2:]
        self.assertEqual((third["planned_case_count"],third["common_case_count"],
            third["withheld_unresolved_case_count"]),(1,0,1))
        self.assertEqual(third["status"],"NO_COMPARABLE_CASES")
        self.assertIsNone(third["typed_edge_comparison"])
        self.assertIsNone(third["sensitivity"]["support"]["person_person"])
        self.assertEqual(fourth["status"],"OK")
        self.assertEqual(fourth["common_case_count"],1)
        self.assertEqual(fourth["typed_edge_comparison"],[])
        z=fourth["sensitivity"]["support"]["person_person"]
        self.assertEqual(z["edge_count_range"],{"minimum":0,"maximum":0})
        self.assertEqual(z["community_count_range"],{"minimum":4,"maximum":4})
        self.assertEqual(z["key_person_stability"]["unweighted_betweenness"],
            {"review_a":[],"review_b":[],"same_top_set":True})
        self.assertTrue(all(c["status"]=="NOT_RUN_NO_COMPARABLE_CASES"
            for c in result["adjacent_wave_changes"][1:]))

    def test_outside_fixed_cohort_is_not_silently_added(self):
        r=self.evaluate(self.freeze(settings={**SETTINGS,"actors":["A","B"]}))
        first=r["waves"][0]
        self.assertEqual(r["fixed_cohort"],["A","B"])
        self.assertEqual(first["scenarios"]["review_a"]["excluded_candidate_counts"],
            {"OUTSIDE_FIXED_COHORT":2})
        self.assertEqual(first["scenarios"]["review_b"]["excluded_candidate_counts"],
            {"OUTSIDE_FIXED_COHORT":1})
        self.assertEqual(first["sensitivity"]["support"]["person_person"]["edge_count_range"],
            {"minimum":1,"maximum":1})

    def test_budget_keeps_counts_but_not_unavailable_structure(self):
        r=self.evaluate(self.freeze(settings={**SETTINGS,"max_nodes":2}))
        a=r["waves"][0]["sensitivity"]["support"]["person_person"]
        self.assertEqual(a["status"],"NOT_RUN_STRUCTURE_BUDGET_EXCEEDED")
        self.assertEqual(a["edge_count_range"],{"minimum":1,"maximum":2})
        self.assertIsNone(a["centrality_ranges"])
        self.assertIsNone(a["key_person_stability"])
        self.assertIsNone(r["adjacent_wave_changes"][0]["actions"]["support"]["community_lineage"])
        self.assertFalse(r["adjacent_wave_changes"][0]["actions"]["support"]["edge_count"]["same_direction"])

    def test_plan_and_reference_replay_are_exact_and_no_mutation(self):
        plan=self.freeze()
        before=self.dataset.content_hash
        r=self.evaluate(plan)
        self.assertEqual(r,sn.evaluate_review_sensitivity(self.dataset,list(reversed(self.cases)),
            self.study,list(reversed(self.reviews)),plan))
        self.assertEqual(before,self.dataset.content_hash)
        self.assertFalse(r["network_mutated"])
        self.assertFalse(r["probabilities_assigned"])
        self.assertFalse(r["future_prediction"])
        self.assertNotIn("我支持甲方案",str(r))
        forged=deepcopy(plan)
        forged["journal_prefix_hash"]="bad"
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"plan does not replay"):
            self.evaluate(forged)
        with self.assertRaisesRegex(ValueError,"distinct frozen"):
            sn.freeze_review_sensitivity(self.dataset,self.cases,self.study,[self.reviews[0]]*2,
                as_of=T2,windows=WINDOWS,settings=SETTINGS)

    def test_same_journal_and_current_source_required(self):
        extended=ingest_records(self.dataset,[raw("person-E","entity.observed",
            {"entity_id":"E","entity_type":"person"},0)],received_at=T2)
        with self.assertRaisesRegex(ValueError,"same exact synthetic journal"):
            sn.freeze_review_sensitivity(extended,self.cases,self.study,self.reviews,
                as_of=T2,windows=WINDOWS,settings=SETTINGS)
        payload=next(r["payload"] for r in self.dataset.records if r["record_id"]=="c-ab-early")
        replacement=raw("c-ab-early-new","content.observed",{**payload,"content_revision":"2"},1)
        replacement.update(fact_id="c-ab-early",supersedes="c-ab-early")
        stale=ingest_records(self.dataset,[replacement],received_at=T2)
        cases=[{**c,"dataset":stale} if c["partition"]=="test" else c for c in self.cases]
        with self.assertRaises(ValueError):
            sn.freeze_review_sensitivity(stale,cases,self.study,self.reviews,
                as_of=T2,windows=WINDOWS,settings=SETTINGS)

    def test_window_scope_cohort_and_time_guards(self):
        with self.assertRaisesRegex(ValueError,"exactly one planned window"):
            self.freeze(windows=WINDOWS[:3])
        with self.assertRaisesRegex(ValueError,"contiguous"):
            self.freeze(windows=[WINDOWS[0],WINDOWS[2]])
        with self.assertRaisesRegex(ValueError,"canonical persons"):
            self.freeze(settings={**SETTINGS,"actors":["A","Z"]})
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.freeze(as_of="2026-11-28T08:00:00Z")
        with self.assertRaisesRegex(ValueError,"unknown sensitivity action"):
            self.freeze(settings={**SETTINGS,"actions":["imaginary"]})

    def test_no_actual_real_data_or_store_admission(self):
        # Even a matching external journal is outside the synthetic profile.
        external=EventDataset.from_mapping({**self.dataset.to_dict(),"origin":"external_observation"})
        with self.assertRaisesRegex(ValueError,"synthetic EventDataset"):
            sn.freeze_review_sensitivity(external,self.cases,self.study,self.reviews,
                as_of=T2,windows=WINDOWS,settings=SETTINGS)
        r=self.evaluate()
        self.assertEqual(r["observation_status"],"NOT_ADMITTED")
        self.assertFalse(r["population_coverage_established"])
        self.assertFalse(r["semantic_annotation_created"])
        self.assertFalse(r["review_independence_attested"])
