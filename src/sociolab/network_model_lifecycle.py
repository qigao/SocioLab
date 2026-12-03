"""Opt-in live synthetic model lifecycle on the canonical observation reader.

The operator registers policy identities and explicitly authorizes this local
research consumer. No real-source admission, background worker or persistent
model registry is created. Decisions use the same research epoch tracker.
"""
from copy import deepcopy

from . import network_horizon_forecast as nf
from . import network_adaptation_study as adaptation
from . import network_recovery_study as recovery
from . import network_monitor_calibration as calibration
from . import network_recovery_calibration as recovery_calibration
from . import observation_protocol as op
from .semantic_llm import _digest

PLAN="sociolab.network-live-model-lifecycle-plan.v1"
REPORT="sociolab.network-live-model-lifecycle-report.v1"


def _policy_identity(policy,schema):
    if (type(policy) is not dict or policy.get("schema")!=schema or
            policy.get("policy_hash")!=_digest({k:v for k,v in policy.items() if k!="policy_hash"})):
        raise ValueError("exact declared selected policy identity required")


def freeze_network_model_lifecycle_plan(plan,monitor,*,monitor_policy,recovery_policy,
        authorization_ref,rolling_history_waves,minimum_known_pairs_per_state,minimum_refit_gap_waves):
    nf._verify_plan(plan)
    nf._verify_monitor_plan(plan,monitor)
    _policy_identity(monitor_policy,calibration.POLICY)
    _policy_identity(recovery_policy,recovery_calibration.POLICY)
    if monitor_policy.get("thresholds")!=monitor["thresholds"]:
        raise ValueError("selected monitor thresholds must match the live monitor")
    settings=recovery_policy["settings"]
    op._fields(settings,"candidate_id shadow_origins minimum_brier_gain archive_capacity",
        "selected recovery settings")
    if recovery_policy["candidate_id"]!=settings["candidate_id"]:
        raise ValueError("selected recovery candidate identity differs")
    if (type(settings["shadow_origins"]) is not int or not 2<=settings["shadow_origins"]<=4 or
            type(settings["minimum_brier_gain"]) not in (int,float) or
            not 0<settings["minimum_brier_gain"]<=1 or
            type(settings["archive_capacity"]) is not int or
            not 2<=settings["archive_capacity"]<=recovery.MAX_ARCHIVE_EPOCHS):
        raise ValueError("invalid selected recovery bounds")
    op._id(authorization_ref,"operator research authorization reference")
    if not authorization_ref.startswith("synthetic-live-"):
        raise ValueError("explicit synthetic-live operator authorization required")
    if (type(rolling_history_waves) is not int or not
            max(plan["horizons"])+1<=rolling_history_waves<=plan["initial_history_waves"]):
        raise ValueError("rolling history must support every horizon at initial issuance")
    if type(minimum_known_pairs_per_state) is not int or minimum_known_pairs_per_state<1:
        raise ValueError("positive minimum known training pairs required")
    if type(minimum_refit_gap_waves) is not int or minimum_refit_gap_waves<1:
        raise ValueError("positive activation gap required")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "forecast_plan_hash":plan["plan_hash"],"monitor_plan_hash":monitor["plan_hash"],
        "monitor_policy":deepcopy(monitor_policy),"recovery_policy":deepcopy(recovery_policy),
        "authorization_ref":authorization_ref,"rolling_history_waves":rolling_history_waves,
        "minimum_known_pairs_per_state":minimum_known_pairs_per_state,
        "minimum_refit_gap_waves":minimum_refit_gap_waves,
        "activation_policy":"OPT_IN_LOCAL_RESEARCH_AUTOMATIC_AT_EXACT_ISSUANCE_HEAD",
        "initialization_policy":"FIRST_REGISTERED_ORIGIN_ONLY_NO_BACKDATING",
        "model":"direct_transition_frequency","arms":list((*adaptation.ARMS,"recovery_aware")),
        "policy_provenance_externally_verified":False,"authorization_externally_verified":False,
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify(plan,monitor,lifecycle):
    if type(lifecycle) is not dict or lifecycle.get("schema")!=PLAN:
        raise ValueError("invalid live model lifecycle plan")
    if lifecycle!=freeze_network_model_lifecycle_plan(plan,monitor,
            **{key:lifecycle[key] for key in ("monitor_policy","recovery_policy","authorization_ref",
                "rolling_history_waves","minimum_known_pairs_per_state","minimum_refit_gap_waves")}):
        raise ValueError("live model lifecycle plan does not replay exactly")


class _LiveModelLifecycle:
    """Bounded by the frozen live schedule; no model reconstruction after restart."""
    def __init__(self,plan,monitor,lifecycle):
        _verify(plan,monitor,lifecycle)
        self.plan=deepcopy(lifecycle)
        settings=deepcopy(self.plan["recovery_policy"]["settings"])
        settings["plan_hash"]=self.plan["plan_hash"]
        self.tracker=adaptation._AdaptiveRun(self.plan,recovery=recovery._RecoveryState(settings))

    def clear(self):
        self.tracker.clear()

    def advance(self,forecast_plan,cursors,history,forecasts,scores,monitor,current):
        # The calibrated initial epoch must be issued at its registered first
        # origin. A late-start consumer cannot invent that model after the fact.
        if not self.tracker.issued:
            first=forecast_plan["folds"][0]
            if (len(cursors)!=first["history_wave_count"] or not cursors or
                    current!=cursors[-1] or first["origin_wave_id"] not in forecasts):
                return
        self.tracker.advance(forecast_plan,cursors,history,forecasts,scores,monitor,current=current)

    def report(self,forecast_plan,canonical_folds,current,pin_count):
        tracker=self.tracker
        first=canonical_folds[0]
        status=("ACTIVE" if tracker.issued else "MISSED_INITIALIZATION"
            if first["status"]=="MISSED_ISSUANCE" else "PENDING_INITIALIZATION")
        folds=[]
        for fold in canonical_folds:
            origin=fold["origin_wave_id"]
            issued=tracker.issued.get(origin)
            state=("ISSUED" if issued is not None else "BLOCKED_INITIALIZATION"
                if status=="MISSED_INITIALIZATION" and fold["status"]!="PENDING_ORIGIN"
                else fold["status"])
            targets=[]
            for target in fold["targets"]:
                h=target["horizon"]
                score=tracker.scores.get((origin,h))
                target_state=("SCORED" if score is not None else state
                    if state in ("MISSED_ISSUANCE","BLOCKED_INITIALIZATION","PENDING_ORIGIN")
                    else "PENDING_TARGET")
                targets.append({"horizon":h,"status":target_state,
                    "target_pinned":target["target_pinned"],"score":score})
            folds.append({"origin_wave_id":origin,"status":state,"forecast":issued,"targets":targets})
        horizons=[]
        archive=tracker.recovery
        for i,h in enumerate(forecast_plan["horizons"]):
            matured=[fold["origin_wave_id"] for fold in folds if fold["targets"][i]["target_pinned"]]
            scored=[origin for origin in matured if (origin,h) in tracker.scores]
            summary=tracker._summary(scored,h) if scored and len(scored)==len(matured) else None
            horizons.append({"horizon":h,"planned_origin_count":len(folds),
                "matured_origin_count":len(matured),"scored_origin_count":len(scored),
                "matured_summary":summary,
                "complete_schedule_summary":summary if len(matured)==len(folds) else None,
                "active_epoch_hash":archive.active.get(h),
                "last_activation_origin_index":archive.last_switch.get(h),
                "retained_epochs":list(archive.archives.get(h,{}).values())})
        result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
            "lifecycle_plan_hash":self.plan["plan_hash"],"authorization_ref":self.plan["authorization_ref"],
            "monitor_policy_hash":self.plan["monitor_policy"]["policy_hash"],
            "recovery_policy_hash":self.plan["recovery_policy"]["policy_hash"],
            "status":status,"sampled_head":current,"pinned_wave_count":pin_count,
            "folds":folds,"horizons":horizons,
            "production_model_update":False,"persistent_registry":False,
            "external_authorization_attested":False,"qualification_status":"NOT_ESTABLISHED"}
        result["result_hash"]=_digest(result)
        return result
