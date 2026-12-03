"""Synthetic positive/negative controls; no model fitting or measurement claim about people.

Build real journal/sidecar/panel features once. Generate each outcome stream
from an independently specified arithmetic law, not from extracted features.
The law is intentionally inside the frozen model family: recovery validates
mechanics, not generalization to a social process.
"""
from datetime import datetime, timedelta, timezone
from copy import deepcopy
from pathlib import Path
from random import Random
from statistics import mean, stdev
import subprocess
import sys
from time import monotonic, sleep
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from sociolab.events import EventDataset, ingest_records
from sociolab.semantic_llm import _digest
from sociolab.semantic_observations import SemanticObservationStore
from sociolab.semantic_panel import freeze_semantic_panel, start_semantic_panel, append_semantic_wave
from sociolab.semantic_forecast import (freeze_semantic_forecast_plan, issue_semantic_forecast,
    evaluate_semantic_forecasts, score_semantic_forecast)
from sociolab import observation_protocol as op, observation_store as receipts
from sociolab.forecast_replication import freeze_forecast_replication, evaluate_forecast_replication
from sociolab.observation_alignment import BINDING, CrossStoreAlignmentConsumer
from sociolab.observation_service import call_observation_service
from sociolab import semantic_panel as semantic
from sociolab import semantic_forecast as forecast_core
from sociolab import observation_alignment as alignment
from sociolab.observation_changes import CURSOR
from test_observation_protocol import protocol as observation_protocol, ACTORS as OBS_ACTORS, relation_rows
from test_observation_store import request, stream
from test_semantic_actions import raw, action
from test_semantic_admission import decision
from test_semantic_observations import bind_args, create_model, snapshot, content_payload
from test_semantic_multilayer import interval


ACTORS = ("A", "B", "C", "D")
# Six origin feature waves; the seventh wave is a final outcome only.
SUPPORT = (("A","C"), ("B","D"), ("A","B"), ("C","D"), ("A","D"), ("B","C"))
ATTEND = (("A","B"), ("B","C","D"), ("A","C","D"), ("B","D"), ACTORS, ())
COOPERATE = (("B",),("A","D"),("C",),("A","B","D"),("C","D"),("A","C"))
SOURCE_FEATURE={"layer":"cooperation","state_directions":{"cooperation":True,"trust":False}}
COEFFICIENTS = {"own_only": (0,0), "language_only": (2,0),
                "network_only": (0,1), "joint": (2,1)}
SOURCE = {"system":"fictional-control-outcome","attribute":"constructed_level",
    "minimum":0,"maximum":99,"measurement_reference":"synthetic:known-control-law"}
SETTINGS = {"actors":list(ACTORS),"actions":["support"],"population":"control-team",
    "roles":[],"affiliation_projection":"count","max_pairs":20,"seed":0,
    "resolution":1.0,"max_nodes":20,"max_edges":50}
PEOPLE = {a:"人物"+a for a in ACTORS}
TOPICS = {"alpha":"甲方案"}
TEXT = "我支持甲方案。".encode("utf-8")


def utc(minutes):
    return (datetime(2026,11,28,8,tzinfo=timezone.utc)+timedelta(minutes=minutes)).isoformat().replace("+00:00","Z")


SCHEDULE = [{"wave_id":f"w{i+1}","start":4*i,"end":4*(i+1),"as_of":utc(10*(i+1))}
    for i in range(7)]


def empty(dataset_id):
    return EventDataset.from_mapping({"schema":"sociolab.events.v1","dataset_id":dataset_id,
        "origin":"synthetic","source_revision":"1","clock":{"kind":"ticks","run_id":"control-study"},
        "records":[]})


def initial_feature_journal(dataset_id="control-features"):
    batch = [raw("person-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"},0)
        for a in ACTORS]
    batch += [interval(raw("member-"+a,"membership.observed",
        {"actor":a,"population":"control-team","status":"present"},0),0,28) for a in ACTORS]
    batch.append(interval(raw("coverage","coverage.observed",
        {"population":"control-team","layer":"participation","actors":list(ACTORS),"status":"complete"},0),0,28))
    batch.append(interval(raw("cooperation-coverage","coverage.observed",
        {"population":"control-team","layer":"cooperation","actors":list(ACTORS),"status":"complete"},0),0,28))
    return ingest_records(empty(dataset_id),batch,received_at=utc(0))


def feature_wave(dataset, store, plan, panel, i):
    slot = SCHEDULE[i]
    at, received = slot["start"]+1, slot["as_of"]
    batch, messages = [], []
    for actor in COOPERATE[i]:
        target=ACTORS[(ACTORS.index(actor)+1)%len(ACTORS)]
        batch.append(raw(f"cooperation-{i}-{actor}","relation.observed",
            {"layer":"cooperation","source":actor,"target":target,"directed":True,"strength":1},slot["start"]))
    if ATTEND[i]:
        aid = f"meeting-{i}"
        batch += [raw("entity-"+aid,"entity.observed",{"entity_id":aid,"entity_type":"activity"},at),
            interval(raw("desc-"+aid,"activity.observed",
                {"activity":aid,"activity_type":"meeting","status":"held"},at),slot["start"],slot["end"])]
        batch += [raw("attend-"+aid+"-"+a,"participation.observed",
            {"actor":a,"activity":aid,"role":"participant","status":"attended"},at) for a in ATTEND[i]]
    for a in SUPPORT[i]:
        iid, cid = f"i-{i}-{a}", f"c-{i}-{a}"
        addressee = ACTORS[(ACTORS.index(a)+1)%len(ACTORS)]
        batch += [raw(iid,"interaction.observed",
            {"actor":a,"target":addressee,"action":"utterance","topic":"alpha"},at),
            raw(cid,"content.observed",content_payload(iid,TEXT),at)]
        messages.append((a,iid,cid))
    dataset = ingest_records(dataset,batch,received_at=received)
    for a,iid,cid in messages:
        args = bind_args(dataset,{cid:TEXT},PEOPLE,TOPICS,cid,[],[iid],iid)
        candidate = action(actor=f"A{ACTORS.index(a)+1}")
        candidate["evidence"] = [{"message":"M1","quote":"我支持甲方案"}]
        d = decision([candidate])
        store = snapshot(store,args,create_model(args,d),d,revision_id=iid,received_at=received)
    panel = append_semantic_wave(dataset,store,plan,panel,wave_id=slot["wave_id"],activity_links=None)
    return dataset,store,panel


def expected_features(i,a):
    return int(a in SUPPORT[i]), len(ATTEND[i])-1 if a in ATTEND[i] else 0


def outcome_batch(i,values):
    batch = []
    for a,value in zip(ACTORS,values):
        r = raw(f"out-{i}-{a}","actor.attribute.observed",
            {"actor":a,"name":SOURCE["attribute"],"value":value},SCHEDULE[i]["end"])
        r["source"]["system"] = SOURCE["system"]
        batch.append(r)
    return batch


def expected_next(values,i,language,network):
    return [v+1+language*expected_features(i,a)[0]+network*expected_features(i,a)[1]
        for a,v in zip(ACTORS,values)]


class ForecastControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.initial_dataset = initial_feature_journal()
        cls.initial_store = SemanticObservationStore.empty(cls.initial_dataset)
        cls.panel_plan = freeze_semantic_panel(cls.initial_dataset,cls.initial_store,
            registered_at=utc(0),schedule=SCHEDULE,settings=SETTINGS)
        dataset,store = cls.initial_dataset,cls.initial_store
        panel = start_semantic_panel(dataset,store,cls.panel_plan)
        cls.history = []
        for i in range(6):
            dataset,store,panel = feature_wave(dataset,store,cls.panel_plan,panel,i)
            cls.history.append((dataset,store,panel))

    def test_feature_reconstruction_matches_predeclared_support_and_attendance(self):
        for i,(_,_,panel) in enumerate(self.history):
            wave = panel["waves"][-1]
            self.assertEqual(wave["wave_id"],SCHEDULE[i]["wave_id"])
            for row in wave["features"]["rows"]:
                l,n = expected_features(i,row["actor_id"])
                self.assertEqual(row["expression_actions"]["support"]["person_topic"]["selected_expression_count"],l)
                self.assertEqual(row["attendance"]["coattendance_neighbors"],n)
                self.assertEqual(row["attendance"]["scope"],"COMPLETE_DECLARED_VIEW")
        self.assertEqual(self.history[-1][2]["waves"][:5],self.history[-2][2]["waves"])

    def run_control(self,name,*,source_effect=None):
        language,network = COEFFICIENTS[name]
        outcomes = ingest_records(empty("control-outcomes-"+name),
            [raw("outcome-person-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"},0)
             for a in ACTORS],received_at=utc(0))
        plan = freeze_semantic_forecast_plan(self.initial_dataset,self.initial_store,
            self.panel_plan,outcomes,outcome_source=SOURCE,action="support",initial_history_waves=4,
            source_feature=None if source_effect is None else SOURCE_FEATURE)
        values,manifest,forecasts = [1,2,4,5],[],[]
        for i in range(7):
            if i:
                values = expected_next(values,i-1,language,network)
                if source_effect is not None:
                    values=[v+source_effect*int(a in COOPERATE[i-1]) for a,v in zip(ACTORS,values)]
            self.assertTrue(all(SOURCE["minimum"]<=v<=SOURCE["maximum"] for v in values))
            outcomes = ingest_records(outcomes,outcome_batch(i,values),received_at=SCHEDULE[i]["as_of"])
            if manifest and manifest[-1]["target_cutoff"] is None:
                manifest[-1]["target_cutoff"] = len(outcomes.records)
            if 3<=i<6:
                dataset,store,panel = self.history[i]
                forecast = issue_semantic_forecast(dataset,store,self.panel_plan,panel,outcomes,
                    plan,fold_id=SCHEDULE[i+1]["wave_id"])
                self.assertTrue(all(m["status"]=="OK" for m in forecast["models"].values()))
                self.assertEqual(forecast["models"]["language_network_ols"]["rank"],4)
                # Compare against the known generating law, not a second
                # fitted implementation of OLS or a post-selected threshold.
                full="language_network_ols" if source_effect is None else "language_network_source_ols"
                expected=(1,1,language,network) if source_effect is None else (1,1,language,network,source_effect)
                self.assertEqual(forecast["models"][full]["rank"],len(expected))
                for got,want in zip(forecast["models"][full]["coefficients"],expected):
                    self.assertAlmostEqual(got,want,places=9)
                manifest.append({"panel":panel,"forecast":forecast,"target_cutoff":None})
                forecasts.append(forecast)
        dataset,store,_ = self.history[-1]
        result = evaluate_semantic_forecasts(dataset,store,self.panel_plan,outcomes,plan,manifest)
        self.assertEqual(result["fold_count"],3)
        self.assertEqual(result["actor_forecast_count"],12)
        for m in result["models"].values():
            self.assertEqual(m["n_evaluated"],12)
        full="language_network_ols" if source_effect is None else "language_network_source_ols"
        self.assertAlmostEqual(result["models"][full]["metrics"]["raw"]["mae"],0,places=9)
        self.assertFalse(result["empirical_accuracy_established"])
        summary = {"schema":"sociolab.semantic-forecast-known-law-control.v1",
            "scenario":name if source_effect is None else f"{name}-cooperation-{source_effect}",
            "known_coefficients":[1,1,language,network]+([] if source_effect is None else [source_effect]),
            "measurement_status":"SYNTHETIC_KNOWN_LAW_NOT_INDEPENDENT_EMPIRICAL_EVIDENCE",
            "forecast_hashes":[f["forecast_hash"] for f in forecasts],
            "coefficients":[{m:r["coefficients"] for m,r in f["models"].items()} for f in forecasts],
            "evaluation":result}
        summary["report_hash"] = _digest(summary)
        print("SEMANTIC_FORECAST_CONTROL_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        return result["models"]

    def test_negative_control_own_history_alone(self):
        m = self.run_control("own_only")
        for name in ("own_lag_ols","language_ols","language_network_ols"):
            self.assertAlmostEqual(m[name]["metrics"]["raw"]["mae"],0,places=9)

    def test_positive_control_language_signal(self):
        m = self.run_control("language_only")
        self.assertGreater(m["own_lag_ols"]["metrics"]["raw"]["mae"],0.1)
        self.assertAlmostEqual(m["language_ols"]["metrics"]["raw"]["mae"],0,places=9)

    def test_positive_control_network_signal(self):
        m = self.run_control("network_only")
        self.assertGreater(m["language_ols"]["metrics"]["raw"]["mae"],0.1)

    def test_positive_control_joint_signal(self):
        m = self.run_control("joint")
        self.assertGreater(m["language_ols"]["metrics"]["raw"]["mae"],0.1)


    def test_aligned_cooperation_positive_and_negative_controls(self):
        for effect in (0,2):
            with self.subTest(source_effect=effect):
                models=self.run_control("joint",source_effect=effect)
                augmented=models["language_network_source_ols"]["metrics"]["raw"]["mae"]
                baseline=models["language_network_ols"]["metrics"]["raw"]["mae"]
                self.assertAlmostEqual(augmented,0,places=9)
                if effect:
                    self.assertGreater(baseline,.1)
                else:
                    self.assertAlmostEqual(baseline,0,places=9)


    def test_exact_r5_point_forecast_known_law_controls_and_history_gates(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"r5"
        # Predeclared relation pattern independent of the other three
        # predictor patterns; source token order is deliberately nonidentity.
        pattern=(("A","D"),("C",),("B","C"),("A","B"),("D",),("B","D"))
        mapped=("B","D","A","C")
        spec=observation_protocol()
        spec["registered_at"]=utc(-1)
        spec["authorization"]["decision_at"]=utc(-1)
        spec["retention_until"]=utc(90)
        spec["waves"]=[{"wave_id":f"r{i}","time_index":i,"observed_at":utc(10*i),
            "receipt_deadline":utc(10*i+1)} for i in range(7)]
        frozen=op.freeze_observation_protocol(spec)
        receipts.initialize_observation_store(path,frozen)
        binding={"schema":BINDING,"protocol_hash":frozen["protocol_hash"],
            "plan_hash":self.panel_plan["plan_hash"],"actor_map":dict(zip(OBS_ACTORS,mapped)),
            "clock":{"kind":"ticks","run_id":self.initial_dataset.clock["run_id"],
                "epoch_utc":utc(0),"tick_seconds":150},
            "wave_map":{slot["wave_id"]:f"r{i}" for i,slot in enumerate(SCHEDULE)},
            "state_directions":SOURCE_FEATURE["state_directions"]}
        feature={"frozen":frozen,"binding":binding,"measure":"outgoing_degree"}
        def cursor(row):
            return {"schema":CURSOR,**{k:row[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}}
        def packet(i,kind,values):
            p=op.observation_packet_template(frozen,stream=kind,wave_id=f"r{i}")
            p.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,
                measurements=values)
            return p
        def ordinal(i,a):
            return 1+(ACTORS.index(a)+i)%5

        # The original stopped-store control is the exact reference for a
        # second copy with an actual running, exclusively locked IPC owner.
        live_path=Path(temp.name)/"live"
        address=Path(temp.name)/"live.sock"
        receipts.initialize_observation_store(live_path,frozen)
        child=subprocess.Popen([sys.executable,"-m","sociolab","observation","serve",
            str(live_path),str(address)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        def cleanup():
            if child.poll() is None:
                child.terminate()
            try:
                child.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
        self.addCleanup(cleanup)
        def call(method,params):
            return call_observation_service(address,method,params)
        deadline=monotonic()+15
        while monotonic()<deadline and child.poll() is None:
            try:
                call("head",{})
                break
            except (FileNotFoundError,ConnectionRefusedError):
                sleep(.01)
        else:
            self.fail("live forecast service did not become ready")
        with self.assertRaisesRegex(ValueError,"already in use"):
            receipts.inspect_observation_store(live_path)
        consumer=CrossStoreAlignmentConsumer(live_path,address,self.panel_plan,binding)
        def commit_both(*requests):
            count,rows=stream(path,*requests)
            actual=[call("submit",{"request":q})["receipt"] for q in requests]
            self.assertEqual([cursor(row) for row in actual],[cursor(row) for row in rows])
            return count,rows
        live_manifests=[]
        initial={}
        plans={}
        journals={}
        values={effect:[1,2,4,5] for effect in (0,2)}
        manifests={effect:[] for effect in values}
        history_outcomes={}
        for effect in values:
            initial[effect]=ingest_records(empty(f"r5-outcomes-{effect}"),
                [raw("outcome-person-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"},0)
                    for a in ACTORS],received_at=utc(0))
            journals[effect]=initial[effect]
            plans[effect]=freeze_semantic_forecast_plan(self.initial_dataset,self.initial_store,
                self.panel_plan,initial[effect],outcome_source=SOURCE,action="support",
                initial_history_waves=4,source_feature=SOURCE_FEATURE,r5_feature=feature,
                candidate_algorithms=["ridge","lasso","elastic_net","gradient_boosting","random_forest"])
        with self.assertRaisesRegex(ValueError,"separate from both R5"):
            freeze_semantic_forecast_plan(self.initial_dataset,self.initial_store,
                self.panel_plan,initial[0],outcome_source={**SOURCE,"system":spec["relation"]["source_system"]},
                action="support",initial_history_waves=4,r5_feature=feature)
        pins=[]
        alternate_pin=None
        alternative_second=None
        for i in range(7):
            for effect in values:
                if i:
                    values[effect]=[v+int(a in COOPERATE[i-1])+effect*int(a in pattern[i-1])
                        for a,v in zip(ACTORS,expected_next(values[effect],i-1,2,1))]
                journals[effect]=ingest_records(journals[effect],outcome_batch(i,values[effect]),
                    received_at=SCHEDULE[i]["as_of"])
                if manifests[effect] and manifests[effect][-1]["target_cutoff"] is None:
                    manifests[effect][-1]["target_cutoff"]=len(journals[effect].records)
            if i==6:
                break
            edges={(mapped.index(a),mapped.index(ACTORS[(ACTORS.index(a)+1)%4]))
                for a in pattern[i]}
            relation=packet(i,"relation",relation_rows(edges))
            behavior=packet(i,"behavior",[ordinal(i,a) for a in mapped])
            _,rows=commit_both(request(f"rel-{i}","submit",utc(10*i+.1),relation),
                request(f"beh-{i}","submit",utc(10*i+.2),behavior),
                request(f"close-{i}","advance",utc(10*i+1)))
            pins.append(cursor(rows[-1]))
            if i<3:
                continue
            dataset,store,panel=self.history[i]
            for effect in values:
                forecast=issue_semantic_forecast(dataset,store,self.panel_plan,panel,
                    journals[effect],plans[effect],fold_id=SCHEDULE[i+1]["wave_id"],
                    r5_path=path,r5_cursors=pins)
                evidence=forecast["input"]["r5_evidence"]
                self.assertEqual(evidence["issuance_head"],pins[-1])
                self.assertEqual(evidence["cursors"],pins)
                self.assertEqual(evidence["feature_series_hash"],_digest(
                    [[int(a in pattern[k]) for a in ACTORS] for k in range(i+1)]))
                model=forecast["models"]["language_network_source_r5_ols"]
                self.assertEqual(model["status"],"OK")
                self.assertEqual(model["rank"],6)
                for candidate,specification in plans[effect]["candidate_models"].items():
                    base=specification["baseline"]
                    self.assertEqual(base,"language_network_source_r5_ols")
                    self.assertEqual(forecast["models"][candidate]["status"],"OK")
                    self.assertEqual(forecast["input"]["training_feature_hashes"][candidate],
                        forecast["input"]["training_feature_hashes"][base])
                    self.assertEqual(forecast["input"]["forecast_feature_hashes"][candidate],
                        forecast["input"]["forecast_feature_hashes"][base])
                for got,want in zip(model["coefficients"],(1,1,2,1,1,effect)):
                    self.assertAlmostEqual(got,want,places=9)
                manifests[effect].append({"panel":panel,"forecast":forecast,"target_cutoff":None})
            if i==4:
                # Sample the newer actual head while the prior semantic
                # origin is still supplied. The consumer must not backdate it.
                earlier_dataset,earlier_store,earlier_panel=self.history[3]
                late_consumer=CrossStoreAlignmentConsumer(live_path,address,self.panel_plan,binding)
                with self.assertRaisesRegex(ValueError,"issuance head is unavailable"):
                    issue_semantic_forecast(earlier_dataset,earlier_store,self.panel_plan,earlier_panel,
                        history_outcomes[2],plans[2],fold_id="w5",
                        r5_consumer=late_consumer,r5_cursors=pins[:4])
            if i==3:
                with self.assertRaisesRegex(ValueError,"one bound R5 consumer"):
                    issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],plans[2],
                        fold_id="w5",r5_path=path,r5_consumer=consumer,r5_cursors=pins)
                wrong_binding={**binding,"actor_map":dict(zip(OBS_ACTORS,ACTORS))}
                wrong_consumer=CrossStoreAlignmentConsumer(live_path,address,self.panel_plan,wrong_binding)
                with self.assertRaisesRegex(ValueError,"differs from frozen forecast binding"):
                    issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],plans[2],
                        fold_id="w5",r5_consumer=wrong_consumer,r5_cursors=pins)
            with (patch.object(receipts,"_read_checkpoint",wraps=receipts._read_checkpoint) as reads,
                    patch.object(semantic,"build_multilayer_frame",wraps=semantic.build_multilayer_frame) as frames,
                    patch.object(semantic,"materialize_snapshot",wraps=semantic.materialize_snapshot) as layers,
                    patch.object(alignment,"_point_values",wraps=alignment._point_values) as points,
                    patch.object(forecast_core,"_wave_matrices",wraps=forecast_core._wave_matrices) as matrices):
                live=issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],plans[2],
                    fold_id=SCHEDULE[i+1]["wave_id"],r5_consumer=consumer,r5_cursors=pins)
                self.assertEqual(live,manifests[2][-1]["forecast"])
                # Startup verifies initial checkpoint and all committed rows;
                # a normal later issuance reads only the three new receipts.
                expected_reads=pins[-1]["sequence"]+1 if i==3 else 4 if i==4 else 3
                expected_frames=i+1 if i==3 else 1
                expected_work=(expected_reads,expected_frames,4*expected_frames,
                    expected_frames,expected_frames)
                self.assertEqual((reads.call_count,frames.call_count,layers.call_count,
                    points.call_count,matrices.call_count),expected_work)
                # Returned artifacts must not alias the verified commit cache.
                mutated=deepcopy(live)
                live["input"]["r5_evidence"]["issuance_head"]["checkpoint_hash"]="invalid"
                again=issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],plans[2],
                    fold_id=SCHEDULE[i+1]["wave_id"],r5_consumer=consumer,r5_cursors=pins)
                self.assertEqual(again,mutated)
                live=again
                self.assertEqual((reads.call_count,frames.call_count,layers.call_count,
                    points.call_count,matrices.call_count),expected_work)
                print("LIVE_FORECAST_INCREMENTAL_JSON="+json.dumps({
                    "origin":SCHEDULE[i]["wave_id"],"receipt_reads":reads.call_count,
                    "semantic_frames":frames.call_count,"source_snapshots":layers.call_count,
                    "r5_point_computations":points.call_count,"wave_matrix_computations":matrices.call_count,
                    "unchanged_repeat_added_work":0},sort_keys=True),flush=True)
            live_manifests.append({"panel":panel,"forecast":live,"target_cutoff":None})
            if i==5:
                history_outcomes_at_last_origin=journals[2]
                # A real correction to a historical independent outcome
                # changes that wave's own-lag features and training labels,
                # not the pinned graph/semantic inputs. Keep the original
                # issued artifacts and original outcome path intact.
                old=next(row for row in journals[2].records if row["record_id"]=="out-1-A")
                correction=raw("corrected-out-1-A","actor.attribute.observed",
                    {**old["payload"],"value":old["payload"]["value"]+1},old["occurred_at"])
                correction.update(fact_id=old["fact_id"],supersedes=old["record_id"])
                correction["source"].update(system=SOURCE["system"],revision="2")
                revised_outcomes=ingest_records(journals[2],[correction],received_at=SCHEDULE[i]["as_of"])
                reference=issue_semantic_forecast(dataset,store,self.panel_plan,panel,revised_outcomes,
                    plans[2],fold_id="w7",r5_path=path,r5_cursors=pins)
                with (patch.object(alignment,"_point_values",wraps=alignment._point_values) as points,
                        patch.object(forecast_core,"_wave_matrices",wraps=forecast_core._wave_matrices) as matrices):
                    updated=issue_semantic_forecast(dataset,store,self.panel_plan,panel,revised_outcomes,
                        plans[2],fold_id="w7",r5_consumer=consumer,r5_cursors=pins)
                    self.assertEqual(updated,reference)
                    self.assertNotEqual(updated["input"]["label_hash"],live["input"]["label_hash"])
                    self.assertEqual(updated["input"]["r5_evidence"],live["input"]["r5_evidence"])
                    self.assertEqual((points.call_count,matrices.call_count),(0,1))
                    restored=issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],
                        plans[2],fold_id="w7",r5_consumer=consumer,r5_cursors=pins)
                    self.assertEqual(restored,live)
                    self.assertEqual((points.call_count,matrices.call_count),(0,2))
            if i==3:
                history_outcomes=deepcopy(journals)
                # Qualify the other two allowed point measures on the same
                # real selected prefixes and independent actor ordering.
                for measure,expected in (
                        ("ordinal_behavior",[[ordinal(k,a) for a in ACTORS] for k in range(4)]),
                        ("incoming_degree",[[int(ACTORS[(j-1)%4] in pattern[k]) for j in range(4)]
                            for k in range(4)])):
                    alternative_plan=freeze_semantic_forecast_plan(self.initial_dataset,self.initial_store,
                        self.panel_plan,initial[2],outcome_source=SOURCE,action="support",
                        initial_history_waves=4,r5_feature={**feature,"measure":measure})
                    check=issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],
                        alternative_plan,fold_id="w5",r5_path=path,r5_cursors=pins)
                    self.assertEqual(check["input"]["r5_evidence"]["feature_series_hash"],_digest(expected))
                # A late revision removes the on-time relation from this
                # newly selected prefix, not from the original pinned one.
                predecessor=next(slot["active_packet_hash"] for slot in rows[-1]["slots"]
                    if slot["wave_id"]=="r3" and slot["stream"]=="relation")
                revised={**relation,"source_revision":"relation-3-late"}
                _,[late]=commit_both(request("late-3","revise",utc(32),revised,
                    predecessor=predecessor,review="synthetic-review:late-control"))
                alternate_pin=cursor(late)
                with self.assertRaisesRegex(ValueError,"previously pinned"):
                    issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],plans[2],
                        fold_id="w5",r5_consumer=consumer,r5_cursors=pins[:3]+[alternate_pin])
                missing=issue_semantic_forecast(dataset,store,self.panel_plan,panel,journals[2],
                    plans[2],fold_id="w5",r5_path=path,r5_cursors=pins[:3]+[alternate_pin])
                for name in ("r5_ols","language_network_r5_ols","language_network_source_r5_ols"):
                    self.assertEqual(missing["models"][name]["reason"],"missing_required_feature")
                self.assertEqual(missing["models"]["persistence"]["status"],"OK")
                for name in plans[2]["candidate_models"]:
                    self.assertEqual(missing["models"][name]["reason"],"missing_required_feature")
            if i==4:
                earlier_dataset,earlier_store,earlier_panel=self.history[3]
                with self.assertRaisesRegex(ValueError,"issuance head is unavailable"):
                    issue_semantic_forecast(earlier_dataset,earlier_store,self.panel_plan,earlier_panel,
                        history_outcomes[2],plans[2],fold_id="w5",r5_path=path,r5_cursors=pins[:4])
                alternative_second=issue_semantic_forecast(dataset,store,self.panel_plan,panel,
                    journals[2],plans[2],fold_id="w6",r5_path=path,
                    r5_cursors=pins[:3]+[alternate_pin]+pins[4:])
        dataset,store,_=self.history[-1]
        for live,offline in zip(live_manifests,manifests[2]):
            live["target_cutoff"]=offline["target_cutoff"]
        self.assertEqual(live_manifests,manifests[2])
        # Move the live governance head beyond the saved origin deadline,
        # without changing any historical predictor. Historical scoring
        # uses the actual old issuance head, not this newly sampled head.
        commit_both(request("score-head","advance",utc(65)))
        reference=evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[2],
            plans[2],manifests[2],r5_path=path)
        with (patch.object(receipts,"_read_checkpoint",wraps=receipts._read_checkpoint) as reads,
                patch.object(semantic,"build_multilayer_frame",wraps=semantic.build_multilayer_frame) as frames,
                patch.object(semantic,"materialize_snapshot",wraps=semantic.materialize_snapshot) as layers,
                patch.object(alignment,"_point_values",wraps=alignment._point_values) as points,
                patch.object(forecast_core,"_wave_matrices",wraps=forecast_core._wave_matrices) as matrices,
                patch.object(forecast_core,"_fit",side_effect=AssertionError("scoring must not fit")),
                patch.object(forecast_core,"_fit_candidate",side_effect=AssertionError("scoring must not fit"))):
            online=evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[2],
                plans[2],live_manifests,r5_consumer=consumer)
            self.assertEqual(online,reference)
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,
                points.call_count,matrices.call_count),(1,0,0,0,0))
            self.assertEqual(consumer._cursors,pins)
            self.assertEqual(consumer._panel["waves"],self.history[-1][2]["waves"])
            first=live_manifests[0]
            forged=deepcopy(first["forecast"])
            forged["input"]["r5_evidence"]["issuance_head"]["checkpoint_hash"]="sha256:"+"0"*64
            forged["forecast_hash"]=_digest({k:v for k,v in forged.items() if k!="forecast_hash"})
            with self.assertRaisesRegex(ValueError,"issuance head does not identify"):
                score_semantic_forecast(dataset,store,self.panel_plan,first["panel"],
                    journals[2],plans[2],forged,target_cutoff=first["target_cutoff"],r5_consumer=consumer)
            # A fresh consumer can independently verify one historical
            # issuance from the complete currently sampled prefix.
            cold=CrossStoreAlignmentConsumer(live_path,address,self.panel_plan,binding)
            self.assertEqual(score_semantic_forecast(dataset,store,self.panel_plan,first["panel"],
                journals[2],plans[2],first["forecast"],target_cutoff=first["target_cutoff"],
                r5_consumer=cold),reference["scores"][0])
            print("LIVE_FORECAST_SCORE_JSON="+json.dumps({
                "scored_folds":online["fold_count"],"actor_forecast_count":online["actor_forecast_count"],
                "evaluation_hash":online["result_hash"],"warm_receipt_reads":1,
                "warm_feature_recomputations":0,"offline_equal":True},sort_keys=True),flush=True)
        with patch("numpy.linalg.lstsq",side_effect=AssertionError("scoring must not fit")):
            for effect in values:
                report=evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[effect],
                    plans[effect],manifests[effect],r5_path=path)
                self.assertEqual(report["actor_forecast_count"],12)
                full=report["models"]["language_network_source_r5_ols"]
                base=report["models"]["language_network_source_ols"]
                self.assertEqual(full["n_evaluated"],12)
                for candidate,specification in plans[effect]["candidate_models"].items():
                    self.assertEqual(report["models"][candidate]["n_evaluated"],12)
                    self.assertIsNotNone(report["clipped_pooled_mae_differences"][candidate+"_minus_"+specification["baseline"]])
                self.assertAlmostEqual(full["metrics"]["raw"]["mae"],0,places=9)
                if effect:
                    self.assertGreater(base["metrics"]["raw"]["mae"],.1)
                else:
                    self.assertAlmostEqual(base["metrics"]["raw"]["mae"],0,places=9)
                print("SEMANTIC_R5_FORECAST_CONTROL_JSON="+json.dumps({
                    "source_effect":effect,"known_coefficients":[1,1,2,1,1,effect],
                    "evaluation":report},sort_keys=True),flush=True)
            rewritten=deepcopy(manifests[2])
            rewritten[1]["forecast"]=alternative_second
            with self.assertRaisesRegex(ValueError,"issued R5 cursor history changed"):
                evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[2],
                    plans[2],rewritten,r5_path=path)
            forged=deepcopy(manifests[2][0]["forecast"])
            forged["input"]["r5_evidence"]["issuance_head"]["checkpoint_hash"]="sha256:"+"0"*64
            forged["forecast_hash"]=_digest({k:v for k,v in forged.items() if k!="forecast_hash"})
            with self.assertRaisesRegex(ValueError,"issuance head does not identify"):
                score_semantic_forecast(dataset,store,self.panel_plan,manifests[2][0]["panel"],
                    journals[2],plans[2],forged,target_cutoff=manifests[2][0]["target_cutoff"],
                    r5_path=path)
        withdrawn=packet(6,"behavior",[None,2,2,2])
        withdrawn["actor_status"][0]="WITHDRAWN"
        # The live forecast artifacts must replay against the very same
        # formerly-running store before any later withdrawal.
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        with patch("numpy.linalg.lstsq",side_effect=AssertionError("scoring must not fit")):
            self.assertEqual(evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[2],
                plans[2],live_manifests,r5_path=live_path),
                evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[2],
                    plans[2],manifests[2],r5_path=path))
        # Restart the same immutable store to exercise the live withdrawal
        # barrier before another prediction can be fitted.
        child=subprocess.Popen([sys.executable,"-m","sociolab","observation","serve",
            str(live_path),str(address)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        deadline=monotonic()+15
        while monotonic()<deadline and child.poll() is None:
            try:
                call("head",{})
                break
            except (FileNotFoundError,ConnectionRefusedError):
                sleep(.01)
        else:
            self.fail("live forecast service did not restart")
        commit_both(request("withdraw","submit",utc(66),withdrawn))
        # Reuse the last valid origin's outcome prefix rather than accidentally
        # asking the issue API to consume its already revealed target.
        last_dataset,last_store,last_panel=self.history[5]
        last_history=history_outcomes_at_last_origin
        with patch("numpy.linalg.lstsq",side_effect=AssertionError("withdrawal must prevent fitting")):
            with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
                issue_semantic_forecast(last_dataset,last_store,self.panel_plan,last_panel,last_history,plans[2],
                    fold_id="w7",r5_consumer=consumer,r5_cursors=pins)
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[2],
                plans[2],live_manifests,r5_consumer=consumer)
        self.assertFalse(consumer._analysis_cache.entries)
        self.assertTrue(all(point[:2]==(None,None) for point in consumer._selected.values()))
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            evaluate_semantic_forecasts(dataset,store,self.panel_plan,journals[2],
                plans[2],manifests[2],r5_path=path)


    def test_frozen_replicate_noisy_and_shifted_outcomes_with_complete_coverage(self):
        # Distinct synthetic outcome paths, conditional on the same designed
        # feature patterns; no assertion of independent empirical cohorts.
        schedule=SCHEDULE[:5]
        declared=[]
        for condition,seeds in (("stationary_noise",(17,29)),("heldout_shift",(41,53))):
            for seed in seeds:
                rid=f"{condition}-{seed}"
                dataset=initial_feature_journal(rid+"-features")
                store=SemanticObservationStore.empty(dataset)
                panel_plan=freeze_semantic_panel(dataset,store,registered_at=utc(0),
                    schedule=schedule,settings=SETTINGS)
                outcomes=ingest_records(empty(rid+"-outcomes"),
                    [raw("outcome-person-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"},0)
                        for a in ACTORS],received_at=utc(0))
                plan=freeze_semantic_forecast_plan(dataset,store,panel_plan,outcomes,
                    outcome_source=SOURCE,action="support",initial_history_waves=3,
                    source_feature=SOURCE_FEATURE,
                    candidate_algorithms=["ridge","lasso","elastic_net","gradient_boosting","random_forest"])
                declared.append({"replicate_id":rid,"condition":condition,"seed":seed,
                    "dataset":dataset,"store":store,"panel_plan":panel_plan,"outcomes":outcomes,"plan":plan})
        study=freeze_forecast_replication(declared)
        self.assertEqual(study["conditions"],{"heldout_shift":2,"stationary_noise":2})
        self.assertFalse(study["independence_attested"])
        with self.assertRaisesRegex(ValueError,"distinct replicate"):
            freeze_forecast_replication(declared[:2]+[{**declared[2],"seed":17},declared[3]])
        with self.assertRaisesRegex(ValueError,"distinct feature and outcome"):
            freeze_forecast_replication(declared[:2]+[
                {**declared[0],"replicate_id":"reused","seed":101}])
        actual=[]
        partial_study=None
        for entry in declared:
            rng=Random(entry["seed"])
            dataset,store,panel_plan,outcomes,plan=(entry[k] for k in
                ("dataset","store","panel_plan","outcomes","plan"))
            panel=start_semantic_panel(dataset,store,panel_plan)
            manifest=[]
            values=[rng.randint(2,8) for a in ACTORS]
            for i,slot in enumerate(schedule):
                if i:
                    shift=entry["condition"]=="heldout_shift" and i>=3
                    values=[v+1+(8 if shift else 0)+(-2 if shift else 2)*int(a in SUPPORT[i-1])
                        +expected_features(i-1,a)[1]+int(a in COOPERATE[i-1])+rng.randint(-1,1)
                        for a,v in zip(ACTORS,values)]
                self.assertTrue(all(SOURCE["minimum"]<=v<=SOURCE["maximum"] for v in values))
                outcomes=ingest_records(outcomes,outcome_batch(i,values),received_at=slot["as_of"])
                if manifest and manifest[-1]["target_cutoff"] is None:
                    manifest[-1]["target_cutoff"]=len(outcomes.records)
                if i==len(schedule)-1:
                    break
                previous=panel
                dataset,store,panel=feature_wave(dataset,store,panel_plan,panel,i)
                if i>=2:
                    forecast=issue_semantic_forecast(dataset,store,panel_plan,panel,outcomes,plan,
                        fold_id=schedule[i+1]["wave_id"])
                    manifest.append({"panel":panel,"forecast":forecast,"target_cutoff":None})
                if i==3 and entry is declared[-1]:
                    # Legitimate late partial coverage at the second origin,
                    # without rewriting the first issued feature wave prefix.
                    change=interval(raw("cooperation-partial","coverage.observed",
                        {"population":"control-team","layer":"cooperation",
                            "actors":list(ACTORS),"status":"partial"},0),0,28)
                    change.update(fact_id="cooperation-coverage",supersedes="cooperation-coverage")
                    changed=ingest_records(dataset,[change],received_at=slot["as_of"])
                    alternative=append_semantic_wave(changed,store,panel_plan,previous,
                        wave_id=slot["wave_id"],activity_links=None)
                    other=issue_semantic_forecast(changed,store,panel_plan,alternative,outcomes,plan,
                        fold_id=schedule[i+1]["wave_id"])
                    partial_study=(changed,alternative,other)
            actual.append({**entry,"dataset":dataset,"store":store,"outcomes":outcomes,
                "folds":manifest,"r5_path":None})
        with patch("numpy.linalg.lstsq",side_effect=AssertionError("evaluation must not fit")):
            report=evaluate_forecast_replication(study,actual)
            self.assertEqual(report["replicate_count"],4)
            self.assertFalse(report["confidence_intervals_computed"])
            self.assertFalse(report["empirical_accuracy_established"])
            self.assertFalse(report["model_selected"])
            name="language_network_source_ols"
            candidate=name.removesuffix("_ols")+"_ridge"
            comparison=candidate+"_minus_"+name
            for condition in study["conditions"]:
                rows=[r["evaluation"] for r in report["replicates"] if r["condition"]==condition]
                self.assertTrue(all(r["actor_forecast_count"]==8 for r in rows))
                differences=[r["clipped_pooled_mae_differences"][comparison] for r in rows]
                self.assertTrue(all(v is not None for v in differences))
                summary=report["conditions"][condition]["paired_mae_differences"][comparison]
                self.assertEqual(summary["n_planned"],2)
                self.assertEqual(summary["difference"]["mean"],mean(differences))
                self.assertEqual(summary["difference"]["sample_sd"],stdev(differences))
                self.assertEqual(sum(summary["direction_counts"].values()),2)
                self.assertEqual(len(report["conditions"][condition]["models"][candidate]["origins"]),2)
            with self.assertRaisesRegex(ValueError,"replication plan does not replay"):
                evaluate_forecast_replication(study,actual[::-1])
            with self.assertRaisesRegex(ValueError,"replication plan does not replay"):
                evaluate_forecast_replication(study,actual[:2])
            # Do not report a favorable average from just the complete
            # member of a condition after a genuine missing feature.
            changed,alternative,other=partial_study
            final=actual[-1]
            modified={**final,"dataset":changed,"folds":[final["folds"][0],
                {**final["folds"][1],"panel":alternative,"forecast":other}]}
            incomplete=evaluate_forecast_replication(study,actual[:-1]+[modified])
            summary=incomplete["conditions"]["heldout_shift"]["models"][candidate]
            self.assertEqual(summary["n_available"],1)
            self.assertIsNone(summary["metrics"])
            self.assertEqual(summary["origins"][0]["n_available"],2)
            self.assertEqual(summary["origins"][1]["n_available"],1)
            self.assertIsNone(incomplete["conditions"]["heldout_shift"]["paired_mae_differences"][comparison]["difference"])
            self.assertEqual(incomplete["conditions"]["stationary_noise"],report["conditions"]["stationary_noise"])
        print("SEMANTIC_REPLICATION_CONTROL_JSON="+json.dumps(report,sort_keys=True),flush=True)
