"""Real committed-cursor analysis scheduling, not a timing-based smoke test."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
from queue import Queue
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

from sociolab import observation_analysis as analysis
from sociolab import observation_store as store
from sociolab import observation_stream as stream
from sociolab.cli import main
from sociolab.semantic_llm import _digest
from test_observation_protocol import fixture, ACTORS
from test_observation_store import request, when
from test_observation_changes import _Input, _Output


@unittest.skipUnless(sys.platform=="linux","supervised live analysis requires Linux")
class ObservationAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"store"
        self.f,self.p=fixture()
        store.initialize_observation_store(self.path,self.f)

    def wave(self,i):
        day=7*(i+1)
        return [request(f"rel-{i}","submit",when(day,1),self.p[2*i]),
            request(f"beh-{i}","submit",when(day,1,1),self.p[2*i+1]),
            request(f"close-{i}","advance",when(day+1))]

    def start(self):
        worker=analysis.ObservationAnalysisWorker()
        incoming,outgoing=_Input(),_Output()
        errors=Queue()
        def write():
            try:
                stream.consume_observation_tracking_stream(self.path,incoming,outgoing,
                    emit_changes=True,analysis_worker=worker)
            except BaseException as error:
                errors.put(error)
        writer=Thread(target=write)
        writer.start()
        def cleanup():
            incoming.lines.put("")
            writer.join(15)
            self.assertFalse(writer.is_alive())
        self.addCleanup(cleanup)
        self.assertTrue(worker.wait_ready(10))
        return worker,incoming,outgoing,writer,errors

    def send(self,incoming,outgoing,req):
        incoming.lines.put(json.dumps(req)+"\n")
        return outgoing.rows.get(timeout=10)

    def test_slow_analysis_never_blocks_next_receipt_and_only_latest_cursor_publishes(self):
        entered,release=Event(),Event()
        seen=[]
        compute_pids=set()
        actual=analysis._ComputeProcess.execute
        def delayed(compute,job):
            seq=job[0]["sequence"]
            seen.append(seq)
            pid,result=actual(compute,job)
            if seq==3:
                # Hold the actual child result at the publication boundary.
                entered.set()
                if not release.wait(15):
                    raise AssertionError("test did not release held analysis")
            compute_pids.add(pid)
            return pid,result
        with patch.object(analysis._ComputeProcess,"execute",delayed):
            worker,inp,out,writer,errors=self.start()
            try:
                rows=[self.send(inp,out,req) for req in self.wave(0)]
                old=rows[-1]["change_event"]["cursor"]
                self.assertTrue(entered.wait(10))
                rows.extend(self.send(inp,out,req) for req in self.wave(1))
                latest=rows[-1]["change_event"]["cursor"]
                self.assertEqual(latest["sequence"],6)
                self.assertEqual(worker.latest_cursor(),latest)
                self.assertEqual(worker.resource_status(),{"latest_sequence":6,
                    "running_sequence":3,"pending_sequence":6,"result_ready":False,
                    "closing":False,"closed":False})
                self.assertFalse(rows[-1]["receipt"]["timeline"]["structural_analysis_included"])
                self.assertNotIn("network_structure",rows[-1]["receipt"]["timeline"]["waves"][0])
                self.assertNotIn("joint_degree_behavior",rows[-1]["receipt"]["timeline"]["adjacent_changes"][0])
                self.assertNotIn("joint_community_behavior",rows[-1]["receipt"]["timeline"]["adjacent_changes"][0])
                with self.assertRaises(analysis.AnalysisSuperseded):
                    worker.wait_for(old,timeout=0)
                with self.assertRaises(TimeoutError):
                    worker.wait_for(latest,timeout=0)
                forged=deepcopy(latest)
                forged["checkpoint_hash"]="sha256:"+"0"*64
                with self.assertRaisesRegex(ValueError,"current committed cursor"):
                    worker.wait_for(forged,timeout=0)
                retry=self.send(inp,out,self.wave(0)[0])
                self.assertEqual(retry["receipt"]["status"],"DUPLICATE")
                self.assertEqual(worker.latest_cursor(),latest)
            finally:
                release.set()
            result=worker.wait_for(latest,timeout=10)
            self.assertEqual(worker.resource_status(),{"latest_sequence":6,
                "running_sequence":None,"pending_sequence":None,"result_ready":True,
                "closing":False,"closed":False})
            self.assertEqual(result["cursor"],latest)
            self.assertEqual(result["endpoint_hash"],rows[-1]["receipt"]["timeline"]["result_hash"])
            self.assertEqual(result["timeline"]["waves"][0]["network_structure"]["status"],"OK")
            self.assertEqual(result["timeline"]["adjacent_changes"][0]["structure"]["status"],"OK")
            community=result["timeline"]["adjacent_changes"][0]["joint_community_behavior"]
            self.assertEqual(community["status"],"COMPARABLE")
            self.assertEqual(community["comparable_actors"],4)
            self.assertEqual(sum(community["lineage_counts"]["increased"].values()),3)
            self.assertEqual(sum(community["alignment_counts"]["decreased"].values()),1)
            joint=result["timeline"]["adjacent_changes"][0]["joint_degree_behavior"]
            self.assertEqual(joint["status"],"COMPARABLE")
            self.assertEqual(joint["outgoing"]["counts"]["increased"]["same"],3)
            self.assertEqual(joint["incoming"]["counts"]["decreased"]["same"],1)
            self.assertEqual(joint["outgoing"]["turnover_counts"]["increased"]["mixed_balanced"],3)
            self.assertEqual(joint["incoming"]["partner_change_counts"]["decreased"],{"additions":1,"removals":1})
            self.assertEqual(result["result_hash"],_digest({k:v for k,v in result.items() if k!="result_hash"}))
            self.assertFalse({4,5}&set(seen))
            self.assertEqual(seen.count(6),1)
            self.assertEqual(len(compute_pids),1)
            self.assertNotIn(os.getpid(),compute_pids)
            self.assertEqual(worker._compute_pid,next(iter(compute_pids)))
            result["timeline"]["waves"].clear()
            self.assertEqual(len(worker.wait_for(latest,timeout=0)["timeline"]["waves"]),2)
            inp.lines.put("")
            writer.join(15)
            self.assertFalse(writer.is_alive())
            self.assertTrue(errors.empty())
            from multiprocessing import active_children
            self.assertNotIn(worker._compute_pid,{child.pid for child in active_children()})
        expected=worker.wait_for(latest,timeout=0)
        self.assertEqual(analysis.analyze_observation_store(self.path),expected)
        output=io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["observation","analyze",str(self.path)]),0)
        self.assertEqual(json.loads(output.getvalue()),expected)
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps(expected))

    def test_withdrawal_supersedes_running_analysis_and_withholds_current_result(self):
        entered,release=Event(),Event()
        actual=analysis._ComputeProcess.execute
        def delayed(compute,job):
            if job[0]["sequence"]==3:
                entered.set()
                if not release.wait(15):
                    raise AssertionError("test did not release held analysis")
            return actual(compute,job)
        with patch.object(analysis._ComputeProcess,"execute",delayed):
            worker,inp,out,writer,errors=self.start()
            try:
                rows=[self.send(inp,out,req) for req in self.wave(0)]
                previous=rows[-1]["change_event"]["cursor"]
                self.assertTrue(entered.wait(10))
                withdrawn=deepcopy(self.p[3])
                withdrawn["actor_status"][0]="WITHDRAWN"
                withdrawn["measurements"][0]=None
                row=self.send(inp,out,request("withdraw","submit",when(14,1),withdrawn))
                latest=row["change_event"]["cursor"]
                self.assertTrue(row["receipt"]["withdrawal_seen"])
                with self.assertRaises(analysis.AnalysisSuperseded):
                    worker.wait_for(previous,timeout=0)
            finally:
                release.set()
            inp.lines.put("")
            writer.join(15)
            self.assertFalse(writer.is_alive())
            self.assertTrue(errors.empty())
            result=worker.wait_for(latest,timeout=0)
            self.assertEqual(result["timeline"]["analysis_status"],"WITHHELD")
            self.assertEqual(result["timeline"]["waves"],[])
            self.assertEqual(result["timeline"]["adjacent_changes"],[])

    def test_compute_process_death_propagates_without_rewriting_committed_receipt(self):
        fail,entered=Event(),Event()
        actual=analysis._ComputeProcess.execute
        def broken(compute,job):
            if job[0]["sequence"]==3:
                entered.set()
                if not fail.wait(15):
                    raise AssertionError("test did not release held analysis")
                # The real child has been killed while this job was selected.
                # The next submission must fail; the owner never respawns.
            return actual(compute,job)
        with patch.object(analysis._ComputeProcess,"execute",broken):
            worker,inp,out,writer,errors=self.start()
            try:
                initial=worker.latest_cursor()
                worker.wait_for(initial,timeout=10)
                pid=worker._compute_pid
                self.assertNotEqual(pid,os.getpid())
                rows=[self.send(inp,out,req) for req in self.wave(0)]
                cursor=rows[-1]["change_event"]["cursor"]
                self.assertTrue(entered.wait(10))
                os.kill(pid,signal.SIGKILL)
            finally:
                fail.set()
            with self.assertRaisesRegex(RuntimeError,"authoritative receipts remain committed"):
                worker.wait_for(cursor,timeout=10)
            with self.assertRaisesRegex(RuntimeError,"authoritative receipts remain committed"):
                worker.resource_status()
            inp.lines.put(json.dumps(self.wave(1)[0])+"\n")
            writer.join(15)
            self.assertFalse(writer.is_alive())
            error=errors.get(timeout=1)
            self.assertIsInstance(error,RuntimeError)
            self.assertIsInstance(error.__cause__,analysis.ComputeProcessError)
        saved=store.inspect_observation_store(self.path)
        self.assertEqual(saved["sequence"],3)
        self.assertEqual(saved["checkpoint_hash"],cursor["checkpoint_hash"])
        self.assertTrue(out.rows.empty())
        self.assertEqual(analysis.analyze_observation_store(self.path)["cursor"],cursor)


    def test_hard_deadline_kills_stopped_compute_and_preserves_committed_receipt(self):
        worker,inp,out,writer,errors=self.start()
        initial=worker.latest_cursor()
        worker.wait_for(initial,timeout=10)
        pid=worker._compute_pid
        self.assertNotEqual(pid,os.getpid())
        # The initial result proves startup completed. Stop the real child
        # before submitting another job; no cooperative cancellation can work.
        os.kill(pid,signal.SIGSTOP)
        try:
            with patch.object(analysis,"ANALYSIS_JOB_TIMEOUT_SECONDS",1):
                row=self.send(inp,out,self.wave(0)[0])
                cursor=row["change_event"]["cursor"]
                with self.assertRaisesRegex(RuntimeError,"authoritative receipts remain committed") as raised:
                    worker.wait_for(cursor,timeout=10)
                self.assertIsInstance(raised.exception.__cause__,analysis.AnalysisDeadlineExceeded)
                inp.lines.put(json.dumps(self.wave(0)[1])+"\n")
                writer.join(15)
                self.assertFalse(writer.is_alive())
                self.assertIsInstance(errors.get(timeout=1).__cause__,analysis.AnalysisDeadlineExceeded)
        finally:
            # Resume only a still-live child owned by this worker after a
            # failed assertion, so test cleanup cannot strand it stopped.
            if writer.is_alive():
                try:
                    os.kill(pid,signal.SIGCONT)
                except ProcessLookupError:
                    pass
        from multiprocessing import active_children
        self.assertNotIn(pid,{child.pid for child in active_children()})
        saved=store.inspect_observation_store(self.path)
        self.assertEqual(saved["sequence"],1)
        self.assertEqual(saved["checkpoint_hash"],cursor["checkpoint_hash"])
        self.assertTrue(out.rows.empty())

    def test_kernel_owner_death_guard_terminates_even_stopped_child(self):
        # Use a distinct owner process and its real spawned computation.
        # A stopped child cannot run a Python watchdog; the kernel guard
        # must still end it when the creating owner dies.
        code="""
import signal
from sociolab import observation_analysis as a
from sociolab import observation_store as s
from test_observation_protocol import fixture
with a._ComputeProcess() as child:
    frozen,_=fixture()
    pid,result=child.execute(a._job(s._initial(frozen)))
    print(pid,flush=True)
    signal.pause()
"""
        owner=subprocess.Popen([sys.executable,"-c",code],stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,text=True)
        pidfd=None
        try:
            from select import select
            self.assertTrue(select([owner.stdout],[],[],15)[0])
            line=owner.stdout.readline()
            self.assertTrue(line.strip().isdigit(),line)
            pid=int(line)
            self.assertNotEqual(pid,owner.pid)
            # Use a process descriptor, never a subsequently recycled PID,
            # for both the death observation and failure cleanup.
            pidfd=os.pidfd_open(pid)
            signal.pidfd_send_signal(pidfd,signal.SIGSTOP)
            owner.kill()
            owner.wait(timeout=10)
            self.assertTrue(select([pidfd],[],[],10)[0],
                "compute child still executing after owner death")
        finally:
            if owner.poll() is None:
                owner.kill()
                owner.wait(timeout=10)
            if pidfd is not None:
                try:
                    if not select([pidfd],[],[],0)[0]:
                        signal.pidfd_send_signal(pidfd,signal.SIGKILL)
                finally:
                    os.close(pidfd)
            owner.communicate(timeout=10)
