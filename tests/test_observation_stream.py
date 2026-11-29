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
