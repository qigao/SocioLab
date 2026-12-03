"""Actual NumPy retrospective sensitivity controls with authored review alternatives."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import json
import unittest

from sociolab import semantic_forecast_sensitivity as fs
from sociolab import semantic_sensitivity as sn
from sociolab import semantic_study as ss
from sociolab.events import EventDataset, ingest_records
from sociolab.semantic_llm import _digest
from test_semantic_admission import audit_args, decision
from test_semantic_actions import raw
from test_semantic_observations import bind_args, content_payload
from test_semantic_study import case, freeze, METHODS
from test_semantic_sensitivity import ACTORS, PEOPLE, TOPICS, SETTINGS, make_action

SOURCE={"system":"fictional-sensitivity-outcomes","attribute":"constructed_level",
    "minimum":0,"maximum":99,"measurement_reference":"synthetic:fixed-expression-law"}
TOPIC_A=({"A","C"},{"B","D"},{"A","B"},{"C","D"},set())
NETWORK_A=({"A","B"},{"B","C","D"},{"A","D"},{"B","C"},set())
TOPIC_B=({"A","B"},{"B","C"},{"A","D"},{"A","C"},set())
NETWORK_B=({"B","D"},{"A","C"},{"B","D"},{"A","C"},set())
WINDOWS=[{"wave_id":f"w{i+1}","start":4*i,"end":4*(i+1)} for i in range(5)]
EPOCH=datetime(2026,11,29,8,tzinfo=timezone.utc)


def utc(minutes):
    return (EPOCH+timedelta(minutes=minutes)).isoformat().replace("+00:00","Z")


def empty(dataset_id):
    return EventDataset.from_mapping({"schema":"sociolab.events.v1","dataset_id":dataset_id,
        "origin":"synthetic","source_revision":"1","clock":{"kind":"ticks","run_id":"forecast-sensitivity"},
        "records":[]})


def make_feature_study(*, missing_wave=None):
    # For each window create two distinct utterances for each actor. Two
    # intact authored reviews independently choose direct or no-action.
    batch=[raw("entity-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"},0) for a in ACTORS]
    messages=[]
    for i,slot in enumerate(WINDOWS):
        for actor in ACTORS:
            other=ACTORS[(ACTORS.index(actor)+1)%len(ACTORS)]
            for kind in ("topic","network"):
                cid=f"{i}-{actor}-{kind}"
                text=(f"第{i+1}次讨论，{actor}对甲方案表示意见。" if kind=="topic"
                      else f"第{i+1}次交流，{actor}对{other}的处理表示意见。")
                at=slot["start"]+1
                iid,rid="i-"+cid,"c-"+cid
                batch.extend([raw(iid,"interaction.observed",
                    {"actor":actor,"target":other,"action":"utterance","topic":"meeting"},at),
                    raw(rid,"content.observed",content_payload(iid,text.encode()),at)])
                messages.append((i,kind,cid,actor,other,text,iid,rid))
    dataset=ingest_records(empty("sensitivity-features"),batch,received_at=utc(0))
    dev=audit_args(prior="开发用的另一段讨论。",target="先检查记录。",case_id="forecast-sensitivity-dev")
    cases=[case(dev,"development","development")]
    references=[{},{}]
    no=decision([],"NO_IN_SCOPE_ACTION")
    for i,kind,cid,actor,other,text,iid,rid in messages:
        args=bind_args(dataset,{rid:text.encode()},PEOPLE,TOPICS,rid,[],[iid],"session-"+cid)
        row=case(args,cid)
        row["source_group"]="forecast-sensitivity-single-synthetic-network"
        row["topic_families"]={"alpha":"forecast-sensitivity-alpha-family"}
        cases.append(row)
        candidate=make_action(actor,"T1" if kind=="topic" else "A"+str(ACTORS.index(other)+1),
            text,topic="T1" if kind=="topic" else "NONE")
        pools=(TOPIC_A,TOPIC_B) if kind=="topic" else (NETWORK_A,NETWORK_B)
        for j,pool in enumerate(pools):
            references[j][cid]=(decision([],"UNRESOLVED") if missing_wave==i and j==0
                else decision([candidate]) if actor in pool[i] else no)
    study=freeze(cases)
    bundles=[]
    for method,refs in zip(METHODS,references):
        packet=ss.build_review_packet(cases,study,reviewer_id=method["id"])
        bundles.append(ss.seal_review_bundle(cases,study,packet,
            [{"case_id":cid,"decision":d} for cid,d in refs.items()]))
    plan=sn.freeze_review_sensitivity(dataset,cases,study,bundles,as_of=utc(100),
        windows=WINDOWS,settings=SETTINGS)
    return dataset,cases,study,bundles,plan


def outcome_inputs():
    values=[[1,2,4,5]]
    for i in range(4):
        values.append([v+1+2*int(a in TOPIC_A[i])+int(a in NETWORK_A[i])
            for a,v in zip(ACTORS,values[-1])])
    dataset=ingest_records(empty("sensitivity-outcomes"),
        [raw("person-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"},0) for a in ACTORS],
        received_at=utc(0))
    prefixes,slots=[],[]
    for i,slot in enumerate(WINDOWS):
        batch=[]
        for a,v in zip(ACTORS,values[i]):
            row=raw(f"y-{i}-{a}","actor.attribute.observed",
                {"actor":a,"name":SOURCE["attribute"],"value":v},slot["end"])
            row["source"]["system"]=SOURCE["system"]
            batch.append(row)
        when=utc(10*(i+1))
        dataset=ingest_records(dataset,batch,received_at=when)
        prefixes.append(dataset)
        slots.append({"wave_id":slot["wave_id"],"as_of":when,"outcome_cutoff":len(dataset.records)})
    return prefixes,slots


class ForecastSensitivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.feature=make_feature_study()
        cls.prefixes,cls.slots=outcome_inputs()
        cls.plan=fs.freeze_review_forecast(*cls.feature,cls.prefixes[2],outcome_source=SOURCE,
            action="support",initial_history_waves=3,outcome_schedule=cls.slots)
        cls.result=fs.evaluate_review_forecasts(*cls.feature,cls.prefixes[-1],cls.plan)

    def freeze(self,**changes):
        return fs.freeze_review_forecast(*self.feature,self.prefixes[2],**{
            **{"outcome_source":SOURCE,"action":"support","initial_history_waves":3,
               "outcome_schedule":self.slots},**changes})

    def evaluate(self,plan=None,outcomes=None):
        return fs.evaluate_review_forecasts(*self.feature,self.prefixes[-1] if outcomes is None else outcomes,
            self.plan if plan is None else plan)

    def test_actual_two_fold_known_law_and_robustness_reversal(self):
        result=self.result
        self.assertEqual(result["fold_count"],2)
        self.assertEqual(result["actor_forecast_count"],8)
        name="language_expression_network_ols"
        a,b=(result["models"][s][name] for s in sn.SCENARIOS)
        self.assertEqual(a["n_evaluated"],8)
        self.assertEqual(b["n_evaluated"],8)
        self.assertAlmostEqual(a["metrics"]["clipped"]["mae"],0,places=8)
        self.assertGreater(b["metrics"]["clipped"]["mae"],1.0)
        for fold in result["folds"]:
            for got,expected in zip(fold["scenarios"]["review_a"][name]["coefficients"],[1,1,2,1]):
                self.assertAlmostEqual(got,expected,places=8)
        relative=result["paired"][name]["relative_to_own"]
        self.assertEqual(relative["directions"],{"review_a":"BETTER_THAN_OWN","review_b":"WORSE_THAN_OWN"})
        self.assertFalse(relative["same_direction"])
        self.assertGreater(result["paired"][name]["clipped_prediction_difference"]["changed_actor_forecast_count"],0)
        print("REVIEW_FORECAST_SENSITIVITY_JSON="+json.dumps(result,sort_keys=True),flush=True)

    def test_matched_baselines_and_outcome_evidence(self):
        for fold in self.result["folds"]:
            for name in fs.BASELINES:
                self.assertEqual(fold["scenarios"]["review_a"][name],fold["scenarios"]["review_b"][name])
                self.assertEqual(fold["paired"][name]["clipped_prediction_difference"]["changed_actor_count"],0)
            self.assertTrue(fold["history_outcome_evidence_hash"].startswith("sha256:"))
            self.assertTrue(fold["target_evidence_hash"].startswith("sha256:"))
            self.assertNotEqual(fold["history_outcome_prefix_hash"],fold["target_prefix_hash"])
        self.assertEqual([r["history_wave_ids"] for r in self.result["folds"]],
            [["w1","w2","w3"],["w1","w2","w3","w4"]])
        self.assertFalse(self.result["feature_availability_at_origin_established"])
        self.assertFalse(self.result["external_issuance_attested"])

    def test_unknown_window_is_not_zero_or_partial_fold_aggregation(self):
        feature=make_feature_study(missing_wave=3)
        plan=fs.freeze_review_forecast(*feature,self.prefixes[2],outcome_source=SOURCE,action="support",
            initial_history_waves=3,outcome_schedule=self.slots)
        r=fs.evaluate_review_forecasts(*feature,self.prefixes[-1],plan)
        name="language_expression_network_ols"
        self.assertEqual(r["folds"][0]["scenarios"]["review_a"][name]["status"],"OK")
        self.assertEqual(r["folds"][1]["scenarios"]["review_a"][name]["reason"],"missing_required_feature")
        self.assertEqual(r["models"]["review_a"][name]["n_evaluated"],4)
        self.assertIsNone(r["models"]["review_a"][name]["metrics"])
        self.assertEqual(r["paired"][name]["n_compared"],4)
        self.assertIsNone(r["paired"][name]["clipped_pooled_mae_range"])
        self.assertEqual(r["models"]["review_a"]["own_lag_ols"]["n_evaluated"],8)

    def test_origin_fit_uses_only_supplied_historical_windows(self):
        sensitivity=sn.evaluate_review_sensitivity(*self.feature)
        first=self.result["folds"][0]
        waves=sensitivity["waves"][:3]
        values=[dict(zip(ACTORS,v)) for v in ([1,2,4,5],[5,4,7,6],[6,8,9,10])]
        fit,bindings,label_hash,n=fs._fit_scenarios(waves,ACTORS,"support",values,SOURCE)
        self.assertEqual(first["scenario_feature_bindings"],bindings)
        self.assertEqual(first["label_hash"],label_hash)
        self.assertEqual(n,8)
        self.assertEqual(fit["review_a"]["language_expression_network_ols"]["rank"],4)

    def test_rank_deficient_one_alternative_does_not_create_pair(self):
        sensitivity=sn.evaluate_review_sensitivity(*self.feature)
        waves=deepcopy(sensitivity["waves"][:3])
        # Remove only one alternative's expression-network column. This
        # tests the fit boundary, not an accepted modification of a plan.
        for wave in waves:
            frame=wave["scenarios"]["review_b"]
            frame["expression"]["edges"]=[e for e in frame["expression"]["edges"]
                if e["layer"]!="PERSON_PERSON"]
        labels=[dict(zip(ACTORS,v)) for v in ([1,2,4,5],[5,4,7,6],[6,8,9,10])]
        fits,_,_,_=fs._fit_scenarios(waves,ACTORS,"support",labels,SOURCE)
        name="language_expression_network_ols"
        self.assertEqual(fits["review_a"][name]["status"],"OK")
        self.assertEqual(fits["review_b"][name]["reason"],"rank_deficient_training_design")

    def test_schedule_and_exact_initial_prefix_guards(self):
        with self.assertRaisesRegex(ValueError,"first-origin"):
            fs.freeze_review_forecast(*self.feature,self.prefixes[-1],outcome_source=SOURCE,action="support",
                initial_history_waves=3,outcome_schedule=self.slots)
        with self.assertRaisesRegex(ValueError,"at least three"):
            self.freeze(initial_history_waves=2)
        bad=deepcopy(self.slots)
        bad[3]["outcome_cutoff"]=bad[2]["outcome_cutoff"]
        with self.assertRaisesRegex(ValueError,"strictly increase"):
            self.freeze(outcome_schedule=bad)
        with self.assertRaisesRegex(ValueError,"selected by sensitivity"):
            self.freeze(action="threat")
        forged=deepcopy(self.plan)
        forged["initial_outcome_prefix_hash"]="wrong"
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            self.evaluate(forged)

    def test_no_future_outcome_already_in_history(self):
        # Move first target measurement into the first-origin prefix while
        # maintaining an explicit coherent schedule. Raw-stream gate rejects.
        original=self.prefixes[2]
        row=raw("future-fact","actor.attribute.observed",{"actor":"A",
            "name":SOURCE["attribute"],"value":10},WINDOWS[3]["end"])
        row["source"]["system"]=SOURCE["system"]
        contaminated=ingest_records(original,[row],received_at=utc(30))
        slots=deepcopy(self.slots)
        slots[2]["outcome_cutoff"]+=1
        with self.assertRaisesRegex(ValueError,"target-or-later"):
            fs.freeze_review_forecast(*self.feature,contaminated,outcome_source=SOURCE,action="support",
                initial_history_waves=3,outcome_schedule=slots)

    def test_target_backdated_receipt_rejected(self):
        original=self.prefixes[2]
        batch=[]
        for r in self.prefixes[3].records[len(original.records):]:
            row={k:v for k,v in r.items() if k not in ("ingest_seq","recorded_at")}
            batch.append(row)
        backdated=ingest_records(original,batch,received_at=utc(30))
        # Directly exercise the actual target-selection gate with the
        # same exact frozen history prefix and declared target cutoff.
        fold=self.plan["folds"][0]
        history=fs.sf._outcome_context(self.feature[0],backdated,self.plan["actors"],SOURCE,
            fold["history_cutoff"],fold["origin_as_of"],self.feature[-1]["journal_cutoff"])
        with self.assertRaisesRegex(ValueError,"timestamp must follow"):
            fs._target(self.feature[0],backdated,self.plan,fold,history,self.feature[-1]["journal_cutoff"])

    def test_no_future_outcome_versions_after_last_selected_cutoff(self):
        full=self.prefixes[-1]
        old=next(r for r in full.records if r["record_id"]=="y-4-A")
        row={k:v for k,v in old.items() if k not in ("ingest_seq","recorded_at")}
        row.update(record_id="y-4-A-later",supersedes="y-4-A",
            payload={**row["payload"],"value":90},source={**row["source"],"record_id":"y-4-A-later","revision":"2"})
        later=ingest_records(full,[row],received_at=utc(60))
        self.assertEqual(self.result,self.evaluate(outcomes=later))

    def test_no_observation_writes_or_qualification(self):
        r=self.result
        for flag in ("network_mutated","causal_effect_identified","empirical_accuracy_established",
                     "probabilities_assigned","raw_records_exported","individual_predictions_exported"):
            self.assertFalse(r[flag])
        self.assertEqual(r["observation_status"],"NOT_ADMITTED")
        self.assertEqual(r["qualification_status"],"NOT_ESTABLISHED")
        self.assertEqual(r["result_hash"],_digest({k:v for k,v in r.items() if k!="result_hash"}))

    def test_target_fact_ancestry_cannot_be_relabelled_after_origin(self):
        original=self.prefixes[2]
        old=raw("unrelated-prior","actor.attribute.observed",
            {"actor":"A","name":"unrelated","value":1},WINDOWS[2]["end"])
        old["source"]["system"]=SOURCE["system"]
        history=ingest_records(original,[old],received_at=utc(30))
        revised=raw("relabelled-target","actor.attribute.observed",
            {"actor":"A","name":SOURCE["attribute"],"value":10},WINDOWS[3]["end"])
        revised.update(fact_id="unrelated-prior",supersedes="unrelated-prior")
        revised["source"].update(system=SOURCE["system"],revision="2")
        batch=[revised]
        for record in self.prefixes[3].records[len(original.records):]:
            if record["payload"]["actor"]!="A":
                batch.append({k:v for k,v in record.items() if k not in ("ingest_seq","recorded_at")})
        later=ingest_records(history,batch,received_at=utc(40))
        fold={**self.plan["folds"][0],"history_cutoff":len(history.records),"target_cutoff":len(later.records)}
        ctx=fs.sf._outcome_context(self.feature[0],later,self.plan["actors"],SOURCE,
            fold["history_cutoff"],fold["origin_as_of"],self.feature[-1]["journal_cutoff"])
        with self.assertRaisesRegex(ValueError,"first received"):
            fs._target(self.feature[0],later,self.plan,fold,ctx,self.feature[-1]["journal_cutoff"])

    def test_ambiguous_target_measurement_rejected(self):
        full=self.prefixes[3]
        extra=raw("duplicate-target","actor.attribute.observed",
            {"actor":"A","name":SOURCE["attribute"],"value":10},WINDOWS[3]["end"])
        extra["source"]["system"]=SOURCE["system"]
        later=ingest_records(full,[extra],received_at=utc(40))
        fold={**self.plan["folds"][0],"target_cutoff":len(later.records)}
        ctx=fs.sf._outcome_context(self.feature[0],later,self.plan["actors"],SOURCE,
            fold["history_cutoff"],fold["origin_as_of"],self.feature[-1]["journal_cutoff"])
        with self.assertRaisesRegex(ValueError,"exactly one"):
            fs._target(self.feature[0],later,self.plan,fold,ctx,self.feature[-1]["journal_cutoff"])
