"""Private POSIX Unix-socket transport for the single observation writer.

One UTF-8 JSON object per connection in each direction, terminated by LF.
No public listener, alternative store, remote actor access, or graph engine.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import sys
from threading import BoundedSemaphore, Event, Lock

from . import observation_store as store
from .observation_analysis import ObservationAnalysisWorker, AnalysisSuperseded
from .observation_changes import ObservationChangeFeed, SubscriptionOverrun, MAX_CAPACITY
from .observation_protocol import MAX_JSON_BYTES
from .observation_stream import _tracking_writer
from .tracking_store import MAX_LINE_CHARACTERS

REQUEST="sociolab.observation-service-request.v1"
RESPONSE="sociolab.observation-service-response.v1"
MAX_CLIENTS=16
MAX_WAITERS=8
MAX_WAIT_MS=5000
IO_TIMEOUT=10.0


class ObservationServiceError(ValueError):
    """An explicit error response from the local service."""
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


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(IO_TIMEOUT)
        try:
            request=_read_frame(self.rfile,MAX_LINE_CHARACTERS)
        except ObservationServiceError as error:
            response=_error(error.code,str(error))
        except (UnicodeError,ValueError):
            response=_error("INVALID_REQUEST","invalid JSON request")
        except OSError:
            return
        else:
            try:
                response=_ok(self.server.dispatch(request))
            except ObservationServiceError as error:
                response=_error(error.code,str(error))
            except Exception as error:
                self.server.fail(error)
                response=_error("OWNER_FAILED","observation writer failed; inspect and retry exact request")
        try:
            encoded=_frame(response)
            if len(encoded)>MAX_JSON_BYTES:
                encoded=_frame(_error("RESPONSE_TOO_LARGE","response exceeds byte budget; request a smaller page"))
            self.wfile.write(encoded)
            self.wfile.flush()
        except OSError:
            return


class _Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
    daemon_threads=False
    block_on_close=True
    request_queue_size=MAX_CLIENTS

    def __init__(self,address,writer,feed,worker):
        self.writer=writer
        self.feed=feed
        self.worker=worker
        self.owner=Lock()
        self.clients=BoundedSemaphore(MAX_CLIENTS)
        self.waiters=BoundedSemaphore(MAX_WAITERS)
        self.stop=Event()
        self.failure=None
        self.failure_lock=Lock()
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
        if not self.clients.acquire(blocking=False):
            # Bound handler threads even when every client is stalled.
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,client_address)
        except BaseException:
            self.clients.release()
            raise

    def process_request_thread(self,request,client_address):
        try:
            super().process_request_thread(request,client_address)
        finally:
            self.clients.release()

    def _running(self):
        if self.stop.is_set():
            raise ObservationServiceError("CLOSED","observation service is stopping")

    @contextmanager
    def _wait_slot(self):
        if not self.waiters.acquire(blocking=False):
            raise ObservationServiceError("BUSY","bounded long-poll capacity exhausted")
        try:
            self._running()
            yield
        finally:
            self.waiters.release()

    def dispatch(self,request):
        _fields(request,("schema","method","params"))
        if request["schema"]!=REQUEST or type(request["method"]) is not str:
            raise ObservationServiceError("INVALID_REQUEST","unsupported service request schema or method")
        method,params=request["method"],request["params"]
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
        if method=="shutdown":
            _fields(params,())
            with self.owner:
                self._running()
                self.stop.set()
            return {"status":"STOPPING"}
        raise ObservationServiceError("INVALID_REQUEST","unknown service method")


def serve_observation_store(path,socket_path,*,checkpoint_key=None,checkpoint_every=8):
    """Serve one private existing store until shutdown, interrupt or failure.

    The socket parent must be a nonsymlink directory owned by the effective
    user with no group/other permissions, outside the store. Never remove a
    pre-existing socket. All clients with that OS-level access are trusted.
    """
    address=Path(socket_path).absolute()
    parent=address.parent
    info=parent.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or
            stat.S_IMODE(info.st_mode)&0o077):
        raise ValueError("socket directory must be private, owned and nonsymlink")
    if address.resolve().is_relative_to(Path(path).resolve()):
        raise ValueError("service socket must be outside the observation store")
    feed=ObservationChangeFeed()
    worker=ObservationAnalysisWorker()
    with _tracking_writer(path,checkpoint_key=checkpoint_key,checkpoint_every=checkpoint_every,
            change_feed=feed,emit_changes=True,analysis_worker=worker) as writer:
        server=_Server(str(address),writer,feed,worker)
        identity=address.lstat()
        try:
            try:
                address.chmod(0o600)
                while not server.stop.is_set():
                    worker._raise_failure()
                    server.handle_request()
            finally:
                server.stop.set()
                server.server_close()
            if server.failure is not None:
                raise RuntimeError("observation service owner failed") from server.failure
        finally:
            server.stop.set()
            # Delete only the socket created by this owner.
            try:
                current=address.lstat()
            except FileNotFoundError:
                current=None
            if current is not None and (current.st_dev,current.st_ino)==(identity.st_dev,identity.st_ino):
                address.unlink()


def call_observation_service(socket_path,method,params):
    """Send one request and return its result; propagate explicit service errors."""
    request=_frame({"schema":REQUEST,"method":method,"params":params})
    if len(request)>MAX_LINE_CHARACTERS:
        raise ValueError("service request exceeds byte budget")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(IO_TIMEOUT+MAX_WAIT_MS/1000)
        client.connect(str(socket_path))
        client.sendall(request)
        client.shutdown(socket.SHUT_WR)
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
