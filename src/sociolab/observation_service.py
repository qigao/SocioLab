"""Private Unix socket or mutually authenticated TLS for one observation writer.

One UTF-8 JSON object per connection in each direction, terminated by LF.
Both transports use the same request dispatcher, budgets and durable owner.
"""
from contextlib import contextmanager, nullcontext
from hashlib import sha256
import ipaddress
import json
import os
from pathlib import Path
import socket
import socketserver
import ssl
import stat
import sys
from threading import Event, Lock, Timer
from time import monotonic

from . import observation_store as store
from .observation_audit import _Audit
from .semantic_llm import _digest
from .observation_analysis import ObservationAnalysisWorker, AnalysisSuperseded
from .observation_changes import ObservationChangeFeed, SubscriptionOverrun, MAX_CAPACITY
from .observation_protocol import MAX_JSON_BYTES
from .observation_stream import _tracking_writer
from .tracking_store import MAX_LINE_CHARACTERS

REQUEST="sociolab.observation-service-request.v1"
RESPONSE="sociolab.observation-service-response.v1"
TLS_SERVER="sociolab.observation-tls-server.v2"
TLS_CLIENT="sociolab.observation-tls-client.v2"
METHODS=frozenset(("submit","head","changes","next","analysis","health","shutdown"))
HEALTH="sociolab.observation-service-health.v1"
MAX_PRINCIPALS=128
MAX_CLIENTS=16
MAX_WAITERS=8
MAX_WAIT_MS=5000
IO_TIMEOUT=10.0
CONNECTION_LIFETIME_SECONDS=20.0


class ObservationServiceError(ValueError):
    """An explicit error response from the observation service."""
    def __init__(self,code,message):
        super().__init__(message)
        self.code=code


def _fields(value,keys):
    if type(value) is not dict or set(value)!=set(keys):
        raise ObservationServiceError("INVALID_REQUEST","invalid request fields")


def _frame(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8")+b"\n"


def _read_frame(stream,limit):
    raw=stream.readline(limit+1)
    if not raw:
        raise ConnectionError("peer closed before a JSON frame was delivered")
    if not raw.endswith(b"\n") or len(raw)>limit:
        raise ObservationServiceError("INVALID_REQUEST","missing LF or frame exceeds byte budget")
    return store._decode_request(raw.decode("utf-8"))


def _ok(result):
    return {"schema":RESPONSE,"status":"OK","result":result}


def _error(code,message):
    return {"schema":RESPONSE,"status":"ERROR","error":{"code":code,"message":message}}


def _wait_ms(value):
    if type(value) is not int or not 0<=value<=MAX_WAIT_MS:
        raise ObservationServiceError("INVALID_REQUEST","wait_ms outside supported bounds")
    return value/1000


def _tls_fields(config,keys,schema):
    if (type(config) is not dict or set(config)!=set(keys) or
            config["schema"]!=schema):
        raise ValueError("invalid TLS configuration schema or fields")
    for field in ("certificate","private_key","trust_bundle"):
        if type(config[field]) is not str or not config[field]:
            raise ValueError("TLS certificate, private key and CA/CRL trust bundle paths are required")
    info=Path(config["private_key"]).lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or
            stat.S_IMODE(info.st_mode)&0o077):
        raise ValueError("TLS private key must be a private owned regular file")


def _load_trust(context,path):
    context.load_verify_locations(cafile=path)
    if context.cert_store_stats()["crl"]==0:
        raise ValueError("TLS trust bundle must contain certificate revocation lists")
    context.verify_flags |= ssl.VERIFY_CRL_CHECK_CHAIN


def _server_tls(config):
    _tls_fields(config,("schema","certificate","private_key","trust_bundle","permissions","audit_file"),TLS_SERVER)
    if type(config["audit_file"]) is not str or not config["audit_file"]:
        raise ValueError("TLS requires an explicit new audit file")
    permissions=config["permissions"]
    if type(permissions) is not dict or not 1<=len(permissions)<=MAX_PRINCIPALS:
        raise ValueError("TLS permissions must contain a bounded explicit principal map")
    allowed={}
    for fingerprint,methods in permissions.items():
        if (type(fingerprint) is not str or len(fingerprint)!=64 or
                any(ch not in "0123456789abcdef" for ch in fingerprint) or
                type(methods) is not list or not methods or
                any(type(method) is not str or method not in METHODS for method in methods) or
                len(set(methods))!=len(methods)):
            raise ValueError("invalid TLS certificate fingerprint or allowed methods")
        allowed[fingerprint]=frozenset(methods)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_3
    context.verify_mode=ssl.CERT_REQUIRED
    _load_trust(context,config["trust_bundle"])
    context.load_cert_chain(config["certificate"],config["private_key"],password="")
    # Every connection must establish its current peer certificate.
    context.num_tickets=0
    # Operator-provisioned certificate and trust files are immutable for
    # this startup. Bind the configuration before replaying the store.
    policy_hash=_digest({
        "certificate_file_sha256":sha256(Path(config["certificate"]).read_bytes()).hexdigest(),
        "trust_bundle_sha256":sha256(Path(config["trust_bundle"]).read_bytes()).hexdigest(),
        "permissions":{fp:sorted(methods) for fp,methods in allowed.items()}})
    return context,allowed,policy_hash


def _client_tls(config):
    _tls_fields(config,("schema","certificate","private_key","trust_bundle","server_hostname"),TLS_CLIENT)
    if (type(config["server_hostname"]) is not str or not config["server_hostname"] or
            config["server_hostname"].strip()!=config["server_hostname"]):
        raise ValueError("explicit TLS server hostname or IP is required")
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version=ssl.TLSVersion.TLSv1_3
    context.hostname_checks_common_name=False
    _load_trust(context,config["trust_bundle"])
    context.load_cert_chain(config["certificate"],config["private_key"],password="")
    return context


def _tcp_address(address,*,listener):
    if type(address) is not str:
        raise ValueError("TLS endpoint must be host:port")
    host,sep,port=address.rpartition(":")
    if (not sep or not host or ":" in host or host.strip()!=host or
            not port.isascii() or not port.isdecimal() or len(port)>5 or not 1<=int(port)<=65535):
        raise ValueError("TLS endpoint must be host:port with port 1..65535")
    if listener:
        # This profile binds a deliberately selected IPv4 address, not a
        # hostname that may silently resolve to a different interface.
        host=str(ipaddress.IPv4Address(host))
    return host,int(port)


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(IO_TIMEOUT)
        request=None
        response=None
        try:
            request=_read_frame(self.rfile,MAX_LINE_CHARACTERS)
        except ObservationServiceError as error:
            response=_error(error.code,str(error))
        except (UnicodeError,ValueError,RecursionError):
            response=_error("INVALID_REQUEST","invalid JSON request")
        except OSError:
            return
        try:
            principal=self.server.principal(self.connection)
            method=request.get("method") if type(request) is dict else None
            method=method if type(method) is str and method in METHODS else None
            ticket=None if self.server.audit is None else self.server.audit.begin(principal,method)
            if response is None:
                try:
                    response=_ok(self.server.dispatch(request,principal))
                except ObservationServiceError as error:
                    response=_error(error.code,str(error))
                except Exception as error:
                    self.server.fail(error)
                    response=_error("OWNER_FAILED","observation writer failed; inspect and retry exact request")
            if self.server.audit is not None:
                self.server.audit.finish(ticket,response)
        except Exception as error:
            # In particular, an audit write failure is an owner failure,
            # not a transport disconnect or successful acknowledgement.
            self.server.fail(error)
            response=_error("OWNER_FAILED","observation service failed; inspect and retry exact request")
        try:
            encoded=_frame(response)
            if len(encoded)>MAX_JSON_BYTES:
                encoded=_frame(_error("RESPONSE_TOO_LARGE","response exceeds byte budget; request a smaller page"))
            self.wfile.write(encoded)
            self.wfile.flush()
        except OSError:
            return


class _Capacity:
    """Nonblocking bounded admission with one authoritative occupancy count."""
    def __init__(self,limit):
        self.limit=limit
        self._lock=Lock()
        self._in_use=0
        self._rejected=0

    def acquire(self):
        with self._lock:
            if self._in_use==self.limit:
                self._rejected+=1
                return False
            self._in_use+=1
            return True

    def release(self):
        with self._lock:
            if self._in_use==0:
                raise RuntimeError("unowned service capacity release")
            self._in_use-=1

    def status(self):
        with self._lock:
            return {"limit":self.limit,"in_use":self._in_use,
                "rejected":self._rejected}


class _Server(socketserver.ThreadingMixIn):
    daemon_threads=False
    block_on_close=True
    request_queue_size=MAX_CLIENTS

    def __init__(self,address,writer,feed,worker,*,tls_context=None,permissions=None,audit=None):
        self.writer=writer
        self.feed=feed
        self.worker=worker
        self.owner=Lock()
        self.clients=_Capacity(MAX_CLIENTS)
        self.waiters=_Capacity(MAX_WAITERS)
        self.started=monotonic()
        self.stop=Event()
        self.failure=None
        self.failure_lock=Lock()
        self.tls_context=tls_context
        self.permissions=permissions
        self.audit=audit
        super().__init__(address,_Handler)
        self.timeout=.2

    def fail(self,error):
        with self.failure_lock:
            if self.failure is None:
                self.failure=error
            self.stop.set()

    def handle_error(self,request,client_address):
        # Unhandled internal handler failures are fatal to this owner.
        self.fail(sys.exc_info()[1])

    def process_request(self,request,client_address):
        if not self.clients.acquire():
            # Bound handler threads even when every client is stalled.
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,client_address)
        except BaseException:
            self.clients.release()
            raise

    def process_request_thread(self,request,client_address):
        timer=None
        try:
            request.settimeout(IO_TIMEOUT)
            if self.tls_context is not None:
                try:
                    request=self.tls_context.wrap_socket(request,server_side=True,
                        do_handshake_on_connect=False)
                except OSError:
                    request.close()
                    return
            # The idle timeout alone permits a client to drip-feed forever.
            # The independent socket lifetime watchdog covers handshake,
            # frame read, dispatch wait and response write. Shut down the
            # transport, never interrupt an authoritative commit.
            def expire():
                try:
                    socket.socket.shutdown(request,socket.SHUT_RDWR)
                except OSError:
                    pass  # Peer or the handler may already have closed.
            timer=Timer(CONNECTION_LIFETIME_SECONDS,expire)
            timer.start()
            if self.tls_context is not None:
                try:
                    request.do_handshake()
                except OSError:
                    request.close()
                    return
            super().process_request_thread(request,client_address)
        finally:
            if timer is not None:
                timer.cancel()
                timer.join()
            self.clients.release()

    def principal(self,connection):
        if self.tls_context is None:
            return None
        return sha256(connection.getpeercert(binary_form=True)).hexdigest()

    def _authorize(self,principal,method):
        if self.tls_context is None:
            return  # The Unix listener admits by filesystem permissions.
        if method not in self.permissions.get(principal,()):
            raise ObservationServiceError("FORBIDDEN","certificate is not authorized for this method")

    def _running(self):
        if self.stop.is_set():
            raise ObservationServiceError("CLOSED","observation service is stopping")

    @contextmanager
    def _wait_slot(self):
        if not self.waiters.acquire():
            raise ObservationServiceError("BUSY","bounded long-poll capacity exhausted")
        try:
            self._running()
            yield
        finally:
            self.waiters.release()

    def _health(self):
        # These independently locked, inexpensive snapshots deliberately
        # do not take the writer mutex or replay any observation history.
        # They are not a cross-component atomic observation checkpoint.
        import resource
        usage=resource.getrusage(resource.RUSAGE_SELF)
        return {"schema":HEALTH,"status":"RUNNING",
            "transport":"IPC" if self.tls_context is None else "MTLS",
            "uptime_seconds":monotonic()-self.started,
            "connections":self.clients.status(),"long_polls":self.waiters.status(),
            "feed":self.feed.resource_status(),
            "analysis":self.worker.resource_status(),
            "audit":None if self.audit is None else self.audit.resource_status(),
            "owner_process":{"peak_rss_kib":usage.ru_maxrss,
                "user_cpu_seconds":usage.ru_utime,"system_cpu_seconds":usage.ru_stime}}

    def dispatch(self,request,principal):
        _fields(request,("schema","method","params"))
        if request["schema"]!=REQUEST or type(request["method"]) is not str:
            raise ObservationServiceError("INVALID_REQUEST","unsupported service request schema or method")
        method,params=request["method"],request["params"]
        if method not in METHODS:
            raise ObservationServiceError("INVALID_REQUEST","unknown service method")
        self._authorize(principal,method)
        self._running()
        if method=="submit":
            _fields(params,("request",))
            with self.owner:
                self._running()
                try:
                    return self.writer.submit(params["request"])
                except store.ObservationRequestRejected as error:
                    raise ObservationServiceError("REJECTED",str(error)) from error
                except Exception as error:
                    # Once preparation/publication starts, do not guess
                    # whether the mutable owner can safely accept more work.
                    self.fail(error)
                    raise ObservationServiceError("OWNER_FAILED",
                        "observation writer failed; inspect and retry exact request") from error
        if method=="head":
            _fields(params,())
            with self.owner:
                self._running()
                return self.writer.head()
        if method=="changes":
            _fields(params,("after","limit"))
            try:
                return self.feed.page(after=params["after"],limit=params["limit"])
            except ValueError as error:
                raise ObservationServiceError("INVALID_CURSOR_OR_LIMIT",str(error)) from error
        if method in ("next","analysis"):
            _fields(params,("cursor","wait_ms"))
            seconds=_wait_ms(params["wait_ms"])
            cursor=params["cursor"]
            if type(cursor) is not dict:
                raise ObservationServiceError("INVALID_CURSOR","an exact committed cursor is required")
            with self._wait_slot():
                try:
                    # Validate against the retained authoritative event
                    # sequence even for superseded analysis cursors.
                    if method=="analysis":
                        self.feed.require_cursor(cursor)
                        return self.worker.wait_for(cursor,timeout=seconds)
                    with self.feed.subscribe(after=cursor,capacity=MAX_CAPACITY) as subscriber:
                        event=subscriber.get(timeout=seconds)
                    if event is None:
                        raise ObservationServiceError("CLOSED","change feed closed")
                    return event
                except AnalysisSuperseded as error:
                    raise ObservationServiceError("SUPERSEDED",str(error)) from error
                except TimeoutError as error:
                    raise ObservationServiceError("TIMEOUT",str(error)) from error
                except SubscriptionOverrun as error:
                    raise ObservationServiceError("OVERRUN",str(error)) from error
                except ObservationServiceError:
                    raise
                except ValueError as error:
                    raise ObservationServiceError("INVALID_CURSOR",str(error)) from error
        if method=="health":
            _fields(params,())
            return self._health()
        if method=="shutdown":
            _fields(params,())
            with self.owner:
                self._running()
                self.stop.set()
            return {"status":"STOPPING"}
        raise RuntimeError("admitted service method has no implementation")


class _UnixServer(_Server,socketserver.UnixStreamServer):
    pass


class _TLSServer(_Server,socketserver.TCPServer):
    allow_reuse_address=True


@contextmanager
def _listener(path,address,writer,feed,worker,tls_context,permissions,audit):
    if tls_context is not None:
        with _TLSServer(_tcp_address(address,listener=True),writer,feed,worker,
                tls_context=tls_context,permissions=permissions,audit=audit) as server:
            yield server
        return
    address=Path(address).absolute()
    parent=address.parent
    info=parent.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or
            stat.S_IMODE(info.st_mode)&0o077):
        raise ValueError("socket directory must be private, owned and nonsymlink")
    if address.resolve().is_relative_to(Path(path).resolve()):
        raise ValueError("service socket must be outside the observation store")
    server=_UnixServer(str(address),writer,feed,worker)
    identity=address.lstat()
    try:
        address.chmod(0o600)
        yield server
    finally:
        # Close admitted handlers before removing the socket pathname.
        server.stop.set()
        server.server_close()
        try:
            current=address.lstat()
        except FileNotFoundError:
            current=None
        if current is not None and (current.st_dev,current.st_ino)==(identity.st_dev,identity.st_ino):
            address.unlink()


def serve_observation_store(path,address,*,checkpoint_key=None,checkpoint_every=8,tls_config=None,
        stop_requested=None):
    """Serve one store; an optional operator stop predicate requests normal drain."""
    context,permissions,policy_hash=(None,None,None) if tls_config is None else _server_tls(tls_config)
    feed=ObservationChangeFeed()
    worker=ObservationAnalysisWorker()
    with _tracking_writer(path,checkpoint_key=checkpoint_key,checkpoint_every=checkpoint_every,
            change_feed=feed,emit_changes=True,analysis_worker=worker) as writer:
        if tls_config is None:
            audit_owner=nullcontext(None)
        else:
            audit_owner=_Audit(tls_config["audit_file"],path,policy_hash,writer.state["head"])
        with audit_owner as audit:
            with _listener(path,address,writer,feed,worker,context,permissions,audit) as server:
                try:
                    while not server.stop.is_set():
                        worker._raise_failure()
                        # The CLI signal handler only records a request. Observe
                        # it on the owner thread, never raise asynchronously in
                        # the writer, audit, or resource cleanup paths.
                        if stop_requested is not None and stop_requested():
                            break
                        server.handle_request()
                finally:
                    server.stop.set()
            if server.failure is not None:
                raise RuntimeError("observation service owner failed") from server.failure


@contextmanager
def _connection(address,tls_config):
    timeout=IO_TIMEOUT+MAX_WAIT_MS/1000
    if tls_config is None:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(address))
            yield client
    else:
        context=_client_tls(tls_config)
        with socket.create_connection(_tcp_address(address,listener=False),timeout=timeout) as raw:
            with context.wrap_socket(raw,server_hostname=tls_config["server_hostname"],
                    suppress_ragged_eofs=False) as client:
                yield client


def call_observation_service(address,method,params,*,tls_config=None):
    """Send one request and return its result; propagate explicit service errors."""
    request=_frame({"schema":REQUEST,"method":method,"params":params})
    if len(request)>MAX_LINE_CHARACTERS:
        raise ValueError("service request exceeds byte budget")
    with _connection(address,tls_config) as client:
        client.sendall(request)
        with client.makefile("rb") as incoming:
            response=_read_frame(incoming,MAX_JSON_BYTES)
    if type(response) is not dict or response.get("schema")!=RESPONSE:
        raise ValueError("invalid service response schema")
    if response.get("status")=="OK" and set(response)=={"schema","status","result"}:
        return response["result"]
    if response.get("status")=="ERROR" and set(response)=={"schema","status","error"}:
        error=response["error"]
        _fields(error,("code","message"))
        if type(error["code"]) is str and type(error["message"]) is str:
            raise ObservationServiceError(error["code"],error["message"])
    raise ValueError("invalid service response fields")
