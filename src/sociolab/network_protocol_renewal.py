"""Explicit synthetic protocol succession over separate authenticated sources.

A renewal orders two independently registered protocols. It does not identify
actors across them, pool metrics, copy model state or admit historical targets.
"""
from contextlib import contextmanager,ExitStack
from copy import deepcopy
from pathlib import Path

from . import observation_protocol as op
from . import observation_journal_bridge as bridge
from . import network_horizon_forecast as nf
from . import network_window_supervisor as windows
from . import network_lifecycle_checkpoint as cp
from .observation_alignment import _LiveObservationReader
from .semantic_llm import _digest

PLAN="sociolab.network-protocol-renewal-plan.v1"
REPORT="sociolab.network-protocol-renewal-report.v1"


def freeze_network_protocol_renewal(predecessor,successor,*,authorization_ref):
    """Register a prospective, nonoverlapping protocol boundary."""
    old,_=op._replay(predecessor)
    new,_=op._replay(successor)
    for protocol in (old,new):
        if protocol["origin"]!="synthetic":
            raise ValueError("network protocol renewal is synthetic research only")
        bridge._limits(protocol)
    if predecessor["protocol_hash"]==successor["protocol_hash"]:
        raise ValueError("renewal requires a distinct successor protocol")
    old_end=old["waves"][-1]["receipt_deadline"]
    new_start=new["waves"][0]["observed_at"]
    if op._time(new_start)<=op._time(old_end):
        raise ValueError("successor observation must follow the predecessor final receipt deadline")
    op._id(authorization_ref,"protocol renewal authorization reference")
    if not authorization_ref.startswith("synthetic-live-"):
        raise ValueError("explicit synthetic-live protocol renewal authorization required")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "predecessor_protocol_hash":predecessor["protocol_hash"],
        "successor_protocol_hash":successor["protocol_hash"],
        "predecessor_final_deadline":old_end,"successor_first_observation":new_start,
        "authorization_ref":authorization_ref,
        "declaration_matches":{k:old[k]==new[k] for k in
            ("study_id","actors","population_definition","purpose","relation","behavior")},
        "boundary_policy":"DRAIN_PREDECESSOR_BEFORE_PROSPECTIVE_SUCCESSOR_ISSUANCE",
        "model_policy":"INDEPENDENT_INITIALIZATION_NO_CROSS_PROTOCOL_TARGETS",
        "withdrawal_policy":"BLOCK_LINEAGE_ON_PREDECESSOR_WITHDRAWAL_NO_CROSS_SCOPE_ERASURE",
        "actor_identity_established":False,"cross_protocol_comparability_established":False,
        "authorization_externally_verified":False,"qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify_config(config):
    # Each segment has exactly the same registration as the existing
    # single-protocol window supervisor. No alternate prediction API.
    windows._validate_registration(config["window_plans"],config["monitor_plans"],
        config["lifecycle_plans"],config["checkpoint_budget_bytes"])
    return config["window_plans"][0]["frozen"]


def _gate(owner,pins):
    # All source waves, not merely completed issued forecasts, are needed
    # to establish the boundary. Missing forecasts remain missing.
    if len(pins)!=len(owner.plans[0]["frozen"]["protocol"]["waves"]):
        raise ValueError("renewal requires all predecessor deadline pins")
    report=owner.refresh(cursors=pins)
    if any(w["phase"]!="COMPLETE" or w["report_hash"] is None for w in report["windows"]):
        raise ValueError("renewal requires every predecessor window to be drained")
    return report


def _binding(plan,owner,pins,report):
    return {"renewal_plan_hash":plan["plan_hash"],
        "predecessor_owner_hash":_digest(owner.binding),
        "predecessor_final_pin":deepcopy(pins[-1]),
        "predecessor_report_hashes":[w["report_hash"] for w in report["windows"]]}


class _ProtocolRenewal:
    def __init__(self,plan,old,new,pins,binding):
        self.plan=deepcopy(plan)
        self.old=old
        self.new=new
        self.pins=deepcopy(pins)
        self.binding=deepcopy(binding)
        self.failed=False
        self.closed=False

    def refresh(self,*,cursors):
        """Revalidate the predecessor before any successor publication."""
        if self.closed or self.failed:
            raise ValueError("protocol renewal is closed or failed; reopen explicitly")
        self.failed=True
        try:
            old_report=_gate(self.old,self.pins)
            if _binding(self.plan,self.old,self.pins,old_report)!=self.binding:
                raise ValueError("authenticated predecessor handoff identity differs")
            new_report=self.new.refresh(cursors=cursors)
            result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
                "renewal_plan_hash":self.plan["plan_hash"],
                "handoff":deepcopy(self.binding),
                "predecessor_sampled_head":old_report["sampled_head"],
                "successor":new_report,
                "actor_identity_established":False,
                "cross_protocol_comparability_established":False,
                "cross_protocol_forecast_or_score":False,
                "qualification_status":"NOT_ESTABLISHED"}
            result["result_hash"]=_digest(result)
            self.failed=False
            return result
        finally:
            if self.failed:
                self.new.close()

    def close(self):
        self.closed=True


@contextmanager
def open_network_protocol_renewal(plan,*,predecessor,successor,predecessor_cursors,mode):
    """Own an explicitly linked pair of finite supervisors.

    Initialize only against a genuinely empty successor source. On every
    refresh verify the old source's current governance state before
    advancing the successor. Separate locks and atomic publications do not
    imply a cross-source transaction or simultaneous samples.
    """
    if mode not in ("initialize","resume"):
        raise ValueError("protocol renewal mode must be initialize or resume")
    old_frozen=_verify_config(predecessor)
    new_frozen=_verify_config(successor)
    if plan!=freeze_network_protocol_renewal(old_frozen,new_frozen,
            authorization_ref=plan["authorization_ref"]):
        raise ValueError("network protocol renewal plan does not replay exactly")
    roots=[Path(config[k]).resolve() for config in (predecessor,successor)
        for k in ("path","checkpoint_directory")]
    for i,root in enumerate(roots):
        if any(root.is_relative_to(other) or other.is_relative_to(root) for other in roots[:i]):
            raise ValueError("protocol renewal requires disjoint source and checkpoint directories")
    with ExitStack() as stack:
        old=stack.enter_context(windows.open_network_window_supervisor(**predecessor,mode="resume"))
        old_report=_gate(old,predecessor_cursors)
        binding=_binding(plan,old,predecessor_cursors,old_report)
        if mode=="initialize":
            # Do not initialize a successor relationship after its source
            # has started collecting observations. The ordinary exact-head
            # consumer still governs every subsequent issuance.
            reader=_LiveObservationReader(successor["path"],successor["address"],
                tls_config=successor.get("tls_config"))
            try:
                current=nf._read_network_points(reader,successor["window_plans"][0],[])
                if current["sequence"]!=0 or reader._state["withdrawal"]:
                    raise ValueError("renewal requires a genuinely empty successor source at initialization")
            finally:
                cp._release_reader(reader)
        new=stack.enter_context(windows.open_network_window_supervisor(**successor,mode=mode,
            _renewal_binding=binding))
        session=_ProtocolRenewal(plan,old,new,predecessor_cursors,binding)
        try:
            yield session
        finally:
            session.close()
