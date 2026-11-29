"""Receipt-aligned observed relation and ordinal outcome inputs for cusna.

This is an input bridge to the existing joint model, not another estimator.
Keep it separate from expression candidates and selected semantic networks.
"""
from copy import deepcopy

from .coevolution_input import CoevolutionSpec, validate_coevolution_input
from .events import EventDataset, parse_time
from .journal_forecast import _prefix, _behavior_at
from .semantic_forecast import _outcome_context, _behavior_spec
from .semantic_llm import _digest
from .semantic_multilayer_structure import _ids, _cohort
from .panels import LongitudinalPanel
from .snapshots import materialize_snapshot

SCHEMA = "sociolab.journal-coevolution-panel.v1"
UTC = {"kind":"utc"}


def _fields(value, names, label):
    if type(value) is not dict or set(value)!=set(names.split()):
        raise ValueError("invalid "+label+" fields")


def _text(value, label):
    if type(value) is not str or not value.strip() or value.strip()!=value:
        raise ValueError("nonblank "+label+" required")


def _schedule(network, schedule):
    if type(schedule) is not list or not 2<=len(schedule)<=32:
        raise ValueError("joint study needs 2 to 32 scheduled waves")
    previous=None
    gap=None
    for slot in schedule:
        _fields(slot,"time_index at as_of network_cutoff outcome_cutoff","joint wave")
        index,k,l=(slot[x] for x in ("time_index","network_cutoff","outcome_cutoff"))
        if type(index) is not int or index<0 or any(type(x) is not int or x<1 for x in (k,l)):
            raise ValueError("explicit nonnegative time index and positive receipt cutoffs required")
        at=parse_time(slot["at"],network.clock)
        deadline=parse_time(slot["as_of"],UTC)
        if network.clock["kind"]=="utc" and at>deadline:
            raise ValueError("UTC joint wave must occur by its receipt deadline")
        if previous is not None:
            pi,pt,pd,pk,pl=previous
            step=(index-pi,at-pt)
            if min(step)<=0 or deadline<=pd or k<pk or l<=pl:
                raise ValueError("joint waves require increasing source times/deadlines and nondecreasing network/strictly increasing outcome prefixes")
            if gap is not None and step!=gap:
                raise ValueError("joint waves require equal source and index gaps")
            gap=step
        previous=(index,at,deadline,k,l)
    return deepcopy(schedule)


def _cohort_identity(context,actors):
    # No aliases may enter, leave, or change their mapping to the fixed
    # cohort between the selected prefixes in this first joint profile.
    return {raw:context["identity_map"].get(raw,raw)
        for raw,kind in context["entities"].items()
        if kind=="person" and context["identity_map"].get(raw,raw) in actors}


def freeze_joint_journal_panel(network,outcomes,*,actors,population,layer,behavior_source,
                               specification,schedule):
    """Build the original typed joint-model panel with exact per-wave receipts."""
    if not isinstance(network,EventDataset) or network.origin!="synthetic":
        raise ValueError("joint journal bridge requires a synthetic observed-relation journal")
    if not isinstance(specification,CoevolutionSpec):
        raise ValueError("explicit typed CoevolutionSpec required")
    actors=_ids(actors,"fixed joint actors")
    if not 2<=len(actors)<=200:
        raise ValueError("joint cohort requires 2 to 200 people")
    _text(population,"population")
    _text(layer,"observed relation layer")
    _fields(behavior_source,"system attribute","behavior source")
    for key in ("system","attribute"):
        _text(behavior_source[key],key)
    source={**behavior_source,"minimum":specification.minimum,"maximum":specification.maximum,
        "measurement_reference":specification.measurement_reference}
    schedule=_schedule(network,schedule)
    waves,manifests=[],[]
    previous_identities=None
    for slot in schedule:
        k,l=slot["network_cutoff"],slot["outcome_cutoff"]
        nc=_prefix(network,k)
        deadline=parse_time(slot["as_of"],UTC)
        if parse_time(nc["receipt_records"][-1]["recorded_at"],UTC)>deadline:
            raise ValueError("network receipt prefix unavailable at wave deadline")
        _cohort(network,k,actors)
        oc=_outcome_context(network,outcomes,actors,source,l,slot["as_of"],k)
        identities=(_cohort_identity(nc,actors),_cohort_identity(oc,actors))
        if previous_identities is not None and previous_identities!=identities:
            raise ValueError("fixed cohort identity resolution changed between joint waves")
        previous_identities=identities
        # State views read relation.observed/changed, never utterance counts,
        # semantic annotations, expression candidates or attendance projection.
        view=materialize_snapshot(network,{"schema":"sociolab.view.v1",
            "population":population,"layer":layer,"mode":"state","directed":True,
            "at":slot["at"]},knowledge_cutoff=k)
        view.require_complete()
        if list(view.persons)!=actors or view.bipartite or not view.directed:
            raise ValueError("every complete observed relation snapshot must equal the fixed roster")
        snapshot=view.to_dict()
        if any(e["strength"]!=1 for e in snapshot["edges"]):
            raise ValueError("observed positive relation strengths must be exactly one")
        spec=_behavior_spec(actors,source,l,slot["at"])
        values,evidence=_behavior_at(outcomes,spec,slot["at"],oc)
        manifest={"slot":deepcopy(slot),"network_prefix_hash":nc["prefix_content_hash"],
            "outcome_prefix_hash":oc["prefix_content_hash"],
            "network_identity_state_hash":nc["identity_state_hash"],
            "outcome_identity_state_hash":oc["identity_state_hash"],
            "snapshot":snapshot,"behavior_evidence":evidence}
        manifest["manifest_hash"]=_digest(manifest)
        manifests.append(manifest)
        waves.append({"time_index":slot["time_index"],"source_revision":manifest["manifest_hash"],
            "network_complete":True,"edges":[[e["source"],e["target"]] for e in snapshot["edges"]],
            "behavior":values})
    panel=LongitudinalPanel.from_mapping({"schema":"sociolab.longitudinal.v1",
        "dataset_id":network.dataset_id,"origin":"synthetic","source_reference":None,
        "actors":actors,"relation":"directed_observed_social_tie",
        "behavior_variable":specification.behavior_variable,"waves":waves})
    # Reuse upstream adapter's ordinal bounds/endpoints contract; direction
    # inference is checked by the actual cusna model construction.
    validate_coevolution_input(panel,specification)
    result={"schema":SCHEMA,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "network_dataset":nc["prefix_envelope"],"outcome_dataset":oc["prefix_envelope"],
        "settings":{"actors":actors,"population":population,"layer":layer,
            "behavior_source":deepcopy(behavior_source),"schedule":schedule},
        "specification":specification.to_dict(),"specification_hash":specification.content_hash,
        "panel":panel.to_dict(),"panel_hash":panel.content_hash,"wave_manifests":manifests,
        "network_source_scope":"DECLARED_COMPLETE_DIRECTED_BINARY_RELATION_STATE",
        "behavior_source_scope":"SEPARATE_DECLARED_POINT_ORDINAL_MEASUREMENT",
        "identity_correspondence":"SHARED_CANONICAL_IDS_CALLER_DECLARED_NOT_AUTHENTICATED",
        "historical_availability_attested":False,"source_rights_attested":False,
        "empirical_model_qualified":False,"forecast_validated":False,"causal_effect_identified":False,
        "semantic_events_used_as_ties":False,"network_mutated":False,
        "contains_private_measurements":True}
    result["bundle_hash"]=_digest(result)
    return result


def replay_joint_journal_panel(network,outcomes,bundle):
    if type(bundle) is not dict or bundle.get("bundle_hash")!=_digest(
            {k:v for k,v in bundle.items() if k!="bundle_hash"}):
        raise ValueError("joint panel digest mismatch")
    rebuilt=freeze_joint_journal_panel(network,outcomes,
        specification=CoevolutionSpec.from_mapping(bundle["specification"]),**bundle["settings"])
    if rebuilt!=bundle:
        raise ValueError("joint panel does not replay exactly")
    return LongitudinalPanel.from_mapping(rebuilt["panel"]),CoevolutionSpec.from_mapping(rebuilt["specification"])


def _bind_report(bundle,report):
    if (report["dataset_hash"]!=bundle["panel_hash"] or
            report["specification_hash"]!=bundle["specification_hash"]):
        raise RuntimeError("joint model result differs from frozen panel")
    result={"schema":"sociolab.journal-coevolution-model.v1","panel_bundle_hash":bundle["bundle_hash"],
        "panel_hash":bundle["panel_hash"],"specification_hash":bundle["specification_hash"],
        "model":report,"empirical_model_qualified":False,"forecast_validated":False,
        "causal_effect_identified":False,"historical_availability_attested":False,
        "network_mutated":False}
    result["result_hash"]=_digest(result)
    return result


def inspect_joint_journal_model(network,outcomes,bundle):
    """Call actual existing cusna model construction, without estimating."""
    from .coevolution import coevolution_model_report
    panel,spec=replay_joint_journal_panel(network,outcomes,bundle)
    return _bind_report(bundle,coevolution_model_report(panel,spec))


def fit_joint_journal_model(network,outcomes,bundle,*,seed,n1,nD,n3,batch2,n2):
    """Call the existing estimator with explicit budgets; retain its convergence gate."""
    from .coevolution import fit_coevolution_saom
    panel,spec=replay_joint_journal_panel(network,outcomes,bundle)
    return _bind_report(bundle,fit_coevolution_saom(panel,spec,seed=seed,n1=n1,nD=nD,
        n3=n3,batch2=batch2,n2=n2))
