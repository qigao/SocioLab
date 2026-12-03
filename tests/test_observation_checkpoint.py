"""Authenticated restart checkpoints with original complete replay oracle."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sociolab import observation_checkpoint as checkpoint
from sociolab import snapshots
from sociolab import observation_journal_bridge as bridge
from sociolab import observation_store as store
from sociolab import observation_stream as online
from sociolab.cli import main
from sociolab.semantic_llm import _digest
from test_observation_protocol import fixture, ACTORS
from test_observation_store import request, when
from test_observation_stream import source


@unittest.skipUnless(os.name=="posix","shared receipt store requires POSIX flock")
class ObservationCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.path=self.root/"store"
        self.key=self.root/"cache.key"
        self.key.write_bytes(os.urandom(32))
        self.key.chmod(0o600)
        self.cache=self.path/store.STREAM_CACHE
        self.f,self.p=fixture()
        store.initialize_observation_store(self.path,self.f)

    def wave(self,i):
        day=7*(i+1)
        return [request(f"rel-{i}","submit",when(day,1),self.p[2*i]),
            request(f"beh-{i}","submit",when(day,1,1),self.p[2*i+1]),
            request(f"close-{i}","advance",when(day+1))]

    def run_stream(self,*requests,key=None,every=8):
        out=io.StringIO()
        self.assertEqual(online.consume_observation_tracking_stream(self.path,source(*requests),out,
            checkpoint_key=self.key if key is None else key,checkpoint_every=every),len(requests))
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def assert_oracle(self,rows):
        report=bridge.replay_observation_journal_bridge(self.path)
        for row in rows:
            receipt=row["receipt"]
            self.assertEqual(row["bridge_checkpoint"],report["checkpoints"][receipt["sequence"]])
            self.assertEqual(receipt["timeline"],store.inspect_observation_store(self.path,
                sequence=receipt["sequence"])["timeline"])
            self.assertEqual(row["result_hash"],_digest({k:v for k,v in row.items() if k!="result_hash"}))
            for actor in ACTORS:
                self.assertNotIn(actor,json.dumps(row))

    def test_authenticated_restore_validates_each_snapshot_once_before_owned_use(self):
        first=self.run_stream(*self.wave(0),*self.wave(1))
        with patch.object(snapshots.NetworkSnapshot,"from_mapping",
                wraps=snapshots.NetworkSnapshot.from_mapping) as admission:
            rows=self.run_stream(self.wave(0)[0])
        self.assertEqual(admission.call_count,4)
        self.assertEqual(rows[0]["receipt"]["status"],"DUPLICATE")
        self.assertEqual(rows[0]["recovery"]["receipt_checkpoints_replayed"],0)
        self.assert_oracle(first+rows)

    def test_clean_restart_skips_all_historical_projection_visits_and_exact_retry(self):
        first=self.run_stream(*self.wave(0),*self.wave(1))
        self.assertEqual(first[0]["recovery"]["mode"],"FULL_REPLAY")
        self.assertEqual(self.cache.stat().st_mode&0o777,0o600)
        envelope=json.loads(self.cache.read_text())
        self.assertEqual(envelope["schema"],"sociolab.observation-stream-cache.v6")
        network=envelope["payload"]["network"]
        self.assertEqual(network["knowledge_cutoff"],len(network["dataset"]["records"]))
        for view in network["views"]:
            snapshot=view["snapshot"]
            self.assertNotIn("dataset",snapshot)
            self.assertNotIn("knowledge_cutoff",snapshot)
            self.assertEqual(set(snapshot["provenance"]),{"selected_records"})
        before={p.name:p.read_bytes() for p in self.path.glob("[0-9]*.json")}
        with patch.object(online._IncrementalProjection,"visit",
                side_effect=AssertionError("historical projection visit")):
            rows=self.run_stream(self.wave(0)[0])
        row=rows[0]
        self.assertEqual(row["recovery"]["mode"],"AUTHENTICATED_TAIL_REPLAY")
        self.assertEqual(row["recovery"]["checkpoint_sequence"],6)
        self.assertEqual(row["recovery"]["prefix_files_verified"],7)
        self.assertEqual(row["recovery"]["receipt_checkpoints_replayed"],0)
        self.assertEqual(row["work"]["snapshot_materializations"],0)
        self.assertEqual(row["receipt"]["status"],"DUPLICATE")
        self.assertEqual(row["receipt"]["sequence"],1)
        self.assertEqual(row["receipt"]["head_sequence"],6)
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.path.glob("[0-9]*.json")})
        self.assert_oracle(first+rows)

    def test_output_loss_replays_only_uncheckpointed_tail_then_applies_new_request(self):
        first=self.run_stream(*self.wave(0))
        saved=self.cache.read_bytes()
        class Lost(io.StringIO):
            def __init__(self):
                super().__init__()
                self.flushes=0
            def flush(self):
                self.flushes+=1
                if self.flushes==3:
                    raise OSError("simulated output loss")
        with self.assertRaisesRegex(OSError,"already be committed"):
            online.consume_observation_tracking_stream(self.path,source(*self.wave(1)),Lost(),
                checkpoint_key=self.key,checkpoint_every=8)
        self.assertEqual(self.cache.read_bytes(),saved)
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],6)
        rows=self.run_stream(self.wave(2)[0],self.wave(1)[2])
        self.assertEqual(rows[0]["recovery"]["checkpoint_sequence"],3)
        self.assertEqual(rows[0]["recovery"]["prefix_files_verified"],4)
        self.assertEqual(rows[0]["recovery"]["receipt_checkpoints_replayed"],3)
        self.assertEqual(rows[0]["work"]["snapshot_materializations"],1)
        self.assertEqual(rows[-1]["receipt"]["status"],"DUPLICATE")
        self.assertEqual(rows[-1]["receipt"]["sequence"],6)
        self.assertEqual(rows[-1]["receipt"]["head_sequence"],7)
        self.assert_oracle(first+rows)

    def test_authenticated_checkpoint_preserves_revision_history_and_sticky_withdrawal(self):
        first=self.run_stream(*self.wave(0),*self.wave(1))
        slot=next(s for s in first[-1]["receipt"]["slots"]
            if s["wave_id"]=="w0" and s["stream"]=="relation")
        amended=deepcopy(self.p[0])
        amended["source_revision"]="checkpoint-late"
        withdrawn=deepcopy(self.p[5])
        withdrawn["actor_status"][0]="WITHDRAWN"
        withdrawn["measurements"][0]=None
        later=self.run_stream(request("late","revise",when(16),amended,
                slot["active_packet_hash"],"synthetic-review:late"),
            request("withdraw","submit",when(21,1),withdrawn))
        self.assertTrue(later[-1]["bridge_checkpoint"]["withdrawal_seen"])
        retry=self.run_stream(request("advance-withdrawn","advance",when(22)))
        self.assertEqual(retry[0]["recovery"]["receipt_checkpoints_replayed"],0)
        self.assertTrue(retry[0]["bridge_checkpoint"]["withdrawal_seen"])
        self.assertTrue(all(w["known_dyad_count"]==0 and w["known_behavior_count"]==0
            for w in retry[0]["bridge_checkpoint"]["waves"]))
        self.assert_oracle(first+later+retry)

    def test_wrong_key_and_modified_cache_fail_closed(self):
        self.run_stream(*self.wave(0))
        wrong=self.root/"wrong.key"
        wrong.write_bytes(os.urandom(32))
        wrong.chmod(0o600)
        with self.assertRaisesRegex(ValueError,"MAC mismatch"):
            self.run_stream(self.wave(1)[0],key=wrong)
        original=self.cache.read_bytes()
        value=json.loads(original)
        value["schema"]="sociolab.observation-stream-cache.v5"
        self.cache.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,"unsupported authenticated stream checkpoint"):
            self.run_stream(self.wave(1)[0])
        self.cache.write_bytes(original)
        value=json.loads(original)
        value["payload"]["rows"][-1]["network_records_appended"]=100
        self.cache.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,"MAC mismatch"):
            self.run_stream(self.wave(1)[0])
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],3)

    def test_changed_rehashed_prefix_and_truncated_prefix_fail_closed(self):
        self.run_stream(*self.wave(0))
        path=self.path/"00000001.json"
        original=path.read_bytes()
        value=json.loads(original)
        value["timeline"]["analysis_status"]="FORGED"
        value["content_hash"]=_digest({k:v for k,v in value.items() if k!="content_hash"})
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,"prefix file differs"):
            self.run_stream(self.wave(1)[0])
        path.write_bytes(original)
        (self.path/"00000003.json").unlink()
        with self.assertRaisesRegex(ValueError,"prefix missing"):
            self.run_stream(self.wave(1)[0])

    def test_rehashed_uncheckpointed_tail_still_requires_exact_replay(self):
        self.run_stream(*self.wave(0))
        store.consume_observation_stream(self.path,source(self.wave(1)[0]),io.StringIO())
        path=self.path/"00000004.json"
        value=json.loads(path.read_text())
        value["timeline"]["analysis_status"]="FORGED"
        value["content_hash"]=_digest({k:v for k,v in value.items() if k!="content_hash"})
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,"exact receipt replay"):
            self.run_stream(self.wave(1)[1])
        self.assertFalse((self.path/"00000005.json").exists())

    def test_private_key_and_runtime_are_required(self):
        self.run_stream(*self.wave(0))
        with patch.object(checkpoint,"_runtime",return_value="changed-runtime"):
            with self.assertRaisesRegex(ValueError,"runtime mismatch"):
                self.run_stream(self.wave(1)[0])
        self.key.chmod(0o644)
        with self.assertRaisesRegex(ValueError,"private owner-controlled"):
            self.run_stream(self.wave(1)[0])
        self.key.chmod(0o600)
        link=self.root/"linked.key"
        link.symlink_to(self.key)
        with self.assertRaises(OSError):
            self.run_stream(self.wave(1)[0],key=link)
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],3)

    def test_failed_cache_replace_keeps_old_checkpoint_and_authoritative_commit(self):
        self.run_stream(*self.wave(0))
        before=self.cache.read_bytes()
        with patch.object(checkpoint.os,"replace",side_effect=OSError("simulated failure")):
            with self.assertRaisesRegex(OSError,"receipt may already be committed"):
                self.run_stream(self.wave(1)[0],every=1)
        self.assertEqual(self.cache.read_bytes(),before)
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],4)
        rows=self.run_stream(self.wave(1)[0])
        self.assertEqual(rows[0]["recovery"]["receipt_checkpoints_replayed"],1)
        self.assertEqual(rows[0]["receipt"]["status"],"DUPLICATE")
        self.assert_oracle(rows)

    def test_actual_cli_without_recovery_cache_replays_authoritative_receipts(self):
        out=io.StringIO()
        with patch("sys.stdin",source(*self.wave(0))),redirect_stdout(out):
            self.assertEqual(main(["observation","stream",str(self.path),"--checkpoint-key",
                str(self.key),"--checkpoint-every","2"]),0)
        rows=[json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(rows),3)
        legacy=io.StringIO()
        online.consume_observation_tracking_stream(self.path,source(self.wave(0)[0]),legacy)
        row=json.loads(legacy.getvalue())
        self.assertNotIn("recovery",row)
        self.assertEqual(row["receipt"]["status"],"DUPLICATE")
        self.assert_oracle(rows+[row])
