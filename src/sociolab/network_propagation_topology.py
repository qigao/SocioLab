"""Receipt-bound pretrial topology inputs for rolling propagation research.

The graph is private, fixed within each forecast window, and never inferred
from later adoption measurements.
"""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path

from . import network_interference as ni
from . import network_policy_diffusion as diffusion
from . import network_propagation_observation as propagation
from .semantic_llm import _digest
from .tracking_store import _locked_store

PLAN="sociolab.network-propagation-topology-plan.v1"
SNAPSHOT="sociolab.network-propagation-topology-snapshot.v1"


def _prepare(parent,baseline,logging,topology_protocol):
    rebuilt,dataset,_=propagation._prepare(parent["diffusion_plan"],baseline,logging,parent["adoption_protocols"])
    if rebuilt!=parent:
        raise ValueError("propagation observation plan does not replay exactly")
    record=propagation._record_plan(parent["diffusion_plan"])
    protocol,_=ni.op._replay(topology_protocol)
    originals=[record["frozen"]["protocol"],*(p["protocol"] for p in record["source_protocols"].values()),
        *(p["protocol"] for p in parent["adoption_protocols"])]
    systems={p[k]["source_system"] for p in originals for k in ni.op.STREAMS}
    if (protocol["origin"]!="synthetic" or protocol["actors"]!=list(dataset.actors) or
            protocol["study_id"] in {p["study_id"] for p in originals} or
            any(protocol[k]["source_system"] in systems for k in ni.op.STREAMS)):
        raise ValueError("topology requires a distinct synthetic relation source and identical actor order")
    if len(protocol["waves"])!=len(record["schedule"]):
        raise ValueError("one pretrial topology window per registered trial required")
    first=ni.op._time(protocol["waves"][0]["observed_at"])
    if ni.op._time(protocol["registered_at"])>=first:
        raise ValueError("topology protocol must precede the first topology window")
    last=ni.op._time(baseline[2]["observation_as_of"])
    for i,(wave,trial) in enumerate(zip(protocol["waves"],record["schedule"])):
        if (wave["wave_id"]!=trial["trial_id"] or
                not last<ni.op._time(wave["observed_at"])<=ni.op._time(wave["receipt_deadline"])<
                    ni.op._time(trial["assignment"]["observed_at"])):
            raise ValueError("topology must close between the previous trial and current assignment")
        last=max(ni.op._time(trial["outcome"]["receipt_deadline"]),
            ni.op._time(parent["adoption_protocols"][-1]["protocol"]["waves"][i]["receipt_deadline"]))
    result={"schema":PLAN,"profile":"SYNTHETIC_ROLLING_TOPOLOGY_INPUT_ONLY",
        "propagation_plan":deepcopy(parent),"propagation_plan_hash":parent["plan_hash"],
        "topology_protocol":deepcopy(topology_protocol),
        "orientation":parent["diffusion_plan"]["orientation"],
        "topology_policy":"COMPLETE_PREASSIGNMENT_FIXED_ROSTER_DIRECTED_ENDPOINT_PER_TRIAL",
        "within_forecast_window":"FIXED_AT_PRETRIAL_OBSERVATION",
        "qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result,dataset


def _roots(path,parent,sources,adoption_sources,topology_source):
    roots,adoption=propagation._roots(path,sources,adoption_sources,parent["steps"])
    topology=Path(topology_source).absolute()
    resolved=topology.resolve()
    for other in [Path(path).resolve(),*(p.resolve() for p in roots.values()),*(p.resolve() for p in adoption)]:
        if resolved.is_relative_to(other) or other.is_relative_to(resolved):
            raise ValueError("topology and propagation stores must be disjoint")
    return roots,adoption,topology


def freeze_rolling_topology_plan(path,parent,*,sources,adoption_sources,topology_source,topology_protocol):
    roots,adoption,topology=_roots(path,parent,sources,adoption_sources,topology_source)
    record=propagation._record_plan(parent["diffusion_plan"])
    baseline,logging,_=ni._verify_record_design(path,record,require_current=True)
    plan,_=_prepare(parent,baseline,logging,topology_protocol)
    with ExitStack() as locks:
        for role in ni.RECORD_ROLES:
            root=locks.enter_context(_locked_store(roots[role]))
            ni._record_stream(root,record["source_protocols"][role],[],require_empty=True)
        for root,frozen in zip(adoption,parent["adoption_protocols"]):
            root=locks.enter_context(_locked_store(root))
            ni._record_stream(root,frozen,[],require_empty=True)
        root=locks.enter_context(_locked_store(topology))
        ni._record_stream(root,topology_protocol,[],require_empty=True,stream="relation")
    return plan


def _capture(path,plan,sources,adoption_sources,topology_source,cursors,assignment_prefix,*,require_current):
    parent=plan["propagation_plan"]
    roots,_,topology=_roots(path,parent,sources,adoption_sources,topology_source)
    record=propagation._record_plan(parent["diffusion_plan"])
    baseline,logging,draws=ni._verify_record_design(path,record,require_current=False)
    rebuilt,base_dataset=_prepare(parent,baseline,logging,plan["topology_protocol"])
    if rebuilt!=plan:
        raise ValueError("rolling topology plan does not replay exactly")
    if type(cursors) is not list or not 1<=len(cursors)<=len(record["schedule"]):
        raise ValueError("nonempty exact registered topology prefix required")
    if type(assignment_prefix) is not list or len(assignment_prefix)!=len(cursors)-1:
        raise ValueError("exact assignment prefix preceding the current topology required")
    with ExitStack() as locks:
        assignment=locks.enter_context(_locked_store(roots["assignment"]))
        prior=ni._record_stream(assignment,record["source_protocols"]["assignment"],assignment_prefix,
            require_current=require_current)
        for i,row in enumerate(prior):
            ni._recorded_allocation(row[0],draws[i])
        root=locks.enter_context(_locked_store(topology))
        rows=ni._record_stream(root,plan["topology_protocol"],cursors,
            require_current=require_current,stream="relation")
    return _snapshots(plan,base_dataset,rows,cursors,assignment_prefix)


def _snapshots(plan,base_dataset,rows,cursors,assignment_prefix):
    record=propagation._record_plan(plan["propagation_plan"]["diffusion_plan"])
    snapshots=[]
    n=len(base_dataset.actors)
    full=(1<<n)-1
    previous=None
    for i,(relation,meta) in enumerate(rows):
        known=sum(k.bit_count() for k,_ in relation.masks)
        complete=all(k==(full^(1<<j)) for j,(k,_) in enumerate(relation.masks))
        dataset=None
        added=removed=None
        if complete:
            dataset=diffusion._opportunity_dataset(base_dataset.actors,
                tuple(p for _,p in relation.masks),relation.source_revision,relation.time_index)
            if previous is not None:
                added=len(set(dataset.edges)-set(previous.edges))
                removed=len(set(previous.edges)-set(dataset.edges))
        snapshot={"schema":SNAPSHOT,"plan_hash":plan["plan_hash"],
            "trial_id":record["schedule"][i]["trial_id"],"topology_cursor":deepcopy(cursors[i]),
            "preceding_assignment_cursor":deepcopy(assignment_prefix[i-1]) if i else None,
            "status":"COMPLETE" if complete else "INCOMPLETE_TOPOLOGY",
            "known_dyads":known,"planned_dyads":n*(n-1),
            "dataset":None if dataset is None else dataset.to_dict(),
            "dataset_hash":None if dataset is None else dataset.content_hash,
            "adjacent_edge_additions":added,"adjacent_edge_removals":removed,
            "private_topology":True,"external_timestamp_attested":False}
        snapshot["snapshot_hash"]=_digest(snapshot)
        snapshots.append(snapshot)
        previous=dataset
    return snapshots


def capture_rolling_topology(path,plan,*,sources,adoption_sources,topology_source,cursors,assignment_prefix):
    """Capture the current topology before the assignment source advances."""
    return _capture(path,plan,sources,adoption_sources,topology_source,cursors,assignment_prefix,require_current=True)


def replay_rolling_topology(path,plan,*,sources,adoption_sources,topology_source,cursors,assignment_prefix):
    """Rebuild historical topology inputs while enforcing sticky withdrawal."""
    return _capture(path,plan,sources,adoption_sources,topology_source,cursors,assignment_prefix,require_current=False)
