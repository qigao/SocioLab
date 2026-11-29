"""Live owner-local delivery and durable cursor catch-up on real receipt files."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from sociolab import observation_changes as changes
from sociolab import observation_store as store
from sociolab import observation_stream as online
from sociolab.cli import main
from sociolab.semantic_llm import _digest
from test_observation_protocol import fixture, ACTORS
from test_observation_store import request, when
from test_observation_stream import source


class _Input:
    def __init__(self):
        self.lines=Queue()

    def readline(self,_limit):
        return self.lines.get(timeout=10)


class _Output:
    def __init__(self):
        self.rows=Queue()

    def write(self,line):
        self.rows.put(json.loads(line))

    def flush(self):
        pass


@unittest.skipUnless(os.name=="posix","shared receipt store requires POSIX flock")
class ObservationChangeTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.path=self.root/"store"
        self.f,self.p=fixture()
        store.initialize_observation_store(self.path,self.f)

    def wave(self,i):
        day=7*(i+1)
        return [request(f"rel-{i}","submit",when(day,1),self.p[2*i]),
            request(f"beh-{i}","submit",when(day,1,1),self.p[2*i+1]),
            request(f"close-{i}","advance",when(day+1))]

    def write(self,*requests,**kwargs):
        out=io.StringIO()
        online.consume_observation_tracking_stream(self.path,source(*requests),out,
            emit_changes=True,**kwargs)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def start_live(self):
        feed=changes.ObservationChangeFeed()
        incoming,outgoing=_Input(),_Output()
        errors=Queue()
        def writer():
            try:
                online.consume_observation_tracking_stream(self.path,incoming,outgoing,
                    change_feed=feed,emit_changes=True)
            except Exception as error:
                errors.put(error)
        worker=Thread(target=writer)
        worker.start()
        def cleanup():
            incoming.lines.put("")
            worker.join(15)
            self.assertFalse(worker.is_alive())
        self.addCleanup(cleanup)
        self.assertTrue(feed.wait_ready(10))
        return feed,incoming,outgoing,worker,errors

    def send(self,incoming,outgoing,req):
        incoming.lines.put(json.dumps(req)+"\n")
        return outgoing.rows.get(timeout=10)

    def test_actual_live_delivery_and_duplicate_not_broadcast(self):
        feed,inp,out,worker,errors=self.start_live()
        sub=feed.subscribe(capacity=4)
        baseline=sub.last_delivered_cursor
        self.assertEqual(baseline["sequence"],0)
        rows=[]
        for req in self.wave(0):
            row=self.send(inp,out,req)
            rows.append(row)
            event=sub.get(timeout=2)
            self.assertEqual(event,row["change_event"])
            self.assertEqual(event["cursor"]["checkpoint_hash"],row["receipt"]["checkpoint_hash"])
        duplicate=self.send(inp,out,self.wave(0)[0])
        self.assertEqual(duplicate["receipt"]["status"],"DUPLICATE")
        self.assertIsNone(duplicate["change_event"])
        with self.assertRaises(TimeoutError):
            sub.get(timeout=0)
        inp.lines.put("")
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertTrue(errors.empty())
        self.assertIsNone(sub.get(timeout=0))
        page=changes.read_observation_changes(self.path,after=baseline)
        self.assertEqual(page["events"],[row["change_event"] for row in rows])

    def test_slow_subscriber_overrun_does_not_block_writer_and_resume_exactly(self):
        feed,inp,out,worker,errors=self.start_live()
        slow=feed.subscribe(capacity=1)
        fast=feed.subscribe(capacity=4)
        first=self.send(inp,out,self.wave(0)[0])
        first_event=slow.get(timeout=2)
        self.assertEqual(first_event,first["change_event"])
        self.assertEqual(fast.get(timeout=2),first_event)
        rows=[self.send(inp,out,req) for req in self.wave(0)[1:]]
        with self.assertRaises(changes.SubscriptionOverrun) as raised:
            slow.get(timeout=0)
        cursor=raised.exception.last_delivered_cursor
        self.assertEqual(cursor,first_event["cursor"])
        resumed=feed.subscribe(after=cursor,capacity=2)
        for row in rows:
            self.assertEqual(fast.get(timeout=2),row["change_event"])
            self.assertEqual(resumed.get(timeout=2),row["change_event"])
        inp.lines.put("")
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertTrue(errors.empty())

    def test_receipt_coverage_graph_behavior_and_adjacent_changes_are_separate(self):
        rows=self.write(*self.wave(0),*self.wave(1))
        events=[r["change_event"] for r in rows]
        first=events[0]["wave_changes"][0]
        self.assertFalse(first["flags"]["observed_graph_changed"])
        self.assertTrue(first["flags"]["receipt_coverage_changed"])
        self.assertTrue(first["flags"]["evidence_changed"])
        closed=events[2]["wave_changes"][0]
        self.assertTrue(closed["flags"]["observed_graph_changed"])
        self.assertTrue(closed["flags"]["receipt_window_changed"])
        self.assertTrue(closed["flags"]["behavior_distribution_changed"])
        self.assertEqual(closed["same_point_comparison"]["status"],"NOT_RUN")
        pair=events[-1]["adjacent_changes"][0]["after"]
        self.assertEqual((pair["from_wave_id"],pair["to_wave_id"]),("w0","w1"))
        self.assertIn("observed_additions",pair["relation"])
        self.assertIn("increased",pair["behavior"])
        self.assertNotIn("structure",pair)
        self.assertEqual(pair["relation"]["status"],"COMPARABLE")
        slot=next(s for s in rows[-1]["receipt"]["slots"]
            if s["wave_id"]=="w0" and s["stream"]=="relation")
        amended=deepcopy(self.p[0])
        amended["source_revision"]="late-change-event"
        late=self.write(request("late","revise",when(16),amended,
            slot["active_packet_hash"],"synthetic-review:late"))[0]["change_event"]
        wave=late["wave_changes"][0]
        self.assertTrue(wave["flags"]["observed_graph_changed"])
        self.assertTrue(wave["flags"]["projection_coverage_changed"])
        self.assertEqual(wave["same_point_comparison"]["status"],"NOT_RUN")
        self.assertIsNone(wave["same_point_comparison"]["aggregate"])
        self.assertNotEqual(late["adjacent_changes"][0]["before"],late["adjacent_changes"][0]["after"])
        self.assertEqual(late["meaning"],"RECEIPT_KNOWLEDGE_CHANGE_NOT_CONTINUOUS_SOCIAL_EVENT")
        for event in events+[late]:
            self.assertEqual(event["event_hash"],_digest({k:v for k,v in event.items() if k!="event_hash"}))
            for actor in ACTORS:
                self.assertNotIn(actor,json.dumps(event))

    def test_page_cursor_binding_and_clock_only_event(self):
        rows=self.write(*self.wave(0),request("clock","advance",when(9)))
        first=changes.read_observation_changes(self.path,limit=2)
        self.assertEqual(first["events"][0]["kind"],"INITIALIZED")
        self.assertTrue(first["has_more"])
        second=changes.read_observation_changes(self.path,after=first["next_cursor"],limit=3)
        self.assertEqual(first["events"][1:]+second["events"],[r["change_event"] for r in rows])
        self.assertFalse(second["has_more"])
        self.assertEqual(second["events"][-1]["wave_changes"],[])
        self.assertEqual(second["events"][-1]["adjacent_changes"],[])
        empty=changes.read_observation_changes(self.path,after=second["next_cursor"])
        self.assertEqual(empty["events"],[])
        self.assertEqual(empty["next_cursor"],second["next_cursor"])
        forged=deepcopy(second["next_cursor"])
        forged["checkpoint_hash"]="sha256:"+"0"*64
        with self.assertRaisesRegex(ValueError,"exact committed"):
            changes.read_observation_changes(self.path,after=forged)

    def test_withdrawal_removes_adjacent_analysis_not_observed_relationships(self):
        self.write(*self.wave(0),*self.wave(1))
        withdrawn=deepcopy(self.p[5])
        withdrawn["actor_status"][0]="WITHDRAWN"
        withdrawn["measurements"][0]=None
        event=self.write(request("withdraw","submit",when(21,1),withdrawn))[0]["change_event"]
        self.assertTrue(event["withdrawal_changed"])
        self.assertTrue(event["withdrawal_seen"])
        self.assertEqual(event["analysis_status"],"WITHHELD")
        self.assertTrue(event["adjacent_changes"])
        self.assertTrue(all(p["after"] is None for p in event["adjacent_changes"]))
        self.assertTrue(all(v["after"]["edge_count"]==0 for v in event["wave_changes"]))
        self.assertTrue(all(v["same_point_comparison"]["aggregate"] is None
            for v in event["wave_changes"]))

    def test_authenticated_restart_and_cli_emit_match_offline_history(self):
        key=self.root/"cache.key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        first=self.write(*self.wave(0),checkpoint_key=key)
        out=io.StringIO()
        with patch("sys.stdin",source(*self.wave(1),self.wave(0)[0])),redirect_stdout(out):
            self.assertEqual(main(["observation","stream",str(self.path),"--checkpoint-key",
                str(key),"--emit-changes"]),0)
        later=[json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(later[0]["recovery"]["receipt_checkpoints_replayed"],0)
        self.assertIsNone(later[-1]["change_event"])
        cursor_file=self.root/"cursor.json"
        cursor_file.write_text(json.dumps(first[-1]["change_event"]["cursor"]))
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["observation","changes",str(self.path),"--after",
                str(cursor_file),"--limit","3"]),0)
        self.assertEqual(json.loads(out.getvalue())["events"],[r["change_event"] for r in later[:-1]])

    def test_committed_event_survives_failed_output_and_feed_closes(self):
        class Broken(io.StringIO):
            def flush(self):
                raise OSError("simulated output loss")
        feed=changes.ObservationChangeFeed()
        with self.assertRaisesRegex(OSError,"may already be committed"):
            online.consume_observation_tracking_stream(self.path,source(self.wave(0)[0]),Broken(),
                change_feed=feed,emit_changes=True)
        self.assertTrue(feed._closed)
        page=changes.read_observation_changes(self.path)
        self.assertEqual(len(page["events"]),2)
        self.assertEqual(page["events"][1]["cursor"]["sequence"],1)
        self.assertIsNone(self.write(self.wave(0)[0])[0]["change_event"])

    def test_failed_projection_does_not_publish_and_tampering_rejects_catchup(self):
        feed=changes.ObservationChangeFeed()
        with patch.object(online._IncrementalProjection,"_apply_network",
                side_effect=RuntimeError("simulated projection error")):
            with self.assertRaisesRegex(RuntimeError,"projection error"):
                online.consume_observation_tracking_stream(self.path,source(self.wave(0)[0]),
                    io.StringIO(),change_feed=feed)
        self.assertTrue(feed._closed)
        self.assertEqual(len(changes.read_observation_changes(self.path)["events"]),1)
        self.write(self.wave(0)[0])
        path=self.path/"00000001.json"
        saved=json.loads(path.read_text())
        saved["timeline"]["analysis_status"]="FORGED"
        saved["content_hash"]=_digest({k:v for k,v in saved.items() if k!="content_hash"})
        path.write_text(json.dumps(saved))
        with self.assertRaisesRegex(ValueError,"exact receipt replay"):
            changes.read_observation_changes(self.path)
