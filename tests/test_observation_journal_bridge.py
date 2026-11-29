"""Real receipt replay through both original network tracking engines."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sociolab import observation_journal_bridge as bridge
from sociolab import observation_store as store
from sociolab.events import EventDataset
from sociolab import relation_blocks as blocks
from sociolab.tracking_store import _locked_store
from sociolab.cli import main
from sociolab.semantic_llm import _digest
from test_observation_protocol import fixture,ACTORS,set_relation
from test_observation_store import request,stream,when

ARCHIVE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-observation-store.json"


@unittest.skipUnless(os.name=="posix","shared receipt store requires POSIX flock")
class ObservationJournalBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"store"
        self.f,self.p=fixture()
        self.initial=store.initialize_observation_store(self.path,self.f)

    def submit(self,n=4):
        requests=[]
        for i in range(n):
            day=7*(i+1)
            requests.extend([request(f"rel-{i}","submit",when(day,1),self.p[2*i]),
                request(f"beh-{i}","submit",when(day,1,1),self.p[2*i+1])])
        return stream(self.path,*requests)[1]

    def close(self,day=29):
        return stream(self.path,request("close","advance",when(day)))[1][0]

    def test_prior_actual_receipt_store_evidence(self):
        with ARCHIVE.open(encoding="utf-8") as f:
            a=json.load(f)
        self.assertEqual(a["head_sha"],"52f732358e6dcaceeba5435414f32291b268da57")
        self.assertEqual(a["run_id"],46224514419)
        self.assertEqual(a["core_tests"],341)
        r=a["report"]
        self.assertEqual(r["checkpoint_hash"],"sha256:872e5a2845e0fab526714940190fc3ca73448548f747222b1e2bbc34ce2b97a1")
        self.assertEqual(r["sequence"],9)
        self.assertEqual(r["head_sequence"],9)
        self.assertEqual(len(r["slots"]),8)
        t=r["timeline"]
        self.assertEqual(t["result_hash"],_digest({k:v for k,v in t.items() if k!="result_hash"}))
        self.assertEqual(t["preflight"]["complete_wave_count"],3)

    def test_initial_and_open_wave_do_not_project_observations(self):
        r=bridge.replay_observation_journal_bridge(self.path)
        self.assertEqual(r["network_knowledge_cutoff"],4)
        self.assertEqual(r["behavior_knowledge_cutoff"],4)
        self.submit(1)
        r=bridge.replay_observation_journal_bridge(self.path)
        self.assertEqual(len(r["checkpoints"]),3)
        self.assertEqual(r["network_knowledge_cutoff"],4)
        self.assertEqual(r["behavior_knowledge_cutoff"],4)
        self.assertTrue(all(w["known_dyad_count"]==0 for w in r["checkpoints"][-1]["waves"]))
        self.assertTrue(all(not p["snapshot"]["complete"] for p in r["source_time_probes"]))
        self.assertEqual(r["adjacent_point_tracking"],[])

    def test_closed_wave_replays_explicit_zeros_and_separate_behavior(self):
        self.submit(1)
        closed=self.close(8)
        before={p.name:p.read_bytes() for p in self.path.glob("*.json")}
        r=bridge.replay_observation_journal_bridge(self.path)
        self.assertEqual(r["head_checkpoint_hash"],closed["checkpoint_hash"])
        self.assertEqual(r["network_knowledge_cutoff"],10)
        self.assertEqual(r["behavior_knowledge_cutoff"],8)
        last=r["checkpoints"][-1]
        self.assertEqual((last["network_records_appended"],last["behavior_records_appended"]),(6,4))
        first=last["waves"][0]
        self.assertTrue(first["complete"])
        self.assertEqual((first["known_dyad_count"],first["explicit_zero_dyad_count"],first["edge_count"]),(12,8,4))
        self.assertEqual(first["known_behavior_count"],4)
        self.assertEqual(first["coverage_actor_counts"]["complete"],4)
        self.assertEqual(r,bridge.replay_observation_journal_bridge(self.path))
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.path.glob("*.json")})
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps(r))
        self.assertEqual(r["result_hash"],_digest({k:v for k,v in r.items() if k!="result_hash"}))

    def test_actual_event_receipt_time_point_and_separate_source_contract(self):
        self.submit(1)
        self.close(8)
        p=bridge._Projection()
        def visit(state):
            admitted=deepcopy(state["active"])
            p.visit(state)
            self.assertEqual(state["active"],admitted)
            self.assertEqual([row["view_id"] for row in p.rows[-1]["waves"]],
                [wave["wave_id"] for wave in self.f["protocol"]["waves"]])
        with _locked_store(self.path) as root:
            state,_=store._load(root,visitor=visit)
        n=EventDataset.from_mapping(p.network_state["dataset"])
        b=p.behavior
        self.assertNotEqual(n.dataset_id,b.dataset_id)
        self.assertEqual(n.clock,b.clock)
        relation=[x for x in n.as_known() if x["kind"]==blocks.KIND]
        behavior=[x for x in b.as_known() if x["kind"]=="actor.attribute.observed"]
        self.assertEqual(len(relation),1)
        self.assertEqual(relation[0]["payload"]["actors"],ACTORS)
        self.assertEqual(blocks.counts(relation[0]["payload"]["rows"]),(12,4))
        self.assertEqual(relation[0]["payload"]["rows"],self.p[0]["measurements"])
        self.assertEqual(state["active"][("w0","relation")]["data"]["measurements"],
            self.p[0]["measurements"])
        self.assertEqual(len(behavior),4)
        self.assertTrue(all(x["valid_interval"] is None and x["occurred_at"]==when(7)
            and x["recorded_at"]==when(8) for x in relation+behavior))
        self.assertTrue(all(x["source"]["system"]=="relation-form" for x in relation))
        self.assertTrue(all(x["source"]["system"]=="task-observer" for x in behavior))
        self.assertFalse(any(x["kind"].endswith(".changed") for x in n.records))
        self.assertEqual(n.as_known(4),tuple(x for x in n.records[:4]))

    def test_point_expiry_is_unknown_not_relation_termination(self):
        self.submit()
        self.close()
        r=bridge.replay_observation_journal_bridge(self.path)
        self.assertEqual(len(r["source_time_probes"]),8)
        for point,after in zip(r["source_time_probes"][::2],r["source_time_probes"][1::2]):
            self.assertEqual(point["probe"],"POINT")
            self.assertTrue(point["snapshot"]["complete"])
            self.assertEqual(point["snapshot"]["edge_count"],4)
            self.assertEqual(after["probe"],"AFTER_POINT")
            self.assertFalse(after["snapshot"]["complete"])
            self.assertEqual(after["snapshot"]["edge_count"],0)
            self.assertEqual(after["snapshot"]["unknown_membership_count"],4)
            self.assertEqual(after["knowledge_cutoff"],point["knowledge_cutoff"])
            self.assertEqual(after["transition"]["source"]["appended_record_count"],0)
            self.assertEqual(after["transition"]["views"][0]["comparison_reason"],"incomplete_before_or_after_coverage")
        self.assertEqual(len(r["adjacent_point_tracking"]),3)
        for row in r["adjacent_point_tracking"]:
            v=row["transition"]["views"][0]
            self.assertEqual(v["comparison_status"],"OK")
            self.assertEqual(v["aggregate_comparison"]["observed_additions"],4)
            self.assertEqual(v["aggregate_comparison"]["observed_removals"],4)

    def test_partial_wave_retains_known_dyads_but_blocks_structure_comparison(self):
        set_relation(self.p[2],0,2,None)
        self.p[3]["measurements"][1]=None
        self.submit()
        self.close()
        r=bridge.replay_observation_journal_bridge(self.path)
        row=r["checkpoints"][-1]["waves"][1]
        self.assertFalse(row["complete"])
        self.assertEqual(row["known_dyad_count"],11)
        self.assertEqual(row["explicit_zero_dyad_count"],8)
        self.assertEqual(row["edge_count"],3)
        self.assertEqual(row["known_behavior_count"],3)
        self.assertEqual(row["coverage_actor_counts"]["partial"],4)
        a,b,c=[x["transition"]["views"][0] for x in r["adjacent_point_tracking"]]
        self.assertEqual(a["comparison_reason"],"incomplete_before_or_after_coverage")
        self.assertEqual(b["comparison_reason"],"incomplete_before_or_after_coverage")
        self.assertEqual(c["comparison_status"],"OK")

    def test_late_revision_appends_retractions_without_rewriting_old_projection(self):
        receipts=self.submit(1)
        closed=self.close(8)
        before=bridge.replay_observation_journal_bridge(self.path)
        predecessor=next(s["active_packet_hash"] for s in receipts[0]["slots"] if s["stream"]=="relation")
        revised=deepcopy(self.p[0])
        revised["source_revision"]="late-bridge-revision"
        stream(self.path,request("late","revise",when(9),revised,predecessor,"synthetic-review:late"))
        r=bridge.replay_observation_journal_bridge(self.path)
        self.assertEqual(r["checkpoints"][:-1],before["checkpoints"])
        last=r["checkpoints"][-1]
        self.assertEqual(last["receipt_sequence"],closed["sequence"]+1)
        self.assertEqual(last["tracking_transition"]["source"]["retraction_count"],1)
        self.assertEqual(last["tracking_transition"]["source"]["revised_assertion_count"],1)
        row=last["waves"][0]
        self.assertFalse(row["complete"])
        self.assertEqual(row["known_dyad_count"],0)
        self.assertEqual(row["explicit_zero_dyad_count"],0)
        self.assertEqual(row["known_behavior_count"],4)
        self.assertEqual(last["tracking_transition"]["views"][0]["comparison_reason"],"incomplete_before_or_after_coverage")

    def test_behavior_retraction_is_not_a_relation_change(self):
        receipts=self.submit(1)
        self.close(8)
        predecessor=next(s["active_packet_hash"] for s in receipts[-1]["slots"] if s["stream"]=="behavior")
        stream(self.path,request("remove-beh","retract",when(9),predecessor=predecessor,
            review="synthetic-review:remove"))
        r=bridge.replay_observation_journal_bridge(self.path)
        last=r["checkpoints"][-1]
        self.assertEqual(last["behavior_records_appended"],4)
        self.assertEqual(last["waves"][0]["known_behavior_count"],0)
        self.assertTrue(last["waves"][0]["complete"])
        v=last["tracking_transition"]["views"][0]
        self.assertFalse(v["observed_graph_changed"])
        self.assertFalse(v["coverage_changed"])
        self.assertEqual(last["waves"][0]["known_dyad_count"],12)

    def test_withdrawal_removes_current_projection_but_retains_receipt_history(self):
        self.submit(1)
        self.close(8)
        before=bridge.replay_observation_journal_bridge(self.path)
        packet=deepcopy(self.p[3])
        packet["actor_status"][0]="WITHDRAWN"
        packet["measurements"][0]=None
        stream(self.path,request("withdraw","submit",when(14,1),packet))
        r=bridge.replay_observation_journal_bridge(self.path)
        self.assertEqual(r["checkpoints"][:-1],before["checkpoints"])
        self.assertTrue(r["withdrawal_seen"])
        self.assertTrue(all(w["known_dyad_count"]==0 and w["known_behavior_count"]==0
            and not w["complete"] for w in r["checkpoints"][-1]["waves"]))
        self.assertTrue(all(p["snapshot"]["edge_count"]==0 for p in r["source_time_probes"]))
        self.assertEqual(r["checkpoints"][-1]["tracking_transition"]["source"]["retraction_count"],6)

    def test_actor_status_disagreement_conservatively_blocks_complete_graph(self):
        self.p[1]["actor_status"][0]="ABSENT"
        self.p[1]["measurements"][0]=None
        self.submit(1)
        self.close(8)
        r=bridge.replay_observation_journal_bridge(self.path)
        first=r["checkpoints"][-1]["waves"][0]
        self.assertEqual(first["known_dyad_count"],12)
        self.assertFalse(first["complete"])
        self.assertEqual(first["coverage_actor_counts"]["partial"],4)
        self.assertEqual(first["known_behavior_count"],3)

    def test_bounded_bridge_does_not_change_store(self):
        self.submit(1)
        self.close(8)
        head=store.inspect_observation_store(self.path)
        for field,value,reason in (("MAX_ACTORS",3,"at most 3"),
                ("MAX_CHECKPOINTS",1,"checkpoint budget"),("MAX_DERIVED_RECORDS",7,"receipt budget")):
            with self.subTest(field=field),patch.object(bridge,field,value),self.assertRaisesRegex(ValueError,reason):
                bridge.replay_observation_journal_bridge(self.path)
        self.assertEqual(head,store.inspect_observation_store(self.path))

    def test_actual_cli_bridge(self):
        self.submit(1)
        self.close(8)
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["observation","bridge",str(self.path)]),0)
        report=json.loads(out.getvalue())
        self.assertEqual(report,bridge.replay_observation_journal_bridge(self.path))
        self.assertTrue(report["actual_fixed_tracker_executed"])
        self.assertTrue(report["actual_temporal_tracker_executed"])
        for flag in ("automatic_wall_clock_tracking","raw_journals_exported","actor_tokens_exported",
                     "observations_admitted","model_fitted","forecast_validated","causal_effect_identified",
                     "graph_mutated","public_release_safe"):
            self.assertFalse(report[flag])
