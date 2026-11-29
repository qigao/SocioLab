"""Version-bound structural analysis outside the authoritative receipt writer.

One local worker owns one running job and one replaceable pending job.
Results are derived, not authoritative commits, and never expose private
actor identities or individual measurements.
"""
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from multiprocessing import get_context
import os
from threading import Condition, Thread

from . import observation_store as store
from . import observation_timeline as timeline
from .observation_changes import _cursor
from .semantic_llm import _digest
from .tracking_store import _locked_store

SCHEMA="sociolab.observation-analysis-result.v1"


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


def _initialize_compute():
    # One cache belongs exclusively to the spawned compute process. No
    # writer locks, sockets or parent-owned mutable state are inherited.
    global _compute_cache
    _compute_cache=timeline._TimelineCache()


def _compute(job):
    return os.getpid(),_analyze(job,cache=_compute_cache)


def _execute(executor,job):
    # Exactly one submitted future at a time. The scheduler owns coalescing,
    # so the process executor never accumulates superseded queued jobs.
    return executor.submit(_compute,job).result()


class AnalysisSuperseded(RuntimeError):
    """The requested result is no longer the latest offered commit."""


class ObservationAnalysisWorker:
    """Single-use owner-local scheduler with latest-commit semantics.

    The receipt writer offers each newly committed state before acknowledging
    it. An executing NetworkX call is not forcibly interrupted; its obsolete
    result is discarded. Pending work is replaced, never queued without bound.
    A parent scheduler thread coordinates one spawned compute process.
    The child runs the original algorithm and owns its reusable cache.
    """
    def __init__(self):
        self._condition=Condition()
        self._thread=None
        self._compute_pid=None
        self._pending=None
        self._latest=None
        self._result=None
        self._failure=None
        self._closing=False
        self._closed=False

    def _start(self,state):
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
            with ProcessPoolExecutor(max_workers=1,mp_context=get_context("spawn"),
                    initializer=_initialize_compute) as executor:
                while True:
                    with self._condition:
                        self._condition.wait_for(lambda:self._pending is not None or self._closing)
                        if self._pending is None:
                            break
                        job=self._pending
                        self._pending=None
                    pid,result=_execute(executor,job)
                    with self._condition:
                        self._compute_pid=pid
                        if job[0]==self._latest:
                            self._result=result
                        self._condition.notify_all()
        except BaseException as error:
            with self._condition:
                self._failure=error
                self._pending=None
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
