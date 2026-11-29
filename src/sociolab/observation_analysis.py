"""Version-bound structural analysis outside the authoritative receipt writer.

One local worker owns one running job and one replaceable pending job.
Results are derived, not authoritative commits, and never expose private
actor identities or individual measurements.
"""
from copy import deepcopy
import ctypes
from multiprocessing import get_context
import os
import signal
import sys
from threading import Condition, Event, Thread, Timer
from time import monotonic

from . import observation_store as store
from . import observation_timeline as timeline
from .observation_changes import _cursor
from .semantic_llm import _digest
from .tracking_store import _locked_store

SCHEMA="sociolab.observation-analysis-result.v2"
ANALYSIS_JOB_TIMEOUT_SECONDS=30
COMPUTE_CLOSE_TIMEOUT_SECONDS=5


def _job(state):
    # All referenced data belong to an immutable admitted receipt state.
    # The writer replaces active maps and checkpoint objects on each commit.
    return (_cursor(state["head"],state["frozen"]["protocol_hash"]),
        state["head"]["timeline"],state["frozen"]["protocol"],state["active"])


def _analyze(job,*,cache=None):
    cursor,endpoints,protocol,selected=job
    result={"schema":SCHEMA,"cursor":deepcopy(cursor),
        "endpoint_hash":endpoints["result_hash"],
        "timeline":timeline._analyze_timeline(endpoints,protocol,selected,cache=cache),
        "aggregate_only":True,"authoritative":False,"public_release_safe":False}
    result["result_hash"]=_digest(result)
    return result


def analyze_observation_store(path):
    """Capture the current verified receipt under lock; analyze after release.

    The returned cursor identifies the captured commit, not a promise that
    the store is still at that commit when analysis finishes.
    """
    with _locked_store(path) as root:
        state,_=store._load(root,cache=timeline._TimelineCache())
        job=_job(state)
    return _analyze(job)


class ComputeProcessError(RuntimeError):
    """The single compute process failed; no replacement is started."""


class AnalysisDeadlineExceeded(TimeoutError):
    """A submitted compute job exhausted its hard execution budget."""


def _bind_parent_death(owner_pid):
    # Linux PR_SET_PDEATHSIG is tied to the creating parent thread.
    # Checking getppid after prctl closes the startup race: no job is
    # executed if the owner died before the kernel guard was installed.
    libc=ctypes.CDLL(None,use_errno=True)
    prctl=libc.prctl
    prctl.argtypes=(ctypes.c_int,ctypes.c_ulong,ctypes.c_ulong,
        ctypes.c_ulong,ctypes.c_ulong)
    prctl.restype=ctypes.c_int
    if prctl(1,signal.SIGKILL,0,0,0)!=0:
        raise OSError(ctypes.get_errno(),"cannot bind compute process to owner lifetime")
    if os.getppid()!=owner_pid:
        os._exit(1)


def _compute_main(channel,owner_pid):
    try:
        _bind_parent_death(owner_pid)
        cache=timeline._TimelineCache()
        while True:
            try:
                job=channel.recv()
            except EOFError:
                return
            try:
                result=_analyze(job,cache=cache)
            except Exception as error:
                channel.send(("error",f"{type(error).__name__}: {error}"))
                return
            channel.send(("ok",result))
    finally:
        channel.close()


class _ComputeProcess:
    """One spawned child and one private channel; no executor or auto-respawn."""
    def __enter__(self):
        context=get_context("spawn")
        self.channel,child=context.Pipe(duplex=True)
        self.process=context.Process(target=_compute_main,args=(child,os.getpid()),
            name="observation-compute",daemon=True)
        try:
            self.process.start()
        except BaseException:
            self.channel.close()
            raise
        finally:
            child.close()
        return self

    def require_alive(self):
        code=self.process.exitcode
        if code is not None:
            raise ComputeProcessError(f"compute process exited with status {code}")

    def execute(self,job):
        self.require_alive()
        expired=Event()
        deadline=monotonic()+ANALYSIS_JOB_TIMEOUT_SECONDS
        def terminate_overdue():
            expired.set()
            self.process.kill()
        # The watchdog also covers pipe writes and partial result frames,
        # not only waiting for an already complete result.
        timer=Timer(ANALYSIS_JOB_TIMEOUT_SECONDS,terminate_overdue)
        timer.start()
        try:
            self.channel.send(job)
            status,value=self.channel.recv()
        except (EOFError,OSError) as error:
            if expired.is_set():
                raise AnalysisDeadlineExceeded("structural analysis execution deadline exceeded") from error
            raise ComputeProcessError("compute process channel closed") from error
        finally:
            timer.cancel()
            timer.join()
        if expired.is_set() or monotonic()>=deadline:
            raise AnalysisDeadlineExceeded("structural analysis execution deadline exceeded")
        if status!="ok":
            raise ComputeProcessError(value)
        return self.process.pid,value

    def __exit__(self,kind,value,traceback):
        self.channel.close()
        try:
            if kind is not None and self.process.is_alive():
                self.process.kill()
            self.process.join(COMPUTE_CLOSE_TIMEOUT_SECONDS)
            if self.process.is_alive():
                self.process.kill()
                self.process.join()
                if kind is None:
                    raise ComputeProcessError("compute process did not close before deadline")
            elif kind is None and self.process.exitcode!=0:
                raise ComputeProcessError(f"compute process exited with status {self.process.exitcode}")
        finally:
            self.process.close()


class AnalysisSuperseded(RuntimeError):
    """The requested result is no longer the latest offered commit."""


class ObservationAnalysisWorker:
    """Single-use owner-local scheduler with latest-commit semantics.

    The receipt writer offers each newly committed state before acknowledging
    it. Superseded results are discarded; a job exceeding its execution
    deadline terminates the child and fails the owner. Pending work is
    replaced, never queued without bound. One supervised spawned process
    runs the original algorithm and owns its reusable cache.
    """
    def __init__(self):
        self._condition=Condition()
        self._thread=None
        self._compute_pid=None
        self._pending=None
        self._running_sequence=None
        self._latest=None
        self._result=None
        self._failure=None
        self._closing=False
        self._closed=False

    def _start(self,state):
        if sys.platform!="linux":
            raise ValueError("supervised live analysis requires Linux parent-death signaling")
        with self._condition:
            if self._thread is not None or self._closing:
                raise RuntimeError("analysis worker already used")
            self._pending=_job(state)
            self._latest=self._pending[0]
            self._thread=Thread(target=self._run,name="observation-analysis")
            self._thread.start()
            self._condition.notify_all()

    def _offer(self,state):
        job=_job(state)
        with self._condition:
            self._raise_failure_locked()
            if self._closing or self._thread is None:
                raise RuntimeError("analysis worker is not running")
            if (job[0]["protocol_hash"]!=self._latest["protocol_hash"] or
                    job[0]["sequence"]!=self._latest["sequence"]+1):
                raise RuntimeError("analysis worker requires contiguous committed cursors")
            self._latest=job[0]
            self._result=None
            self._pending=job
            self._condition.notify_all()

    def _run(self):
        try:
            with _ComputeProcess() as compute:
                while True:
                    with self._condition:
                        while self._pending is None and not self._closing:
                            self._condition.wait(timeout=.2)
                            compute.require_alive()
                        if self._pending is None:
                            break
                        job=self._pending
                        self._pending=None
                        self._running_sequence=job[0]["sequence"]
                    pid,result=compute.execute(job)
                    with self._condition:
                        self._running_sequence=None
                        self._compute_pid=pid
                        if job[0]==self._latest:
                            self._result=result
                        self._condition.notify_all()
        except BaseException as error:
            with self._condition:
                self._failure=error
                self._pending=None
                self._running_sequence=None
                self._result=None
                self._closing=True
                self._condition.notify_all()
        finally:
            with self._condition:
                self._closed=True
                self._condition.notify_all()

    def _raise_failure_locked(self):
        if self._failure is not None:
            raise RuntimeError("structural analysis failed; authoritative receipts remain committed") from self._failure

    def _raise_failure(self):
        with self._condition:
            self._raise_failure_locked()

    def wait_ready(self,timeout=None):
        """Wait for the writer to offer its initial committed state."""
        with self._condition:
            ready=self._condition.wait_for(lambda:self._latest is not None or self._closed,timeout)
            self._raise_failure_locked()
            return ready and self._latest is not None

    def resource_status(self):
        """Sample actual latest-only scheduling state under its own lock."""
        with self._condition:
            self._raise_failure_locked()
            return {"latest_sequence":None if self._latest is None else self._latest["sequence"],
                "running_sequence":self._running_sequence,
                "pending_sequence":None if self._pending is None else self._pending[0]["sequence"],
                "result_ready":self._result is not None,
                "closing":self._closing,"closed":self._closed}

    def latest_cursor(self):
        with self._condition:
            self._raise_failure_locked()
            return deepcopy(self._latest)

    def wait_for(self,cursor,timeout=None):
        """Return analysis for exactly the latest offered cursor.

        A replaced cursor raises AnalysisSuperseded; a forged or future
        cursor is rejected. Returned dictionaries never alias worker state.
        """
        with self._condition:
            def available():
                return self._failure is not None or self._closed or self._latest!=cursor or self._result is not None
            if not self._condition.wait_for(available,timeout):
                raise TimeoutError("structural analysis is still pending")
            self._raise_failure_locked()
            if type(cursor) is not dict or self._latest is None or cursor!=self._latest:
                if (type(cursor) is dict and self._latest is not None and
                        cursor.get("protocol_hash")==self._latest["protocol_hash"] and
                        type(cursor.get("sequence")) is int and cursor["sequence"]<self._latest["sequence"]):
                    raise AnalysisSuperseded("analysis cursor has been superseded")
                raise ValueError("analysis cursor is not the current committed cursor")
            if self._result is None:
                raise RuntimeError("analysis worker closed before result publication")
            return deepcopy(self._result)

    def _close(self,*,drain):
        with self._condition:
            self._closing=True
            if not drain:
                self._pending=None
                self._latest=None
                self._result=None
            self._condition.notify_all()
        if self._thread is not None:
            self._thread.join()
