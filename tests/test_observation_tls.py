"""Actual TLS 1.3 service transport, certificate admission and method ACLs.

All certificates are generated for this run in a temporary private directory.
No production key, remote service, or mocked TLS handshake is involved.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
from queue import Queue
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
from sociolab import observation_store as store
from sociolab import observation_changes as changes
from sociolab.observation_analysis import analyze_observation_store
from test_observation_protocol import fixture, ACTORS
from test_observation_store import request, when


def _openssl(*args):
    subprocess.run(["openssl",*map(str,args)],check=True,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)


def _authority(root,name):
    cert,key=root/(name+".pem"),root/(name+".key")
    _openssl("req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
        "-nodes","-days","2","-sha256","-subj","/CN="+name,
        "-addext","basicConstraints=critical,CA:TRUE",
        "-addext","keyUsage=critical,keyCertSign,cRLSign","-out",cert,"-keyout",key)
    key.chmod(0o600)
    return cert,key


def _certificate(root,name,authority,serial,*,server=False):
    cert,key,csr,ext=(root/(name+suffix) for suffix in (".pem",".key",".csr",".ext"))
    _openssl("req","-new","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
        "-nodes","-subj","/CN="+name,"-keyout",key,"-out",csr)
    key.chmod(0o600)
    ext.write_text("basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\nextendedKeyUsage="+
        ("serverAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n" if server else "clientAuth\n"))
    ca,ca_key=authority
    _openssl("x509","-req","-in",csr,"-CA",ca,"-CAkey",ca_key,
        "-set_serial",serial,"-days","2","-sha256","-extfile",ext,"-out",cert)
    return cert,key


def _fingerprint(cert):
    return sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()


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
        clients={}
        permissions={}
        for serial,(name,methods) in enumerate((
            ("reader",["head","changes","next","analysis"]),
            ("publisher",["submit"]),
            ("administrator",["shutdown"]),
            ("unlisted",[]),
            ("untrusted",[])),3):
            cert,key=_certificate(root,name,other if name=="untrusted" else ca,serial)
            clients[name]={"schema":service.TLS_CLIENT,"certificate":str(cert),
                "private_key":str(key),"ca":str(ca[0]),"server_hostname":"localhost"}
            if methods:
                permissions[_fingerprint(cert)]=methods
        cls.server_config={"schema":service.TLS_SERVER,"certificate":str(server_cert),
            "private_key":str(server_key),"ca":str(ca[0]),"permissions":permissions}
        cls.clients=clients
        cls.other_ca=str(other[0])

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
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps([rows,page,result]))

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
        child=self.start()
        valid=self.clients["reader"]
        context=service._client_tls(valid)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        with socket.create_connection(("127.0.0.1",self.port),timeout=5) as raw:
            with context.wrap_socket(raw,server_hostname="localhost") as encrypted:
                self.assertEqual(encrypted.version(),"TLSv1.3")
        for config in ({**valid,"server_hostname":"wrong.invalid"},{**valid,"ca":self.other_ca}):
            with self.assertRaises(ssl.SSLCertVerificationError):
                service.call_observation_service(self.address,"head",{},tls_config=config)
        with self.assertRaises(OSError):
            self.call("untrusted","head",{})
        bare=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        bare.minimum_version=ssl.TLSVersion.TLSv1_3
        bare.load_verify_locations(cafile=valid["ca"])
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
