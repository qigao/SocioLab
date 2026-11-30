"""Authenticated local restart of genuine live lifecycle issuance.

The private consumer checkpoint is authoritative for its issued predictions,
not for source observations. Only the live reader can admit source receipts.
The owner-held key and directory are the trust boundary, not a remote
attestation or a rollback-proof external ledger.
"""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import stat

from . import network_horizon_forecast as nf
from . import observation_protocol as op
from .observation_checkpoint import _canonical,_private_bytes,_runtime,_write_checkpoint
from .tracking_store import _locked_store,_fsync_directory
from ._json import unique_object
from .semantic_llm import _digest

SCHEMA="sociolab.network-live-lifecycle-checkpoint.v2"
FILENAME="lifecycle.json"


def _private_directory(path):
    info=path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or
            stat.S_IMODE(info.st_mode)&0o077):
        raise ValueError("lifecycle checkpoint requires a private owner-controlled directory")
    return [info.st_dev,info.st_ino]


def _hash_matches(value,field):
    if value[field]!=_digest({k:v for k,v in value.items() if k!=field}):
        raise ValueError("authenticated lifecycle artifact hash differs")


def _map_epochs(report,convert):
    """Transform exactly the epoch-bearing positions of the lifecycle report."""
    result=deepcopy(report)
    model=result["lifecycle"]
    for fold in model["folds"]:
        forecast=fold["forecast"]
        if forecast is None:
            continue
        for estimate in forecast["horizons"]:
            estimate["arms"]={name:convert(epoch) for name,epoch in estimate["arms"].items()}
            saved=estimate["recovery"]
            saved["active_epoch"]=convert(saved["active_epoch"])
            saved["shadow_epochs"]=[convert(epoch) for epoch in saved["shadow_epochs"]]
    for horizon in model["horizons"]:
        horizon["retained_epochs"]=[convert(epoch) for epoch in horizon["retained_epochs"]]
    return result


def _pack_report(report):
    # The producer owns immutable epochs. Each content identity is stored
    # exactly once, even if it was active at many historical origins.
    epochs={}
    def intern(epoch):
        key=epoch["epoch_hash"]
        if key not in epochs:
            epochs[key]=epoch
        return key
    return _map_epochs(report,intern),epochs


def _expand_report(report,epochs):
    # Admit the authenticated serialized content-addressed table once.
    if type(epochs) is not dict:
        raise ValueError("invalid authenticated lifecycle epoch table")
    for key,epoch in epochs.items():
        if type(epoch) is not dict or epoch.get("epoch_hash")!=key:
            raise ValueError("authenticated lifecycle epoch identity differs")
        _hash_matches(epoch,"epoch_hash")
    referenced=set()
    def resolve(key):
        if type(key) is not str or key not in epochs:
            raise ValueError("authenticated lifecycle epoch reference missing")
        referenced.add(key)
        return deepcopy(epochs[key])
    expanded=_map_epochs(report,resolve)
    if referenced!=set(epochs):
        raise ValueError("authenticated lifecycle epoch table contains unreferenced entries")
    return expanded


def _restore_report(consumer,report,cursors):
    """Recover indexes from authenticated issued artifacts, never refit them."""
    plan=consumer._plan
    lifecycle=consumer._lifecycle
    tracker=lifecycle.tracker
    archive=tracker.recovery
    _hash_matches(report,"result_hash")
    model=report["lifecycle"]
    _hash_matches(model,"result_hash")
    if (report["schema"]!=nf.LIVE_REPORT or report["plan_hash"]!=plan["plan_hash"] or
            model["lifecycle_plan_hash"]!=lifecycle.plan["plan_hash"] or
            model["sampled_head"]!=report["sampled_head"] or
            model["pinned_wave_count"]!=len(cursors) or report["pinned_wave_count"]!=len(cursors)):
        raise ValueError("authenticated lifecycle report does not bind its plan and pins")
    if len(report["folds"])!=len(plan["folds"]) or len(model["folds"])!=len(plan["folds"]):
        raise ValueError("authenticated lifecycle report differs from forecast schedule")
    for fold,base,derived in zip(plan["folds"],report["folds"],model["folds"]):
        origin=fold["origin_wave_id"]
        n=fold["history_wave_count"]
        if origin!=base["origin_wave_id"] or origin!=derived["origin_wave_id"]:
            raise ValueError("authenticated lifecycle origin differs from schedule")
        forecast=base["forecast"]
        issued=derived["forecast"]
        if forecast is not None:
            _hash_matches(forecast,"forecast_hash")
            if (n>len(cursors) or forecast["fold"]!=fold or
                    forecast["history_cursors"]!=cursors[:n] or
                    forecast["issuance_head"]!=cursors[n-1] or forecast["plan_hash"]!=plan["plan_hash"] or
                    forecast["history_metadata_hash"]!=_digest([consumer._selected[i][2]
                        for i in range(n)])):
                raise ValueError("authenticated canonical forecast does not bind exact origin receipts")
            consumer._forecasts[origin]=forecast
        if issued is not None:
            _hash_matches(issued,"forecast_hash")
            if (forecast is None or issued["canonical_forecast_hash"]!=forecast["forecast_hash"] or
                    issued["issuance_head"]!=forecast["issuance_head"] or issued["origin_wave_index"]!=n-1 or
                    issued["origin_wave_id"]!=origin or issued["study_plan_hash"]!=lifecycle.plan["plan_hash"]):
                raise ValueError("authenticated lifecycle forecast differs from genuine canonical issuance")
            tracker.issued[origin]=issued
            for estimate in issued["horizons"]:
                h=estimate["horizon"]
                tracker.fixed[h]=estimate["arms"]["fixed"]
                tracker.active[h]=estimate["arms"]["drift_triggered"]
                if estimate["decision"]["status"]=="REFIT":
                    tracker.refits.append({"horizon":h,"origin_wave_index":n-1,
                        "epoch_hash":tracker.active[h]["epoch_hash"],"decision":estimate["decision"]})
                saved=estimate["recovery"]
                decision=saved["decision"]
                archive.archives[h]={e["epoch_hash"]:e for e in saved["shadow_epochs"]}
                archive.active[h]=saved["active_epoch"]["epoch_hash"]
                if decision["status"]=="INITIALIZE":
                    archive.initial[h]=archive.active[h]
                if decision["status"] in ("INITIALIZE","REFIT","REUSE_ARCHIVED_EPOCH"):
                    archive.last_switch[h]=n-1
        if len(base["targets"])!=len(fold["targets"]) or len(derived["targets"])!=len(fold["targets"]):
            raise ValueError("authenticated lifecycle target schedule differs")
        for target,canonical,saved in zip(fold["targets"],base["targets"],derived["targets"]):
            h=target["horizon"]
            index=n-1+h
            score=canonical["score"]
            value=saved["score"]
            if h!=canonical["horizon"] or h!=saved["horizon"]:
                raise ValueError("authenticated lifecycle horizon differs from schedule")
            if score is not None:
                if (forecast is None or index>=len(cursors) or score["horizon"]!=h or
                        score["target_cursor"]!=cursors[index] or
                        score["target_metadata_hash"]!=_digest(consumer._selected[index][2])):
                    raise ValueError("authenticated canonical score does not bind exact target receipt")
                consumer._scores[origin,h]=score
            if value is not None:
                _hash_matches(value,"score_hash")
                shadow=value["shadow_evaluation"]
                _hash_matches(shadow,"shadow_score_hash")
                if (issued is None or score is None or value["horizon"]!=h or
                        value["canonical_score_hash"]!=_digest(score) or
                        value["forecast_hash"]!=issued["forecast_hash"] or
                        value["target_cursor"]!=score["target_cursor"] or
                        shadow["forecast_hash"]!=issued["forecast_hash"] or
                        shadow["origin_wave_index"]!=n-1 or shadow["horizon"]!=h or
                        shadow["target_cursor"]!=score["target_cursor"]):
                    raise ValueError("authenticated lifecycle score differs from genuine issued forecast")
                tracker.scores[origin,h]=value
                archive.shadows[h,n-1]=shadow
    monitoring=report["monitoring"]
    _hash_matches(monitoring,"result_hash")
    monitor=consumer._monitor_plan
    if monitoring["monitor_plan_hash"]!=monitor["plan_hash"]:
        raise ValueError("authenticated monitor differs from registered plan")
    reference_n=monitor["reference_origins"]
    rolling_n=monitor["rolling_origins"]
    for group in monitoring["horizons"]:
        h=group["horizon"]
        if group["reference"] is not None:
            consumer._monitor_cache[h,0,reference_n]=group["reference"]
        for end,comparison in enumerate(group["comparisons"],reference_n+rolling_n):
            consumer._monitor_cache[h,end-rolling_n,end]=comparison["rolling"]


def _validate_pin_prefix(previous,anchor,cursors):
    if cursors[:len(previous)]!=previous:
        raise ValueError("previously persisted observation cursors cannot change")
    if anchor is not None and any(c["sequence"]<anchor["sequence"] for c in cursors[len(previous):]):
        raise ValueError("historical cursor must be pinned before persistent consumer advances past it")


def _verify_source_anchor(reader,anchor):
    if anchor is not None:
        commit=reader._commits.get(anchor["sequence"])
        if commit is None or commit[0]!=anchor:
            raise ValueError("persisted lifecycle anchor differs from exact source replay")


class _LifecycleCheckpoint:
    def __init__(self,consumer,root,key_path,mode,*,byte_limit=op.MAX_JSON_BYTES):
        self.byte_limit=byte_limit
        self.root=root
        self.closed=False
        self.failed=False
        self.restored=False
        self.key=_private_bytes(key_path,32)
        if len(self.key)!=32:
            raise ValueError("lifecycle checkpoint key must contain exactly 32 random bytes")
        self.binding={"source_root":str(consumer._root.resolve()),
            "source_identity":list(consumer._identity),
            "checkpoint_root":str(root.resolve()),"checkpoint_identity":_private_directory(root),
            "runtime":_runtime(),"forecast_plan_hash":consumer._plan["plan_hash"],
            "monitor_plan_hash":consumer._monitor_plan["plan_hash"],
            "lifecycle_plan_hash":consumer._lifecycle.plan["plan_hash"]}
        if mode=="initialize":
            self.payload={"binding":self.binding,"anchor":None,"cursors":[],"report":None,
                "epochs":{},"withdrawn":False}
            self._save(self.payload)
        else:
            def invalid(_):
                raise ValueError("nonfinite lifecycle checkpoint JSON number")
            envelope=json.loads(_private_bytes(root/FILENAME,self.byte_limit).decode("utf-8"),
                object_pairs_hook=unique_object,parse_constant=invalid)
            op._fields(envelope,"schema payload mac","authenticated lifecycle checkpoint")
            if envelope["schema"]!=SCHEMA or type(envelope["mac"]) is not str:
                raise ValueError("invalid authenticated lifecycle checkpoint")
            self.payload=envelope["payload"]
            if not hmac.compare_digest(envelope["mac"],self._mac(self.payload)):
                raise ValueError("authenticated lifecycle checkpoint MAC mismatch")
            op._fields(self.payload,"binding anchor cursors report epochs withdrawn","lifecycle checkpoint payload")
            if self.payload["binding"]!=self.binding:
                raise ValueError("authenticated lifecycle checkpoint owner, plan or runtime mismatch")
    def _mac(self,payload):
        return hmac.new(self.key,_canonical(payload),sha256).hexdigest()

    def _save(self,payload):
        if _private_directory(self.root)!=self.binding["checkpoint_identity"]:
            raise ValueError("lifecycle checkpoint directory identity changed")
        _write_checkpoint(self.root,FILENAME,{"schema":SCHEMA,"payload":payload,"mac":self._mac(payload)},
            byte_limit=self.byte_limit)
        self.payload=deepcopy(payload)

    def refresh(self,consumer,cursors,*,sample=None):
        if self.closed or self.failed:
            raise ValueError("persistent lifecycle session is closed or failed; reopen explicitly")
        self.failed=True
        report=consumer._refresh(cursors,sample=sample)
        saved=self.payload["report"]
        if (saved is None or saved["result_hash"]!=report["result_hash"] or
                self.payload["anchor"]!=report["sampled_head"] or self.payload["cursors"]!=cursors):
            packed,epochs=_pack_report(report)
            self._save({"binding":self.binding,"anchor":report["sampled_head"],"cursors":cursors,
                "report":packed,"epochs":epochs,"withdrawn":False})
        self.failed=False
        return report

    def validate_pins(self,cursors):
        _validate_pin_prefix(self.payload["cursors"],self.payload["anchor"],cursors)

    def admit(self,consumer,current):
        _verify_source_anchor(consumer,self.payload["anchor"])
        if consumer._state["withdrawal"]:
            # Do not restore any derived artifact on a withdrawn source.
            # Already-published tombstones make coordinated withdrawal resumable.
            if not self.payload["withdrawn"]:
                self._save({"binding":self.binding,"anchor":current,"cursors":[],
                    "report":None,"epochs":{},"withdrawn":True})
            return
        if self.payload["withdrawn"]:
            raise ValueError("R5 withdrawal requires governance review before network forecast or scoring")
        if not self.restored:
            if self.payload["report"] is not None:
                report=_expand_report(self.payload["report"],self.payload["epochs"])
                _restore_report(consumer,report,self.payload["cursors"])
            self.restored=True

    def close(self):
        self.closed=True
        self.key=None
        self.payload=None


def _release_reader(reader):
    reader._selected.clear()
    reader._commits.clear()
    reader._cursors.clear()
    reader._state=None
    reader._replay_cache.entries.clear()
    reader._analysis_cache.entries.clear()


def _close_consumer(consumer):
    consumer._checkpoint.close()
    consumer._clear_models()
    _release_reader(consumer)


@contextmanager
def open_persistent_network_forecast_consumer(path,address,plan,*,monitor_plan,lifecycle_plan,
        checkpoint_directory,key_path,mode,tls_config=None):
    """Own one explicit initialize/resume session; publish before returning reports."""
    if mode not in ("initialize","resume"):
        raise ValueError("persistent lifecycle mode must be initialize or resume")
    if lifecycle_plan is None or monitor_plan is None:
        raise ValueError("persistent lifecycle requires explicit lifecycle and monitor plans")
    consumer=nf.NetworkForecastConsumer(path,address,plan,monitor_plan=monitor_plan,
        lifecycle_plan=lifecycle_plan,tls_config=tls_config)
    root=Path(checkpoint_directory).absolute()
    source=consumer._root.resolve()
    dest=root.resolve()
    key=Path(key_path).absolute()
    if dest.is_relative_to(source) or source.is_relative_to(dest):
        raise ValueError("lifecycle checkpoint directory must be separate from observation store")
    if key.resolve().is_relative_to(dest) or key.resolve().is_relative_to(source):
        raise ValueError("lifecycle checkpoint key must be outside both stores")
    if mode=="initialize":
        root.mkdir(mode=0o700)
        _fsync_directory(root.parent)
    _private_directory(root)
    with _locked_store(root) as owned:
        checkpoint=_LifecycleCheckpoint(consumer,owned,key,mode)
        consumer._checkpoint=checkpoint
        try:
            if checkpoint.payload["withdrawn"]:
                raise ValueError("R5 withdrawal requires governance review before network forecast or scoring")
            yield consumer
        finally:
            _close_consumer(consumer)
