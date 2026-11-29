"""Actual local receipt commits, revision history, and recovery boundaries."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import timedelta
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sociolab import observation_store as store
from sociolab import observation_timeline as ot
from sociolab.cli import main
from sociolab.semantic_llm import _digest
from test_observation_protocol import fixture,protocol,at,BASE,ACTORS,set_relation

ARCHIVE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-observation-timeline.json"


def when(days=0,hours=0,minutes=0):
    return (BASE+timedelta(days=days,hours=hours,minutes=minutes)).isoformat().replace("+00:00","Z")


def request(rid,kind,instant,packet=None,predecessor=None,review=None):
    raw=deepcopy(packet)
    if raw is not None:
        raw["received_at"]=None
    return {"schema":store.REQUEST,"request_id":rid,"operation":kind,"at":instant,
        "packet":raw,"predecessor":predecessor,"review_ref":review}


def stream(path,*requests):
    output=io.StringIO()
    count=store.consume_observation_stream(path,
        io.StringIO("".join(json.dumps(r)+"\n" for r in requests)),output)
    return count,[json.loads(line) for line in output.getvalue().splitlines()]


@unittest.skipUnless(os.name=="posix","shared receipt store requires POSIX flock")
class ObservationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"store"
        self.f,self.p=fixture()
        self.first=store.initialize_observation_store(self.path,self.f)

    def submit_pair(self):
        a=request("rel-0","submit",when(7,1),self.p[0])
        b=request("beh-0","submit",when(7,1,1),self.p[1])
        return stream(self.path,a,b)[1]

    def test_exact_prior_actual_timeline_evidence(self):
        with ARCHIVE.open(encoding="utf-8") as f:
            a=json.load(f)
        self.assertEqual(a["head_sha"],"9b30f365119a7674c2574212b482a0ab4f25ccbc")
        self.assertEqual(a["run_id"],46221727333)
        self.assertEqual(a["core_tests"],328)
        r=a["report"]
        self.assertEqual(r["result_hash"],"sha256:d130f85015b0f13976b0e60fc20f19fca373e0b468fad8528afcea6b75b5c318")
        self.assertEqual(r["result_hash"],_digest({k:v for k,v in r.items() if k!="result_hash"}))
        self.assertEqual(r["preflight"]["complete_wave_count"],3)
        self.assertEqual(r["adjacent_changes"][0]["relation"]["coverage_lost"],1)
        self.assertEqual(r["adjacent_changes"][1]["relation"]["coverage_gained"],1)
        self.assertEqual(r["adjacent_changes"][1]["relation"]["observed_additions"],0)

    def test_actual_incremental_closed_wave_equals_existing_timeline(self):
        first,second=self.submit_pair()
        self.assertEqual(first["sequence"],1)
        self.assertEqual(second["sequence"],2)
        self.assertEqual(second["timeline"]["analysis_status"],"PENDING")
        _,[closed]=stream(self.path,request("close-0","advance",when(8)))
        self.assertEqual(closed["sequence"],3)
        self.assertEqual(closed["previous_checkpoint_hash"],second["checkpoint_hash"])
        self.assertEqual(closed["timeline"]["preflight"]["complete_wave_count"],1)
        expected=deepcopy(self.p[:2])
        expected[0]["received_at"]=when(7,1)
        expected[1]["received_at"]=when(7,1,1)
        self.assertEqual(closed["timeline"],ot.observation_timeline(self.f,expected,as_of=when(8)))
        head=store.inspect_observation_store(self.path)
        self.assertEqual(head["timeline"],closed["timeline"])
        self.assertEqual(head["checkpoint_hash"],closed["checkpoint_hash"])
        self.assertEqual(store.inspect_observation_store(self.path,sequence=2)["timeline"],second["timeline"])
        self.assertEqual(store.inspect_observation_store(self.path,sequence=0)["timeline"],self.first["timeline"])
        self.assertEqual(len(list(self.path.glob("*.json"))),4)
        self.assertEqual(self.path.stat().st_mode&0o777,0o700)
        for file in self.path.glob("*.json"):
            self.assertEqual(file.stat().st_mode&0o777,0o600)
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps(closed))

    def test_explicit_predeadline_revision_replaces_only_current_version(self):
        a=self.submit_pair()[0]
        prior_hash=a["slots"][0]["active_packet_hash"]
        amended=deepcopy(self.p[0])
        amended["source_revision"]="corrected-rel-0"
        set_relation(amended,0,1,0)
        _,[changed]=stream(self.path,request("rev-0","revise",when(7,1,30),amended,
            prior_hash,"synthetic-review:fixture-review"))
        slot=next(s for s in changed["slots"] if s["stream"]=="relation")
        self.assertEqual(slot["version_count"],2)
        self.assertNotEqual(slot["active_packet_hash"],prior_hash)
        self.assertEqual(changed["superseded_packet_hash"],prior_hash)
        _,[closed]=stream(self.path,request("close-0","advance",when(8)))
        self.assertEqual(closed["timeline"]["waves"][0]["network_structure"]["directed_edge_count"],3)
        self.assertEqual(store.inspect_observation_store(self.path,sequence=1)["slots"][0]["active_packet_hash"],prior_hash)
        self.assertFalse(closed["review_authority_verified"])

    def test_late_revision_withholds_on_time_measurement_and_preserves_issued_checkpoint(self):
        a=self.submit_pair()[0]
        _,[closed]=stream(self.path,request("close-0","advance",when(8)))
        amended=deepcopy(self.p[0])
        amended["source_revision"]="late-relation-0"
        _,[later]=stream(self.path,request("late-rev","revise",when(9),amended,
            a["slots"][0]["active_packet_hash"],"synthetic-review:late"))
        row=later["timeline"]["waves"][0]
        self.assertEqual(row["relation_coverage"]["status"],"LATE")
        self.assertEqual(row["relation_coverage"]["unknown"],12)
        self.assertEqual(row["network_structure"]["status"],"NOT_RUN")
        self.assertEqual(store.inspect_observation_store(self.path,sequence=3)["timeline"],closed["timeline"])
        self.assertFalse(later["historical_reports_rewritten"])

    def test_retraction_creates_tombstone_not_zero_graph(self):
        a=self.submit_pair()[0]
        predecessor=a["slots"][0]["active_packet_hash"]
        _,[retracted]=stream(self.path,request("retract-0","retract",when(8),
            predecessor=predecessor,review="synthetic-review:withdraw-record"))
        slot=next(s for s in retracted["slots"] if s["stream"]=="relation")
        self.assertEqual(slot["status"],"RETRACTED")
        self.assertIsNone(slot["active_packet_hash"])
        self.assertEqual(slot["version_count"],2)
        self.assertEqual(retracted["timeline"]["waves"][0]["relation_coverage"]["status"],"MISSING")
        self.assertEqual(retracted["timeline"]["waves"][0]["network_structure"]["status"],"NOT_RUN")
        with self.assertRaisesRegex(ValueError,"receipt history"):
            stream(self.path,request("resubmit","submit",when(9),self.p[0]))
        with self.assertRaisesRegex(ValueError,"current active"):
            stream(self.path,request("retract-again","retract",when(9),predecessor=predecessor,
                review="synthetic-review:invalid"))

    def test_withdrawal_sticks_after_replacement_and_retraction(self):
        packet=deepcopy(self.p[1])
        packet["actor_status"][0]="WITHDRAWN"
        packet["measurements"][0]=None
        _,[a]=stream(self.path,request("withdraw","submit",when(7,1),packet))
        self.assertTrue(a["withdrawal_seen"])
        self.assertEqual(a["timeline"]["analysis_status"],"WITHHELD")
        amended=deepcopy(self.p[1])
        amended["source_revision"]="revised-beh-0"
        _,[b]=stream(self.path,request("attempt-replace","revise",when(7,1,10),amended,
            a["slots"][0]["active_packet_hash"],"synthetic-review:fixture"))
        self.assertTrue(b["withdrawal_seen"])
        self.assertIn("WITHDRAWAL_REQUIRES_RESEARCH_GOVERNANCE_REVIEW",b["timeline"]["preflight"]["blockers"])
        _,[c]=stream(self.path,request("retract-beh","retract",when(8),
            predecessor=b["slots"][0]["active_packet_hash"],review="synthetic-review:fixture"))
        self.assertTrue(c["withdrawal_seen"])
        self.assertEqual(c["timeline"]["analysis_reason"],"withdrawal_requires_governance_review")
        self.assertEqual(c["timeline"]["waves"],[])

    def test_idempotent_retry_returns_original_commit_without_new_version(self):
        req=request("rel-0","submit",when(7,1),self.p[0])
        _,[a]=stream(self.path,req)
        stream(self.path,request("close-0","advance",when(8)))
        _,[b]=stream(self.path,req)
        self.assertEqual(b["status"],"DUPLICATE")
        self.assertEqual(b["sequence"],1)
        self.assertEqual(b["head_sequence"],2)
        self.assertEqual(b["checkpoint_hash"],a["checkpoint_hash"])
        self.assertEqual(b["timeline"],a["timeline"])
        self.assertEqual(len(list(self.path.glob("*.json"))),3)
        changed=deepcopy(req)
        changed["packet"]["source_revision"]="changed"
        with self.assertRaisesRegex(ValueError,"reused with different"):
            stream(self.path,changed)

    def test_bad_time_revision_predecessor_and_approval_fail_without_commit(self):
        a=self.submit_pair()[0]
        prior=a["slots"][0]["active_packet_hash"]
        amended=deepcopy(self.p[0])
        amended["source_revision"]="rev-new"
        for req,reason in (
            (request("backdated","advance",when(7,1)),"strictly increase"),
            (request("future","advance",when(60)),"retention window"),
            (request("stale","revise",when(8),amended,"sha256:invalid","synthetic-review:fixture"),"current active"),
            (request("wrong-slot","revise",when(8),self.p[1],prior,"synthetic-review:fixture"),"predecessor wave"),
            (request("same-source-revision","revise",when(8),self.p[0],prior,"synthetic-review:fixture"),"source revision"),
            (request("unreviewed","revise",when(8),amended,prior,None),"review reference")):
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                stream(self.path,req)
        raw=request("fake-receipt","submit",when(14,1),self.p[2])
        raw["packet"]["received_at"]=when(14,1)
        with self.assertRaisesRegex(ValueError,"null receipt"):
            stream(self.path,raw)
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],2)

    def test_published_commit_survives_output_loss_and_retry(self):
        req=request("rel-0","submit",when(7,1),self.p[0])
        class Broken(io.StringIO):
            def flush(self):
                raise OSError("lost output")
        with self.assertRaisesRegex(OSError,"already be committed"):
            store.consume_observation_stream(self.path,io.StringIO(json.dumps(req)+"\n"),Broken())
        actual=store.inspect_observation_store(self.path)
        self.assertEqual(actual["sequence"],1)
        _,[again]=stream(self.path,req)
        self.assertEqual(again["status"],"DUPLICATE")
        self.assertEqual(again["checkpoint_hash"],actual["checkpoint_hash"])

    def test_exact_replay_rejects_rehashed_tampering_and_gap(self):
        self.submit_pair()
        path=self.path/"00000002.json"
        saved=json.loads(path.read_text())
        old=deepcopy(saved)
        old["schema"]="sociolab.observation-store-checkpoint.v1"
        old["content_hash"]=_digest({k:v for k,v in old.items() if k!="content_hash"})
        path.write_text(json.dumps(old))
        with self.assertRaisesRegex(ValueError,"invalid observation checkpoint sequence or schema"):
            store.inspect_observation_store(self.path)
        self.assertEqual(json.loads(path.read_text()),old)
        forged=deepcopy(saved)
        forged["timeline"]["preflight"]["complete_wave_count"]=100
        forged["content_hash"]=_digest({k:v for k,v in forged.items() if k!="content_hash"})
        path.write_text(json.dumps(forged))
        with self.assertRaisesRegex(ValueError,"exact receipt replay"):
            store.inspect_observation_store(self.path)
        path.write_text(json.dumps(saved))
        (self.path/"00000001.json").unlink()
        with self.assertRaisesRegex(ValueError,"sequence has a gap"):
            store.inspect_observation_store(self.path)

    def test_private_storage_lock_and_external_scope(self):
        from sociolab.tracking_store import _locked_store
        with _locked_store(self.path):
            with self.assertRaisesRegex(ValueError,"already in use"):
                store.inspect_observation_store(self.path)
        self.path.chmod(0o755)
        with self.assertRaisesRegex(ValueError,"must be private"):
            store.inspect_observation_store(self.path)
        self.path.chmod(0o700)
        p=protocol()
        p.update(origin="external_observation",source_reference="https://example.invalid/study")
        p["authorization"]["status"]="RESEARCH_USE_DECLARED"
        external,_=fixture(p)
        other=Path(self.temp.name)/"external"
        with self.assertRaisesRegex(ValueError,"synthetic protocols only"):
            store.initialize_observation_store(other,external)
        self.assertFalse(other.exists())

    def test_strict_stream_preserves_committed_prefix(self):
        req=request("rel-0","submit",when(7,1),self.p[0])
        for malformed in ('{"x":1,"x":2}', '{"x":NaN}'):
            with self.assertRaises(ValueError):
                store.consume_observation_stream(self.path,io.StringIO(json.dumps(req)+"\n"+malformed+"\n"),io.StringIO())
            self.assertEqual(store.inspect_observation_store(self.path)["sequence"],1)
        with self.assertRaisesRegex(ValueError,"line budget"):
            store.consume_observation_stream(self.path,io.StringIO(" "* (store.MAX_LINE_CHARACTERS+1)),io.StringIO())
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],1)

    def test_actual_cli_store_lifecycle_and_history(self):
        root=Path(self.temp.name)
        path=root/"cli-store"
        protocol_path=root/"frozen.json"
        protocol_path.write_text(json.dumps(self.f),encoding="utf-8")
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["observation","store-init",str(path),str(protocol_path)]),0)
        self.assertEqual(json.loads(out.getvalue())["sequence"],0)
        req=request("rel-0","submit",when(7,1),self.p[0])
        out=io.StringIO()
        with patch("sys.stdin",io.StringIO(json.dumps(req)+"\n")),redirect_stdout(out):
            self.assertEqual(main(["observation","store-run",str(path)]),0)
        self.assertEqual(json.loads(out.getvalue())["sequence"],1)
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["observation","store-inspect",str(path),"--sequence","0"]),0)
        r=json.loads(out.getvalue())
        self.assertEqual(r["sequence"],0)
        self.assertEqual(r["head_sequence"],1)
