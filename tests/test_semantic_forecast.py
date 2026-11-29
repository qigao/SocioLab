"""Two held-out synthetic origins with separately supplied outcome observations."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from sociolab.events import EventDataset, ingest_records
from sociolab.semantic_llm import _digest
from sociolab.semantic_panel import freeze_semantic_panel, start_semantic_panel, append_semantic_wave
from sociolab import semantic_forecast as sf
from test_semantic_actions import raw
from test_semantic_multilayer import setup, interval
from test_semantic_observations import T1, T2, T3

T4 = "2026-11-28T08:40:00Z"
T5 = "2026-11-28T08:50:00Z"
SOURCE = {"system":"fictional-independent-observer","attribute":"task_completion_level",
    "minimum":0,"maximum":6,"measurement_reference":"fictional:separate-observer"}
ACTORS = ("A","B","C")
OUTCOMES = ((1,2,4),(2,3,1),(3,4,2),(2,5,3),(4,4,2))


def observation(record_id, actor, at, value, *, attribute=None):
    r = raw(record_id,"actor.attribute.observed",
        {"actor":actor,"name":SOURCE["attribute"] if attribute is None else attribute,"value":value},at)
    r["source"]["system"] = SOURCE["system"]
    return r


def batch(wave):
    return [observation(f"out-{wave}-{a}",a,3+2*wave,v)
        for a,v in zip(ACTORS,OUTCOMES[wave])]


def rehash(value, field):
    value[field] = _digest({k:v for k,v in value.items() if k!=field})


class SemanticForecastTests(unittest.TestCase):
    def setUp(self):
        self.dataset,self.store,_ = setup()
        self.schedule = [{"wave_id":f"w{i+1}","start":1+2*i,"end":3+2*i,"as_of":t}
            for i,t in enumerate((T1,T2,T3,T4,T5))]
        self.settings = {"actors":list(ACTORS),"actions":["support","insult"],
            "population":"team","roles":[],"affiliation_projection":"count",
            "max_pairs":10,"seed":0,"resolution":1.0,"max_nodes":10,"max_edges":20}
        self.panel_plan = freeze_semantic_panel(self.dataset,self.store,registered_at=T1,
            schedule=self.schedule,settings=self.settings)
        empty = EventDataset.from_mapping({"schema":"sociolab.events.v1",
            "dataset_id":"independent-outcomes","origin":"synthetic","source_revision":"1",
            "clock":self.dataset.clock,"records":[]})
        self.outcomes = ingest_records(empty,[raw("entity-"+a,"entity.observed",
            {"entity_id":a,"entity_type":"person"},0) for a in ACTORS]+batch(0),received_at=T1)
        self.plan = self.freeze()
        self.first = append_semantic_wave(self.dataset,self.store,self.panel_plan,
            start_semantic_panel(self.dataset,self.store,self.panel_plan),wave_id="w1",activity_links=None)

    def freeze(self, **kwargs):
        return sf.freeze_semantic_forecast_plan(self.dataset,self.store,self.panel_plan,self.outcomes,
            **{**{"outcome_source":SOURCE,"action":"support","initial_history_waves":3},**kwargs})

    def history(self, *, incomplete=False):
        additions = [
            raw("attendance-A-later","participation.observed",
                {"actor":"A","activity":"workshop","role":"participant","status":"attended"},4),
            raw("attendance-B","participation.observed",
                {"actor":"B","activity":"workshop","role":"participant","status":"attended"},4)]
        if incomplete:
            coverage = interval(raw("coverage-partial","coverage.observed",
                {"population":"team","layer":"participation","actors":list(ACTORS),"status":"partial"},0),0,10)
            coverage.update(fact_id="coverage",supersedes="coverage")
            additions.append(coverage)
        dataset = ingest_records(self.dataset,additions,received_at=T2)
        second = append_semantic_wave(dataset,self.store,self.panel_plan,self.first,
            wave_id="w2",activity_links=None)
        third = append_semantic_wave(dataset,self.store,self.panel_plan,second,
            wave_id="w3",activity_links=None)
        outcomes = ingest_records(self.outcomes,batch(1),received_at=T2)
        outcomes = ingest_records(outcomes,batch(2),received_at=T3)
        return dataset,third,outcomes

    def issue(self,dataset,panel,outcomes,fold="w4"):
        return sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,outcomes,self.plan,fold_id=fold)

    def score(self,dataset,panel,outcomes,forecast,cutoff=None):
        return sf.score_semantic_forecast(dataset,self.store,self.panel_plan,panel,outcomes,
            self.plan,forecast,target_cutoff=len(outcomes.records) if cutoff is None else cutoff)

    def test_two_origin_actual_ols_and_aggregate(self):
        dataset,panel,outcomes = self.history()
        first = self.issue(dataset,panel,outcomes)
        self.assertEqual(first["input"]["training_row_count"],6)
        self.assertEqual(first["models"]["persistence"]["raw_predictions"],[3.0,4.0,2.0])
        self.assertTrue(all(m["status"]=="OK" for m in first["models"].values()))
        self.assertEqual(first["models"]["language_network_ols"]["rank"],4)
        target4 = ingest_records(outcomes,batch(3),received_at=T4)
        saved_cutoff = len(target4.records)
        with patch("numpy.linalg.lstsq",side_effect=AssertionError("scoring must not fit")):
            score4 = self.score(dataset,panel,target4,first)
        fourth = append_semantic_wave(dataset,self.store,self.panel_plan,panel,
            wave_id="w4",activity_links=None)
        second = self.issue(dataset,fourth,target4,fold="w5")
        target5 = ingest_records(target4,batch(4),received_at=T5)
        manifest = [{"panel":panel,"forecast":first,"target_cutoff":saved_cutoff},
                    {"panel":fourth,"forecast":second,"target_cutoff":len(target5.records)}]
        with patch("numpy.linalg.lstsq",side_effect=AssertionError("evaluation must not fit")):
            report = sf.evaluate_semantic_forecasts(dataset,self.store,self.panel_plan,target5,self.plan,manifest)
        self.assertEqual(report["scores"][0],score4)
        self.assertEqual(report["actor_forecast_count"],6)
        self.assertTrue(all(m["status"]=="OK" for m in report["models"].values()))
        self.assertTrue(all(m["n_evaluated"]==6 for m in report["models"].values()))
        self.assertAlmostEqual(report["models"]["persistence"]["metrics"]["clipped"]["mae"],7/6)
        self.assertFalse(report["empirical_accuracy_established"])
        self.assertFalse(report["causal_effect_identified"])
        print("SEMANTIC_FORECAST_EVALUATION_JSON="+json.dumps(report,sort_keys=True),flush=True)
        self.assertEqual(report,sf.evaluate_semantic_forecasts(dataset,self.store,self.panel_plan,target5,self.plan,manifest))
        with self.assertRaisesRegex(ValueError,"all planned"):
            sf.evaluate_semantic_forecasts(dataset,self.store,self.panel_plan,target5,self.plan,manifest[:1])
        with self.assertRaisesRegex(ValueError,"frozen order"):
            sf.evaluate_semantic_forecasts(dataset,self.store,self.panel_plan,target5,self.plan,manifest[::-1])

    def test_unknown_network_feature_is_not_zero_or_fallback(self):
        dataset,panel,outcomes = self.history(incomplete=True)
        forecast = self.issue(dataset,panel,outcomes)
        self.assertEqual(forecast["models"]["own_lag_ols"]["status"],"OK")
        self.assertEqual(forecast["models"]["language_ols"]["status"],"OK")
        m = forecast["models"]["language_network_ols"]
        self.assertEqual(m["reason"],"missing_required_feature")
        self.assertIsNone(m["raw_predictions"])
        target = ingest_records(outcomes,batch(3),received_at=T4)
        score = self.score(dataset,panel,target,forecast)
        self.assertEqual(score["models"]["language_network_ols"]["n_evaluated"],0)
        self.assertIsNone(score["models"]["language_network_ols"]["clipped"])

        # No cooperation coverage has been declared in this fixture.
        # The requested source models are unavailable, not a zero feature
        # or an automatic substitution by the simpler model.
        source_feature={"layer":"cooperation","state_directions":{"cooperation":True,"trust":False}}
        plan=self.freeze(source_feature=source_feature)
        forecast=sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,outcomes,
            plan,fold_id="w4")
        self.assertIsNotNone(forecast["input"]["aligned_source_result_hash"])
        for name in ("source_ols","language_network_source_ols"):
            self.assertEqual(forecast["models"][name]["reason"],"missing_required_feature")
            self.assertIsNone(forecast["models"][name]["raw_predictions"])
        self.assertEqual(forecast["models"]["persistence"]["status"],"OK")
        with patch("numpy.linalg.lstsq",side_effect=AssertionError("scoring must not fit")):
            scored=sf.score_semantic_forecast(dataset,self.store,self.panel_plan,panel,target,
                plan,forecast,target_cutoff=len(target.records))
        self.assertEqual(scored["models"]["source_ols"]["n_evaluated"],0)
        self.assertIsNone(scored["models"]["source_ols"]["clipped"])
        forged=deepcopy(forecast)
        forged["input"]["aligned_source_result_hash"]="sha256:"+"0"*64
        rehash(forged,"forecast_hash")
        with self.assertRaisesRegex(ValueError,"input does not replay"):
            sf.score_semantic_forecast(dataset,self.store,self.panel_plan,panel,target,
                plan,forged,target_cutoff=len(target.records))
        with self.assertRaisesRegex(ValueError,"source layer"):
            self.freeze(source_feature={**source_feature,"layer":"unregistered"})
        with self.assertRaisesRegex(ValueError,"direction"):
            self.freeze(source_feature={**source_feature,"state_directions":{"cooperation":True}})

    def test_missing_and_ambiguous_behavior_are_rejected(self):
        dataset,panel,outcomes = self.history()
        missing = ingest_records(outcomes,[{**observation("withdraw","C",7,2),
            "fact_id":"out-2-C","operation":"retract","supersedes":"out-2-C","payload":None}],
            received_at=T3)
        with self.assertRaisesRegex(ValueError,"exactly one"):
            self.issue(dataset,panel,missing)
        dup = ingest_records(outcomes,[observation("duplicate","A",7,3)],received_at=T3)
        with self.assertRaisesRegex(ValueError,"exactly one"):
            self.issue(dataset,panel,dup)

    def test_raw_target_or_later_assertion_even_if_retracted_rejected(self):
        dataset,panel,outcomes = self.history()
        early = observation("early-target","A",9,5)
        withdrawal = {**early,"record_id":"early-withdraw","operation":"retract",
            "supersedes":"early-target","payload":None}
        withdrawal["source"]={**early["source"],"record_id":"early-withdraw","revision":"2"}
        contaminated = ingest_records(outcomes,[early,withdrawal],received_at=T3)
        with self.assertRaisesRegex(ValueError,"target-or-later assertion"):
            self.issue(dataset,panel,contaminated)

    def test_future_receipt_and_already_received_target_rejected(self):
        dataset,panel,outcomes = self.history()
        later = ingest_records(outcomes,batch(3),received_at=T4)
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.issue(dataset,panel,later)
        forecast = self.issue(dataset,panel,outcomes)
        backdated = ingest_records(outcomes,batch(3),received_at=T3)
        with self.assertRaisesRegex(ValueError,"receipt timestamp must follow"):
            self.score(dataset,panel,backdated,forecast)
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.score(dataset,panel,ingest_records(outcomes,batch(3),received_at=T5),forecast)

    def test_renamed_target_fact_ancestry_rejected(self):
        dataset,panel,outcomes = self.history()
        pre = observation("old-fact","A",7,2,attribute="unrelated")
        known = ingest_records(outcomes,[pre],received_at=T3)
        forecast = self.issue(dataset,panel,known)
        revised = observation("target-revision","A",9,2)
        revised.update(fact_id="old-fact",supersedes="old-fact")
        revised["source"]["revision"]="2"
        target = ingest_records(known,[revised,*batch(3)[1:]],received_at=T4)
        with self.assertRaisesRegex(ValueError,"first received"):
            self.score(dataset,panel,target,forecast)

    def test_target_correction_preserves_selected_scoring_version(self):
        dataset,panel,outcomes = self.history()
        forecast = self.issue(dataset,panel,outcomes)
        original = ingest_records(outcomes,batch(3),received_at=T4)
        score = self.score(dataset,panel,original,forecast)
        correction = observation("corrected-target","A",9,4)
        correction.update(fact_id="out-3-A",supersedes="out-3-A")
        correction["source"]["revision"]="2"
        changed = ingest_records(original,[correction],received_at=T4)
        self.assertEqual(score,self.score(dataset,panel,changed,forecast,len(original.records)))
        self.assertNotEqual(score["target_evidence_hash"],self.score(dataset,panel,changed,forecast)["target_evidence_hash"])
        self.assertEqual(score["forecast_hash"],forecast["forecast_hash"])

    def test_forecast_scope_and_plan_binding(self):
        for kwargs in ({"action":"threat"},{"initial_history_waves":2},{"initial_history_waves":4},
                       {"outcome_source":{**SOURCE,"maximum":True}}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                self.freeze(**kwargs)
        with self.assertRaisesRegex(ValueError,"separate synthetic"):
            sf.freeze_semantic_forecast_plan(self.dataset,self.store,self.panel_plan,self.dataset,
                outcome_source=SOURCE,action="support",initial_history_waves=3)
        forged = deepcopy(self.plan)
        forged["registration_outcome_prefix_hash"]="unrelated"
        rehash(forged,"plan_hash")
        dataset,panel,outcomes=self.history()
        with self.assertRaisesRegex(ValueError,"plan does not replay"):
            sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,outcomes,forged,fold_id="w4")

    def test_rehashed_prediction_tampering_and_future_panel_fail(self):
        dataset,panel,outcomes=self.history()
        forecast=self.issue(dataset,panel,outcomes)
        target=ingest_records(outcomes,batch(3),received_at=T4)
        forged=deepcopy(forecast)
        forged["models"]["own_lag_ols"]["raw_predictions"][0]+=1
        rehash(forged,"forecast_hash")
        with self.assertRaisesRegex(ValueError,"saved predictions"):
            self.score(dataset,panel,target,forged)
        later=append_semantic_wave(dataset,self.store,self.panel_plan,panel,wave_id="w4",activity_links=None)
        with self.assertRaisesRegex(ValueError,"exact issued history"):
            self.score(dataset,later,target,forecast)

    def test_rank_deficient_design_is_visible(self):
        dataset,panel,outcomes=self.history()
        # Keep the same labels but select an action with no historical expressions.
        plan=sf.freeze_semantic_forecast_plan(self.dataset,self.store,self.panel_plan,self.outcomes,
            outcome_source=SOURCE,action="insult",initial_history_waves=3)
        forecast=sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,outcomes,plan,fold_id="w4")
        self.assertEqual(forecast["models"]["own_lag_ols"]["status"],"OK")
        self.assertEqual(forecast["models"]["language_ols"]["reason"],"rank_deficient_training_design")
        self.assertIsNone(forecast["models"]["language_ols"]["clipped_predictions"])

    def test_partial_model_coverage_does_not_publish_favorable_fold_average(self):
        dataset,panel,outcomes=self.history()
        first=self.issue(dataset,panel,outcomes)
        self.assertEqual(first["models"]["language_network_ols"]["status"],"OK")
        target4=ingest_records(outcomes,batch(3),received_at=T4)
        coverage=interval(raw("later-partial","coverage.observed",
            {"population":"team","layer":"participation","actors":list(ACTORS),"status":"partial"},0),0,10)
        coverage.update(fact_id="coverage",supersedes="coverage")
        later=ingest_records(dataset,[coverage],received_at=T4)
        fourth=append_semantic_wave(later,self.store,self.panel_plan,panel,wave_id="w4",activity_links=None)
        second=self.issue(later,fourth,target4,fold="w5")
        self.assertEqual(second["models"]["language_network_ols"]["reason"],"missing_required_feature")
        final=ingest_records(target4,batch(4),received_at=T5)
        report=sf.evaluate_semantic_forecasts(later,self.store,self.panel_plan,final,self.plan,[
            {"panel":panel,"forecast":first,"target_cutoff":len(target4.records)},
            {"panel":fourth,"forecast":second,"target_cutoff":len(final.records)}])
        m=report["models"]["language_network_ols"]
        self.assertEqual((m["n_evaluated"],m["n_planned"]),(3,6))
        self.assertEqual(m["unavailable_folds"],["w5"])
        self.assertIsNone(m["metrics"])
        self.assertIsNone(report["clipped_pooled_mae_differences"]["language_network_ols_minus_own_lag_ols"])

    def test_individually_valid_but_rewritten_feature_history_rejected_across_folds(self):
        from sociolab.semantic_multilayer import freeze_activity_links
        from sociolab.semantic_observations import project_reviewed_expressions
        from test_semantic_observations import AUTHORITY
        dataset,panel,outcomes=self.history()
        first=self.issue(dataset,panel,outcomes)
        projection=project_reviewed_expressions(self.dataset,self.store,
            journal_cutoff=len(self.dataset.records),observation_cutoff=1,start=1,end=3)
        event,=projection["events"]
        links=freeze_activity_links(self.dataset,self.store,
            journal_cutoff=len(self.dataset.records),observation_cutoff=1,as_of=T1,
            start=1,end=3,authority=AUTHORITY,links=[{"event_id":event["event_id"],
            "activity_record_id":"workshop-desc","evidence_ref":"fictional:alternative-context"}])
        alternate=append_semantic_wave(self.dataset,self.store,self.panel_plan,
            start_semantic_panel(self.dataset,self.store,self.panel_plan),
            wave_id="w1",activity_links=links)
        for wave in ("w2","w3","w4"):
            alternate=append_semantic_wave(dataset,self.store,self.panel_plan,alternate,
                wave_id=wave,activity_links=None)
        target4=ingest_records(outcomes,batch(3),received_at=T4)
        second=self.issue(dataset,alternate,target4,fold="w5")
        final=ingest_records(target4,batch(4),received_at=T5)
        with self.assertRaisesRegex(ValueError,"issued feature history changed"):
            sf.evaluate_semantic_forecasts(dataset,self.store,self.panel_plan,final,self.plan,[
                {"panel":panel,"forecast":first,"target_cutoff":len(target4.records)},
                {"panel":alternate,"forecast":second,"target_cutoff":len(final.records)}])


    def test_regularized_same_columns_rank_deficiency_and_no_refit(self):
        from sklearn.linear_model import Ridge,Lasso,ElasticNet
        from sklearn.preprocessing import StandardScaler
        import numpy as np
        algorithms=["elastic_net","ridge","lasso"]
        # Insult has zero selected expression counts in this fixture, so
        # the full OLS design is rank deficient. Regularization is explicit,
        # not a fallback for that model.
        plan=self.freeze(action="insult",candidate_algorithms=algorithms)
        self.assertEqual(plan["candidate_algorithms"],["ridge","lasso","elastic_net"])
        dataset,panel,outcomes=self.history()
        forecast=sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,
            outcomes,plan,fold_id="w4")
        base="language_network_ols"
        self.assertEqual(forecast["models"][base]["reason"],"rank_deficient_training_design")
        # Independent direct upstream pipeline on the hand-specified fixture.
        # Wave 1: no insults, no coattendance; wave 2: A and B attend together.
        x=np.array([[1,0,0],[2,0,0],[4,0,0],[2,0,1],[3,0,1],[1,0,0]],dtype=float)
        y=np.array([2,3,1,3,4,2],dtype=float)
        last=np.array([[3,0,0],[4,0,0],[2,0,0]],dtype=float)
        scaler=StandardScaler().fit(x)
        classes={"sklearn.linear_model.Ridge":Ridge,"sklearn.linear_model.Lasso":Lasso,
            "sklearn.linear_model.ElasticNet":ElasticNet}
        for name,spec in plan["candidate_models"].items():
            self.assertEqual(spec["baseline"],base)
            self.assertEqual(plan["model_features"][name],plan["model_features"][base])
            self.assertEqual(forecast["input"]["training_feature_hashes"][name],
                forecast["input"]["training_feature_hashes"][base])
            self.assertEqual(forecast["input"]["forecast_feature_hashes"][name],
                forecast["input"]["forecast_feature_hashes"][base])
            model=forecast["models"][name]
            self.assertEqual(model["status"],"OK")
            direct=classes[spec["algorithm"]](**spec["parameters"]).fit(scaler.transform(x),y)
            np.testing.assert_allclose(model["raw_predictions"],direct.predict(scaler.transform(last)),
                rtol=0,atol=1e-10)
        target=ingest_records(outcomes,batch(3),received_at=T4)
        with (patch.object(Ridge,"fit",side_effect=AssertionError("scoring must not fit")),
                patch.object(Lasso,"fit",side_effect=AssertionError("scoring must not fit")),
                patch.object(ElasticNet,"fit",side_effect=AssertionError("scoring must not fit")),
                patch.object(StandardScaler,"fit",side_effect=AssertionError("scoring must not fit"))):
            score=sf.score_semantic_forecast(dataset,self.store,self.panel_plan,panel,target,
                plan,forecast,target_cutoff=len(target.records))
        self.assertTrue(all(score["models"][name]["n_evaluated"]==3 for name in plan["candidate_models"]))
        forged=deepcopy(forecast)
        name=next(iter(plan["candidate_models"]))
        forged["models"][name]["raw_predictions"][0]+=1
        rehash(forged,"forecast_hash")
        with self.assertRaisesRegex(ValueError,"saved predictions"):
            sf.score_semantic_forecast(dataset,self.store,self.panel_plan,panel,target,
                plan,forged,target_cutoff=len(target.records))
        dataset,panel,outcomes=self.history(incomplete=True)
        unavailable=sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,
            outcomes,plan,fold_id="w4")
        for name in plan["candidate_models"]:
            self.assertEqual(unavailable["models"][name]["reason"],"missing_required_feature")
            self.assertIsNone(unavailable["models"][name]["raw_predictions"])
        for bad in (["ridge","ridge"],["unregistered_algorithm"],"ridge"):
            with self.assertRaisesRegex(ValueError,"registered candidate"):
                self.freeze(candidate_algorithms=bad)


    def test_numeric_nonlinear_candidates_upstream_parity_and_interaction(self):
        from sklearn.ensemble import GradientBoostingRegressor,RandomForestRegressor
        import numpy as np
        import json
        plan=self.freeze(action="insult",candidate_algorithms=["random_forest","gradient_boosting"])
        self.assertEqual(plan["candidate_algorithms"],["gradient_boosting","random_forest"])
        dataset,panel,outcomes=self.history()
        forecast=sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,
            outcomes,plan,fold_id="w4")
        base="language_network_ols"
        self.assertEqual(forecast["models"][base]["reason"],"rank_deficient_training_design")
        x=np.array([[1,0,0],[2,0,0],[4,0,0],[2,0,1],[3,0,1],[1,0,0]],dtype=float)
        y=np.array([2,3,1,3,4,2],dtype=float)
        last=np.array([[3,0,0],[4,0,0],[2,0,0]],dtype=float)
        classes={"sklearn.ensemble.GradientBoostingRegressor":GradientBoostingRegressor,
            "sklearn.ensemble.RandomForestRegressor":RandomForestRegressor}
        # Numeric JSON round-trip, not pickle or a serialized executable model.
        saved=json.loads(json.dumps(forecast))
        self.assertEqual(saved,forecast)
        for name,spec in plan["candidate_models"].items():
            self.assertEqual(spec["baseline"],base)
            self.assertEqual(plan["model_features"][name],plan["model_features"][base])
            self.assertEqual(forecast["input"]["training_feature_hashes"][name],
                forecast["input"]["training_feature_hashes"][base])
            self.assertEqual(forecast["input"]["forecast_feature_hashes"][name],
                forecast["input"]["forecast_feature_hashes"][base])
            model=saved["models"][name]
            self.assertEqual(model["status"],"OK")
            self.assertIsNone(model["coefficients"])
            self.assertEqual(len(model["tree_ensemble"]["trees"]),32)
            self.assertTrue(all(len(tree)<=15 for tree in model["tree_ensemble"]["trees"]))
            upstream=classes[spec["algorithm"]](**spec["parameters"]).fit(x,y)
            np.testing.assert_allclose(model["raw_predictions"],upstream.predict(last),
                rtol=0,atol=1e-10)
        target=ingest_records(outcomes,batch(3),received_at=T4)
        with (patch.object(GradientBoostingRegressor,"fit",side_effect=AssertionError("scoring must not fit")),
                patch.object(RandomForestRegressor,"fit",side_effect=AssertionError("scoring must not fit")),
                patch.object(GradientBoostingRegressor,"predict",side_effect=AssertionError("numeric replay must not load estimator")),
                patch.object(RandomForestRegressor,"predict",side_effect=AssertionError("numeric replay must not load estimator"))):
            scored=sf.score_semantic_forecast(dataset,self.store,self.panel_plan,panel,target,
                plan,saved,target_cutoff=len(target.records))
        self.assertTrue(all(scored["models"][name]["n_evaluated"]==3 for name in plan["candidate_models"]))
        name=next(iter(plan["candidate_models"]))
        for alteration in ("prediction","cycle","unreachable","feature","ensemble_size","initial"):
            forged=deepcopy(saved)
            model=forged["models"][name]
            artifact=model["tree_ensemble"]
            if alteration=="prediction":
                model["raw_predictions"][0]+=1
            elif alteration=="cycle":
                artifact["trees"][0]=[[0,1,0,0.5,None],[None,None,None,None,1.0]]
            elif alteration=="unreachable":
                artifact["trees"][0]=[[None,None,None,None,1.0],[None,None,None,None,2.0]]
            elif alteration=="feature":
                artifact["trees"][0]=[[1,2,99,0.5,None],[None,None,None,None,1.0],[None,None,None,None,2.0]]
            elif alteration=="ensemble_size":
                artifact["trees"].pop()
            else:
                artifact["initial"]+=1
            rehash(forged,"forecast_hash")
            with self.subTest(alteration=alteration),self.assertRaisesRegex(ValueError,"saved predictions|numeric tree"):
                sf.score_semantic_forecast(dataset,self.store,self.panel_plan,panel,target,
                    plan,forged,target_cutoff=len(target.records))
        dataset,panel,outcomes=self.history(incomplete=True)
        unavailable=sf.issue_semantic_forecast(dataset,self.store,self.panel_plan,panel,
            outcomes,plan,fold_id="w4")
        for name in plan["candidate_models"]:
            self.assertEqual(unavailable["models"][name]["reason"],"missing_required_feature")
            self.assertIsNone(unavailable["models"][name]["tree_ensemble"])
        # Independent nonlinear interaction control: balanced binary factorial
        # training rows, held-out factorial rows and a predeclared AND law.
        # This checks interpolation capacity, not extrapolation or human data.
        design=[[1.0,a,b] for a,b in ((0,0),(0,1),(1,0),(1,1))]
        train=design*16
        labels=np.asarray([1+4*a*b for _,a,b in train],dtype=np.float64)
        truth=np.asarray([1+4*a*b for _,a,b in design],dtype=np.float64)
        linear=sf._fit({"ols":train},{"ols":design},labels,SOURCE,"ols")
        linear_mae=float(np.mean(np.abs(np.asarray(linear["raw_predictions"])-truth)))
        self.assertAlmostEqual(linear_mae,1.0)
        for name,spec in plan["candidate_models"].items():
            nonlinear=sf._fit_candidate(train,design,labels,SOURCE,spec)
            error=float(np.mean(np.abs(np.asarray(nonlinear["raw_predictions"])-truth)))
            self.assertLess(error,0.5)
            print("SEMANTIC_NONLINEAR_INTERACTION_CONTROL_JSON="+json.dumps({
                "algorithm":spec["algorithm"],"linear_mae":linear_mae,"nonlinear_mae":error,
                "training_rows":len(train),"held_out_rows":len(design),
                "qualification":"DESIGNED_FACTORIAL_INTERPOLATION_ONLY"},sort_keys=True),flush=True)
