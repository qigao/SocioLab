"""Real Unix-socket service lifecycle, recovery and fail-stop contracts."""
from copy import deepcopy
import json
import os
from pathlib import Path
from queue import Queue
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from sociolab import observation_service as service
from sociolab import observation_store as store
from sociolab import observation_changes as changes
from sociolab import observation_stream as stream
from test_observation_protocol import fixture, ACTORS
from test_observation_store import request, when


@unittest.skipUnless(sys.platform=="linux","supervised local service requires Linux")
class ObservationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.path=self.root/"store"
        self.address=self.root/"service.sock"
        self.key=self.root/"cache.key"
        self.key.write_bytes(os.urandom(32))
        self.key.chmod(0o600)
        self.f,self.p=fixture()
        store.initialize_observation_store(self.path,self.f)

    def call(self,method,params):
        return service.call_observation_service(self.address,method,params)

    def ready(self,alive):
        # Only the connection-start boundary is polled, never a computation
        # duration or a guessed readiness sleep.
        deadline=monotonic()+15
        while monotonic()<deadline and alive():
            try:
                return self.call("head",{})
            except (FileNotFoundError,ConnectionRefusedError):
                sleep(.01)
        self.fail("service did not become ready")

    def start_process(self):
        child=subprocess.Popen([sys.executable,"-m","sociolab","observation","serve",
            str(self.path),str(self.address),"--checkpoint-key",str(self.key)],
            stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        def cleanup():
            if child.poll() is None:
                child.terminate()
            try:
                child.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
        self.addCleanup(cleanup)
        head=self.ready(lambda:child.poll() is None)
        return child,head

    def stop_process(self,child):
        self.assertEqual(self.call("shutdown",{}),{"status":"STOPPING"})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        self.assertFalse(self.address.exists())

    def wave(self,i):
        day=7*(i+1)
        return [request(f"rel-{i}","submit",when(day,1),self.p[2*i]),
                request(f"beh-{i}","submit",when(day,1,1),self.p[2*i+1]),
                request(f"close-{i}","advance",when(day+1))]

    def assert_code(self,code,method,params):
        with self.assertRaises(service.ObservationServiceError) as raised:
            self.call(method,params)
        self.assertEqual(raised.exception.code,code)

    def test_actual_cli_process_concurrent_delivery_exact_retry_and_restart(self):
        child,head=self.start_process()
        self.assertEqual(head["receipt"]["sequence"],0)
        self.assertEqual(self.address.stat().st_mode&0o777,0o600)
        with self.assertRaisesRegex(ValueError,"already in use"):
            store.inspect_observation_store(self.path)
        baseline=self.call("changes",{"after":None,"limit":1})["head_cursor"]
        result=Queue()
        def poll():
            try:
                result.put(self.call("next",{"cursor":baseline,"wait_ms":5000}))
            except BaseException as error:
                result.put(error)
        subscriber=Thread(target=poll)
        subscriber.start()
        reqs=self.wave(0)+self.wave(1)
        first=self.call("submit",{"request":reqs[0]})
        subscriber.join(10)
        self.assertFalse(subscriber.is_alive())
        self.assertEqual(result.get(timeout=1),first["change_event"])
        rows=[first]+[self.call("submit",{"request":req}) for req in reqs[1:]]
        latest=rows[-1]["change_event"]["cursor"]
        self.assertEqual(latest["sequence"],6)
        retry=self.call("submit",{"request":reqs[0]})
        self.assertEqual(retry["receipt"]["status"],"DUPLICATE")
        self.assertIsNone(retry["change_event"])
        bad=deepcopy(reqs[0])
        bad["at"]=when(16)
        self.assert_code("REJECTED","submit",{"request":bad})
        self.assert_code("TIMEOUT","next",{"cursor":latest,"wait_ms":0})
        self.assert_code("SUPERSEDED","analysis",{"cursor":baseline,"wait_ms":0})
        forged=deepcopy(latest)
        forged["checkpoint_hash"]="sha256:"+"0"*64
        self.assert_code("INVALID_CURSOR","analysis",{"cursor":forged,"wait_ms":0})
        self.assert_code("INVALID_REQUEST","next",{"cursor":latest,"wait_ms":-1})
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as raw:
            raw.settimeout(5)
            raw.connect(str(self.address))
            raw.sendall(b'{"schema":"x","schema":"y"}\n')
            raw.shutdown(socket.SHUT_WR)
            with raw.makefile("rb") as incoming:
                malformed=json.loads(incoming.readline())
        self.assertEqual(malformed["error"]["code"],"INVALID_REQUEST")
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as raw:
            raw.settimeout(5)
            raw.connect(str(self.address))
            raw.sendall(b"["*3000+b"0"+b"]"*3000+b"\n")
            with raw.makefile("rb") as incoming:
                nested=json.loads(incoming.readline())
        self.assertEqual(nested["error"]["code"],"INVALID_REQUEST")
        page=self.call("changes",{"after":baseline,"limit":service.MAX_CAPACITY})
        self.assertEqual(page["events"],[row["change_event"] for row in rows])
        analysis=self.call("analysis",{"cursor":latest,"wait_ms":5000})
        self.assertEqual(analysis["cursor"],latest)
        self.assertEqual(analysis["endpoint_hash"],rows[-1]["receipt"]["timeline"]["result_hash"])
        self.assertEqual(analysis["timeline"]["waves"][0]["network_structure"]["status"],"OK")
        community=analysis["timeline"]["adjacent_changes"][0]["joint_community_behavior"]
        self.assertEqual(community["status"],"COMPARABLE")
        self.assertEqual(community["comparable_actors"],4)
        self.assertEqual(sum(community["lineage_counts"]["increased"].values()),3)
        self.assertEqual(sum(community["alignment_counts"]["decreased"].values()),1)
        joint=analysis["timeline"]["adjacent_changes"][0]["joint_degree_behavior"]
        self.assertEqual(joint["status"],"COMPARABLE")
        self.assertEqual(joint["incoming"]["counts"]["increased"]["same"],3)
        self.assertEqual(joint["outgoing"]["counts"]["decreased"]["same"],1)
        self.assertEqual(joint["incoming"]["turnover_counts"]["increased"]["mixed_balanced"],3)
        self.assertEqual(joint["outgoing"]["partner_change_counts"]["decreased"],{"additions":1,"removals":1})
        health=self.call("health",{})
        self.assertEqual(health["schema"],service.HEALTH)
        self.assertEqual(health["status"],"RUNNING")
        self.assertEqual(health["transport"],"IPC")
        self.assertIsNone(health["audit"])
        self.assertEqual(health["feed"]["latest_sequence"],latest["sequence"])
        self.assertEqual(health["feed"]["retained_events"],latest["sequence"]+1)
        self.assertEqual(health["analysis"]["latest_sequence"],latest["sequence"])
        self.assertTrue(health["analysis"]["result_ready"])
        self.assertIsNone(health["analysis"]["running_sequence"])
        self.assertIsNone(health["analysis"]["pending_sequence"])
        self.assertEqual(health["connections"]["limit"],service.MAX_CLIENTS)
        self.assertGreaterEqual(health["connections"]["in_use"],1)
        self.assertGreater(health["owner_process"]["peak_rss_kib"],0)
        self.assertGreaterEqual(health["uptime_seconds"],0)
        self.assert_code("INVALID_REQUEST","health",{"extra":1})
        params=self.root/"params.json"
        params.write_text("{}")
        rpc=subprocess.run([sys.executable,"-m","sociolab","observation","rpc",
            str(self.address),"head",str(params)],capture_output=True,text=True,timeout=15)
        self.assertEqual(rpc.returncode,0,rpc.stderr)
        self.assertEqual(json.loads(rpc.stdout)["receipt"]["checkpoint_hash"],latest["checkpoint_hash"])
        self.stop_process(child)
        self.assertEqual(changes.read_observation_changes(self.path,after=baseline,
            limit=service.MAX_CAPACITY),page)
        self.assertEqual(store.inspect_observation_store(self.path)["checkpoint_hash"],latest["checkpoint_hash"])
        from sociolab.observation_analysis import analyze_observation_store
        self.assertEqual(analyze_observation_store(self.path),analysis)
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps([rows,analysis,page,health]))
        child,head=self.start_process()
        self.assertEqual(head["recovery"]["receipt_checkpoints_replayed"],0)
        self.assertEqual(head["receipt"]["checkpoint_hash"],latest["checkpoint_hash"])
        self.assertEqual(self.call("submit",{"request":reqs[0]})["receipt"]["status"],"DUPLICATE")
        self.assertEqual(self.call("analysis",{"cursor":latest,"wait_ms":5000}),analysis)
        # Hold an actual admitted long poll while the external supervisor
        # requests shutdown of the CLI owner PID, not its compute child.
        delivered=Queue()
        def tail():
            try:
                delivered.put(self.call("next",{"cursor":latest,"wait_ms":5000}))
            except BaseException as error:
                delivered.put(error)
        waiter=Thread(target=tail)
        waiter.start()
        try:
            deadline=monotonic()+3
            while monotonic()<deadline:
                if self.call("health",{})["feed"]["subscribers"]==1:
                    break
                sleep(.01)
            else:
                self.fail("long poll was not admitted before signal")
            child.send_signal(signal.SIGINT)
            out,err=child.communicate(timeout=20)
            self.assertEqual(child.returncode,0,(out,err))
            self.assertFalse(self.address.exists())
            waiter.join(10)
            self.assertFalse(waiter.is_alive())
            result=delivered.get(timeout=1)
            self.assertIsInstance(result,service.ObservationServiceError)
            self.assertEqual(result.code,"TIMEOUT")
        finally:
            waiter.join(10)
        self.assertEqual(store.inspect_observation_store(self.path)["checkpoint_hash"],latest["checkpoint_hash"])
        self.assertEqual(analyze_observation_store(self.path),analysis)

    def test_long_poll_capacity_is_bounded_without_blocking_commit(self):
        subscribed=Event()
        errors=Queue()
        delivered=Queue()
        original=changes.ObservationChangeFeed.subscribe
        def observe(feed,**kwargs):
            sub=original(feed,**kwargs)
            subscribed.set()
            return sub
        def run():
            try:
                service.serve_observation_store(self.path,self.address)
            except BaseException as error:
                errors.put(error)
        with patch.object(service,"MAX_WAITERS",1), \
                patch.object(changes.ObservationChangeFeed,"subscribe",observe):
            owner=Thread(target=run)
            owner.start()
            try:
                self.ready(owner.is_alive)
                cursor=self.call("changes",{"after":None,"limit":1})["head_cursor"]
                def poll():
                    try:
                        delivered.put(self.call("next",{"cursor":cursor,"wait_ms":5000}))
                    except BaseException as error:
                        delivered.put(error)
                subscriber=Thread(target=poll)
                subscriber.start()
                self.assertTrue(subscribed.wait(3))
                self.assert_code("BUSY","next",{"cursor":cursor,"wait_ms":0})
                health=self.call("health",{})
                self.assertEqual(health["long_polls"],{"limit":1,"in_use":1,"rejected":1})
                self.assertEqual(health["feed"]["subscribers"],1)
                self.assertGreaterEqual(health["connections"]["in_use"],2)
                row=self.call("submit",{"request":self.wave(0)[0]})
                subscriber.join(10)
                self.assertFalse(subscriber.is_alive())
                self.assertEqual(delivered.get(timeout=1),row["change_event"])
                self.assertEqual(self.call("head",{})["receipt"]["sequence"],1)
                health=self.call("health",{})
                self.assertEqual(health["long_polls"],{"limit":1,"in_use":0,"rejected":1})
                self.assertEqual(health["feed"]["subscribers"],0)
                self.assertEqual(health["feed"]["latest_sequence"],1)
            finally:
                if owner.is_alive():
                    self.call("shutdown",{})
                owner.join(15)
                self.assertFalse(owner.is_alive())
        self.assertTrue(errors.empty())

    def test_drip_fed_incomplete_request_cannot_hold_client_slot_forever(self):
        admitted,finished=Event(),Event()
        errors=Queue()
        actual=service._UnixServer.process_request_thread
        def observed(server,connection,peer):
            admitted.set()
            try:
                return actual(server,connection,peer)
            finally:
                finished.set()
        def run():
            try:
                service.serve_observation_store(self.path,self.address)
            except BaseException as error:
                errors.put(error)
        with patch.object(service,"MAX_CLIENTS",1), \
                patch.object(service,"CONNECTION_LIFETIME_SECONDS",1.0), \
                patch.object(service._UnixServer,"process_request_thread",observed):
            owner=Thread(target=run)
            owner.start()
            try:
                deadline=monotonic()+15
                while monotonic()<deadline and owner.is_alive():
                    try:
                        raw=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
                        raw.connect(str(self.address))
                        break
                    except (FileNotFoundError,ConnectionRefusedError):
                        raw.close()
                        sleep(.01)
                else:
                    self.fail("service did not become ready")
                with raw:
                    raw.settimeout(.2)
                    self.assertTrue(admitted.wait(3))
                    # Keep sending bytes with gaps far below the idle
                    # timeout; never complete an input frame.
                    deadline=monotonic()+5
                    while not finished.is_set() and monotonic()<deadline:
                        try:
                            raw.sendall(b" ")
                            if raw.recv(1)==b"":
                                break
                        except TimeoutError:
                            continue
                        except (BrokenPipeError,ConnectionResetError):
                            break
                    self.assertTrue(finished.wait(3))
                    finished.clear()
                    self.assertEqual(self.call("head",{})["receipt"]["sequence"],0)
                    self.assertTrue(finished.wait(3))
            finally:
                if owner.is_alive():
                    self.call("shutdown",{})
                owner.join(15)
                self.assertFalse(owner.is_alive())
        self.assertTrue(errors.empty())
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],0)

    def test_owner_preparation_failure_stops_service_without_committing_request(self):
        errors=Queue()
        actual=stream._IncrementalProjection.visit
        def fail_at_new_commit(projection,state):
            if state["head"]["sequence"]==1:
                raise RuntimeError("injected projection failure")
            return actual(projection,state)
        def run():
            try:
                service.serve_observation_store(self.path,self.address)
            except BaseException as error:
                errors.put(error)
        with patch.object(stream._IncrementalProjection,"visit",fail_at_new_commit):
            owner=Thread(target=run)
            owner.start()
            try:
                self.ready(owner.is_alive)
                self.assert_code("OWNER_FAILED","submit",{"request":self.wave(0)[0]})
            finally:
                owner.join(15)
                self.assertFalse(owner.is_alive())
        error=errors.get(timeout=1)
        self.assertIsInstance(error,RuntimeError)
        self.assertIsInstance(error.__cause__,RuntimeError)
        self.assertFalse(self.address.exists())
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],0)
        child,head=self.start_process()
        self.assertEqual(head["receipt"]["sequence"],0)
        self.assertEqual(self.call("submit",{"request":self.wave(0)[0]})["receipt"]["sequence"],1)
        self.stop_process(child)

    def test_private_socket_boundary_and_existing_path_not_removed(self):
        exposed=self.root/"exposed"
        exposed.mkdir(mode=0o755)
        with self.assertRaisesRegex(ValueError,"socket directory must be private"):
            service.serve_observation_store(self.path,exposed/"s.sock")
        with self.assertRaisesRegex(ValueError,"outside the observation store"):
            service.serve_observation_store(self.path,self.path/"s.sock")
        self.address.write_text("existing file")
        with self.assertRaises(OSError):
            service.serve_observation_store(self.path,self.address)
        self.assertEqual(self.address.read_text(),"existing file")
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],0)
