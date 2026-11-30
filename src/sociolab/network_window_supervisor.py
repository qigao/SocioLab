"""Owner-driven automatic rollover over one sampled synthetic observation source.

One finite registered partition, one reader, independent authenticated window
publications. No background thread, cross-window metric or transaction.
"""
from contextlib import contextmanager,ExitStack
from copy import deepcopy
from hashlib import sha256
import hmac
import json
from pathlib import Path

from . import network_horizon_forecast as nf
from . import network_model_lifecycle as lifecycle
from . import network_lifecycle_checkpoint as cp
from . import observation_protocol as op
from .observation_alignment import _LiveObservationReader,_selected_sequences
from .observation_checkpoint import _canonical,_private_bytes,_runtime,_write_checkpoint
from .tracking_store import _locked_store,_fsync_directory
from ._json import unique_object
from .semantic_llm import _digest

SCHEMA="sociolab.network-window-supervisor.v2"
FILENAME="windows.json"
MANIFEST_LIMIT=65536
MIN_WINDOW_BYTES=4096
WITHDRAWAL="R5 withdrawal requires governance review before network forecast or scoring"


def _validate_registration(plans,monitors,lifecycles,budget):
    if (type(plans) is not list or len(plans)<2 or type(monitors) is not list or
            type(lifecycles) is not list or len(monitors)!=len(plans) or len(lifecycles)!=len(plans)):
        raise ValueError("one monitor and lifecycle plan per registered window required")
    for plan,monitor,registered in zip(plans,monitors,lifecycles):
        lifecycle._verify(plan,monitor,registered)
    first=plans[0]
    if plans!=nf.freeze_network_forecast_windows(first["frozen"],
            initial_history_waves=first["initial_history_waves"],horizons=first["horizons"],
            origin_counts=[len(p["folds"]) for p in plans]):
        raise ValueError("supervisor requires one exact ordered partition of the same frozen protocol")
    if (type(budget) is not int or not MANIFEST_LIMIT+len(plans)*MIN_WINDOW_BYTES<=budget
            <=MANIFEST_LIMIT+len(plans)*op.MAX_JSON_BYTES):
        raise ValueError("invalid registered total checkpoint byte budget")
    return (budget-MANIFEST_LIMIT)//len(plans)


class _WindowSupervisor:
    def __init__(self,reader,root,children,key_path,plans,monitors,lifecycles,budget,limit,mode,renewal_binding):
        self.reader=reader
        self.root=root
        self.children=children
        self.key_path=key_path
        self.key=_private_bytes(key_path,32)
        if len(self.key)!=32:
            raise ValueError("window supervisor key must contain exactly 32 random bytes")
        self.plans,self.monitors,self.lifecycles=deepcopy((plans,monitors,lifecycles))
        self.limit=limit
        self.budget=budget
        self.closed=False
        self.failed=False
        self.owners={}
        self.metadata=[]
        self.binding={"root":str(root.resolve()),"identity":cp._private_directory(root),
            "source":str(reader._root.resolve()),"source_identity":list(reader._identity),
            "runtime":_runtime(),"budget":budget,"window_byte_limit":limit,
            "windows":[[p["plan_hash"],m["plan_hash"],l["plan_hash"]]
                for p,m,l in zip(plans,monitors,lifecycles)]}
        if renewal_binding is not None:
            self.binding["renewal"]=deepcopy(renewal_binding)
        if mode=="resume":
            def invalid(_):
                raise ValueError("nonfinite window manifest JSON number")
            envelope=json.loads(_private_bytes(root/FILENAME,MANIFEST_LIMIT).decode("utf-8"),
                object_pairs_hook=unique_object,parse_constant=invalid)
            op._fields(envelope,"schema payload mac","window supervisor manifest")
            if (envelope["schema"]!=SCHEMA or type(envelope["mac"]) is not str or
                    not hmac.compare_digest(envelope["mac"],self._mac(envelope["payload"]))):
                raise ValueError("authenticated window supervisor manifest mismatch")
            self.manifest=envelope["payload"]
            op._fields(self.manifest,"binding anchor cursors withdrawn archive","window supervisor payload")
            if self.manifest["binding"]!=self.binding:
                raise ValueError("window supervisor registration, owner or runtime mismatch")
            if self.manifest["withdrawn"]:
                raise ValueError(WITHDRAWAL)
        else:
            self.manifest=None
        # Read/authenticate each child once, without expanding any model.
        # Locks for every registered child remain owned by the outer context.
        for i in range(len(plans)):
            owner=self._open(i,mode)
            self.metadata.append(self._metadata(owner))
            cp._close_consumer(owner)
        if mode=="initialize":
            self._save(None,[],False)

    def _mac(self,payload):
        return hmac.new(self.key,_canonical(payload),sha256).hexdigest()

    def _save(self,anchor,cursors,withdrawn,*,archive=None):
        # An ordinary same-head refresh preserves a verified retired index.
        # A changed head/pin prefix or withdrawal invalidates it unless
        # this publication itself follows exact archived-source validation.
        if (archive is None and not withdrawn and self.manifest is not None and
                self.manifest["anchor"]==anchor and self.manifest["cursors"]==cursors):
            prior=self.manifest["archive"]
            if prior is not None and prior["children"]==self.metadata:
                archive=prior
        payload={"binding":self.binding,"anchor":anchor,"cursors":cursors,
            "withdrawn":withdrawn,"archive":archive}
        if self.manifest==payload:
            return
        if cp._private_directory(self.root)!=self.binding["identity"]:
            raise ValueError("window supervisor directory identity changed")
        _write_checkpoint(self.root,FILENAME,{"schema":SCHEMA,"payload":payload,"mac":self._mac(payload)},
            byte_limit=MANIFEST_LIMIT)
        self.manifest=deepcopy(payload)

    def _open(self,i,mode):
        owner=nf.NetworkForecastConsumer(self.reader._root,self.reader._address,self.plans[i],
            monitor_plan=self.monitors[i],lifecycle_plan=self.lifecycles[i],tls_config=self.reader._tls_config)
        owner._checkpoint=cp._LifecycleCheckpoint(owner,self.children[i],self.key_path,mode,
            byte_limit=self.limit)
        return owner

    def _metadata(self,owner):
        saved=owner._checkpoint.payload
        report=saved["report"]
        return {"anchor":deepcopy(saved["anchor"]),"cursors":deepcopy(saved["cursors"]),
            "report_hash":None if report is None else report["result_hash"],
            "withdrawn":saved["withdrawn"],
            "bytes":(owner._checkpoint.root/cp.FILENAME).stat().st_size}

    def _drop(self,i):
        cp._close_consumer(self.owners.pop(i))

    def _withdraw(self,current):
        # Each atomic child tombstone is independently durable. A resumed
        # coordinator can finish the remaining files after a write failure.
        for i in range(len(self.plans)):
            if i not in self.owners:
                self.owners[i]=self._open(i,"resume")
            owner=self.owners[i]
            owner._clear_models()
            owner._checkpoint.admit(self.reader,current)
            self.metadata[i]=self._metadata(owner)
            self._drop(i)
        self._save(current,[],True)
        cp._release_reader(self.reader)
        raise ValueError(WITHDRAWAL)

    def refresh(self,*,cursors):
        """Sample once, publish independently, and retire drained windows.

        Return expanded reports only for windows advanced in this call;
        retired windows thereafter expose their authenticated identity.
        """
        return self._refresh(cursors)

    def _refresh(self,cursors,*,sample=None,archive_files=None):
        if self.closed or self.failed:
            raise ValueError("window supervisor is closed or failed; reopen explicitly")
        self.failed=True
        _selected_sequences(cursors,len(self.plans[0]["frozen"]["protocol"]["waves"]),0)
        cp._validate_pin_prefix(self.manifest["cursors"],self.manifest["anchor"],cursors)
        current=nf._read_network_points(self.reader,self.plans[0],cursors,sample=sample)
        cp._verify_source_anchor(self.reader,self.manifest["anchor"])
        for item in self.metadata:
            cp._verify_source_anchor(self.reader,item["anchor"])
        if self.reader._state["withdrawal"]:
            self._withdraw(current)
        # Validate every previously committed prefix, including publications
        # ahead of the supervisor manifest after an interrupted refresh.
        for item in self.metadata:
            if item["withdrawn"]:
                raise ValueError(WITHDRAWAL)
            cp._validate_pin_prefix(item["cursors"],item["anchor"],cursors)
        windows=[]
        for i,plan in enumerate(self.plans):
            first=plan["folds"][0]["history_wave_count"]
            end=plan["folds"][-1]["history_wave_count"]+max(plan["horizons"])
            item=self.metadata[i]
            report=None
            if item["report_hash"] is not None and len(item["cursors"])>=end:
                phase="COMPLETE"
            elif len(cursors)<first:
                phase="WARMUP"
            else:
                if i not in self.owners:
                    self.owners[i]=self._open(i,"resume")
                owner=self.owners[i]
                report=owner._checkpoint.refresh(owner,cursors,sample=(self.reader,current))
                phase=owner.window_phase
                item=self.metadata[i]=self._metadata(owner)
                if phase=="COMPLETE":
                    self._drop(i)
            windows.append({"plan_hash":plan["plan_hash"],"phase":phase,
                "report_hash":item["report_hash"],"report_head":deepcopy(item["anchor"]),
                "checkpoint_bytes":item["bytes"],"report":report})
        archive=None
        if archive_files is not None:
            if (len(cursors)!=len(self.plans[0]["frozen"]["protocol"]["waves"]) or
                    any(row["phase"]!="COMPLETE" or row["report_hash"] is None for row in windows)):
                raise ValueError("renewal requires every predecessor window to be drained")
            archive={"receipt_hash":_digest(sample[0]),"files":archive_files,
                "children":deepcopy(self.metadata)}
        self._save(current,cursors,False,archive=archive)
        used=sum(row["checkpoint_bytes"] for row in windows)+(self.root/FILENAME).stat().st_size
        result={"schema":SCHEMA,"profile":"SYNTHETIC_RESEARCH_ONLY",
            "sampled_head":deepcopy(current),"pinned_wave_count":len(cursors),"windows":windows,
            "active_window_count":len(self.owners),"checkpoint_bytes":used,
            "checkpoint_budget_bytes":self.budget,"window_byte_limit":self.limit,
            "qualification_status":"NOT_ESTABLISHED"}
        result["result_hash"]=_digest(result)
        self.failed=False
        return result

    def close(self):
        for i in list(self.owners):
            self._drop(i)
        cp._release_reader(self.reader)
        self.key=None
        self.closed=True


@contextmanager
def open_network_window_supervisor(path,address,*,window_plans,monitor_plans,lifecycle_plans,
        checkpoint_directory,key_path,checkpoint_budget_bytes,mode,tls_config=None,_renewal_binding=None):
    """Register or resume one finite schedule, keeping all child locks."""
    if mode not in ("initialize","resume"):
        raise ValueError("window supervisor mode must be initialize or resume")
    limit=_validate_registration(window_plans,monitor_plans,lifecycle_plans,checkpoint_budget_bytes)
    reader=_LiveObservationReader(path,address,tls_config=tls_config)
    root=Path(checkpoint_directory).absolute()
    key=Path(key_path).absolute()
    source=reader._root.resolve()
    dest=root.resolve()
    if dest.is_relative_to(source) or source.is_relative_to(dest):
        raise ValueError("window supervisor directory must be separate from observation store")
    if key.resolve().is_relative_to(dest) or key.resolve().is_relative_to(source):
        raise ValueError("window supervisor key must be outside both stores")
    with ExitStack() as locks:
        owned=locks.enter_context(_locked_store(root,create=mode=="initialize"))
        cp._private_directory(owned)
        if mode=="initialize":
            _fsync_directory(owned.parent)
        children=[]
        for i in range(len(window_plans)):
            child=locks.enter_context(_locked_store(owned/f"window-{i}",create=mode=="initialize"))
            cp._private_directory(child)
            children.append(child)
        if mode=="initialize":
            _fsync_directory(owned)
        supervisor=_WindowSupervisor(reader,owned,children,key,window_plans,monitor_plans,
            lifecycle_plans,checkpoint_budget_bytes,limit,mode,_renewal_binding)
        try:
            yield supervisor
        finally:
            supervisor.close()
