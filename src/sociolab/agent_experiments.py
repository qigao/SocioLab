"""Researcher-selected observations and independent fictional experiments.

The observer describes an actual trace. A case selects a reported transition;
the investigator, not a fitted model, chooses alternative agent policies.
"""
from copy import deepcopy

from . import agent_society as society
from .agent_observer import MAX_TICKS,SocietyObserver
from .events import EventDataset
from .snapshots import content_hash

CASE="sociolab.society-phenomenon-case.v1"
FORK="sociolab.society-experiment-fork.v1"
KINDS=("component_splits","component_merges","articulation_gained",
    "articulation_lost","isolated_gained","isolated_lost","behavior_changes",
    "simultaneous_behavior_degree_changes","behavior_dispersion_direction")


def _case(report,tick,kind,index,anchor):
    frames=report["frames"]
    if type(tick) is not int or not 1<=tick<len(frames):
        raise ValueError("phenomenon case requires an observed noninitial tick")
    if kind not in KINDS or type(index) is not int or index<0:
        raise ValueError("unknown phenomenon selection")
    before,after=frames[tick-1:tick+1]
    if anchor!=after["journal_hash"]:
        raise ValueError("phenomenon anchor does not identify its committed tick")
    value=after["phenomena"]["transitions"][kind]
    if kind=="behavior_dispersion_direction":
        values=[] if value=="UNCHANGED" else [value]
    else:
        values=value
    if index>=len(values):
        raise ValueError("phenomenon selection does not identify an observed change")
    # Context includes both complete observed frames and the actual interval
    # event evidence. Do not filter away unselected actors or infer causes.
    result={"schema":CASE,"profile":"PRIVATE_FICTIONAL_PHENOMENON_CASE",
        "dataset_id":report["dataset_id"],"tick":tick,"kind":kind,"index":index,
        "anchor":anchor,"observation":deepcopy(values[index]),
        "before":deepcopy(before),"after":deepcopy(after),
        "context_meaning":"ADJACENT_COMPLETE_OBSERVATION_NOT_CAUSAL_EXPLANATION",
        "future_frames_included":False,"message_bodies_exported":False,
        "causal_effect_identified":False}
    result["case_hash"]=content_hash(result)
    return result


def select_phenomenon(dataset,*,tick,kind,index,anchor):
    """Select a real transition from the canonical observed trace."""
    return _case(SocietyObserver().refresh(dataset),tick,kind,index,anchor)


def fork_phenomenon_experiment(dataset,case,*,run_id,bodies):
    """Start a separate fictional execution immediately before a selected case.

    Return a new immutable journal, its exact prior content map and a private
    lineage manifest. Call advance_society with explicit new personal/social
    policies; no future source record or source decision is copied.
    """
    report=SocietyObserver().refresh(dataset)
    expected=_case(report,case["tick"],case["kind"],case["index"],case["anchor"])
    if expected!=case:
        raise ValueError("phenomenon case does not replay exactly")
    if type(run_id) is not str or not run_id or run_id.strip()!=run_id or run_id==dataset.dataset_id:
        raise ValueError("experiment requires a distinct nonempty run identity")
    cutoff=case["before"]["receipt_cutoff"]
    value=dataset.to_dict()
    value["records"]=value["records"][:cutoff]
    prior=EventDataset.from_mapping(value)
    if prior.content_hash!=case["before"]["journal_hash"]:
        raise ValueError("experiment source prefix does not replay exactly")
    hashes={r["payload"]["content_hash"] for r in prior.as_known()
        if r["kind"]=="content.observed"}
    # Only content bound to the pre-case prefix is inherited. The caller may
    # supply the full parent body mapping or exactly the earlier bodies.
    if type(bodies) is not dict or not hashes<=set(bodies):
        raise ValueError("experiment requires committed pre-case message bodies")
    inherited={key:bodies[key] for key in sorted(hashes)}
    actors=list(case["before"]["graphs"]["relation"]["persons"])
    society._message_memory(prior,inherited,actors)
    value["dataset_id"]=run_id
    value["clock"]={"kind":"ticks","run_id":run_id}
    fork=EventDataset.from_mapping(value)
    manifest={"schema":FORK,"profile":"PRIVATE_FICTIONAL_EXPERIMENT",
        "parent_dataset_id":dataset.dataset_id,"source_case_hash":case["case_hash"],
        "source_prefix_hash":prior.content_hash,"source_receipt_cutoff":cutoff,
        "start_tick":case["tick"]-1,"experiment_dataset_id":run_id,
        "experiment_initial_journal_hash":fork.content_hash,
        "inherited_content_hashes":sorted(hashes),
        "policy_reexecution_required":True,"future_source_records_inherited":False,
        "model_evaluation_required":False,"causal_effect_identified":False}
    manifest["fork_hash"]=content_hash(manifest)
    return fork,inherited,manifest


SCENARIOS="sociolab.society-scenario-observation.v1"
MAX_SCENARIOS=8
MAX_EXPERIMENT_ROUNDS=32


def run_phenomenon_scenarios(dataset,case,*,bodies,scenarios,rounds,received_at=None):
    """Execute separate caller-defined fictional policies from one observed prefix.

    Return private branch artifacts and one aligned descriptive observation
    report. The supplied callbacks must have separate state or be stateless;
    no reproducibility is asserted for opaque/nondeterministic policies.
    """
    if type(rounds) is not int or not 1<=rounds<=MAX_EXPERIMENT_ROUNDS:
        raise ValueError("scenario rounds must be between one and thirty-two")
    if case["tick"]-1+rounds>=MAX_TICKS:
        raise ValueError("scenario exceeds the society observation tick budget")
    if type(scenarios) is not list or not 2<=len(scenarios)<=MAX_SCENARIOS:
        raise ValueError("two to eight independently named scenarios required")
    ids=set()
    for scenario in scenarios:
        if type(scenario) is not dict or set(scenario)!={"run_id","description","social_policies","personal_policies"}:
            raise ValueError("scenario requires explicit run identity, description and both policy maps")
        run_id=scenario["run_id"]
        if (type(run_id) is not str or not run_id or run_id.strip()!=run_id or
                run_id in ids or run_id==dataset.dataset_id):
            raise ValueError("scenario run identities must be distinct")
        society._text(scenario["description"],"scenario description",1024)
        ids.add(run_id)
    artifacts=[]
    observed=[]
    for scenario in scenarios:
        run_id=scenario["run_id"]
        journal,inherited,lineage=fork_phenomenon_experiment(dataset,case,run_id=run_id,bodies=bodies)
        observer=SocietyObserver()
        observer.refresh(journal)
        start=lineage["start_tick"]
        audits=[]
        for step in range(rounds):
            journal,audit,inherited=society.advance_society(journal,scenario["social_policies"],
                scenario["personal_policies"],bodies=inherited,received_at=received_at)
            report=observer.refresh(journal)
            audits.append(audit)
        frames=report["frames"][start:]
        observed.append({"run_id":run_id,"description":scenario["description"],
            "lineage":lineage,"journal_hash":journal.content_hash,"report_hash":report["report_hash"],
            "frames":frames})
        artifacts.append({"run_id":run_id,"journal":journal,"bodies":inherited,
            "lineage":lineage,"audits":audits})
    # Every comparison uses relative elapsed time from the same committed
    # starting state. Retain all branches, never choose an optimal one.
    comparison={"schema":SCENARIOS,"profile":"PRIVATE_FICTIONAL_SCENARIO_OBSERVATION",
        "source_case_hash":case["case_hash"],"source_prefix_hash":case["before"]["journal_hash"],
        "source_dataset_id":dataset.dataset_id,"start_tick":case["tick"]-1,"rounds":rounds,
        "elapsed_ticks":list(range(rounds+1)),"scenarios":observed,
        "message_bodies_exported":False,"model_evaluation_required":False,
        "causal_effect_identified":False,"future_source_records_inherited":False,
        "comparison_meaning":"REALIZED_FICTIONAL_TRAJECTORIES_NOT_EMPIRICAL_EFFECT_ESTIMATES"}
    comparison["comparison_hash"]=content_hash(comparison)
    return artifacts,comparison
