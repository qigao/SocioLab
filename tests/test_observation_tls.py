"""Actual TLS 1.3 service transport, certificate admission and method ACLs.

All certificates are generated for this run in a temporary private directory.
No production key, remote service, or mocked TLS handshake is involved.
"""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from queue import Queue
import signal
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from sociolab import observation_service as service
from sociolab import observation_audit as audit
from sociolab.semantic_llm import _digest
from sociolab import observation_store as store
from sociolab import observation_changes as changes
from sociolab.observation_analysis import analyze_observation_store
from test_observation_protocol import fixture, ACTORS
from test_observation_store import request, when
from observation_tls_fixture import _authority, _certificate, _trust_bundle, _fingerprint, issue_client


@unittest.skipUnless(sys.platform=="linux","supervised TLS owner requires Linux")
class ObservationTLSTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pki=TemporaryDirectory(prefix="sl-pki-")
        cls.addClassCleanup(cls.pki.cleanup)
        root=Path(cls.pki.name)
        ca=_authority(root,"trusted-ca")
        other=_authority(root,"untrusted-ca")
        server_cert,server_key=_certificate(root,"server",ca,2,server=True)
        cls.renewed_server_cert,cls.renewed_server_key=_certificate(root,"server-renewed",ca,90,server=True)
        trust=_trust_bundle(root,"trusted",ca)
        other_trust=_trust_bundle(root,"untrusted",other)
        clients={}
        permissions={}
        for serial,(name,methods) in enumerate((
            ("reader",["head","changes","next","analysis"]),
            ("publisher",["submit"]),
            ("administrator",["shutdown"]),
            ("operator",["health"]),
            ("unlisted",[]),
            ("untrusted",[]),
            ("replacement",[])),3):
            client=issue_client(root,name,other if name=="untrusted" else ca,serial,trust)
            clients[name]=client
            if methods:
                permissions[_fingerprint(Path(client["certificate"]))]=methods
        cls.base_server_config={"schema":service.TLS_SERVER,"certificate":str(server_cert),
            "private_key":str(server_key),"trust_bundle":str(trust),"permissions":permissions}
        cls.clients=clients
        cls.other_trust=str(other_trust)
        cls.ca_certificate=str(ca[0])
        cls.revoked_publisher_trust=str(_trust_bundle(root,"revoked-publisher",ca,
            revoked=(clients["publisher"]["certificate"],)))
        cls.revoked_server_trust=str(_trust_bundle(root,"revoked-server",ca,
            revoked=(server_cert,)))

    def setUp(self):
        self.temp=TemporaryDirectory(prefix="sl-tls-")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.path=self.root/"store"
        self.f,self.p=fixture()
        store.initialize_observation_store(self.path,self.f)
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1",0))
            self.port=probe.getsockname()[1]
        self.address=f"127.0.0.1:{self.port}"
        self.config=self.root/"server.json"
        self.audit_path=self.root/"operations.jsonl"
        self.server_config={**deepcopy(self.base_server_config),"audit_file":str(self.audit_path)}
        self.config.write_text(json.dumps(self.server_config))

    def call(self,role,method,params):
        return service.call_observation_service(self.address,method,params,
            tls_config=self.clients[role])

    def ready(self,alive):
        deadline=monotonic()+15
        while monotonic()<deadline and alive():
            try:
                return self.call("reader","head",{})
            except ConnectionRefusedError:
                sleep(.01)
        self.fail("TLS service did not become ready")

    def start(self):
        child=subprocess.Popen([sys.executable,"-m","sociolab","observation","serve",
            str(self.path),self.address,"--tls-config",str(self.config)],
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
        self.ready(lambda:child.poll() is None)
        return child

    def stop(self,child):
        self.assertEqual(self.call("administrator","shutdown",{}),{"status":"STOPPING"})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))

    def denied(self,role,method,params):
        with self.assertRaises(service.ObservationServiceError) as error:
            self.call(role,method,params)
        self.assertEqual(error.exception.code,"FORBIDDEN")

    def wave(self):
        return [request("rel-0","submit",when(7,1),self.p[0]),
            request("beh-0","submit",when(7,1,1),self.p[1]),
            request("close-0","advance",when(8))]

    def test_real_tls_cli_acl_delivery_and_committed_analysis(self):
        child=self.start()
        initial=self.call("reader","changes",{"after":None,"limit":1})["head_cursor"]
        requests=self.wave()
        self.denied("reader","submit",{"request":requests[0]})
        self.denied("reader","shutdown",{})
        self.denied("publisher","head",{})
        self.denied("administrator","changes",{"after":None,"limit":1})
        self.denied("unlisted","head",{})
        self.denied("reader","health",{})
        self.denied("publisher","health",{})
        self.denied("administrator","health",{})
        self.denied("operator","head",{})
        received=Queue()
        def poll():
            try:
                received.put(self.call("reader","next",{"cursor":initial,"wait_ms":5000}))
            except BaseException as error:
                received.put(error)
        subscriber=Thread(target=poll)
        subscriber.start()
        rows=[self.call("publisher","submit",{"request":req}) for req in requests]
        subscriber.join(10)
        self.assertFalse(subscriber.is_alive())
        self.assertEqual(received.get(timeout=1),rows[0]["change_event"])
        cursor=rows[-1]["change_event"]["cursor"]
        self.assertEqual(cursor["sequence"],3)
        result=self.call("reader","analysis",{"cursor":cursor,"wait_ms":5000})
        self.assertEqual(result["cursor"],cursor)
        self.assertEqual(result["endpoint_hash"],rows[-1]["receipt"]["timeline"]["result_hash"])
        self.assertEqual(result["timeline"]["waves"][0]["network_structure"]["status"],"OK")
        duplicate=self.call("publisher","submit",{"request":requests[0]})
        self.assertEqual(duplicate["receipt"]["status"],"DUPLICATE")
        self.assertIsNone(duplicate["change_event"])
        page=self.call("reader","changes",{"after":initial,"limit":16})
        self.assertEqual(page["events"],[r["change_event"] for r in rows])
        health_params=self.root/"health-params.json"
        health_params.write_text("{}")
        operator_config=self.root/"operator.json"
        operator_config.write_text(json.dumps(self.clients["operator"]))
        health_rpc=subprocess.run([sys.executable,"-m","sociolab","observation","rpc",
            self.address,"health",str(health_params),"--tls-config",str(operator_config)],
            capture_output=True,text=True,timeout=15)
        self.assertEqual(health_rpc.returncode,0,health_rpc.stderr)
        health=json.loads(health_rpc.stdout)
        self.assertEqual(health["schema"],service.HEALTH)
        self.assertEqual(health["transport"],"MTLS")
        self.assertEqual(health["feed"]["latest_sequence"],cursor["sequence"])
        self.assertEqual(health["analysis"]["latest_sequence"],cursor["sequence"])
        self.assertTrue(health["analysis"]["result_ready"])
        self.assertEqual(health["audit"]["intent_limit"],audit.MAX_AUDIT_REQUESTS)
        self.assertEqual(health["audit"]["remaining_intent_budget"],
            audit.MAX_AUDIT_REQUESTS-health["audit"]["intents"])
        self.assertEqual(health["audit"]["incomplete_intents"],1)
        params=self.root/"params.json"
        params.write_text("{}")
        client_config=self.root/"client.json"
        client_config.write_text(json.dumps(self.clients["reader"]))
        rpc=subprocess.run([sys.executable,"-m","sociolab","observation","rpc",
            self.address,"head",str(params),"--tls-config",str(client_config)],
            capture_output=True,text=True,timeout=15)
        self.assertEqual(rpc.returncode,0,rpc.stderr)
        self.assertEqual(json.loads(rpc.stdout)["receipt"]["checkpoint_hash"],cursor["checkpoint_hash"])
        self.stop(child)
        self.assertEqual(changes.read_observation_changes(self.path,after=initial),page)
        self.assertEqual(analyze_observation_store(self.path),result)
        records=self.audit_records(self.audit_path)
        self.assertEqual(records[-1]["status"],"CLOSED")
        self.assertEqual(records[-1]["incomplete_intents"],[])
        tampered=deepcopy(records)
        tampered[1]["method"]="shutdown"
        # Rehashing one modified entry cannot preserve the next link.
        tampered[1]["record_hash"]=_digest({k:v for k,v in tampered[1].items() if k!="record_hash"})
        corrupted=self.root/"tampered.jsonl"
        corrupted.write_text("".join(json.dumps(r,sort_keys=True,separators=(",",":"))+"\n" for r in tampered))
        corrupted.chmod(0o600)
        with self.assertRaisesRegex(ValueError,"hash chain"):
            audit.inspect_operation_audit(corrupted)
        inspected=subprocess.run([sys.executable,"-m","sociolab","observation",
            "audit-inspect",str(self.audit_path)],capture_output=True,text=True,timeout=15)
        self.assertEqual(inspected.returncode,0,inspected.stderr)
        summary=json.loads(inspected.stdout)
        self.assertEqual(summary,audit.inspect_operation_audit(self.audit_path))
        self.assertEqual(summary["status"],"CLOSED")
        self.assertEqual(summary["incomplete_intents"],0)
        self.assertEqual(summary["final_record_hash"],records[-1]["record_hash"])
        self.assertEqual(summary["bytes"],self.audit_path.stat().st_size)
        self.assertEqual(summary["file_sha256"],sha256(self.audit_path.read_bytes()).hexdigest())
        self.assertEqual(summary["remaining_intent_budget"],audit.MAX_AUDIT_REQUESTS-summary["intents"])
        self.assertFalse(summary["externally_authenticated"])
        self.assertEqual(summary["schema"],"sociolab.observation-operation-audit-inspection.v2")
        invalid_archive=self.root/"invalid-archive"
        invalid_archive.mkdir(mode=0o700)
        with self.assertRaisesRegex(ValueError,"hash chain"):
            audit.archive_operation_audit(corrupted,invalid_archive/"invalid.jsonl",max_archive_bytes=1024*1024)
        self.assertEqual(list(invalid_archive.iterdir()),[])
        corrupted.write_bytes(self.audit_path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError,"incomplete frame"):
            audit.inspect_operation_audit(corrupted)
        corrupted.chmod(0o644)
        with self.assertRaisesRegex(ValueError,"private owned"):
            audit.inspect_operation_audit(corrupted)
        self.assertEqual(sum(r.get("error_code")=="FORBIDDEN" for r in records),9)
        health_intents=[r for r in records if r.get("method")=="health" and
            r.get("principal")==_fingerprint(Path(self.clients["operator"]["certificate"]))]
        self.assertEqual(len(health_intents),1)
        self.assertEqual(health_intents[0]["sequence"],health["audit"]["records"]-1)
        self.assertEqual([r["status"] for r in records if r.get("intent")==health_intents[0]["sequence"]],["OK"])
        self.assertEqual([r["receipt_status"] for r in records if r.get("receipt_status") in ("APPLIED","DUPLICATE")],["APPLIED"]*3+["DUPLICATE"])
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps([rows,page,result,records,health]))
        self.assertNotIn("measurements",json.dumps(records))

    def audit_records(self,path):
        records,_,_,_=audit.read_operation_audit(path)
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(records[-1]["kind"],"STOP")
        return records

    def test_certificate_revocation_rotation_and_new_audit_run(self):
        first=self.start()
        request0=self.wave()[0]
        committed=self.call("publisher","submit",{"request":request0})
        self.denied("replacement","submit",{"request":self.wave()[1]})
        # An updated client CRL must reject the original server certificate.
        renewed_reader={**self.clients["reader"],"trust_bundle":self.revoked_server_trust}
        with self.assertRaises(OSError):
            service.call_observation_service(self.address,"head",{},tls_config=renewed_reader)
        first.send_signal(signal.SIGTERM)
        out,err=first.communicate(timeout=20)
        self.assertEqual(first.returncode,0,(out,err))
        old=self.audit_records(self.audit_path)
        old_bytes=self.audit_path.read_bytes()
        with self.assertRaises(FileExistsError):
            service.serve_observation_store(self.path,self.address,tls_config=self.server_config)
        self.assertEqual(self.audit_path.read_bytes(),old_bytes)
        self.assertEqual(old[-1]["status"],"CLOSED")
        self.assertEqual(old[-1]["incomplete_intents"],[])
        self.assertIn("FORBIDDEN",[r.get("error_code") for r in old])
        self.assertIn(committed["receipt"]["checkpoint_hash"],json.dumps(old))
        # Explicit controlled restart, updated issuer CRL and a new grant.
        # Keep the revoked certificate's grant to prove that CRL verification
        # rejects it independently of the method ACL.
        self.audit_path=self.root/"rotated.jsonl"
        permissions=self.server_config["permissions"]
        permissions[_fingerprint(Path(self.clients["replacement"]["certificate"]))]=["submit"]
        self.server_config.update(trust_bundle=self.revoked_publisher_trust,
            certificate=str(self.renewed_server_cert),private_key=str(self.renewed_server_key),
            audit_file=str(self.audit_path))
        self.config.write_text(json.dumps(self.server_config))
        # New client configuration trusts the renewed server and revokes the
        # original leaf. Keep other tests' class fixture immutable.
        self.clients={role:{**config,"trust_bundle":self.revoked_server_trust}
            for role,config in self.clients.items()}
        second=self.start()
        with self.assertRaises(OSError):
            self.call("publisher","submit",{"request":self.wave()[1]})
        applied=self.call("replacement","submit",{"request":self.wave()[1]})
        self.assertEqual(applied["receipt"]["sequence"],2)
        duplicate=self.call("replacement","submit",{"request":request0})
        self.assertEqual(duplicate["receipt"]["status"],"DUPLICATE")
        self.stop(second)
        new=self.audit_records(self.audit_path)
        self.assertNotEqual(old[0]["policy_hash"],new[0]["policy_hash"])
        self.assertEqual(new[0]["head"]["checkpoint_hash"],committed["receipt"]["checkpoint_hash"])
        self.assertEqual((self.root/"operations.jsonl").read_bytes(),old_bytes)
        self.assertEqual(new[-1]["status"],"CLOSED")
        self.assertEqual(new[-1]["incomplete_intents"],[])
        self.assertFalse(any(r.get("method")=="shutdown" for r in old))
        archive_dir=self.root/"archive"
        archive_dir.mkdir(mode=0o700)
        old_path=self.root/"operations.jsonl"
        archived_old=archive_dir/"first.jsonl"
        archived_new=archive_dir/"second.jsonl"
        new_bytes=self.audit_path.read_bytes()
        budget=len(old_bytes)+len(new_bytes)
        exported=subprocess.run([sys.executable,"-m","sociolab","observation","audit-archive",
            str(old_path),str(archived_old),"--max-archive-bytes",str(budget)],
            capture_output=True,text=True,timeout=15)
        self.assertEqual(exported.returncode,0,exported.stderr)
        report=json.loads(exported.stdout)
        self.assertEqual(report["archive_bytes"],len(old_bytes))
        self.assertEqual(report["archive_files"],1)
        self.assertEqual(report["audit"],audit.inspect_operation_audit(old_path))
        self.assertEqual(archived_old.read_bytes(),old_bytes)
        self.assertEqual(archived_old.stat().st_mode&0o777,0o600)
        self.assertNotEqual(archived_old.stat().st_ino,old_path.stat().st_ino)
        anchor=report["audit"]["file_sha256"]
        verified=subprocess.run([sys.executable,"-m","sociolab","observation","audit-inspect",
            str(archived_old),"--expected-sha256",anchor],capture_output=True,text=True,timeout=15)
        self.assertEqual(verified.returncode,0,verified.stderr)
        self.assertEqual(json.loads(verified.stdout),report["audit"])
        with self.assertRaisesRegex(ValueError,"retention budget"):
            audit.archive_operation_audit(self.audit_path,archived_new,max_archive_bytes=budget-1)
        self.assertFalse(archived_new.exists())
        second_report=audit.archive_operation_audit(self.audit_path,archived_new,max_archive_bytes=budget)
        self.assertEqual(second_report["archive_files"],2)
        self.assertEqual(second_report["archive_bytes"],budget)
        self.assertEqual(archived_new.read_bytes(),new_bytes)
        unprotected=self.root/"unprotected-archive"
        unprotected.mkdir(mode=0o755)
        unprotected.chmod(0o755)
        with self.assertRaisesRegex(ValueError,"private and owned"):
            audit.archive_operation_audit(old_path,unprotected/"bad.jsonl",max_archive_bytes=budget)
        self.assertEqual(list(unprotected.iterdir()),[])
        with self.assertRaises(FileExistsError):
            audit.archive_operation_audit(old_path,archived_old,max_archive_bytes=3*budget)
        with self.assertRaisesRegex(ValueError,"SHA-256 differs"):
            audit.inspect_operation_audit(archived_new,expected_sha256=anchor)
        self.assertEqual(set(archive_dir.iterdir()),{archived_old,archived_new})
        self.assertEqual(old_path.read_bytes(),old_bytes)
        self.assertEqual(self.audit_path.read_bytes(),new_bytes)
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],2)
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps(old+new))
        self.assertNotIn("measurements",json.dumps(old+new))

    def test_audit_write_failure_stops_owner_on_both_commit_boundaries(self):
        request0=self.wave()[0]
        for phase,expected_sequence in (("INTENT",0),("OUTCOME",1)):
            with self.subTest(phase=phase):
                self.audit_path=self.root/(phase.lower()+".jsonl")
                self.server_config["audit_file"]=str(self.audit_path)
                errors=Queue()
                original=audit._Audit._append
                def fail_write(log,kind,**fields):
                    # Close the actual audit file at the selected boundary;
                    # the original append must fail. Store I/O is untouched.
                    if kind==phase and (fields.get("method")=="submit" or
                            fields.get("receipt_status")=="APPLIED"):
                        log.stream.close()
                    return original(log,kind,**fields)
                def run():
                    try:
                        service.serve_observation_store(self.path,self.address,
                            tls_config=self.server_config)
                    except BaseException as error:
                        errors.put(error)
                with patch.object(audit._Audit,"_append",fail_write):
                    owner=Thread(target=run)
                    owner.start()
                    try:
                        self.ready(owner.is_alive)
                        with self.assertRaises(service.ObservationServiceError) as raised:
                            self.call("publisher","submit",{"request":request0})
                        self.assertEqual(raised.exception.code,"OWNER_FAILED")
                    finally:
                        owner.join(20)
                        self.assertFalse(owner.is_alive())
                error=errors.get(timeout=1)
                self.assertIsInstance(error,RuntimeError)
                self.assertIsInstance(error.__cause__,ValueError)
                saved=store.inspect_observation_store(self.path)
                self.assertEqual(saved["sequence"],expected_sequence)
                records,_,_,_=audit.read_operation_audit(self.audit_path)
                summary=audit.inspect_operation_audit(self.audit_path)
                self.assertEqual(summary["status"],"NO_STOP")
                self.assertEqual(summary["incomplete_intents"],expected_sequence)
                evidence_dir=self.root/(phase.lower()+"-archive")
                evidence_dir.mkdir(mode=0o700)
                preserved=evidence_dir/"incomplete.jsonl"
                source_bytes=self.audit_path.read_bytes()
                archived=audit.archive_operation_audit(self.audit_path,preserved,
                    max_archive_bytes=len(source_bytes))
                self.assertEqual(archived["audit"],summary)
                self.assertEqual(preserved.read_bytes(),source_bytes)
                self.assertEqual(self.audit_path.read_bytes(),source_bytes)
                self.assertEqual(audit.inspect_operation_audit(preserved,
                    expected_sha256=summary["file_sha256"]),summary)
                self.assertNotEqual(records[-1]["kind"],"STOP")
                intents=[r for r in records if r["kind"]=="INTENT" and r["method"]=="submit"]
                self.assertEqual(len(intents),expected_sequence)
                if intents:
                    self.assertFalse(any(r.get("intent")==intents[0]["sequence"] for r in records))
        # The post-commit failure never rolls back or creates another commit.
        self.audit_path=self.root/"recovery.jsonl"
        self.server_config["audit_file"]=str(self.audit_path)
        self.config.write_text(json.dumps(self.server_config))
        child=self.start()
        duplicate=self.call("publisher","submit",{"request":request0})
        self.assertEqual(duplicate["receipt"]["status"],"DUPLICATE")
        self.assertEqual(duplicate["receipt"]["sequence"],1)
        self.stop(child)
        records=self.audit_records(self.audit_path)
        self.assertEqual(records[-1]["status"],"CLOSED")
        self.assertEqual(records[-1]["incomplete_intents"],[])
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],1)

    def test_missing_untrusted_wrong_hostname_and_plaintext_are_rejected(self):
        fingerprint=next(iter(self.server_config["permissions"]))
        for permissions in ({}, {"*":["head"]}, {fingerprint:["*"]},
                            {fingerprint:["head","head"]}, {fingerprint.upper():["head"]}):
            with self.subTest(permissions=permissions), self.assertRaises(ValueError):
                service._server_tls({**self.server_config,"permissions":permissions})
        exposed_key=self.root/"exposed.key"
        exposed_key.write_bytes(Path(self.server_config["private_key"]).read_bytes())
        exposed_key.chmod(0o644)
        with self.assertRaisesRegex(ValueError,"private owned regular file"):
            service._server_tls({**self.server_config,"private_key":str(exposed_key)})
        with self.assertRaisesRegex(ValueError,"revocation lists"):
            service._server_tls({**self.server_config,"trust_bundle":self.ca_certificate})
        valid=self.clients["reader"]
        with self.assertRaisesRegex(ValueError,"revocation lists"):
            service._client_tls({**valid,"trust_bundle":self.ca_certificate})
        with self.assertRaisesRegex(ValueError,"configuration schema"):
            service._server_tls({**self.server_config,"schema":"sociolab.observation-tls-server.v1"})
        with self.assertRaisesRegex(ValueError,"configuration schema"):
            service._client_tls({**valid,"schema":"sociolab.observation-tls-client.v1"})
        child=self.start()
        context=service._client_tls(valid)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        with socket.create_connection(("127.0.0.1",self.port),timeout=5) as raw:
            with context.wrap_socket(raw,server_hostname="localhost") as encrypted:
                self.assertEqual(encrypted.version(),"TLSv1.3")
        for config in ({**valid,"server_hostname":"wrong.invalid"},{**valid,"trust_bundle":self.other_trust},
                       {**valid,"trust_bundle":self.revoked_server_trust}):
            with self.assertRaises(ssl.SSLCertVerificationError):
                service.call_observation_service(self.address,"head",{},tls_config=config)
        with self.assertRaises(OSError):
            self.call("untrusted","head",{})
        bare=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        bare.minimum_version=ssl.TLSVersion.TLSv1_3
        bare.load_verify_locations(cafile=valid["trust_bundle"])
        frame=service._frame({"schema":service.REQUEST,"method":"head","params":{}})
        with self.assertRaises(OSError):
            with socket.create_connection(("127.0.0.1",self.port),timeout=5) as raw:
                with bare.wrap_socket(raw,server_hostname="localhost") as encrypted:
                    encrypted.sendall(frame)
                    with encrypted.makefile("rb") as incoming:
                        service._read_frame(incoming,service.MAX_JSON_BYTES)
        older=service._client_tls(valid)
        older.minimum_version=ssl.TLSVersion.TLSv1_2
        older.maximum_version=ssl.TLSVersion.TLSv1_2
        with self.assertRaises(OSError):
            with socket.create_connection(("127.0.0.1",self.port),timeout=5) as raw:
                with older.wrap_socket(raw,server_hostname="localhost"):
                    self.fail("obsolete TLS version was accepted")
        with socket.create_connection(("127.0.0.1",self.port),timeout=5) as raw:
            raw.sendall(frame)
            try:
                reply=raw.recv(4096)
            except ConnectionResetError:
                reply=b""
            self.assertFalse(reply.startswith(b"{"))
        self.assertEqual(self.call("reader","head",{})["receipt"]["sequence"],0)
        self.stop(child)
        self.assertEqual(store.inspect_observation_store(self.path)["sequence"],0)

    def test_handshake_capacity_rejects_excess_connections_without_stopping_owner(self):
        accepted,finished=Event(),Event()
        errors=Queue()
        original=service._TLSServer.process_request_thread
        def observed(server,connection,peer):
            accepted.set()
            try:
                return original(server,connection,peer)
            finally:
                finished.set()
        def run():
            try:
                service.serve_observation_store(self.path,self.address,tls_config=self.server_config)
            except BaseException as error:
                errors.put(error)
        with patch.object(service,"MAX_CLIENTS",1), \
                patch.object(service,"CONNECTION_LIFETIME_SECONDS",2.0), \
                patch.object(service._TLSServer,"process_request_thread",observed):
            owner=Thread(target=run)
            owner.start()
            try:
                deadline=monotonic()+15
                while monotonic()<deadline and owner.is_alive():
                    try:
                        stalled=socket.create_connection(("127.0.0.1",self.port),timeout=5)
                        break
                    except ConnectionRefusedError:
                        sleep(.01)
                else:
                    self.fail("TLS listener did not become ready")
                with stalled:
                    self.assertTrue(accepted.wait(3))
                    # A TCP connection stalled before TLS is already counted.
                    with self.assertRaises(OSError):
                        self.call("reader","head",{})
                    # Keep the original TCP client open. The total
                    # lifetime, not its close or the 10-second idle timer,
                    # must reclaim the admitted handshake slot.
                    self.assertTrue(finished.wait(6))
                finished.clear()
                self.assertEqual(self.call("reader","head",{})["receipt"]["sequence"],0)
                self.assertTrue(finished.wait(10))
            finally:
                if owner.is_alive():
                    self.call("administrator","shutdown",{})
                owner.join(20)
                self.assertFalse(owner.is_alive())
        self.assertTrue(errors.empty())
