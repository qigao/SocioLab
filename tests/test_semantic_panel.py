"""Longitudinal panel tests: explicit schedule, immutable issued prefixes."""
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from sociolab.events import ingest_records
from sociolab import observation_protocol as op, observation_store as receipts
from sociolab.observation_alignment import BINDING, analyze_cross_store_alignment, CrossStoreAlignmentConsumer
from sociolab import observation_alignment as alignment, semantic_panel as semantic
from sociolab.observation_service import call_observation_service
from sociolab.observation_changes import CURSOR
from sociolab.semantic_llm import _digest
from sociolab.semantic_panel import (freeze_semantic_panel, start_semantic_panel,
    append_semantic_wave, verify_semantic_panel, analyze_aligned_source_layers)
from sociolab.semantic_multilayer import freeze_activity_links
from sociolab.semantic_observations import project_reviewed_expressions, withdraw_reviewed_snapshot
from test_semantic_actions import action, raw
from test_semantic_admission import decision
from test_semantic_observations import (bind_args, create_model, snapshot, content_payload,
    T1, T2, T3, AUTHORITY)
from test_semantic_multilayer import setup, interval
from test_observation_protocol import protocol as observation_protocol, ACTORS, relation_rows
from test_observation_store import request, stream


def rehash(value, field):
    value[field] = _digest({k:v for k,v in value.items() if k!=field})


class SemanticPanelTests(unittest.TestCase):
    def setUp(self):
        self.dataset, self.store, self.args = setup()
        self.schedule = [{"wave_id":"w1","start":0,"end":3,"as_of":T1},
            {"wave_id":"w2","start":3,"end":6,"as_of":T2},
            {"wave_id":"w3","start":6,"end":9,"as_of":T3}]
        self.settings = {"actors":["C","B","A"],"actions":["support","insult"],
            "population":"team","roles":[],"affiliation_projection":"count",
            "max_pairs":10,"seed":0,"resolution":1.0,"max_nodes":10,"max_edges":20}
        self.plan = self.freeze()
        self.empty = start_semantic_panel(self.dataset,self.store,self.plan)

    def freeze(self, **overrides):
        return freeze_semantic_panel(self.dataset,self.store,
            **{**{"registered_at":T1,"schedule":self.schedule,"settings":self.settings},**overrides})

    def append(self, panel=None, dataset=None, store=None, wave_id="w1", plan=None, links=None):
        return append_semantic_wave(self.dataset if dataset is None else dataset,
            self.store if store is None else store,self.plan if plan is None else plan,
            self.empty if panel is None else panel,wave_id=wave_id,activity_links=links)

    @staticmethod
    def row(wave, actor):
        return next(r for r in wave["features"]["rows"] if r["actor_id"]==actor)

    def test_frozen_schedule_and_partial_panel(self):
        self.assertEqual(self.plan["settings"]["actors"],["A","B","C"])
        self.assertEqual(self.empty["pending_wave_ids"],["w1","w2","w3"])
        first = self.append()
        self.assertEqual(first["pending_wave_ids"],["w2","w3"])
        self.assertEqual(self.empty["waves"],[])
        b = self.row(first["waves"][0],"B")
        self.assertEqual(b["expression_actions"]["support"]["person_topic"]["selected_expression_count"],1)
        self.assertEqual(b["expression_actions"]["support"]["person_person"]["out_expression_count"],0)
        self.assertEqual(b["attendance"]["complete_view_incidence_count"],0)
        self.assertFalse(first["future_prediction"])
        self.assertFalse(first["external_availability_attested"])
        self.assertEqual(first,verify_semantic_panel(self.dataset,self.store,self.plan,first))

    def test_full_panel_preserves_fixed_cohort_and_equal_windows(self):
        first = self.append()
        second = self.append(first,wave_id="w2")
        third = self.append(second,wave_id="w3")
        self.assertEqual(third["pending_wave_ids"],[])
        self.assertEqual(third["waves"][:2],second["waves"])
        for wave in third["waves"]:
            self.assertEqual([r["actor_id"] for r in wave["features"]["rows"]],["A","B","C"])
        # The third window has declared complete coverage and no activities.
        # Preserve its cohort and valid zero observations, not missing values.
        empty = third["waves"][2]["features"]
        self.assertEqual(empty["attendance"]["structure_status"],"OK")
        self.assertEqual(empty["attendance"]["native_persons"],["A","B","C"])
        self.assertEqual(empty["attendance"]["communities"]["status"],"NO_EDGES")
        for row in empty["rows"]:
            self.assertEqual(row["attendance"]["scope"],"COMPLETE_DECLARED_VIEW")
            self.assertEqual(row["attendance"]["complete_view_incidence_count"],0)
            self.assertEqual(row["attendance"]["coattendance_neighbors"],0)
            self.assertEqual(row["attendance"]["coattendance_weight"],0)
            self.assertEqual(row["attendance"]["coattendance_unweighted_betweenness"],0.0)
        self.assertEqual(third,verify_semantic_panel(self.dataset,self.store,self.plan,third))
        with self.assertRaisesRegex(ValueError,"next scheduled"):
            self.append(third,wave_id="w3")

    def test_late_correction_and_new_expression_do_not_revise_issued_wave(self):
        first = self.append()
        text = "你真是个废物。".encode()
        correction = raw("c2-new","content.observed",content_payload("i2",text,"2"),2)
        correction.update(fact_id="c2",supersedes="c2")
        updated = ingest_records(self.dataset,[
            correction,raw("i3","interaction.observed",{"actor":"B","target":"A",
                "action":"utterance","topic":"meeting"},4),
            raw("c3","content.observed",content_payload("i3",text),4),
            raw("attendance-A-second","participation.observed",
                {"actor":"A","activity":"workshop","role":"participant","status":"attended"},4),
            raw("attendance-B","participation.observed",
                {"actor":"B","activity":"workshop","role":"participant","status":"attended"},4)],
            received_at="2026-11-28T08:15:00Z")
        args = bind_args(updated,{"c1":self.args[3]["c1"],"c3":text},
            self.args[4],self.args[5],"c3",["c1"],["i1","i3"],"panel-second")
        candidate = decision([action(label="insult",subject="A1",topic="NONE",quote="你真是个废物")])
        store = snapshot(self.store,args,create_model(args,candidate),candidate,
            revision_id="r2",received_at=T2)
        second = self.append(first,updated,store,wave_id="w2")
        self.assertEqual(second["waves"][0],first["waves"][0])
        self.assertEqual(second["waves"][1]["observation_cutoff"],2)
        b = self.row(second["waves"][1],"B")
        self.assertEqual(b["expression_actions"]["insult"]["person_person"]["out_expression_count"],1)
        self.assertEqual(b["expression_actions"]["support"]["person_topic"]["selected_expression_count"],0)
        self.assertEqual(b["attendance"]["complete_view_incidence_count"],1)
        self.assertEqual(b["attendance"]["coattendance_neighbors"],1)
        self.assertEqual(b["attendance"]["coattendance_weight"],1)
        self.assertEqual(second,verify_semantic_panel(updated,store,self.plan,second))

    def test_missing_coverage_is_null_not_zero(self):
        first = self.append()
        replacement = interval(raw("coverage-new","coverage.observed",
            {"population":"team","layer":"participation","actors":["A","B","C"],"status":"partial"},0),0,10)
        replacement.update(fact_id="coverage",supersedes="coverage")
        updated = ingest_records(self.dataset,[replacement],received_at="2026-11-28T08:15:00Z")
        second = self.append(first,updated,wave_id="w2")
        b = self.row(second["waves"][1],"B")["attendance"]
        self.assertEqual(b["scope"],"INCOMPLETE_DECLARED_COVERAGE")
        self.assertEqual(b["selected_incidence_count"],0)
        self.assertIsNone(b["complete_view_incidence_count"])
        self.assertIsNone(b["coattendance_neighbors"])
        self.assertEqual(second["waves"][0],first["waves"][0])

    def test_future_journal_or_expression_receipt_rejected(self):
        updated = ingest_records(self.dataset,[raw("attendance-B","participation.observed",
            {"actor":"B","activity":"workshop","role":"participant","status":"attended"},4)],
            received_at=T2)
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.append(dataset=updated)
        key = self.store.records[0]["key"]
        withdrawn = withdraw_reviewed_snapshot(self.store,self.dataset,key=key,
            revision_id="future",supersedes="r1",journal_cutoff=len(self.dataset.records),
            received_at=T2,authority=AUTHORITY)
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.append(store=withdrawn)

    def test_explicit_activity_links_bound_to_wave_availability(self):
        event, = project_reviewed_expressions(self.dataset,self.store,
            journal_cutoff=len(self.dataset.records),observation_cutoff=1,start=0,end=3)["events"]
        args = {"journal_cutoff":len(self.dataset.records),"observation_cutoff":1,
            "start":0,"end":3,"authority":AUTHORITY,
            "links":[{"event_id":event["event_id"],"activity_record_id":"workshop-desc",
                      "evidence_ref":"fictional:panel-context"}]}
        early = freeze_activity_links(self.dataset,self.store,as_of=T1,**args)
        first = self.append(links=early)
        self.assertEqual(len(first["waves"][0]["activity_context_links"]),1)
        self.assertEqual(first["waves"][0]["activity_link_plan_hash"],early["link_hash"])
        future = freeze_activity_links(self.dataset,self.store,as_of=T2,**args)
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.append(links=future)

    def test_budget_preserves_counts_and_skips_costly_structure(self):
        plan = self.freeze(settings={**self.settings,"max_nodes":2})
        empty = start_semantic_panel(self.dataset,self.store,plan)
        first = self.append(empty,plan=plan)
        features = first["waves"][0]["features"]
        self.assertEqual(features["expression"]["support"]["structure_status"],
            "NOT_RUN_STRUCTURE_BUDGET_EXCEEDED")
        self.assertIsNone(features["expression"]["support"]["communities"])
        b = self.row(first["waves"][0],"B")
        self.assertIsNone(b["expression_actions"]["support"]["person_person"]["unweighted_betweenness"])
        self.assertEqual(b["expression_actions"]["support"]["person_topic"]["selected_expression_count"],1)
        self.assertIsNone(b["attendance"]["coattendance_neighbors"])

    def test_noncanonical_cohort_cannot_be_silently_dropped(self):
        first = self.append()
        coverage = interval(raw("coverage-merged","coverage.observed",
            {"population":"team","layer":"participation","actors":["A","B"],"status":"complete"},0),0,10)
        coverage.update(fact_id="coverage",supersedes="coverage")
        updated = ingest_records(self.dataset,[coverage,raw("identity","identity.mapped",
            {"alias":"C","canonical":"A"},3)],received_at="2026-11-28T08:15:00Z")
        with self.assertRaisesRegex(ValueError,"canonical"):
            self.append(first,updated,wave_id="w2")
        self.assertEqual(first,verify_semantic_panel(updated,self.store,self.plan,first))

    def test_schedule_and_order_guards(self):
        for patch in ({"start":2},{"end":7},{"wave_id":"w1"},{"as_of":T1}):
            altered = deepcopy(self.schedule)
            altered[1].update(patch)
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                self.freeze(schedule=altered)
        with self.assertRaisesRegex(ValueError,"next scheduled"):
            self.append(wave_id="w2")

    def test_rehashed_feature_or_registration_tampering_fails_replay(self):
        first = self.append()
        forged = deepcopy(first)
        forged["waves"][0]["features"]["rows"][0]["attendance"]["complete_view_incidence_count"] = 99
        rehash(forged["waves"][0],"wave_hash")
        rehash(forged,"panel_hash")
        with self.assertRaisesRegex(ValueError,"does not replay"):
            verify_semantic_panel(self.dataset,self.store,self.plan,forged)
        plan = deepcopy(self.plan)
        plan["registration"]["journal_prefix_hash"] = "unrelated"
        rehash(plan,"plan_hash")
        with self.assertRaisesRegex(ValueError,"registration does not replay"):
            start_semantic_panel(self.dataset,self.store,plan)


    def test_aligned_source_layers_preserve_prefix_units_and_missingness(self):
        actors=["A","B","C"]
        initial=[]
        for layer in ("cooperation","trust","communication","conflict"):
            initial.append(interval(raw("coverage-"+layer,"coverage.observed",
                {"population":"team","layer":layer,"actors":actors,"status":"complete"},0),0,10))
        initial.extend([
            interval(raw("cooperation-AB","relation.observed",{"layer":"cooperation",
                "source":"A","target":"B","directed":True,"strength":1},0),0,3),
            interval(raw("trust-AC","relation.observed",{"layer":"trust",
                "source":"A","target":"C","directed":False,"strength":1},0),0,10)])
        dataset=ingest_records(self.dataset,initial,received_at=T1)
        plan=self.freeze()
        panel=self.append(dataset=dataset,plan=plan)
        directions={"cooperation":True,"trust":False}
        first=analyze_aligned_source_layers(dataset,self.store,plan,panel,state_directions=directions)
        self.assertEqual(first["waves"][0]["measurements"]["cooperation"]["selected_total"],1)
        self.assertEqual(first["waves"][0]["measurements"]["trust"]["selected_total"],2)
        self.assertEqual(first["waves"][0]["measurements"]["communication"]["selected_total"],2)
        self.assertEqual(first["waves"][0]["measurements"]["attendance"]["selected_total"],1)
        self.assertEqual(first["waves"][0]["measurements"]["expression_topic:support"]["selected_total"],1)
        self.assertEqual(first["pending_wave_ids"],["w2","w3"])
        coverage=interval(raw("trust-coverage-partial","coverage.observed",
            {"population":"team","layer":"trust","actors":actors,"status":"partial"},0),0,10)
        coverage.update(fact_id="coverage-trust",supersedes="coverage-trust")
        updated=ingest_records(dataset,[coverage,
            raw("conflict-BA","interaction.observed",
                {"actor":"B","target":"A","action":"conflict","topic":"meeting"},4),
            raw("attendance-B-second","participation.observed",
                {"actor":"B","activity":"workshop","role":"participant","status":"attended"},4)
            ],received_at=T2)
        second=self.append(panel,updated,wave_id="w2")
        report=analyze_aligned_source_layers(updated,self.store,plan,second,state_directions=directions)
        self.assertEqual(report["waves"][0],first["waves"][0])
        m=report["waves"][1]["measurements"]
        self.assertEqual(m["cooperation"]["selected_total"],0)
        self.assertEqual(m["trust"]["status"],"INCOMPLETE_DECLARED_COVERAGE")
        self.assertIsNone(m["trust"]["selected_total"])
        self.assertEqual(m["communication"]["selected_total"],0)
        self.assertEqual(m["conflict"]["selected_total"],1)
        self.assertEqual(m["attendance"]["selected_total"],1)
        self.assertEqual(m["expression_topic:support"]["status"],"SELECTED_CANDIDATES_ONLY")
        tables={(x["left"],x["right"]):x for x in report["adjacent_changes"][0]["tables"]}
        joint=tables["cooperation","attendance"]
        self.assertEqual(joint["direction_counts"]["decreased"]["decreased"],1)
        self.assertEqual(joint["direction_counts"]["same"]["increased"],1)
        self.assertEqual(joint["direction_counts"]["same"]["same"],1)
        self.assertEqual(tables["trust","conflict"]["left_missing_only"],3)
        self.assertEqual(tables["trust","conflict"]["status"],"NO_KNOWN_OVERLAP")
        self.assertEqual(tables["communication","conflict"]["direction_counts"]["decreased"]["increased"],1)
        self.assertFalse(report["observations_admitted"])
        self.assertFalse(report["causal_effect_identified"])
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        self.assertEqual(report,analyze_aligned_source_layers(updated,self.store,plan,second,
            state_directions=directions))
        with self.assertRaisesRegex(ValueError,"direction"):
            analyze_aligned_source_layers(updated,self.store,plan,second,
                state_directions={"cooperation":True})
        # Fixed expression cohort can be narrower than native attendance;
        # the aligned source profile must not quietly change denominators.
        subset_settings={**self.settings,"actors":["A","B"]}
        subset_plan=self.freeze(settings=subset_settings)
        empty=start_semantic_panel(dataset,self.store,subset_plan)
        subset=self.append(empty,dataset,plan=subset_plan)
        withheld=analyze_aligned_source_layers(dataset,self.store,subset_plan,subset,
            state_directions=directions)["waves"][0]["measurements"]
        self.assertTrue(all(v["known_actors"]==0 and v["selected_total"] is None
            for v in withheld.values()))



    def test_cross_store_exact_identity_clock_cursor_and_withdrawal(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"observation"
        actors=["A","B","C"]
        dataset=ingest_records(self.dataset,[
            *[interval(raw("aligned-coverage-"+layer,"coverage.observed",
                {"population":"team","layer":layer,"actors":actors,"status":"complete"},0),0,10)
                for layer in ("cooperation","trust","communication","conflict")],
            interval(raw("aligned-cooperation","relation.observed",{"layer":"cooperation",
                "source":"A","target":"B","directed":True,"strength":1},0),0,3)
        ],received_at=T1)
        first=self.append(dataset=dataset)
        second=self.append(first,dataset,wave_id="w2")
        third=self.append(second,dataset,wave_id="w3")
        epoch=datetime.fromisoformat("2026-11-28T08:02:00+00:00")
        def instant(minutes=0,seconds=0):
            return (epoch+timedelta(minutes=minutes,seconds=seconds)).isoformat().replace("+00:00","Z")
        spec=observation_protocol()
        spec["actors"]=ACTORS[:3]
        spec["registered_at"]=instant(-2)
        spec["authorization"]["decision_at"]=instant(-2)
        spec["retention_until"]=instant(60)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":instant(i*6),
            "receipt_deadline":instant(i*6+1)} for i in range(4)]
        frozen=op.freeze_observation_protocol(spec)
        receipts.initialize_observation_store(path,frozen)
        binding={"schema":BINDING,"protocol_hash":frozen["protocol_hash"],
            "plan_hash":self.plan["plan_hash"],
            "actor_map":dict(zip(spec["actors"],["B","A","C"])),
            "clock":{"kind":"ticks","run_id":dataset.clock["run_id"],
                "epoch_utc":instant(),"tick_seconds":120},
            "wave_map":{"w1":"w0","w2":"w1","w3":"w2"},
            "state_directions":{"cooperation":True,"trust":False}}
        def packet(i,kind,measurements,states=None):
            value=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
            value.update(source_revision=f"source-{kind}-{i}",measurements=measurements,
                actor_status=["PRESENT"]*3 if states is None else states)
            return value
        def cursor(row):
            return {"schema":CURSOR,**{k:row[k] for k in ("protocol_hash","sequence","checkpoint_hash")}}
        def wave_requests(i,edges,behavior,unknown=()):
            return [
                request(f"rel-{i}","submit",instant(i*6,10),
                    packet(i,"relation",relation_rows(edges,n=3,unknown=unknown))),
                request(f"beh-{i}","submit",instant(i*6,20),packet(i,"behavior",behavior)),
                request(f"close-{i}","advance",instant(i*6+1))]
        def commit(i,edges,behavior,unknown=()):
            return stream(path,*wave_requests(i,edges,behavior,unknown))[1]
        def analyze(panel,cursors,**overrides):
            return analyze_cross_store_alignment(path,dataset,self.store,self.plan,panel,
                **{**{"binding":binding,"cursors":cursors},**overrides})
        rows0=commit(0,{(0,1),(1,2)},[1,3,2])
        c0=cursor(rows0[-1])
        report0=analyze(first,[c0])
        self.assertEqual(report0["pending_wave_ids"],["w2","w3"])
        self.assertEqual(report0["adjacent_changes"],[])
        rows1=commit(1,{(0,1),(2,0)},[2,2,2])
        c1=cursor(rows1[-1])
        report=analyze(second,[c0,c1])
        self.assertEqual(report["waves"][0],report0["waves"][0])
        self.assertEqual(report["checked_observation_head"],c1)
        self.assertEqual(report["waves"][1]["cursor"],c1)
        self.assertEqual(report["source_layer_result_hash"],analyze_aligned_source_layers(
            dataset,self.store,self.plan,second,state_directions=binding["state_directions"])["result_hash"])
        tables={(x["left"],x["right"]):x for x in report["adjacent_changes"][0]["tables"]}
        expected=tables["r5_outgoing_degree","cooperation"]["direction_counts"]
        self.assertEqual(expected["decreased"]["decreased"],1)
        self.assertEqual(expected["same"]["same"],1)
        self.assertEqual(expected["increased"]["same"],1)
        self.assertEqual(tables["r5_incoming_degree","communication"]["direction_counts"]["increased"]["decreased"],1)
        self.assertEqual(tables["r5_ordinal_behavior","expression_topic:support"]["direction_counts"]["increased"]["decreased"],1)
        self.assertEqual(tables["r5_ordinal_behavior","attendance"]["comparable_actors"],3)
        self.assertEqual(report,analyze(second,[c0,c1]))
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        for actor in spec["actors"]:
            self.assertNotIn(actor,str(report))
        for name,change in (
                ("bijection",{"actor_map":dict(zip(spec["actors"],["A","A","C"]))}),
                ("window start",{"clock":{**binding["clock"],"tick_seconds":121}}),
                ("consecutive",{"wave_map":{"w1":"w0","w2":"w2","w3":"w3"}}),
                ("exact frozen",{"protocol_hash":"sha256:"+"0"*64})):
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,name):
                analyze(second,[c0,c1],binding={**binding,**change})
        with self.assertRaisesRegex(ValueError,"exact replayed"):
            analyze(second,[{**c0,"checkpoint_hash":"sha256:"+"0"*64},c1])
        with self.assertRaisesRegex(ValueError,"precedes mapped wave closure"):
            analyze(first,[cursor(rows0[1])])
        with self.assertRaisesRegex(ValueError,"strictly increase"):
            analyze(second,[c1,c0])
        rows2=commit(2,{(0,1),(2,0)},[3,2,None],unknown=[(2,0)])
        c2=cursor(rows2[-1])
        with self.assertRaisesRegex(ValueError,"common availability"):
            analyze(first,[c2])
        partial=analyze(third,[c0,c1,c2])
        self.assertEqual(partial["waves"][:2],report["waves"])
        self.assertEqual(partial["adjacent_changes"][0],report["adjacent_changes"][0])
        tables={(x["left"],x["right"]):x for x in partial["adjacent_changes"][1]["tables"]}
        self.assertEqual(tables["r5_outgoing_degree","cooperation"]["left_missing_only"],1)
        self.assertEqual(tables["r5_incoming_degree","cooperation"]["left_missing_only"],1)
        self.assertEqual(tables["r5_ordinal_behavior","cooperation"]["left_missing_only"],1)
        withdrawal=request("withdraw","submit",instant(18,10),
            packet(3,"behavior",[None,2,2],["WITHDRAWN","PRESENT","PRESENT"]))
        _,[withdrawn]=stream(path,withdrawal)
        withheld=analyze(second,[c0,c1])
        self.assertEqual(withheld["status"],"WITHHELD")
        self.assertEqual(withheld["checked_observation_head"],cursor(withdrawn))
        self.assertEqual(withheld["waves"],[])
        self.assertEqual(withheld["adjacent_changes"],[])
        self.assertIsNone(withheld["source_layer_result_hash"])


        # Replay the identical requests through an actual foreground IPC
        # owner. The local reader may read only the sampled committed prefix,
        # without acquiring the owner's exclusive write lock.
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
            self.fail("live alignment service did not become ready")
        with self.assertRaisesRegex(ValueError,"already in use"):
            receipts.inspect_observation_store(live_path)
        consumer=CrossStoreAlignmentConsumer(live_path,address,self.plan,binding)
        def refresh(panel,cursors):
            return consumer.refresh(dataset,self.store,panel,cursors=cursors)
        def submit(*requests):
            return [cursor(call("submit",{"request":q})["receipt"]) for q in requests][-1]

        with patch.object(receipts,"_read_checkpoint",wraps=receipts._read_checkpoint) as reads, \\
                patch.object(semantic,"build_multilayer_frame",wraps=semantic.build_multilayer_frame) as frames, \\
                patch.object(semantic,"materialize_snapshot",wraps=semantic.materialize_snapshot) as layers, \\
                patch.object(alignment,"_cross_period",wraps=alignment._cross_period) as periods:
            self.assertEqual(refresh(self.empty,[])["status"],"PENDING")
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,periods.call_count),(1,0,0,0))
            self.assertEqual(submit(*wave_requests(0,{(0,1),(1,2)},[1,3,2])),c0)
            self.assertEqual(refresh(self.empty,[c0])["status"],"PENDING")
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,periods.call_count),(4,0,0,0))
            self.assertEqual(refresh(first,[c0]),report0)
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,periods.call_count),(4,1,4,0))
            self.assertEqual(submit(*wave_requests(1,{(0,1),(2,0)},[2,2,2])),c1)
            self.assertEqual(refresh(second,[c0,c1]),report)
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,periods.call_count),(7,2,8,1))
            # Mutating a returned nested object cannot modify a pinned cursor
            # or the private result cache.
            changed=refresh(second,[c0,c1])
            changed["waves"][0]["cursor"]["checkpoint_hash"]="invalid"
            self.assertEqual(refresh(second,[c0,c1]),report)
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,periods.call_count),(7,2,8,1))
            with self.assertRaisesRegex(ValueError,"pinned"):
                refresh(second,[{**c0,"checkpoint_hash":"sha256:"+"0"*64},c1])
            with self.assertRaisesRegex(ValueError,"issued semantic waves"):
                refresh(first,[c0,c1])
            self.assertEqual(submit(*wave_requests(2,{(0,1),(2,0)},[3,2,None],unknown=[(2,0)])),c2)
            self.assertEqual(refresh(third,[c0,c1,c2]),partial)
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,periods.call_count),(10,3,12,2))
            self.assertEqual(submit(withdrawal),cursor(withdrawn))
            stopped=refresh(third,[c0,c1,c2])
            self.assertEqual(stopped["status"],"WITHHELD")
            self.assertEqual(stopped["waves"],[])
            self.assertEqual(stopped["adjacent_changes"],[])
            self.assertEqual((reads.call_count,frames.call_count,layers.call_count,periods.call_count),(11,3,12,2))
            self.assertFalse(consumer._analysis_cache.entries)
            self.assertTrue(all(point[:2]==(None,None) for point in consumer._selected.values()))
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        self.assertEqual(stopped,analyze_cross_store_alignment(live_path,dataset,self.store,
            self.plan,third,binding=binding,cursors=[c0,c1,c2]))
