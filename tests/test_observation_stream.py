"""Actual incremental receipts, exact full replay oracle and work counters."""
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
from sociolab import observation_stream as online
from sociolab import observation_timeline as timeline
from sociolab import snapshots, events
from sociolab.events import EventDataset, ingest_records, _FixedRosterJournal
from sociolab.observation_point_index import _PointFactIndex
from sociolab.observation_protocol import _time
from sociolab.tracking_store import _locked_store
from sociolab.cli import main
from sociolab.semantic_llm import _digest
from test_observation_protocol import fixture, ACTORS
from test_observation_store import request, when


def source(*requests):
    return io.StringIO("".join(json.dumps(r)+"\n" for r in requests))


@unittest.skipUnless(os.name=="posix","shared receipt store requires POSIX flock")
class ObservationStreamTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"store"
        self.f,self.p=fixture()
        store.initialize_observation_store(self.path,self.f)

    def run_stream(self,*requests):
        output=io.StringIO()
        self.assertEqual(online.consume_observation_tracking_stream(self.path,source(*requests),output),
            len(requests))
        return [json.loads(line) for line in output.getvalue().splitlines()]

    def wave(self,i):
        day=7*(i+1)
        return [request(f"rel-{i}","submit",when(day,1),self.p[2*i]),
            request(f"beh-{i}","submit",when(day,1,1),self.p[2*i+1]),
            request(f"close-{i}","advance",when(day+1))]

    def assert_oracle(self,rows):
        report=bridge.replay_observation_journal_bridge(self.path)
        for row in rows:
            receipt=row["receipt"]
            self.assertEqual(row["bridge_checkpoint"],report["checkpoints"][receipt["sequence"]])
            saved=store.inspect_observation_store(self.path,sequence=receipt["sequence"])
            self.assertEqual(receipt["checkpoint_hash"],saved["checkpoint_hash"])
            self.assertEqual(receipt["timeline"],saved["timeline"])
            self.assertEqual(row["result_hash"],_digest({k:v for k,v in row.items() if k!="result_hash"}))
            for actor in ACTORS:
                self.assertNotIn(actor,json.dumps(row))

    def test_all_four_waves_match_full_replay_and_bound_actual_graph_work(self):
        requests=[r for i in range(4) for r in self.wave(i)]
        requests.append(request("clock-only","advance",when(29,1)))
        with patch.object(timeline,"_structure_summary",wraps=timeline._structure_summary) as structural, \
                patch.object(timeline,"_community_changes",wraps=timeline._community_changes) as pairs, \
                patch.object(bridge,"apply_network_tracking_batch",side_effect=AssertionError("full tracker replay")):
            rows=self.run_stream(*requests)
            self.assertEqual(structural.call_count,4)
            self.assertEqual(pairs.call_count,3)
        self.assertEqual(rows[-1]["work"]["snapshot_materializations"],8)
        self.assertEqual(rows[-1]["work"]["snapshot_provenance_rebindings"],12)
        self.assertEqual(rows[-1]["work"]["timeline_cache_misses"],7)
        self.assertGreater(rows[-1]["work"]["timeline_cache_hits"],0)
        self.assertEqual(rows[-1]["bridge_checkpoint"]["network_state_hash"],
            rows[-2]["bridge_checkpoint"]["network_state_hash"])
        self.assertEqual(rows[-1]["work"]["snapshot_materializations"],
            rows[-2]["work"]["snapshot_materializations"])
        self.assert_oracle(rows)

    def test_late_revision_and_behavior_retraction_recompute_only_dirty_points(self):
        rows=self.run_stream(*self.wave(0),*self.wave(1))
        slots=rows[-1]["receipt"]["slots"]
        first=next(s for s in slots if s["wave_id"]==self.p[0]["wave_id"] and s["stream"]=="relation")
        second=next(s for s in slots if s["wave_id"]==self.p[3]["wave_id"] and s["stream"]=="behavior")
        amended=deepcopy(self.p[0])
        amended["source_revision"]="late-incremental-revision"
        later=self.run_stream(request("late","revise",when(16),amended,
                first["active_packet_hash"],"synthetic-review:late"),
            request("retract","retract",when(16,1),predecessor=second["active_packet_hash"],
                review="synthetic-review:retract"))
        self.assertFalse(later[0]["bridge_checkpoint"]["waves"][0]["complete"])
        self.assertEqual(later[0]["bridge_checkpoint"]["waves"][0]["known_dyad_count"],0)
        self.assertEqual(later[1]["bridge_checkpoint"]["waves"][1]["known_behavior_count"],0)
        self.assertEqual(later[0]["work"]["snapshot_materializations"],7)
        self.assert_oracle(rows+later)

    def test_withdrawal_invalidates_all_closed_points(self):
        rows=self.run_stream(*self.wave(0))
        packet=deepcopy(self.p[3])
        packet["actor_status"][0]="WITHDRAWN"
        packet["measurements"][0]=None
        withheld=self.run_stream(request("withdraw","submit",when(14,1),packet))
        row=withheld[0]
        self.assertTrue(row["bridge_checkpoint"]["withdrawal_seen"])
        self.assertTrue(all(w["known_dyad_count"]==0 and w["known_behavior_count"]==0
            for w in row["bridge_checkpoint"]["waves"]))
        self.assertEqual(row["receipt"]["timeline"]["analysis_status"],"WITHHELD")
        self.assert_oracle(rows+withheld)

    def test_restart_retry_and_lost_output_do_not_append(self):
        req=self.wave(0)[0]
        class Broken(io.StringIO):
            def flush(self):
                raise OSError("lost output")
        with self.assertRaisesRegex(OSError,"already be committed"):
            online.consume_observation_tracking_stream(self.path,source(req),Broken())
        later=self.run_stream(*self.wave(0)[1:],req)
        self.assertEqual(later[-1]["receipt"]["status"],"DUPLICATE")
        self.assertEqual(later[-1]["receipt"]["sequence"],1)
        self.assertEqual(later[-1]["receipt"]["head_sequence"],3)
        self.assertEqual(later[-1]["work"],later[-2]["work"])
        self.assertEqual(len(list(self.path.glob("*.json"))),4)
        self.assert_oracle(later)

    def test_projection_failure_precedes_durable_commit(self):
        with patch.object(online._IncrementalProjection,"_apply_network",
                side_effect=RuntimeError("injected projection failure")):
            with self.assertRaisesRegex(RuntimeError,"injected projection failure"):
                self.run_stream(self.wave(0)[0])
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],0)
        self.assertEqual(len(list(self.path.glob("*.json"))),1)

    def test_rehashed_checkpoint_is_rejected_before_stream_output(self):
        self.run_stream(self.wave(0)[0])
        path=self.path/"00000001.json"
        value=json.loads(path.read_text())
        value["timeline"]["analysis_status"]="FORGED"
        value["content_hash"]=_digest({k:v for k,v in value.items() if k!="content_hash"})
        path.write_text(json.dumps(value))
        output=io.StringIO()
        with self.assertRaisesRegex(ValueError,"exact receipt replay"):
            online.consume_observation_tracking_stream(self.path,source(self.wave(0)[1]),output)
        self.assertEqual(output.getvalue(),"")
        self.assertEqual(len(list(self.path.glob("*.json"))),2)

    def test_real_cli_stream(self):
        out=io.StringIO()
        with patch("sys.stdin",source(*self.wave(0))),redirect_stdout(out):
            self.assertEqual(main(["observation","stream",str(self.path)]),0)
        rows=[json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(rows),3)
        self.assert_oracle(rows)

    def test_point_materializer_reads_only_one_bucket_and_indexes_each_accepted_record_once(self):
        requests=[r for i in range(4) for r in self.wave(i)]
        requests.append(request("clock-only","advance",when(29,1)))
        with patch.object(snapshots,"_materialize_indexed_point",
                wraps=snapshots._materialize_indexed_point) as local, \
                patch.object(bridge,"_batch",side_effect=AssertionError("history-based fact diff")):
            rows=self.run_stream(*requests)
        self.assertEqual(local.call_count,4)
        for call in local.call_args_list:
            dataset,view,cutoff,selected,entities,prefix=call.args
            self.assertEqual(len(selected),17)
            self.assertEqual(set(entities),set(ACTORS))
            self.assertTrue(all(r["occurred_at"]==view["at"] for r in selected))
            self.assertEqual(cutoff,len(dataset.records))
            self.assertEqual(len(prefix[1]),cutoff)
            self.assertEqual(snapshots._materialize_indexed_point(*call.args).to_dict(),
                snapshots.materialize_snapshot(dataset,view,knowledge_cutoff=cutoff).to_dict())
        work=rows[-1]["work"]
        self.assertEqual(work["network_records_indexed"],72)
        self.assertEqual(work["behavior_records_indexed"],20)
        self.assertEqual(work["dirty_point_records_selected"],68)
        self.assertEqual(work["point_verification_lookups"],112)
        self.assertEqual(rows[-2]["work"]["network_records_indexed"],72)
        self.assertEqual(rows[-2]["work"]["dirty_point_records_selected"],68)
        self.assert_oracle(rows)

    def test_exact_effective_heads_and_point_buckets_after_revision_retraction_and_withdrawal(self):
        rows=self.run_stream(*self.wave(0),*self.wave(1))
        slots=rows[-1]["receipt"]["slots"]
        rel=next(s for s in slots if s["wave_id"]=="w0" and s["stream"]=="relation")
        beh=next(s for s in slots if s["wave_id"]=="w1" and s["stream"]=="behavior")
        amended=deepcopy(self.p[0])
        amended["source_revision"]="indexed-late"
        withdrawn=deepcopy(self.p[5])
        withdrawn["actor_status"][0]="WITHDRAWN"
        withdrawn["measurements"][0]=None
        self.run_stream(request("late","revise",when(16),amended,rel["active_packet_hash"],
                    "synthetic-review:late"),
            request("remove-behavior","retract",when(16,1),predecessor=beh["active_packet_hash"],
                    review="synthetic-review:retract"),
            request("withdraw","submit",when(21,1),withdrawn))
        indexed=online._IncrementalProjection(timeline._TimelineCache())
        oracle=bridge._Projection()
        def visit(state):
            indexed.visit(state)
            oracle.visit(state)
            self.assertEqual(indexed.network_state,oracle.network_state)
            self.assertEqual(indexed.behavior.to_dict(),oracle.behavior.to_dict())
            self.assertEqual(indexed.rows[-1],oracle.rows[-1])
            for dataset,index in ((EventDataset.from_mapping(oracle.network_state["dataset"]),indexed.network_index),
                    (oracle.behavior,indexed.behavior_index)):
                expected={bridge._key(r):r for r in dataset.records}
                self.assertEqual(list(index.journal._latest.items()),list(expected.items()))
                self.assertEqual(index.count,len(dataset.records))
                for buckets in index.by_point.values():
                    for bucket in buckets.values():
                        for record in bucket.values():
                            self.assertIs(record,index.journal._by_id[record["record_id"]])
                active=dataset.as_known()
                for point in index.points:
                    self.assertEqual(index.records_at(point),tuple(r for r in active
                        if r["kind"] in index.journal._kinds and _time(r["occurred_at"])==point))
                    for kind in index.journal._kinds:
                        self.assertEqual(index.records_at(point,kind),tuple(r for r in active
                            if r["kind"]==kind and _time(r["occurred_at"])==point))
        with _locked_store(self.path) as root:
            store._load(root,visitor=visit)
        self.assertTrue(indexed.rows[-1]["withdrawal_seen"])
        self.assertTrue(all(not indexed.network_index.records_at(p) for p in indexed.network_index.points))
        self.assertTrue(all(not indexed.behavior_index.records_at(p) for p in indexed.behavior_index.points))
        self.assertTrue(any(r["operation"]=="retract" for r in indexed.network_index.journal._latest.values()))

    def test_general_journal_revision_that_moves_point_cannot_enter_owned_index(self):
        self.run_stream(*self.wave(0))
        indexed=online._IncrementalProjection(timeline._TimelineCache())
        with _locked_store(self.path) as root:
            store._load(root,visitor=indexed.visit)
        index=indexed.network_index
        dataset=EventDataset.from_mapping(indexed.network_state["dataset"])
        prior=next(r for r in dataset.as_known() if r["kind"]=="relation.observed")
        raw={**deepcopy(bridge._body(prior)),"operation":"assert",
            "supersedes":prior["record_id"],"record_id":_digest(["moved",prior["record_id"]])}
        raw["occurred_at"]=self.f["protocol"]["waves"][1]["observed_at"]
        raw["source"]["revision"]="moved-point"
        accepted=ingest_records(dataset,[raw],received_at=when(9))
        # This journal is valid at the public admission boundary, but not
        # in the exact-point observation profile. The private point index
        # must reject it before it can be used by the projection.
        owner=_FixedRosterJournal(accepted,index.journal._kinds)
        with self.assertRaisesRegex(RuntimeError,"changed point scope"):
            _PointFactIndex(owner,index.points)

    def test_owned_stream_does_not_readmit_validated_snapshots_or_unchanged_journals(self):
        requests=[r for i in range(4) for r in self.wave(i)]
        with patch.object(snapshots.NetworkSnapshot,"from_mapping",
                wraps=snapshots.NetworkSnapshot.from_mapping) as snapshot_admission, \
                patch.object(snapshots.NetworkSnapshot,"create",
                    wraps=snapshots.NetworkSnapshot.create) as snapshot_construction, \
                patch.object(events,"_validate_dataset",wraps=events._validate_dataset) as journal_admission, \
                patch.object(events,"_accept_receipt",wraps=events._accept_receipt) as receipt_admission:
            rows=self.run_stream(*requests)
        # Two empty envelopes and two initial entity journals. Subsequent
        # append admission visits only the newly accepted receipts.
        self.assertEqual(snapshot_admission.call_count,0)
        self.assertEqual(snapshot_construction.call_count,8)
        self.assertEqual(journal_admission.call_count,4)
        work=rows[-1]["work"]
        self.assertEqual(receipt_admission.call_count,
            work["network_records_indexed"]+work["behavior_records_indexed"])
        with patch.object(snapshots.NetworkSnapshot,"from_mapping",
                wraps=snapshots.NetworkSnapshot.from_mapping) as oracle_admission:
            self.assert_oracle(rows)
        self.assertGreater(oracle_admission.call_count,0)
        self.assertEqual(rows[-1]["work"]["snapshot_materializations"],8)

    def test_owned_projection_retains_exact_admitted_dataset_until_network_changes(self):
        projection=online._IncrementalProjection(timeline._TimelineCache())
        with _locked_store(self.path) as root:
            state,_=store._load(root,visitor=projection.visit)
        initial=projection._load_network()
        first=self.wave(0)[0]
        state=store._next(state,first)
        projection.visit(state)
        self.assertIs(projection._load_network(),initial)
        state=store._next(state,self.wave(0)[1])
        projection.visit(state)
        self.assertIs(projection._load_network(),initial)
        state=store._next(state,self.wave(0)[2])
        projection.visit(state)
        changed=projection._load_network()
        self.assertIsNot(changed,initial)
        self.assertEqual(changed.to_dict(),projection.network_state["dataset"])
        views=[v["snapshot"] for v in projection.network_state["views"]]
        for snapshot in views[1:]:
            self.assertIs(snapshot["dataset"],views[0]["dataset"])
            self.assertIs(snapshot["provenance"]["record_history"],
                          views[0]["provenance"]["record_history"])
        state=store._next(state,request("clock-only","advance",when(9)))
        projection.visit(state)
        self.assertIs(projection._load_network(),changed)
        self.assertEqual(len(initial.records),len(ACTORS))
        self.assertEqual(len(changed.records),len(ACTORS)+17)
