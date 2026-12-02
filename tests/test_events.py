"""Receipt-time replay, typed references and source-event identity invariants."""

from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sociolab import events
from sociolab.events import EventDataset, ingest_records, load_event_dataset, parse_time, _FixedRosterJournal


RECEIPT = "2026-11-27T10:00:00.000001Z"
LATER = "2026-11-27T10:00:01Z"


def empty_dataset(clock=None):
    return EventDataset.from_mapping({
        "schema": "sociolab.events.v1", "dataset_id": "synthetic-events",
        "origin": "synthetic", "source_revision": "source-export-1",
        "clock": {"kind": "ticks", "run_id": "run-1"} if clock is None else clock,
        "records": [],
    })


def raw_record(record_id, kind, payload, *, fact_id=None, supersedes=None,
               operation="assert", occurred_at=0, valid_interval=None, system="study"):
    return {
        "record_id": record_id, "fact_id": record_id if fact_id is None else fact_id,
        "operation": operation, "supersedes": supersedes, "kind": kind,
        "occurred_at": occurred_at, "valid_interval": valid_interval,
        "source": {"system": system, "record_id": record_id,
                   "revision": "source-export-1", "evidence_ref": "source:fixture"},
        "payload": payload,
    }


def entity_record(entity_id, entity_type="person", *, occurred_at=0):
    return raw_record(f"declare-{entity_id}", "entity.observed",
                      {"entity_id": entity_id, "entity_type": entity_type},
                      occurred_at=occurred_at)


def populated_dataset():
    return ingest_records(empty_dataset(), [
        entity_record("alice"), entity_record("bob"), entity_record("alice-alias"),
        entity_record("meeting", "activity"),
    ], received_at=RECEIPT)


def interaction(record_id="speech", **kwargs):
    return raw_record(record_id, "interaction.observed", {
        "actor": "alice", "target": "bob", "action": "utterance", "topic": None,
    }, **kwargs)


def _expressed_pair_trajectories(frames,root):
    """Research-only projection of explicit positions and actual personal ties."""
    from itertools import combinations
    profiles=[next((p for p in frame["phenomena"]["state"]["information_profiles"]
        if p["information_record_id"]==root),None) for frame in frames]
    scopes=[None if profile is None else next(s for s in profile["scopes"] if s["scope"]=="society")
        for profile in profiles]
    # Select pairs with actual definite expressions in the same observation.
    # Keep every earlier/later frame, not just the agreeing or opposing ones.
    pairs=sorted({pair for scope in scopes if scope is not None
        for pair in combinations(sorted(scope["groups"]["endorse"]+scope["groups"]["disagree"]),2)})
    result=[]
    for pair in pairs:
        trajectory=[]
        for frame,profile,scope in zip(frames,profiles,scopes):
            state=frame["phenomena"]["state"]
            people={p["actor"] for p in frame["personal"]}
            receipts={} if profile is None else {r["actor"]:r for r in profile["receptions"]}
            positions={} if scope is None else {actor:bucket for bucket,actors in scope["groups"].items()
                for actor in actors}
            expressions={r["actor"]:r for r in state["expressed_information_stances"]
                if r["information_record_id"]==root}
            left,right=(positions.get(actor) for actor in pair)
            comparison=("outside_population" if not set(pair)<=people else
                "root_not_observed" if scope is None else
                "same_definite_expression" if left==right and left in ("endorse","disagree") else
                "opposed_definite_expressions" if {left,right}=={"endorse","disagree"} else
                "not_both_definite")
            changes=frame["phenomena"]["transitions"] if trajectory else None
            refs={} if changes is None else {
                "information_stance_changes":[i for i,r in enumerate(changes["information_stance_changes"])
                    if r["information_record_id"]==root and r["actor"] in pair],
                "information_group_changes":[i for i,r in enumerate(changes["information_group_changes"])
                    if r["information_record_id"]==root and (list(pair) in r["converged_pairs"]
                        or list(pair) in r["diverged_pairs"])],
                "relationship_changes":[i for i,r in enumerate(changes["relationship_changes"])
                    if {r["source"],r["target"]}==set(pair)],
                "organization_membership_changes":[i for i,r in enumerate(changes["organization_membership_changes"])
                    if r["person"] in pair],
                "actor_evolution":[i for i,r in enumerate(changes["actor_evolution"]) if r["actor"] in pair]}
            trajectory.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                "comparison":comparison,
                "people":[{"actor":a,"active":a in people,"position":positions.get(a),
                    "receipt":receipts.get(a),"expression":expressions.get(a),
                    "affiliations":[m["organization"] for m in frame["organization_network"]["memberships"]
                        if m["person"]==a]} for a in pair],
                "relationships":{layer:[e for e in frame["graphs"][graph]["edges"]
                    if {e["source"],e["target"]}==set(pair)]
                    for layer,graph in (("cooperation","relation"),("trust","trust"))},
                "transition_indices":refs})
        result.append({"actors":list(pair),"steps":trajectory})
    # The same expressions may span disconnected components, and an
    # actual organization need not share either a position or a graph edge.
    def boundary_context(observation,scope,source,target):
        state=observation["phenomena"]["state"]
        positions={} if scope is None else {actor:position for position,actors in scope["groups"].items()
            for actor in actors}
        components=state["components"]
        left=next((members for members in components if source in members),None)
        right=next((members for members in components if target in members),None)
        source_orgs=sorted(m["organization"] for m in observation["organization_network"]["memberships"]
            if m["person"]==source)
        target_orgs=sorted(m["organization"] for m in observation["organization_network"]["memberships"]
            if m["person"]==target)
        a,b=positions.get(source),positions.get(target)
        comparison=("outside_population" if left is None or right is None else
            "root_not_observed" if scope is None else
            "same_definite_expression" if a==b and a in ("endorse","disagree") else
            "opposed_definite_expressions" if {a,b}=={"endorse","disagree"} else "not_both_definite")
        return {"tick":observation["tick"],"anchor":observation["journal_hash"],
            "source_position":a,"target_position":b,"position_comparison":comparison,
            "source_component":left,"target_component":right,
            "same_component":None if left is None or right is None else left==right,
            "source_affiliations":source_orgs,"target_affiliations":target_orgs,
            "shared_organizations":sorted(set(source_orgs).intersection(target_orgs)),
            "cross_organization_assignments":[[a,b] for a in source_orgs for b in target_orgs if a!=b],
            "cooperation_edges":[e for e in observation["graphs"]["relation"]["edges"]
                if {e["source"],e["target"]}=={source,target}],
            "trust_edges":[e for e in observation["graphs"]["trust"]["edges"]
                if {e["source"],e["target"]}=={source,target}]}

    group_steps=[]
    for offset,(frame,scope,profile) in enumerate(zip(frames,scopes,profiles)):
        state=frame["phenomena"]["state"]
        changes=frame["phenomena"]["transitions"] if group_steps else None
        components=state["components"]
        def partition(members):
            return None if scope is None else {position:sorted(set(members).intersection(actors))
                for position,actors in scope["groups"].items()}
        org_scopes={} if profile is None else {row["organization"]:row
            for row in profile["scopes"] if row["scope"]=="organization"}
        organizations=[]
        for group in frame["collectives"]:
            if group["status"]!="formed":
                continue
            key=group["proposal_record_id"]
            members=sorted(m["person"] for m in frame["organization_network"]["memberships"]
                if m["organization"]==key)
            organizations.append({"organization":key,"members":members,"positions":partition(members),
                "observed_expression_scope":org_scopes.get(key),
                "component_memberships":[{"component_index":i,"members":sorted(set(members).intersection(c))}
                    for i,c in enumerate(components) if set(members).intersection(c)]})
        refs={} if changes is None else {
            "information_group_changes":[i for i,row in enumerate(changes["information_group_changes"])
                if row["information_record_id"]==root],
            "component_splits":list(range(len(changes["component_splits"]))),
            "component_merges":list(range(len(changes["component_merges"]))),
            "cooperation_circle_changes":list(range(len(changes["cooperation_circle_changes"]))),
            "organization_formations":list(range(len(changes["organization_formations"]))),
            "organization_membership_changes":list(range(len(changes["organization_membership_changes"]))),
            "organization_status_changes":[i for i,row in enumerate(changes["organization_changes"])
                if row["kind"]=="organization_status"]}
        # Actual delivered acts are not inferred from matching positions,
        # and repeated expressions are still communication events.
        deliveries=[]
        if changes is not None:
            evidence={root}
            evidence.update(row["path"][-1]["speech_act_record_id"]
                for row in changes["information_relays"] if row["root_speech_act_record_id"]==root)
            evidence.update(expression["speech_act_record_id"]
                for row in state["expressed_information_stances"]
                if row["information_record_id"]==root and row["tick"]==frame["tick"]
                for expression in row["expressions"])
            for message in frame["speech_acts"]:
                if message["speech_act_record_id"] not in evidence:
                    continue
                source,target=message["sender"],message["target"]
                deliveries.append({"speech_act_record_id":message["speech_act_record_id"],
                    "act":message["act"],"source":source,"target":target,
                    "reference_record_id":message["reference_record_id"],
                    "prior_context":boundary_context(frames[offset-1],scopes[offset-1],source,target),
                    "committed_context":boundary_context(frame,scope,source,target)})
        boundary_edges=[{"layer":layer,"edge":edge,
            "context":boundary_context(frame,scope,edge["source"],edge["target"])}
            for layer,graph in (("cooperation","relation"),("trust","trust"))
            for edge in frame["graphs"][graph]["edges"]]
        group_steps.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
            "delivered_interactions":deliveries,"personal_boundary_edges":boundary_edges,
            "society_positions":None if scope is None else scope["groups"],
            "cooperation_components":[{"members":members,"positions":partition(members)}
                for members in components],
            "cooperation_circles":[{"circle":circle,"positions":partition(circle["members"])}
                for circle in state["cooperation_circles"]],
            "organizations":organizations,"transition_indices":refs})
    return {"information_record_id":root,"pairs":result,"group_steps":group_steps}


def _social_structure_intervals(frames, configurations):
    """Retain consecutive observations of each exact configuration."""
    from itertools import groupby
    from operator import itemgetter

    intervals = []
    for configuration, group in groupby(zip(frames, configurations, strict=True), key=itemgetter(1)):
        first, *following = (frame for frame, _ in group)
        last = following[-1] if following else first
        intervals.append({
            "start_tick": first["tick"], "start_anchor": first["journal_hash"],
            "end_tick": last["tick"], "end_anchor": last["journal_hash"],
            "starts_at_baseline": first is frames[0],
            "ends_at_final_observation": last is frames[-1],
            "configuration": configuration,
        })
    return intervals


def _longitudinal_social_order(frames):
    """Study sustained structures and enacted governance in one fictional branch."""
    states = [frame["phenomena"]["state"] for frame in frames]
    configurations = {
        "personal_cooperation_components": [state["components"] for state in states],
        "organization_rosters": [sorted(
            (group["proposal_record_id"], sorted(group["members"]))
            for group in frame["collectives"] if group["status"] == "formed"
        ) for frame in frames],
        "governing_norms": [sorted(
            (row["organization"], row["norm"]["record_id"], row["motion_record_id"])
            for row in state["norm_institutionalizations"] if row["governing"]
        ) for state in states],
    }
    for layer in states[0]["organization_structure"]:
        configurations[layer] = [
            {"components": sorted(sorted(row["members"]) for row in structure["components"]),
             "ties": sorted(sorted(tie) for row in structure["components"] for tie in row["ties"]),
             "isolated_organizations": structure["isolated_organizations"]}
            for structure in (state["organization_structure"][layer] for state in states)
        ]

    histories = {}
    for frame in frames[1:]:
        changes = frame["phenomena"]["transitions"]
        tick = frame["tick"]
        point = {"tick": tick, "anchor": frame["journal_hash"]}
        for index, row in enumerate(changes["organization_formations"]):
            histories[row["organization"]] = {
                "organization": row["organization"], "founders": row["founders"],
                "proposal_tick": row["proposal_tick"], "formation": {**point, "index": index},
                "dissolution": None, "norm_adoptions": [], "authorized_activities": [],
            }
        for index, row in enumerate(changes["organization_changes"]):
            if row["kind"] == "organization_status" and row["after"] == "dissolved" and row["identity"] in histories:
                histories[row["identity"]]["dissolution"] = {**point, "index": index}
        for index, row in enumerate(changes["norm_institutionalization_changes"]):
            status = row["after"]
            if (row["phase"] == "institutional_state" and status["approved_tick"] == tick
                    and status["governing"] and status["organization"] in histories):
                histories[status["organization"]]["norm_adoptions"].append({
                    **point, "index": index, "norm_record_id": row["norm"]["record_id"],
                    "motion_record_id": status["motion_record_id"],
                })
        for index, row in enumerate(changes["organization_activity_feedback"]):
            if row["phase"] != "execution":
                continue
            execution = row["execution"]
            for organization in execution["organizations"]:
                if organization in histories:
                    histories[organization]["authorized_activities"].append({**point, "index": index,
                        **{key: execution[key] for key in ("execution_record_id", "authority_record_id",
                            "status", "attended", "resource_used")}})

    return {
        "structure_intervals": {layer: _social_structure_intervals(frames, values)
                                for layer, values in configurations.items()},
        "new_organizations": list(histories.values()),
    }


def _post_dissolution_norm_trajectories(frames, regrouping_cases, organization_histories):
    """Follow an exact norm whose governing authority ended at a dissolution."""
    from sociolab import agent_experiments as experiments
    from sociolab.agent_society import NORM_PROPOSAL_ACTS

    first, last = frames[0]["tick"], frames[-1]["tick"]
    roots = sorted(profile["information_record_id"]
        for profile in frames[-1]["phenomena"]["state"]["information_profiles"]
        if profile["root_act"] in NORM_PROPOSAL_ACTS)
    root_indices = {root: index for index, root in enumerate(roots)}
    histories = {row["organization"]: row for row in organization_histories}
    later_formations = {}
    for formation in regrouping_cases:
        destination = formation["organization"]
        for prior in formation["previously_dissolved_organizations"]:
            later_formations.setdefault(prior["organization"], []).append({"organization": destination,
                "tick": formation["formation_tick"], "anchor": formation["formation_anchor"],
                "case_hash": formation["case_hash"], "overlapping_founders": prior["overlapping_founders"],
                "norm_adoptions": histories[destination]["norm_adoptions"]})
    sequences = {}
    trajectories = []
    for offset, (previous, closed) in enumerate(zip(frames, frames[1:])):
        transitions = closed["phenomena"]["transitions"]
        dissolved = {row["identity"]: index for index, row in enumerate(transitions["organization_changes"])
            if row["kind"] == "organization_status" and row["before"] == "formed" and row["after"] == "dissolved"}
        for authority in previous["phenomena"]["state"]["norm_institutionalizations"]:
            organization = authority["organization"]
            if organization not in dissolved or not authority["governing"]:
                continue
            root = authority["norm"]["record_id"]
            if root not in sequences:
                sequences[root] = experiments._norm_sequence(frames, first, last, root_indices[root])
            sequence = sequences[root]
            closure_tick = closed["tick"]
            former_members = set(authority["members"])
            steps = []
            for frame, observed in zip(frames[offset:], sequence["steps"][offset:], strict=True):
                steps.append({"tick": observed["tick"], "anchor": observed["anchor"],
                    "former_member_receipts": [row for row in observed["profile"]["receptions"]
                        if row["actor"] in former_members],
                    "former_member_expressions": [row for row in
                        frame["phenomena"]["state"]["expressed_information_stances"]
                        if row["information_record_id"] == root and row["actor"] in former_members],
                    "former_member_affiliations": [row for row in frame["organization_network"]["memberships"]
                        if row["person"] in former_members],
                    "cooperation_edges": [edge for edge in frame["graphs"]["relation"]["edges"]
                        if {edge["source"], edge["target"]} <= former_members],
                    "directed_trust_edges": [edge for edge in frame["graphs"]["trust"]["edges"]
                        if {edge["source"], edge["target"]} <= former_members],
                    "delivered_norm_record_ids": observed["delivered_norm_record_ids"]
                        if frame["tick"] >= closure_tick else [],
                    "governing_motion_record_ids": observed["governing_motion_record_ids"],
                })
            intervals = [row for row in sequence["authority_intervals"]
                if row["end_tick_exclusive"] is None or row["end_tick_exclusive"] >= closure_tick]
            trajectories.append({"norm": sequence["norm"], "dissolved_organization": organization,
                "ended_motion_record_id": authority["motion_record_id"], "former_members": sorted(former_members),
                "dissolution": {"tick": closure_tick, "anchor": closed["journal_hash"],
                    "index": dissolved[organization]},
                "authority_intervals": intervals, "later_authorizations": [row for row in intervals
                    if row["organization"] != organization and row["start_tick"] > closure_tick],
                "later_formation_cases": later_formations.get(organization, []), "steps": steps,
            })
    return trajectories


def _cross_seed_social_outcomes(branches):
    """Summarize the same observed outcomes for each independent branch."""
    outcomes = []
    for branch in branches:
        order = branch["longitudinal_social_order"]
        organizations = order["new_organizations"]
        ended_authorities = branch["post_dissolution_norm_trajectories"]
        components = order["structure_intervals"]["personal_cooperation_components"]
        final = components[-1]
        outcomes.append({
            "seed": branch["seed"], "run_id": branch["run_id"], "journal_hash": branch["journal_hash"],
            "final_tick": final["end_tick"], "final_anchor": final["end_anchor"],
            "final_cooperation_components": final["configuration"],
            "whole_population_cooperation_intervals": [
                {key: interval[key] for key in ("start_tick", "start_anchor", "end_tick", "end_anchor")}
                for interval in components if len(interval["configuration"]) == 1],
            "new_organizations": len(organizations),
            "new_organizations_still_formed": sum(row["dissolution"] is None for row in organizations),
            "new_organization_norm_adoptions": sum(len(row["norm_adoptions"]) for row in organizations),
            "dissolutions_ending_norm_authority": len(ended_authorities),
            "dissolutions_with_former_member_receipts_at_end": sum(
                bool(row["steps"][-1]["former_member_receipts"]) for row in ended_authorities),
            "dissolutions_with_later_same_norm_authorization": sum(
                bool(row["later_authorizations"]) for row in ended_authorities),
        })
    return outcomes


def _whole_population_cooperation_transitions(frames, selected_cases):
    """Locate observed cooperation changes across the disconnected partition."""
    case_hashes = {(case["tick"], case["index"]): case["case_hash"] for case in selected_cases
                   if case["kind"] == "relationship_changes"}
    result = []
    for previous, frame in zip(frames, frames[1:]):
        before = previous["phenomena"]["state"]
        after = frame["phenomena"]["state"]
        connected = len(after["components"]) == 1
        if (len(before["components"]) == 1) == connected:
            continue
        disconnected_side, connected_side = (before, after) if connected else (after, before)
        partition = {actor: index for index, component in enumerate(disconnected_side["components"])
                     for actor in component}
        absent_side = "before" if connected else "after"
        boundary = []
        for index, change in enumerate(frame["phenomena"]["transitions"]["relationship_changes"]):
            if change["layer"] != "cooperation" or change[absent_side] is not None:
                continue
            pair = [change["source"], change["target"]]
            if partition[pair[0]] == partition[pair[1]]:
                continue
            participation = [{"record_id": row["record_id"], **row["payload"]} for row in frame["events"]
                             if row["kind"] == "participation.observed" and row["payload"]["actor"] in pair]
            attended = [{row["activity"] for row in participation
                         if row["actor"] == actor and row["status"] == "attended"} for actor in pair]
            boundary.append({
                "change": change, "transition_index": index, "case_hash": case_hashes[frame["tick"], index],
                "bridge_on_connected_side": pair in connected_side["bridges"],
                "memberships_before": [row for row in previous["organization_network"]["memberships"]
                                       if row["person"] in pair],
                "memberships_after": [row for row in frame["organization_network"]["memberships"]
                                      if row["person"] in pair],
                "participation_records": participation,
                "shared_attended_activities": sorted(attended[0] & attended[1]),
                "cooperation_action_record_ids": [row["record_id"] for row in frame["events"]
                    if row["kind"] == "interaction.observed" and row["payload"]["action"] == "cooperation"
                    and {row["payload"]["actor"], row["payload"]["target"]} == set(pair)],
            })
        result.append({
            "tick": frame["tick"], "anchor": frame["journal_hash"], "previous_anchor": previous["journal_hash"],
            "connected": connected, "components_before": before["components"],
            "components_after": after["components"], "boundary_cooperation_changes": boundary,
        })
    return result


def _cooperation_fragmentation_followups(frames, connectivity_transitions):
    """Follow other social layers across each observed split partition."""
    first = frames[0]["tick"]
    result = []
    for index, split in enumerate(connectivity_transitions):
        if split["connected"]:
            continue
        partition = {actor: i for i, component in enumerate(split["components_after"])
                     for actor in component}
        cut_ties = {(row["change"]["source"], row["change"]["target"])
                    for row in split["boundary_cooperation_changes"]}
        reconnect = connectivity_transitions[index + 1] if index + 1 < len(connectivity_transitions) else None
        start = split["tick"] - 1
        end = frames[-1]["tick"] if reconnect is None else reconnect["tick"]
        steps = []
        for frame in frames[start - first:end - first + 1]:
            memberships = {}
            for row in frame["organization_network"]["memberships"]:
                memberships.setdefault(row["organization"], []).append(row["person"])
            cooperation = []
            for edge in frame["graphs"]["relation"]["edges"]:
                source, target = edge["source"], edge["target"]
                if partition[source] != partition[target]:
                    cooperation.append({"edge": edge, "was_cut_tie": tuple(sorted((source, target))) in cut_ties})
            steps.append({
                "tick": frame["tick"], "anchor": frame["journal_hash"],
                "components": frame["phenomena"]["state"]["components"],
                "cooperation_edges": cooperation,
                "directed_trust_edges": [edge for edge in frame["graphs"]["trust"]["edges"]
                                         if partition[edge["source"]] != partition[edge["target"]]],
                "delivered_speech_acts": [{key: act[key] for key in (
                    "speech_act_record_id", "sender", "target", "act", "reference_record_id")}
                    for act in frame["speech_acts"] if partition[act["sender"]] != partition[act["target"]]],
                "organizations_across_partition": [
                    {"organization": organization, "members": sorted(members)}
                    for organization, members in sorted(memberships.items())
                    if len({partition[member] for member in members}) > 1],
            })
        result.append({
            "split_tick": split["tick"], "split_anchor": split["anchor"],
            "split_partition": split["components_after"],
            "reconnection": None if reconnect is None else {"tick": reconnect["tick"], "anchor": reconnect["anchor"]},
            "steps": steps,
        })
    return result


class _ExternalRun:
    """Test-only external commit receiver; no production storage backend."""
    def __init__(self):
        self.commits=[]

    def receive(self,delta):
        value=json.loads(json.dumps(delta,ensure_ascii=False,allow_nan=False))
        if value["tick"]!=len(self.commits):
            raise AssertionError("external receiver requires the next closed tick")
        if (value["journal_header"] is None)!=(value["tick"]!=0) or (value["header"] is None)!=(value["tick"]!=0):
            raise AssertionError("only initialization carries headers")
        if not value["receipts"] or any(r["occurred_at"]!=value["tick"] for r in value["receipts"]):
            raise AssertionError("publication must contain exactly one closed tick")
        self.commits.append(value)

    def publish(self,journal,delta):
        if journal.content_hash!=delta["journal_hash"] or journal._receipt_count!=delta["receipt_cutoff"]:
            raise AssertionError("external commit anchor differs from admitted journal")
        self.receive(delta)

    def checkpoint(self):
        from sociolab.snapshots import content_hash
        header=self.commits[0]["journal_header"]
        evidence=deepcopy(self.commits[0]["header"])
        receipts=[]
        rounds=[]
        bodies={}
        for delta in self.commits:
            receipts.extend(delta["receipts"])
            if len(receipts)!=delta["receipt_cutoff"] or content_hash({**header,"records":receipts})!=delta["journal_hash"]:
                raise AssertionError("externally reconstructed receipt prefix differs")
            if delta["round"] is not None:
                rounds.append(delta["round"])
            if set(bodies)&set(delta["bodies"]):
                raise AssertionError("a retained message body was published twice")
            bodies.update(delta["bodies"])
        journal=EventDataset.from_mapping({**header,"records":receipts})
        evidence.update(journal_hash=journal.content_hash,rounds=rounds,bodies=bodies)
        evidence=deepcopy(evidence)
        evidence["evidence_hash"]=content_hash(evidence)
        return journal,evidence


class EventDatasetTest(unittest.TestCase):
    def test_relation_block_canonical_admission_rejects_ambiguous_or_invalid_dyads(self):
        base=ingest_records(empty_dataset(),[entity_record(a) for a in ("A","B","C")],
            received_at=RECEIPT)
        payload={"layer":"trust","actors":["A","B","C"],"rows":[
            {"known":[[1,3]],"positive":[2]},
            {"known":[[0,1]],"positive":[]},
            {"known":[],"positive":[]}]}
        record=raw_record("block","relation.block.observed",payload)
        accepted=ingest_records(base,[record],received_at=LATER)
        self.assertEqual(accepted.records[-1]["payload"],payload)
        malformed=[]
        for key,value in (("known",[[1,2],[2,3]]),("known",[[0,1]]),
                ("known",[[1,4]]),("known",[[True,3]]),("positive",[0]),
                ("positive",[2,2]),("positive",[2,1])):
            bad=deepcopy(record)
            bad["payload"]["rows"][0][key]=value
            malformed.append(bad)
        unknown=deepcopy(record)
        unknown["payload"]["actors"]=["A","B","D"]
        malformed.append(unknown)
        unsorted=deepcopy(record)
        unsorted["payload"]["actors"]=["B","A","C"]
        malformed.append(unsorted)
        interval={**record,"valid_interval":[0,1]}
        malformed.append(interval)
        for bad in malformed:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ingest_records(base,[bad],received_at=LATER)
        alias=raw_record("alias","identity.mapped",{"alias":"A","canonical":"B"})
        with self.assertRaisesRegex(ValueError,"duplicate an identity"):
            ingest_records(accepted,[alias],received_at=LATER)

    def test_exact_roundtrip_and_public_values_do_not_mutate_journal(self):
        original = populated_dataset().to_dict()
        dataset = EventDataset.from_mapping(original)
        expected = dataset.to_dict()
        digest = dataset.content_hash
        original["records"][0]["payload"]["entity_id"] = "changed"
        dataset.records[0]["source"]["system"] = "changed"
        dataset.as_known()[0]["payload"]["entity_id"] = "changed"
        dataset.clock["run_id"] = "changed"
        dataset.entities_at()["alice"] = "activity"
        self.assertEqual(dataset.to_dict(), expected)
        self.assertEqual(dataset.content_hash, digest)
        self.assertEqual(EventDataset.from_mapping(expected), dataset)
        self.assertEqual(dataset.dataset_id, "synthetic-events")
        self.assertEqual(dataset.origin, "synthetic")
        self.assertEqual(dataset.source_revision, "source-export-1")
        self.assertRegex(digest, r"^sha256:[0-9a-f]{64}$")

    def test_import_assigns_receipts_and_deduplicates_without_changing_them(self):
        original = populated_dataset()
        raw = interaction()
        imported = ingest_records(original, [raw, deepcopy(raw)], received_at=LATER)
        self.assertEqual(len(original.records), 4)
        self.assertEqual(len(imported.records), 5)
        self.assertEqual(imported.records[-1]["ingest_seq"], 5)
        self.assertEqual(imported.records[-1]["recorded_at"], LATER)
        repeated = ingest_records(imported, [raw], received_at="2026-01-01T00:00:00Z")
        self.assertIs(repeated, imported)
        self.assertEqual(repeated.content_hash, imported.content_hash)
        self.assertEqual(imported.source_revision, original.source_revision)

    def test_same_record_id_with_changed_source_content_fails(self):
        raw = interaction()
        original = ingest_records(populated_dataset(), [raw], received_at=LATER)
        for field in ("payload", "source"):
            bad = deepcopy(raw)
            if field == "payload":
                bad[field]["topic"] = "different"
            else:
                bad[field]["revision"] = "different"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "different source content"):
                ingest_records(original, [bad], received_at=LATER)

    def test_identical_actions_with_distinct_ids_remain_two_events(self):
        dataset = ingest_records(populated_dataset(), [interaction("first"), interaction("second")], received_at=LATER)
        self.assertEqual([r["record_id"] for r in dataset.as_known() if r["kind"] == "interaction.observed"], ["first", "second"])

    def test_corrections_and_retractions_preserve_historical_versions(self):
        dataset = ingest_records(populated_dataset(), [interaction(occurred_at=12)], received_at=LATER)
        correction = interaction("corrected", fact_id="speech", supersedes="speech", occurred_at=5)
        dataset = ingest_records(dataset, [correction], received_at=LATER)
        self.assertEqual(dataset.as_known(5)[-1]["record_id"], "speech")
        self.assertEqual(dataset.as_known(5)[-1]["occurred_at"], 12)
        self.assertEqual(dataset.as_known(6)[-1]["record_id"], "corrected")
        self.assertEqual(dataset.as_known(6)[-1]["occurred_at"], 5)
        withdrawal = raw_record("withdrawn", "interaction.observed", None,
                                fact_id="speech", supersedes="corrected", operation="retract")
        dataset = ingest_records(dataset, [withdrawal], received_at=LATER)
        self.assertEqual(len(dataset.as_known()), 4)
        self.assertEqual(dataset.as_known(6)[-1]["record_id"], "corrected")
        restored = interaction("restored", fact_id="speech", supersedes="withdrawn")
        self.assertEqual(ingest_records(dataset, [restored], received_at=LATER).as_known()[-1]["record_id"], "restored")

    def test_missing_predecessors_cross_fact_source_kind_and_forks_fail(self):
        base = ingest_records(populated_dataset(), [interaction()], received_at=LATER)
        revised = ingest_records(base, [interaction("r2", fact_id="speech", supersedes="speech")], received_at=LATER)
        cases = [
            (base, interaction("missing", fact_id="speech", supersedes="unknown")),
            (base, interaction("self", fact_id="speech", supersedes="self")),
            (base, interaction("cross-fact", fact_id="other", supersedes="speech")),
            (base, interaction("cross-source", fact_id="speech", supersedes="speech", system="other")),
            (revised, interaction("fork", fact_id="speech", supersedes="speech")),
            (base, interaction("second-root", fact_id="speech")),
            (base, raw_record("cross-kind", "actor.attribute.observed", {"actor": "alice", "name": "score", "value": 1}, fact_id="speech", supersedes="speech")),
        ]
        for dataset, raw in cases:
            with self.subTest(record_id=raw["record_id"]), self.assertRaises(ValueError):
                ingest_records(dataset, [raw], received_at=LATER)

    def test_fact_ids_are_scoped_to_source_system(self):
        dataset = ingest_records(populated_dataset(), [
            interaction("s1", fact_id="same"),
            interaction("s2", fact_id="same", system="other"),
        ], received_at=LATER)
        self.assertEqual(len(dataset.as_known()), 6)

    def test_entities_and_identity_mapping_respect_knowledge_cutoff(self):
        dataset = populated_dataset()
        self.assertEqual(dataset.entities_at(1), {"alice": "person"})
        self.assertEqual(dataset.entities_at(0), {})
        mapping = raw_record("alias-v1", "identity.mapped", {"alias": "alice-alias", "canonical": "alice"})
        dataset = ingest_records(dataset, [mapping], received_at=LATER)
        self.assertEqual(dataset.identity_map_at(4), {})
        self.assertEqual(dataset.identity_map_at(5), {"alice-alias": "alice"})
        correction = raw_record("alias-v2", "identity.mapped", {"alias": "alice-alias", "canonical": "bob"}, fact_id="alias-v1", supersedes="alias-v1")
        dataset = ingest_records(dataset, [correction], received_at=LATER)
        self.assertEqual(dataset.identity_map_at(5), {"alice-alias": "alice"})
        self.assertEqual(dataset.identity_map_at(), {"alice-alias": "bob"})
        dataset.identity_map_at()["alice-alias"] = "changed"
        self.assertEqual(dataset.identity_map_at(), {"alice-alias": "bob"})
        # A new root adds an entity without changing already admitted
        # references; a second declaration of the same entity still fails.
        expanded=ingest_records(dataset,[entity_record("carol")],received_at=LATER)
        self.assertEqual(expanded.entities_at()["carol"],"person")
        self.assertEqual(expanded.identity_map_at(),dataset.identity_map_at())
        duplicate=raw_record("duplicate-bob","entity.observed",{"entity_id":"bob","entity_type":"person"})
        with self.assertRaisesRegex(ValueError,"one active declaration"):
            ingest_records(expanded,[duplicate],received_at=LATER)

    def test_identity_chains_resolve_and_cycles_unknowns_and_type_merges_fail(self):
        base = populated_dataset()
        one = raw_record("map-one", "identity.mapped", {"alias": "alice-alias", "canonical": "alice"})
        dataset = ingest_records(base, [one], received_at=LATER)
        two = raw_record("map-two", "identity.mapped", {"alias": "alice", "canonical": "bob"})
        chained = ingest_records(dataset, [two], received_at=LATER)
        self.assertEqual(chained.identity_map_at(), {"alice": "bob", "alice-alias": "bob"})
        for alias, canonical in (("alice", "alice-alias"), ("bob", "unknown"), ("bob", "meeting"), ("bob", "bob")):
            with self.subTest(alias=alias, canonical=canonical), self.assertRaises(ValueError):
                ingest_records(dataset, [raw_record("bad-map", "identity.mapped", {"alias": alias, "canonical": canonical})], received_at=LATER)

    def test_identity_merge_cannot_turn_active_relation_into_self_tie(self):
        base = ingest_records(populated_dataset(), [interaction()], received_at=LATER)
        with self.assertRaisesRegex(ValueError, "self-tie"):
            ingest_records(base, [raw_record("merge", "identity.mapped", {"alias": "alice", "canonical": "bob"})], received_at=LATER)

    def test_entity_retraction_rejects_dangling_active_facts_at_that_prefix(self):
        base = ingest_records(populated_dataset(), [interaction()], received_at=LATER)
        remove_alice = raw_record("remove-alice", "entity.observed", None,
                                  fact_id="declare-alice", supersedes="declare-alice", operation="retract")
        remove_speech = raw_record("remove-speech", "interaction.observed", None,
                                   fact_id="speech", supersedes="speech", operation="retract")
        with self.assertRaisesRegex(ValueError, "known person"):
            ingest_records(base, [remove_alice, remove_speech], received_at=LATER)
        result = ingest_records(base, [remove_speech, remove_alice], received_at=LATER)
        self.assertNotIn("alice", result.entities_at())
        self.assertIn("alice", result.entities_at(5))
        self.assertEqual(result.as_known(5)[-1]["record_id"], "speech")

    def test_observed_membership_requires_interval_and_change_requires_point(self):
        payload = {"actor": "alice", "population": "cohort", "status": "present"}
        observed = raw_record("presence", "membership.observed", payload, occurred_at=1, valid_interval=[0, 10])
        changed = raw_record("left", "membership.changed", {**payload, "status": "absent"}, occurred_at=10)
        result = ingest_records(populated_dataset(), [observed, changed], received_at=LATER)
        self.assertEqual(result.as_known()[-2]["valid_interval"], [0, 10])
        self.assertIsNone(result.as_known()[-1]["valid_interval"])
        for raw in (raw_record("bad", "membership.observed", payload), raw_record("bad", "membership.changed", payload, valid_interval=[0, None])):
            with self.subTest(kind=raw["kind"]), self.assertRaises(ValueError):
                ingest_records(populated_dataset(), [raw], received_at=LATER)

    def test_typed_activity_participation_coverage_and_reference_validation(self):
        good = [
            raw_record("held", "activity.observed", {"activity": "meeting", "activity_type": "meeting", "status": "held"}, valid_interval=[0, 20]),
            raw_record("attended", "participation.observed", {"actor": "alice", "activity": "meeting", "role": "speaker", "status": "attended"}, valid_interval=[2, 10]),
            raw_record("coverage", "coverage.observed", {"population": "cohort", "layer": "communication", "actors": ["alice", "bob"], "status": "partial"}, valid_interval=[0, 20]),
            raw_record("attribute", "actor.attribute.observed", {"actor": "alice", "name": "observed_score", "value": None}),
            raw_record("zero", "relation.observed", {"layer": "trust_rating", "source": "alice", "target": "bob", "directed": True, "strength": 0}),
        ]
        result = ingest_records(populated_dataset(), good, received_at=LATER)
        self.assertEqual(result.as_known()[-3]["payload"]["status"], "partial")
        self.assertIsNone(result.as_known()[-2]["payload"]["value"])
        self.assertEqual(result.as_known()[-1]["payload"]["strength"], 0)
        bad_activity = deepcopy(good[0])
        bad_activity["payload"]["activity"] = "alice"
        bad_participant = deepcopy(good[1])
        bad_participant["payload"]["actor"] = "meeting"
        bad_coverage = deepcopy(good[2])
        bad_coverage["payload"]["actors"] = ["alice", "unknown"]
        for raw in (bad_activity, bad_participant, bad_coverage):
            with self.subTest(kind=raw["kind"]), self.assertRaises(ValueError):
                ingest_records(populated_dataset(), [raw], received_at=LATER)
        with self.assertRaisesRegex(ValueError, "known person"):
            ingest_records(empty_dataset(), [interaction(), entity_record("alice"), entity_record("bob")], received_at=RECEIPT)

    def test_numeric_and_shape_errors_are_value_errors(self):
        relation = raw_record("relation", "relation.changed", {"layer": "trust", "source": "alice", "target": "bob", "directed": True, "strength": 1})
        for strength in (True, "1", [], -1, float("nan"), float("inf"), 10 ** 1000):
            raw = deepcopy(relation)
            raw["payload"]["strength"] = strength
            with self.subTest(strength_type=type(strength).__name__), self.assertRaises(ValueError):
                ingest_records(populated_dataset(), [raw], received_at=LATER)
        invalid = []
        for field, value in (("kind", []), ("source", []), ("payload", []), ("operation", {}), ("valid_interval", [0, True])):
            raw = interaction()
            raw[field] = value
            invalid.append(raw)
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                ingest_records(populated_dataset(), [raw], received_at=LATER)
        for attribute in ([], {}, float("nan"), float("inf")):
            with self.subTest(attribute=attribute), self.assertRaises(ValueError):
                ingest_records(populated_dataset(), [raw_record("attr", "actor.attribute.observed", {"actor": "alice", "name": "score", "value": attribute})], received_at=LATER)

    def test_receipt_prefix_order_and_raw_receipt_injection_fail(self):
        for field, value in (("ingest_seq", 2), ("ingest_seq", True), ("recorded_at", "2026-11-26T00:00:00Z")):
            mapping = populated_dataset().to_dict()
            mapping["records"][1][field] = value
            if field == "ingest_seq" and value == 2:
                mapping["records"][1][field] = 3
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                EventDataset.from_mapping(mapping)
        injected = interaction()
        injected["ingest_seq"] = 5
        injected["recorded_at"] = LATER
        with self.assertRaises(ValueError):
            ingest_records(populated_dataset(), [injected], received_at=LATER)
        with self.assertRaisesRegex(ValueError, "nondecreasing"):
            ingest_records(populated_dataset(), [interaction()], received_at="2026-01-01T00:00:00Z")
        for cutoff in (-1, 5, True, "1", 1.0):
            with self.subTest(cutoff=cutoff), self.assertRaises(ValueError):
                populated_dataset().as_known(cutoff)

    def test_file_loading_rejects_duplicate_json_and_undeclared_schema(self):
        mapping = populated_dataset().to_dict()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.json"
            path.write_text(json.dumps(mapping), encoding="utf-8")
            self.assertEqual(load_event_dataset(path).to_dict(), mapping)
            duplicate = json.dumps(mapping).replace('"system": "study"', '"system": "other", "system": "study"', 1)
            path.write_text(duplicate, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON object key"):
                load_event_dataset(path)
        for field, value in (("origin", []), ("clock", {"kind": "ticks"}), ("records", ()), ("schema", "other")):
            bad = deepcopy(mapping)
            bad[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                EventDataset.from_mapping(bad)
        with self.assertRaises(ValueError):
            ingest_records(populated_dataset(), [raw_record("label", "annotation.recorded", {})], received_at=LATER)

    def test_utc_and_ticks_are_exact_distinct_clock_domains(self):
        utc = {"kind": "utc"}
        ticks = {"kind": "ticks", "run_id": "run-1"}
        self.assertEqual(parse_time("1970-01-01T00:00:00Z", utc), 0)
        self.assertEqual(parse_time("1970-01-01T00:00:00.000001+00:00", utc), 1)
        self.assertEqual(parse_time("1969-12-31T23:59:59.999999Z", utc), -1)
        self.assertEqual(parse_time(123, ticks), 123)
        dataset = ingest_records(empty_dataset(utc), [entity_record("alice", occurred_at="2026-11-27T10:00:00.123456Z")], received_at=RECEIPT)
        self.assertEqual(dataset.records[0]["occurred_at"], "2026-11-27T10:00:00.123456Z")
        for value in (True, 0.0, -1, "1", float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_time(value, ticks)
        for value in (0, "2026-11-27", "2026-11-27T10:00:00", "2026-11-27T10:00:00+09:00", "2026-11-27T10:00:00.1234567Z", "2026-02-30T10:00:00Z"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_time(value, utc)


class FixedRosterAdmissionTests(unittest.TestCase):
    KINDS={"relation.observed", "membership.observed", "coverage.observed",
           "actor.attribute.observed"}

    def base(self):
        return ingest_records(empty_dataset(), [entity_record("alice"), entity_record("bob")],
                              received_at=RECEIPT)

    def relation(self, rid="r1", *, strength=1, **kwargs):
        return raw_record(rid, "relation.observed", {
            "layer":"trust", "source":"alice", "target":"bob", "directed":True, "strength":strength,
        }, **kwargs)

    def test_tail_admission_matches_original_importer_and_exact_duplicate_semantics(self):
        base=self.base()
        owner=_FixedRosterJournal(base,self.KINDS)
        original=base
        first=self.relation()
        revised=self.relation("r2",fact_id="r1",supersedes="r1",strength=0.0)
        retract=raw_record("r3","relation.observed",None,fact_id="r1",
                           supersedes="r2",operation="retract")
        restored=self.relation("r4",fact_id="r1",supersedes="r3",strength=0)
        coverage=raw_record("coverage","coverage.observed",{
            "population":"cohort","layer":"trust","actors":["alice","bob"],"status":"complete"
        },valid_interval=[0,1])
        for batch in ([first,deepcopy(first),coverage],[revised,retract,restored],
                      [first,restored]):
            original=ingest_records(original,batch,received_at=LATER)
            updated=owner.append(batch,received_at=LATER)
            self.assertEqual(updated.to_dict(),original.to_dict())
            self.assertEqual(updated.content_hash,original.content_hash)
            self.assertEqual(EventDataset.from_mapping(updated.to_dict()),updated)
        self.assertIs(owner.append([first,restored],received_at="2026-01-01T00:00:00Z"),updated)
        self.assertEqual(updated.as_known()[-1]["record_id"],"r4")
        self.assertEqual(len(base.records),2)
        updated.records[-1]["payload"]["strength"]=100
        self.assertEqual(owner.dataset.as_known()[-1]["payload"]["strength"],0)

    def test_invalid_tail_matches_public_validation_and_is_atomic(self):
        first=self.relation()
        revision=self.relation("r2",fact_id="r1",supersedes="r1",strength=0)
        base=ingest_records(self.base(),[first,revision],received_at=LATER)
        staged=self.relation("staged",fact_id="new")
        wrong_person=self.relation("bad-person")
        wrong_person["payload"]["target"]="unknown"
        self_tie=self.relation("self-tie")
        self_tie["payload"]["target"]="alice"
        duplicate=deepcopy(first)
        duplicate["payload"]["strength"]=1.0
        bads=[
            self.relation("fork",fact_id="r1",supersedes="r1"),
            self.relation("missing",fact_id="r1",supersedes="not-present"),
            self.relation("second-root",fact_id="r1"),
            self.relation("cross-fact",fact_id="other",supersedes="r2"),
            self.relation("cross-source",fact_id="r1",supersedes="r2",system="other"),
            raw_record("cross-kind","actor.attribute.observed",{"actor":"alice","name":"score","value":1},
                       fact_id="r1",supersedes="r2"),
            wrong_person,self_tie,duplicate,
        ]
        for bad in bads:
            with self.subTest(record=bad["record_id"]):
                owner=_FixedRosterJournal(base,self.KINDS)
                with self.assertRaises(ValueError) as expected:
                    ingest_records(base,[staged,bad],received_at=LATER)
                with self.assertRaises(ValueError) as actual:
                    owner.append([staged,bad],received_at=LATER)
                self.assertEqual(str(actual.exception),str(expected.exception))
                self.assertIs(owner.dataset,base)
                self.assertEqual(owner.append([staged],received_at=LATER),
                                 ingest_records(base,[staged],received_at=LATER))
        owner=_FixedRosterJournal(base,self.KINDS)
        with self.assertRaisesRegex(ValueError,"nondecreasing"):
            owner.append([staged],received_at=RECEIPT)
        self.assertIs(owner.dataset,base)

    def test_restored_admission_validates_only_new_receipts_and_keeps_public_boundary(self):
        batch=[self.relation(f"r{i}") for i in range(120)]
        admitted=ingest_records(self.base(),batch,received_at=LATER)
        owner=_FixedRosterJournal(EventDataset.from_mapping(admitted.to_dict()),self.KINDS)
        fresh=self.relation("next",fact_id="r119",supersedes="r119",strength=0)
        with patch.object(events,"_accept_receipt",wraps=events._accept_receipt) as accepted, \
                patch.object(events,"_validate_dataset",wraps=events._validate_dataset) as full:
            result=owner.append([batch[0],fresh],received_at=LATER)
            self.assertEqual(accepted.call_count,1)
            self.assertEqual(full.call_count,0)
        self.assertEqual(result,ingest_records(admitted,[batch[0],fresh],received_at=LATER))
        with patch.object(events,"_accept_receipt",wraps=events._accept_receipt) as accepted:
            EventDataset.from_mapping(result.to_dict())
            self.assertEqual(accepted.call_count,len(result.records))
        identity=raw_record("alias","identity.mapped",{"alias":"alice","canonical":"bob"})
        for raw in (entity_record("carol"),identity):
            with self.assertRaisesRegex(ValueError,"immutable roster"):
                owner.append([raw],received_at=LATER)
        with self.assertRaisesRegex(ValueError,"immutable initial person"):
            _FixedRosterJournal(ingest_records(self.base(),[self.relation(),entity_record("carol")],
                received_at=LATER),self.KINDS)
        self.assertEqual(owner.dataset,result)


class SimulationReceiptAdmissionTests(unittest.TestCase):
    def test_branch_isolation_exact_unicode_hash_and_atomic_failed_suffix(self):
        from hashlib import sha256
        value=empty_dataset().to_dict()
        value.update(origin="simulation_export",dataset_id="社会 🌐")
        root=EventDataset.from_mapping(value)
        base=ingest_records(root,[entity_record("alice"),entity_record("bob")],received_at=RECEIPT)
        value=base.to_dict()
        admitted=EventDataset.from_mapping(value)
        value["records"][0]["payload"]["entity_id"]="mutated input"
        fresh=raw_record("goal","actor.attribute.observed",
            {"actor":"alice","name":"goal","value":"共同学习 🌱"},occurred_at=1)
        missing=raw_record("bad","actor.attribute.observed",
            {"actor":"missing","name":"goal","value":"invalid"},occurred_at=1)
        with self.assertRaises(ValueError):
            ingest_records(admitted,[entity_record("carol",occurred_at=1),fresh,missing],received_at=LATER)
        with self.assertRaises(ValueError):
            ingest_records(admitted,[raw_record("unknown","actor.attribute.observed",
                {"actor":"carol","name":"goal","value":"not committed"})],received_at=LATER)
        with patch.object(events,"_accept_receipt",wraps=events._accept_receipt) as accepted:
            left=ingest_records(admitted,[fresh,deepcopy(fresh)],received_at=LATER)
            self.assertEqual(accepted.call_count,1)
            self.assertIs(ingest_records(left,[fresh],received_at=LATER),left)
            self.assertEqual(accepted.call_count,1)
        right=ingest_records(admitted,[entity_record("carol",occurred_at=1)],received_at=LATER)
        for journal in (root,base,admitted,left,right):
            canonical=json.dumps(journal.to_dict(),sort_keys=True,ensure_ascii=False,
                separators=(",",":"),allow_nan=False).encode("utf-8")
            self.assertEqual(journal.content_hash,"sha256:"+sha256(canonical).hexdigest())
            self.assertEqual(journal,EventDataset.from_mapping(journal.to_dict()))
        self.assertTrue(left._extends(admitted))
        self.assertTrue(right._extends(admitted))
        self.assertFalse(left._extends(right))
        self.assertFalse(right._extends(left))
        self.assertEqual(base,admitted)
        self.assertEqual(len(admitted.records),2)


class AgentSocietyTest(unittest.TestCase):
    def test_social_opportunity_individual_choices_and_observed_feedback(self):
        from sociolab import agent_society as society, agent_observer as observation
        from sociolab.agent_observer_html import render_society_html
        from sociolab.agent_observer_live import _SocietyHTTPServer
        from sociolab import agent_experiments as experiments
        from sociolab.snapshots import content_hash
        from http.client import HTTPConnection
        from threading import Thread
        from urllib.parse import urlencode
        from sociolab.changes import compare_snapshots
        from sociolab.cli import main
        from contextlib import redirect_stdout
        from io import StringIO
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        actors=("A","B","C","D")
        journal=society.initialize_society("fictional-agent-society",
            {a:{"behavior":0,"goal":"observe </script> & <study>" if a=="A" else "find collaborators"}
                for a in actors},received_at=RECEIPT)
        bodies={}
        origin=journal
        def offer(kind,invited,capacity,budget):
            return {"activity_type":kind,"invited":invited,"capacity":capacity,
                "resource_budget":budget,"resource_per_attendee":2}
        def workshop(dataset,tick,public_context):
            self.assertEqual(public_context,"The community has a shared room." if tick==1 else None)
            self.assertEqual(dataset.content_hash,journal.content_hash)
            prior=society.observe_society(dataset,tick-1)
            self.assertEqual(prior["tick"],tick-1)
            if tick==1:
                return offer("workshop",list(actors),3,8)
            if tick==2:
                return offer("joint-task",list(actors),4,4)
            return offer("community-meeting",["A","C","D"],3,6)
        def community(dataset,tick,public_context):
            self.assertEqual(dataset.content_hash,journal.content_hash)
            if tick==1:
                return offer("community-room",["A","D"],2,4)
            if tick==2:
                return offer("community-room",["A"],1,2)
            return None
        social_policies={"workshop":workshop,"community":community}
        def personal(actor):
            def decide(view):
                self.assertEqual(view["actor"],actor)
                self.assertNotIn("other_actor_behavior",view)
                tick=view["tick"]
                self.assertEqual(view["public_context"],"The community has a shared room." if tick==1 else None)
                self.assertEqual({r["payload"]["actor"] for r in view["state_history"]},{actor})
                partners={
                    1:{"A":["B"],"B":["A"],"C":["B"],"D":["C"]},
                    2:{"B":["C"],"C":["B"]},
                    3:{"A":["C"],"C":["A","D"],"D":["C"]}
                }[tick].get(actor,[])
                choices={o["organizer"]:o for o in view["opportunities"]}
                if tick==1 and actor=="B":
                    self.assertEqual(set(choices),{"workshop"})
                selected="workshop" if partners else None
                if tick==2 and actor=="A":
                    selected="community"
                if tick==2 and actor=="D":
                    selected="workshop"
                activity=None if selected is None else choices[selected]["activity"]
                # B's own realized interaction history drives a later
                # declared behavior update; the institution cannot set it.
                level=min(4,view["behavior"]+int(bool(view["history"])))
                # Explicit fictional choice exercises divergence and reconvergence.
                if actor=="D" and tick==2:
                    level=view["behavior"]
                if actor=="D" and tick==3:
                    level=2
                if tick==2 and actor=="B":
                    self.assertIn("A",view["neighbors"])
                    self.assertTrue(any(r["kind"]=="interaction.observed" for r in view["history"]))
                withdraw=["B"] if actor=="A" and tick==2 else []
                goal=view["goal"]
                messages=[]
                if tick==1 and actor=="A":
                    messages=[{"target":"B","text":"一起合作吧。","language":"zh","topic":"joint task","act":"statement","reference_record_id":None}]
                if tick==1 and actor=="C":
                    messages=[{"target":"D","text":"Want to join?","language":"en","topic":None,"act":"statement","reference_record_id":None}]
                if tick==2 and actor=="B":
                    self.assertEqual([m["text"] for m in view["messages"]],["一起合作吧。"])
                    goal="find a new collaborator after the invitation"
                    messages=[{"target":"C","text":"Can we work together?","language":"en","topic":"joint task","act":"statement","reference_record_id":None}]
                if tick==2 and actor in ("C","D"):
                    self.assertEqual(view["messages"],[])
                if tick==2 and actor=="C":
                    messages=[{"target":"A","text":"Meet here?","language":"en","topic":"joint task","act":"statement","reference_record_id":None}]
                if tick==3 and actor=="C":
                    self.assertEqual([m["text"] for m in view["messages"]],["Can we work together?"])
                if tick==3 and actor=="A":
                    self.assertEqual([m["text"] for m in view["messages"]],["一起合作吧。"])
                return {"activity":activity,"behavior":level,"goal":goal,"collaborate_with":partners,
                    "withdraw_from":withdraw,"messages":messages,"trust_updates":{},"collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
            return decide
        policies={a:personal(a) for a in actors}
        snapshots=[society.observe_society(journal,0)]
        observer=observation.SocietyObserver()
        observed_history=[observer.refresh(journal)]
        journals=[journal]
        audits=[]
        for tick in range(1,4):
            previous=journal
            journal,audit,bodies=society.advance_society(journal,social_policies,policies,bodies=bodies,
                public_context="The community has a shared room." if tick==1 else None,received_at=LATER)
            audits.append(audit)
            snapshots.append(society.observe_society(journal,tick))
            with patch.object(observation,"_frame",wraps=observation._frame) as build:
                view=observer.refresh(journal)
                self.assertEqual(build.call_count,1)
                self.assertEqual(view["frames"][:-1],observed_history[-1]["frames"])
                self.assertEqual(observer.refresh(journal),view)
                self.assertEqual(build.call_count,1)
            observed_history.append(view)
            journals.append(journal)
            self.assertEqual(journal.records[:len(previous.records)],previous.records)
            self.assertEqual(audit["previous_journal_hash"],previous.content_hash)
            self.assertEqual(audit["journal_hash"],journal.content_hash)
            self.assertTrue(all(r["source"]["evidence_ref"]==audit["decision_hash"]
                for r in journal.records[len(previous.records):]))
        expected=[set(),{("A","B")},{("B","C")},{("A","C"),("B","C"),("C","D")}]
        for snapshot,edges in zip(snapshots,expected):
            self.assertTrue(snapshot["relation"].coverage_complete)
            self.assertEqual({tuple(sorted(e)) for e in snapshot["relation"].to_graph().edges},edges)
        institutions=[{p["organizer"]:p for p in a["activities"]} for a in audits]
        first=institutions[0]["workshop"]
        self.assertEqual(first["attended"],["A","B","C"])
        self.assertEqual(first["denied"],[{"actor":"D","reason":"CAPACITY"}])
        self.assertEqual(first["resource_remaining"],2)
        self.assertEqual(institutions[0]["community"]["attended"],[])
        self.assertEqual(institutions[1]["workshop"]["attended"],["B","C"])
        self.assertEqual(institutions[1]["workshop"]["denied"],[{"actor":"D","reason":"RESOURCE_BUDGET"}])
        self.assertEqual(institutions[1]["community"]["attended"],["A"])
        self.assertEqual(institutions[1]["workshop"]["resource_remaining"],0)
        observed=[{p["organizer"]:p for p in snap["institutional"]} for snap in snapshots]
        self.assertEqual(observed[1]["community"]["status"],"cancelled")
        self.assertEqual(observed[2]["community"]["status"],"held")
        self.assertEqual(observed[2]["workshop"]["activity_type"],"joint-task")
        self.assertEqual(observed[2]["workshop"]["resource_used"],4)
        self.assertEqual(observed[2]["workshop"]["resource_remaining"],0)
        self.assertEqual(len(snapshots[2]["participation"].activities),2)
        self.assertEqual(set(snapshots[2]["participation"].to_graph().neighbors(
            institutions[1]["community"]["activity"])),{"A"})
        self.assertEqual(set(snapshots[2]["participation"].to_graph().neighbors(
            institutions[1]["workshop"]["activity"])),{"B","C"})
        self.assertEqual(audits[0]["realized_collaborations"],[["A","B"]])
        self.assertEqual(len(audits[0]["delivered_messages"]),1)
        self.assertEqual(audits[0]["blocked_messages"][0]["reason"],"NO_REALIZED_CONTACT")
        self.assertEqual(audits[0]["blocked_messages"][0]["target"],"D")
        self.assertEqual(audits[1]["blocked_messages"][0]["target"],"A")
        self.assertEqual(set(bodies.values()),{"一起合作吧。","Can we work together?"})
        self.assertEqual(snapshots[1]["goals"]["B"],"find collaborators")
        self.assertEqual(snapshots[2]["goals"]["B"],"find a new collaborator after the invitation")
        self.assertEqual(set(snapshots[1]["communication"].to_graph().edges),{("A","B")})
        self.assertEqual(set(snapshots[2]["communication"].to_graph().edges),{("B","C")})
        self.assertEqual(set(snapshots[3]["communication"].to_graph().edges),set())
        self.assertEqual(audits[1]["removed_relations"],[["A","B"]])
        self.assertEqual(audits[1]["added_relations"],[["B","C"]])
        self.assertEqual(snapshots[1]["behavior"]["B"],0)
        self.assertEqual(snapshots[2]["behavior"]["B"],1)
        self.assertEqual(snapshots[3]["behavior"]["B"],2)
        participation=snapshots[1]["participation"].to_graph()
        self.assertEqual(set(participation.neighbors(institutions[0]["workshop"]["activity"])),{"A","B","C"})
        self.assertEqual(set(snapshots[1]["interactions"].to_graph().edges),{("A","B"),("B","A")})
        report=compare_snapshots(snapshots[1]["relation"],snapshots[2]["relation"],algorithm="greedy")
        self.assertFalse(report["causal_effect_identified"])
        historical=society.observe_society(EventDataset.from_mapping(journal.to_dict()),1)
        self.assertEqual(historical["behavior"],snapshots[1]["behavior"])
        self.assertEqual(historical["goals"],snapshots[1]["goals"])
        self.assertEqual(historical["institutional"],snapshots[1]["institutional"])
        self.assertEqual(set(historical["relation"].to_graph().edges),set(snapshots[1]["relation"].to_graph().edges))
        self.assertEqual(origin.origin,"simulation_export")
        report_view=observed_history[-1]
        self.assertEqual(observation.SocietyObserver().refresh(
            EventDataset.from_mapping(journal.to_dict())),report_view)
        frames=report_view["frames"]
        self.assertEqual([f["tick"] for f in frames],[0,1,2,3])
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0,1,1,3])
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="B")
            for f in frames],[0,0,1,2])
        self.assertEqual([next(p["cooperation_degree"] for p in f["personal"] if p["actor"]=="C")
            for f in frames],[0,0,1,3])
        self.assertEqual(len(frames[2]["relation_changes"]["added"]),1)
        self.assertEqual(len(frames[2]["relation_changes"]["removed"]),1)
        self.assertEqual(frames[0]["graphs"]["communication"]["status"],"NO_WINDOW")
        self.assertEqual([len(f["phenomena"]["state"]["components"]) for f in frames],[4,3,3,1])
        shift=frames[2]["phenomena"]["transitions"]
        self.assertEqual(shift["component_splits"],[{"before":["A","B"],"after":[["A"],["B","C"]]}])
        self.assertEqual(shift["component_merges"],[{"before":[["A","B"],["C"]],"after":["B","C"]}])
        self.assertEqual(shift["isolated_gained"],["A"])
        self.assertEqual(shift["isolated_lost"],["C"])
        self.assertEqual(shift["simultaneous_behavior_degree_changes"],[
            {"actor":"A","behavior_delta":1,"degree_delta":-1},
            {"actor":"C","behavior_delta":1,"degree_delta":1}])
        # B changes both its declared goal and behavior and replaces a
        # partner without changing degree. Degree alone missed this case.
        b=next(p for p in shift["actor_evolution"] if p["actor"]=="B")
        self.assertEqual(b["dimensions"],["behavior","relationships"])
        self.assertEqual(b["cooperation_degree"],{"before":1,"after":1})
        self.assertEqual([(r["source"],r["target"],r["before"],r["after"])
            for r in b["relationship_changes"]],[("A","B",1,None),("B","C",None,1)])
        self.assertEqual(b["personal_changes"]["behavior"]["before"],0)
        self.assertEqual(b["personal_changes"]["behavior"]["after"],1)
        self.assertEqual(b["personal_changes"]["goal"]["after"],snapshots[2]["goals"]["B"])
        self.assertEqual(shift["goal_changes"],[{"actor":"B",**b["personal_changes"]["goal"]}])
        by_id={r["record_id"]:r for r in journal.records}
        for change in b["relationship_changes"]:
            rows=[by_id[key] for key in change["evidence_record_ids"]]
            self.assertTrue(rows)
            self.assertTrue(all(r["kind"]=="relation.changed" and r["occurred_at"]==2 for r in rows))
            self.assertEqual(rows[-1]["payload"]["strength"],change["after"] or 0)
        for field,name in (("behavior",society.BEHAVIOR),("goal",society.GOAL)):
            change=b["personal_changes"][field]
            prior,current=[by_id[key] for key in change["evidence_record_ids"]]
            self.assertEqual([prior["occurred_at"],current["occurred_at"]],[1,2])
            self.assertEqual([prior["payload"]["name"],current["payload"]["name"]],[name,name])
            self.assertEqual([prior["payload"]["value"],current["payload"]["value"]],
                [change["before"],change["after"]])
        candidate=next(p for p in experiments.discover_phenomena(journal)["candidates"]
            if p["kind"]=="actor_coevolution" and p["tick"]==2 and p["observation"]["actor"]=="B")
        coupled_selector={k:candidate[k] for k in ("tick","kind","index","anchor")}
        coupled=experiments.select_phenomenon(journal,**coupled_selector)
        self.assertEqual(coupled["observation"],b)
        self.assertEqual(coupled,experiments.select_phenomenon(journals[2],**coupled_selector))
        self.assertEqual(coupled["before"],frames[1])
        self.assertEqual(coupled["after"],frames[2])
        self.assertFalse(coupled["causal_effect_identified"])
        coupled_fork,_,_=experiments.fork_phenomenon_experiment(journal,coupled,
            run_id="same-degree-rewiring-case",bodies=bodies)
        self.assertEqual(coupled_fork.records,journals[1].records)
        sequence_selector={"tick":3,"kind":"actor_sequence","index":1,
            "anchor":frames[3]["journal_hash"],"start_tick":1}
        sequence=experiments.select_phenomenon(journal,**sequence_selector)
        self.assertEqual(sequence["before"],frames[1])
        self.assertEqual(sequence["intermediate_frames"],frames[2:3])
        self.assertEqual(sequence["after"],frames[3])
        self.assertEqual(sequence["observation"]["actor"],"B")
        self.assertEqual(sequence["observation"]["dimensions"],["behavior","relationships"])
        self.assertEqual([step["tick"] for step in sequence["observation"]["steps"]],[2,3])
        self.assertEqual(sequence["observation"]["steps"][0],
            {"tick":2,"anchor":frames[2]["journal_hash"],**b})
        self.assertEqual(sequence["observation"]["steps"][1]["dimensions"],["behavior"])
        self.assertFalse(sequence["causal_effect_identified"])
        with self.assertRaisesRegex(ValueError,"two rounds"):
            experiments.select_phenomenon(journal,**{**sequence_selector,"start_tick":2})
        with self.assertRaisesRegex(ValueError,"baseline participant"):
            experiments.select_phenomenon(journal,**{**sequence_selector,"index":99})
        changed=deepcopy(sequence)
        changed["intermediate_frames"]=[]
        changed["case_hash"]=content_hash({k:v for k,v in changed.items() if k!="case_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            experiments.fork_phenomenon_experiment(journal,changed,run_id="altered-interval",bodies=bodies)
        self.assertEqual(frames[3]["phenomena"]["state"]["articulation_points"],["C"])
        self.assertEqual(frames[3]["phenomena"]["transitions"]["articulation_gained"],["C"])
        self.assertEqual(frames[3]["phenomena"]["state"]["bridges"],[["A","C"],["B","C"],["C","D"]])
        self.assertEqual([f["phenomena"]["state"]["behavior_pairwise_absolute_distance"]["sum"]
            for f in frames],[0,0,3,0])
        self.assertEqual([f["phenomena"]["transitions"]["behavior_dispersion_direction"]
            for f in frames[1:]],["UNCHANGED","INCREASED","DECREASED"])
        for tick,frame in enumerate(frames):
            self.assertEqual(frame["graphs"]["relation"]["snapshot_hash"],snapshots[tick]["relation"].content_hash)
            self.assertEqual(frame["institutional"],snapshots[tick]["institutional"])
            self.assertEqual(frame["receipt_cutoff"],len([r for r in journal.records if r["occurred_at"]<=tick]))
            self.assertTrue(all(e["receipt"]<=frame["receipt_cutoff"] for e in frame["events"]))
        selector={"tick":2,"kind":"component_splits","index":0,"anchor":frames[2]["journal_hash"]}
        case=experiments.select_phenomenon(journal,**selector)
        self.assertEqual(case["observation"],shift["component_splits"][0])
        self.assertEqual(case["before"],frames[1])
        self.assertEqual(case["after"],frames[2])
        self.assertEqual(experiments.select_phenomenon(journals[2],**selector),case)
        self.assertFalse(case["future_frames_included"])
        with self.assertRaisesRegex(ValueError,"anchor"):
            experiments.select_phenomenon(journal,**{**selector,"anchor":frames[1]["journal_hash"]})
        with self.assertRaisesRegex(ValueError,"observed change"):
            experiments.select_phenomenon(journal,**{**selector,"index":10})
        forged_case=deepcopy(case)
        forged_case["observation"]={"before":["A","B"],"after":[["A"],["B"]]}
        forged_case["case_hash"]=content_hash({k:v for k,v in forged_case.items() if k!="case_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            experiments.fork_phenomenon_experiment(journal,forged_case,run_id="forged",bodies=bodies)
        with self.assertRaisesRegex(ValueError,"pre-case message"):
            experiments.fork_phenomenon_experiment(journal,case,run_id="missing",bodies={})
        with self.assertRaisesRegex(ValueError,"distinct"):
            experiments.fork_phenomenon_experiment(journal,case,run_id=journal.dataset_id,bodies=bodies)
        def experimental_policy(view):
            # Both alternatives use the same explicitly declared personal policy.
            actor=view["actor"]
            if actor=="B":
                self.assertEqual([m["text"] for m in view["messages"]],["一起合作吧。"])
            if actor=="C":
                self.assertEqual(view["messages"],[])
            choice=view["opportunities"][0]["activity"] if view["opportunities"] else None
            return {"activity":choice,"behavior":view["behavior"],"goal":view["goal"],
                "collaborate_with":[{"B":"C","C":"B"}[actor]] if choice is not None else [],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
        branches=[]
        source_hash=journal.content_hash
        for name,budget in (("experiment-limited",2),("experiment-expanded",4)):
            fork,inherited,lineage=experiments.fork_phenomenon_experiment(
                journal,case,run_id=name,bodies=bodies)
            self.assertEqual(fork.records,journals[1].records)
            self.assertEqual(set(inherited.values()),{"一起合作吧。"})
            self.assertEqual(lineage["source_prefix_hash"],frames[1]["journal_hash"])
            self.assertEqual(lineage["start_tick"],1)
            self.assertEqual(lineage["experiment_initial_journal_hash"],fork.content_hash)
            self.assertFalse(lineage["future_source_records_inherited"])
            def institution(dataset,tick,public_context):
                self.assertEqual(dataset.content_hash,fork.content_hash)
                self.assertEqual(tick,2)
                return offer("alternative-workshop",["B","C"],2,budget)
            evolved,experiment_audit,retained=society.advance_society(fork,
                {"alternative":institution},{a:experimental_policy for a in actors},
                bodies=inherited,received_at=LATER)
            self.assertEqual(evolved.records[:len(fork.records)],fork.records)
            self.assertEqual(retained,inherited)
            experiment_observation=observation.SocietyObserver().refresh(evolved)
            self.assertEqual(experiment_observation["frames"][1]["personal"],frames[1]["personal"])
            self.assertEqual(experiment_observation["frames"][1]["graphs"]["relation"]["edges"],
                frames[1]["graphs"]["relation"]["edges"])
            final_edges=experiment_observation["frames"][2]["graphs"]["relation"]["edges"]
            branches.append({"lineage":lineage,"journal_hash":evolved.content_hash,
                "edge_count":len(final_edges),"attended":experiment_audit["activities"][0]["attended"],
                "components":experiment_observation["frames"][2]["phenomena"]["state"]["components"]})
        self.assertEqual([b["edge_count"] for b in branches],[1,2])
        self.assertEqual([b["attended"] for b in branches],[["B"],["B","C"]])
        self.assertEqual([len(b["components"]) for b in branches],[3,2])
        self.assertEqual(journal.content_hash,source_hash)
        # Longer scenarios: a realized new collaboration changes subsequent
        # personal choices and memory. The blocked message never becomes memory.
        def adaptive_policy(view):
            actor=view["actor"]
            partner={"B":"C","C":"B"}.get(actor)
            choice=view["opportunities"][0]["activity"] if view["opportunities"] else None
            together=partner is not None and any(
                r["kind"]=="interaction.observed" and r["payload"]["action"]=="cooperation" and
                {r["payload"]["actor"],r["payload"]["target"]}=={"B","C"} for r in view["history"])
            self.assertNotIn("Can we work together?",[m["text"] for m in view["messages"]])
            messages=[]
            if actor=="B" and view["tick"]==2:
                messages=[{"target":"C","text":"实验合作","language":"zh","topic":"experiment","act":"statement","reference_record_id":None}]
            goal="continue realized cooperation" if together else view["goal"]
            return {"activity":choice,"behavior":min(4,view["behavior"]+int(together)),
                "goal":goal,"collaborate_with":[partner] if choice is not None else [],
                "withdraw_from":[],"messages":messages,"trust_updates":{},"collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
        def scenario_spec(name,budget):
            def institution(dataset,tick,public_context):
                self.assertEqual(dataset.dataset_id,name)
                return offer("scenario-workshop",["B","C"],2,budget)
            return {"run_id":name,"description":f"Resource budget {budget}",
                "social_policies":{"alternative":institution},"organization_policy":None,
                "personal_policies":{a:adaptive_policy for a in actors}}
        specs=[scenario_spec("multi-limited",2),scenario_spec("multi-expanded",4)]
        artifacts,comparison=experiments.run_phenomenon_scenarios(journal,sequence,
            bodies=bodies,scenarios=specs,rounds=3,received_at=LATER)
        self.assertEqual(comparison["elapsed_ticks"],[0,1,2,3])
        self.assertEqual(comparison["start_tick"],1)
        self.assertEqual([[f["tick"] for f in b["frames"]] for b in comparison["scenarios"]],
            [[1,2,3,4],[1,2,3,4]])
        self.assertEqual([[len(f["graphs"]["relation"]["edges"]) for f in b["frames"]]
            for b in comparison["scenarios"]],[[1,1,1,1],[1,2,2,2]])
        self.assertEqual([[next(p["behavior"] for p in f["personal"] if p["actor"]=="C")
            for f in b["frames"]] for b in comparison["scenarios"]],[[0,0,0,0],[0,0,1,2]])
        self.assertEqual([len(a["audits"]) for a in artifacts],[3,3])
        divergence=comparison["divergence"]
        self.assertEqual(divergence["shared_prefix"]["actors"],list(actors))
        self.assertEqual([row["elapsed"] for row in divergence["aligned"]],[0,1,2,3])
        self.assertFalse(any(divergence["aligned"][0]["pairs"][0]["differences"].values()))
        first_differences=divergence["first_observed_differences"][0]["elapsed_by_domain"]
        self.assertEqual(first_differences["relationships"],1)
        self.assertEqual(first_differences["cooperation_components"],1)
        self.assertEqual(first_differences["external_institutions"],1)
        diff=divergence["aligned"][1]["pairs"][0]["differences"]
        self.assertEqual(diff["relationships"],[{"layer":"cooperation","source":"B","target":"C",
            "left":None,"right":1}])
        self.assertEqual(diff["organizations"],[])
        self.assertEqual(diff["norm_positions"],[])
        self.assertEqual(set(artifacts[0]["bodies"].values()),{"一起合作吧。"})
        self.assertEqual(set(artifacts[1]["bodies"].values()),{"一起合作吧。","实验合作"})
        self.assertEqual(artifacts[0]["audits"][0]["blocked_messages"][0]["target"],"C")
        self.assertEqual(artifacts[1]["audits"][0]["delivered_messages"][0]["target"],"C")
        self.assertEqual(journal.content_hash,source_hash)
        saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in artifacts]
        with patch.object(society,"advance_society",side_effect=AssertionError("replay executed a policy")):
            self.assertEqual(experiments.compare_phenomenon_scenarios(journal,sequence,
                scenarios=saved,rounds=3),comparison)
        with self.assertRaisesRegex(ValueError,"distinct"):
            experiments.run_phenomenon_scenarios(journal,sequence,bodies=bodies,
                scenarios=[specs[0],specs[0]],rounds=3,received_at=LATER)
        with self.assertRaisesRegex(ValueError,"aligned completed rounds"):
            experiments.compare_phenomenon_scenarios(journal,sequence,scenarios=saved,rounds=2)
        changed=deepcopy(saved[0]["lineage"])
        changed["source_prefix_hash"]="sha256:"+"0"*64
        changed["fork_hash"]=content_hash({k:v for k,v in changed.items() if k!="fork_hash"})
        with self.assertRaisesRegex(ValueError,"lineage or committed fork"):
            experiments.compare_phenomenon_scenarios(journal,sequence,
                scenarios=[{**saved[0],"lineage":changed},saved[1]],rounds=3)
        self.assertFalse(comparison["message_bodies_exported"])
        self.assertNotIn("实验合作",json.dumps(comparison,ensure_ascii=False))
        self.assertFalse(report_view["message_bodies_exported"])
        self.assertNotIn("一起合作吧。",json.dumps(report_view,ensure_ascii=False))
        html=render_society_html(report_view)
        marker='<script id="society-data" type="application/json">'
        data_text=html.split(marker,1)[1].split("</script>",1)[0]
        self.assertEqual(json.loads(data_text),report_view)
        self.assertNotIn("observe </script>",data_text)
        self.assertIn("Network evolution",html)
        self.assertIn('id="trajectory"',html)
        self.assertIn('id="sequence-start"',html)
        self.assertIn('id="sequence-steps"',html)
        self.assertIn('id="tick"',html)
        with TemporaryDirectory() as directory:
            path=Path(directory)/"society.json"
            path.write_text(json.dumps(journal.to_dict()),encoding="utf-8")
            output=StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["society","observe",str(path)]),0)
            self.assertEqual(json.loads(output.getvalue()),report_view)
            output=StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["society","observe",str(path),"--format","html"]),0)
            self.assertEqual(output.getvalue(),html)
            output=StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["society","case",str(path),"--tick","2",
                    "--kind","component_splits","--index","0","--anchor",selector["anchor"]]),0)
            self.assertEqual(json.loads(output.getvalue()),case)
            case_path=Path(directory)/"case.json"
            output=StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["society","case",str(path),"--tick","3",
                    "--kind","actor_sequence","--index","1","--start-tick","1",
                    "--anchor",sequence_selector["anchor"]]),0)
            self.assertEqual(json.loads(output.getvalue()),sequence)
            case_path.write_text(json.dumps(sequence,ensure_ascii=False),encoding="utf-8")
            entries=[]
            for a in saved:
                name=a["run_id"]+".json"
                (Path(directory)/name).write_text(json.dumps(a["journal"].to_dict()),encoding="utf-8")
                entries.append({**a,"journal":name})
            manifest_path=Path(directory)/"scenarios.json"
            manifest_path.write_text(json.dumps({"schema":"sociolab.society-scenario-manifest.v1",
                "rounds":3,"scenarios":entries}),encoding="utf-8")
            args=["society","compare",str(path),str(case_path),str(manifest_path)]
            output=StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(args),0)
            self.assertEqual(json.loads(output.getvalue()),comparison)
            output=StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([*args,"--format","html"]),0)
            comparison_html=output.getvalue()
            self.assertEqual(comparison_html,render_society_html(comparison))
            self.assertEqual(json.loads(comparison_html.split(marker,1)[1].split("</script>",1)[0]),comparison)
            self.assertIn("Aligned scenario observations",comparison_html)
            self.assertIn("Observed scenario divergence",comparison_html)
            self.assertIn('id="scenario-focus"',comparison_html)
            # Use the real loopback HTTP endpoint and atomic file publications.
            live_path=Path(directory)/"live.json"
            def publish(value):
                staging=live_path.with_suffix(".tmp")
                staging.write_text(value,encoding="utf-8")
                staging.replace(live_path)
            publish(json.dumps(journals[0].to_dict()))
            with _SocietyHTTPServer(live_path,0) as server:
                thread=Thread(target=server.serve_forever,kwargs={"poll_interval":.01})
                thread.start()
                def get(route,headers=None):
                    connection=HTTPConnection("127.0.0.1",server.server_port,timeout=10)
                    try:
                        connection.request("GET",route,headers={} if headers is None else headers)
                        response=connection.getresponse()
                        return response.status,response.read().decode("utf-8")
                    finally:
                        connection.close()
                try:
                    status,page=get("/")
                    self.assertEqual(status,200)
                    self.assertIn("connect-src 'self'",page)
                    self.assertIn("const live=true",page)
                    self.assertEqual(json.loads(page.split(marker,1)[1].split("</script>",1)[0]),observed_history[0])
                    anchor=frames[0]["journal_hash"]
                    def updates(after,anchor):
                        status,body=get("/updates?"+urlencode({"after":after,"anchor":anchor}))
                        return status,json.loads(body)
                    with patch.object(observation,"_frame",side_effect=AssertionError("unchanged live source rebuilt")):
                        status,delta=updates(1,anchor)
                        self.assertEqual(status,200)
                        self.assertEqual(delta["frames"],[])
                    publish(json.dumps(journals[2].to_dict()))
                    status,delta=updates(1,anchor)
                    self.assertEqual(status,200)
                    self.assertEqual(delta["frames"],frames[1:3])
                    self.assertEqual(delta["report_hash"],observed_history[2]["report_hash"])
                    status,body=get("/case?"+urlencode(selector))
                    self.assertEqual(status,200)
                    self.assertEqual(json.loads(body),case)
                    self.assertEqual(get("/case?"+urlencode({**selector,"anchor":"incorrect"}))[0],409)
                    self.assertEqual(updates(2,"incorrect")[0],409)
                    self.assertEqual(get("/",{"Host":"untrusted.invalid"})[0],403)
                    self.assertEqual(get("/",{"Sec-Fetch-Site":"cross-site"})[0],403)
                    # Incomplete last round must not publish a partial frame.
                    partial=journals[3].to_dict()
                    partial["records"].pop()
                    publish(json.dumps(partial))
                    self.assertEqual(updates(3,frames[2]["journal_hash"])[0],409)
                    publish(json.dumps(journals[0].to_dict()))
                    self.assertEqual(updates(3,frames[2]["journal_hash"])[0],409)
                    publish(json.dumps(journals[3].to_dict()))
                    status,delta=updates(3,frames[2]["journal_hash"])
                    self.assertEqual(status,200)
                    self.assertEqual(delta["frames"],frames[3:])
                    self.assertEqual(delta["report_hash"],report_view["report_hash"])
                    status,body=get("/case?"+urlencode(sequence_selector))
                    self.assertEqual(status,200)
                    self.assertEqual(json.loads(body),sequence)
                    self.assertEqual(updates(4,frames[3]["journal_hash"])[1]["frames"],[])
                finally:
                    server.shutdown()
                    thread.join(timeout=10)
        with self.assertRaisesRegex(ValueError,"previously observed journal prefix"):
            observer.refresh(origin)
        self.assertEqual(observer.refresh(journal),report_view)
        before=journal.content_hash
        forged={**policies,"A":lambda view:{"activity":"nonexistent","behavior":0,"goal":view["goal"],
            "collaborate_with":[],"withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}}
        with self.assertRaisesRegex(ValueError,"invitation"):
            society.advance_society(journal,{"none":lambda dataset,tick,public_context:None},forged,bodies=bodies,received_at=LATER)
        self.assertEqual(journal.content_hash,before)
        with self.assertRaisesRegex(ValueError,"resource budget"):
            society.advance_society(journal,{"bad":lambda dataset,tick,public_context:offer("invalid",["A"],1,-1)},
                policies,bodies=bodies,received_at=LATER)
        corrupt=dict(bodies)
        corrupt[next(iter(corrupt))]="different message"
        with self.assertRaisesRegex(ValueError,"exact content binding"):
            society.advance_society(journal,social_policies,policies,bodies=corrupt,received_at=LATER)
        with self.assertRaisesRegex(ValueError,"missing committed message"):
            society.advance_society(journal,social_policies,policies,bodies={},received_at=LATER)
        self.assertEqual(journal.content_hash,before)
        summary={
            "decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE",
            "actual_model_inference":False,
            "ticks":[f["tick"] for f in frames],
            "edge_counts":[len(f["graphs"]["relation"]["edges"]) for f in frames],
            "behavior_B":[s["behavior"]["B"] for s in snapshots],
            "capacity_denied":first["denied"],"resource_denied":institutions[1]["workshop"]["denied"],
            "simultaneously_held_activities":len(snapshots[2]["participation"].activities),
            "resource_used":[sum(p["resource_used"] for p in snap["institutional"]) for snap in snapshots],
            "explicit_withdrawal":audits[1]["removed_relations"],
            "journal_hash":journal.content_hash,"delivered_messages":sum(len(a["delivered_messages"]) for a in audits),
            "blocked_messages":sum(len(a["blocked_messages"]) for a in audits),
            "communication_edges":[0]+[len(s["communication"].to_graph().edges) for s in snapshots[1:]],
            "goal_B":[s["goals"]["B"] for s in snapshots],
            "observer_report_hash":report_view["report_hash"],
            "observer_frames":len(frames),"observer_incremental_and_replay_equal":True,
            "standalone_html_cli_exact":True,"live_http_delta_parity":True,
            "component_counts":[len(f["phenomena"]["state"]["components"]) for f in frames],
            "articulation_points_final":frames[-1]["phenomena"]["state"]["articulation_points"],
            "behavior_dispersion_sums":[f["phenomena"]["state"]["behavior_pairwise_absolute_distance"]["sum"] for f in frames],
            "phenomenon_case_hash":case["case_hash"],"independent_experiments":branches,
            "case_cli_live_parity":True,"future_memory_excluded":True,
            "scenario_comparison_hash":comparison["comparison_hash"],
            "scenario_edge_counts":[[len(f["graphs"]["relation"]["edges"]) for f in b["frames"]]
                for b in comparison["scenarios"]],
            "scenario_C_behavior":[[next(p["behavior"] for p in f["personal"] if p["actor"]=="C")
                for f in b["frames"]] for b in comparison["scenarios"]],
            "scenario_replay_and_cli_equal":True,
            "forecast_or_evaluation_required":False}
        print("AGENT_SOCIETY_EVOLUTION_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        # Export the very same accepted trace used by all assertions above.
        # This is fictional scripted input and real production engine output,
        # not a prerecorded expected graph or evidence of LLM inference.
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)
            root.mkdir(parents=True,exist_ok=True)
            def save_json(name,value):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            save_json("summary.json",summary)
            save_json("society.json",journal.to_dict())
            save_json("observation.json",report_view)
            save_json("phenomenon.json",case)
            save_json("comparison.json",comparison)
            save_json("fixture-private-evidence.json",{"decision_source":summary["decision_source"],
                "audits":audits,"bodies":bodies,"journal_hash":journal.content_hash})
            entries=[]
            for scenario in saved:
                name=scenario["run_id"]+".json"
                save_json(name,scenario["journal"].to_dict())
                entries.append({**scenario,"journal":name})
            save_json("scenarios.json",{"schema":"sociolab.society-scenario-manifest.v1",
                "rounds":3,"scenarios":entries})
            (root/"observer.html").write_text(html,encoding="utf-8")
            (root/"comparison.html").write_text(comparison_html,encoding="utf-8")
            (root/"README.txt").write_text(
                "Deterministic fictional society test fixture; no real LLM inference.\n"
                "All observations and HTML are produced by the production journal and observer.\n"
                "Open observer.html or comparison.html in a local browser.\n"
                "This demonstrates executable mechanics, not empirical social validity.\n",
                encoding="utf-8")


    def test_local_llm_society_http_actions_and_committed_publication(self):
        """Exercise actual HTTP, not actual inference: the server scripts decisions."""
        from contextlib import redirect_stdout
        from http.server import BaseHTTPRequestHandler,HTTPServer
        from io import StringIO
        from tempfile import TemporaryDirectory
        from threading import Thread
        from pathlib import Path
        from sociolab import agent_llm as llm,agent_society as society
        from sociolab.agent_observer import SocietyObserver
        from sociolab.cli import main
        from sociolab.snapshots import content_hash
        calls=[]
        failing={"tick":None,"collaboration":False}
        alias="fixture-local-chat"
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                request=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                context=json.loads(request["messages"][1]["content"])
                calls.append({"path":self.path,"request":request,"context":context})
                if "organizer" in context:
                    value={"opportunity":None if context["tick"]==2 and failing["tick"]!=2 else
                        {"activity_type":"joint workshop",
                        "invitation":{"first":"A","additional":{"B":context["tick"]!=3}},
                        "capacity":context["capacity_limit"],"resource_budget":5 if failing["tick"]==context["tick"] else 4,
                        "resource_per_attendee":2}}
                else:
                    view=context["perception"]
                    actor=view["actor"]
                    messages=[]
                    if actor=="A" and view["tick"]==1:
                        messages=[{"target":"B","text":"一起合作。","language":"zh","topic":"workshop","act":"statement","reference_record_id":None}]
                    received=any(m["sender"]=="A" and m["text"]=="一起合作。" for m in view["messages"])
                    activity=view["opportunities"][0] if view["opportunities"] else None
                    partner="B" if actor=="A" else "A"
                    value={"activity":activity["activity"] if activity is not None else None,
                        "behavior":1 if actor=="B" and received else view["behavior"],
                        "goal":"continue cooperation" if actor=="B" and received else view["goal"],
                        "collaborate_with":[partner] if activity is not None and partner in activity["invited"] else [],
                        "withdraw_from":[],"messages":messages,"trust_updates":{},"collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
                    if failing["collaboration"] and actor=="A" and view["tick"]==3:
                        # Reproduce the class of invalid action from the real
                        # model run: B is not invited to A's selected activity.
                        value["collaborate_with"]=["B"]
                result={"model":alias,"choices":[{"finish_reason":"stop",
                    "message":{"content":json.dumps(value,ensure_ascii=False),
                    "reasoning_content":"fixture hidden reasoning, never exported"}}]}
                data=json.dumps(result,ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        configuration={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"population":{"mode":"scheduled","schedule":{}},"run_id":"llm-fictional-fixture","rounds":3,
            "organization_advisor":True,"memory_ticks":1,"environment":{"mode":"scheduled","agenda":["A shared room is available.",None,"The room is available again."]},
            "personal_agents":{"A":{"behavior":0,"goal":"find cooperation","persona":"A-private-persona"},
                "B":{"behavior":0,"goal":"B-private-goal","persona":"B-private-persona"}},
            "social_agents":{"workshop":{"charter":"provide cooperation opportunities",
                "resource_limit":4,"capacity_limit":2}}}
        with TemporaryDirectory() as directory, HTTPServer(("127.0.0.1",0),Handler) as server:
            directory=Path(directory)
            model=directory/"fixture.gguf"
            # Deliberately not a model. This verifies transport/identity metadata.
            model.write_bytes(b"fictional test file, no actual inference")
            config_path=directory/"configuration.json"
            config_path.write_text(json.dumps(configuration),encoding="utf-8")
            worker=Thread(target=server.serve_forever,kwargs={"poll_interval":.01})
            worker.start()
            try:
                receiver=_ExternalRun()
                output=StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(["society","run",str(config_path),
                        "--port",str(server.server_port),"--model",alias,"--model-file",str(model),"--steps","1"]),0)
                for line in output.getvalue().splitlines():
                    receiver.receive(json.loads(line))
                self.assertEqual([delta["tick"] for delta in receiver.commits],[0,1])
                self.assertEqual(len(calls),3)
                head,partial=receiver.checkpoint()
                # The external caller, not the engine, retains its checkpoint.
                checkpoint=directory/"external-checkpoint.json"
                checkpoint.write_text(json.dumps({"journal":head.to_dict(),"evidence":partial}),encoding="utf-8")
                output=StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(["society","resume",str(checkpoint),
                        "--port",str(server.server_port),"--model",alias,"--model-file",str(model)]),0)
                for line in output.getvalue().splitlines():
                    receiver.receive(json.loads(line))
                self.assertEqual([delta["tick"] for delta in receiver.commits],[0,1,2,3])
                journal,private=receiver.checkpoint()
                self.assertEqual(len(private["rounds"]),3)
                self.assertEqual(private["journal_hash"],journal.content_hash)
                self.assertEqual(private["evidence_hash"],content_hash(
                    {k:v for k,v in private.items() if k!="evidence_hash"}))
                self.assertEqual(len(calls),9)
                self.assertEqual([c["path"] for c in calls],["/v1/chat/completions"]*9)
                for c in calls:
                    self.assertEqual(c["request"]["model"],alias)
                    self.assertEqual(c["request"]["response_format"]["type"],"json_object")
                    self.assertFalse(c["request"]["chat_template_kwargs"]["enable_thinking"])
                for c in (calls[0],calls[3],calls[6]):
                    self.assertNotIn("persona",c["context"])
                    self.assertNotIn("B-private-goal",json.dumps(c["context"],ensure_ascii=False))
                    self.assertNotIn("一起合作。",json.dumps(c["context"],ensure_ascii=False))
                self.assertEqual(calls[0]["context"]["public_context"],"A shared room is available.")
                self.assertEqual(calls[0]["context"]["own_decisions"],[])
                self.assertEqual(calls[3]["context"]["memory_start_tick"],1)
                self.assertEqual(calls[3]["context"]["public_context"],None)
                self.assertEqual(calls[3]["context"]["own_decisions"],[
                    {"tick":1,"organizer":"workshop","action":"offer","activity":calls[1]["context"]["perception"]["opportunities"][0]["activity"],"activity_status":"held"}])
                self.assertEqual(calls[2]["context"]["perception"]["public_context"],"A shared room is available.")
                self.assertEqual(calls[2]["context"]["perception"]["messages"],[])
                self.assertEqual({r["occurred_at"] for r in calls[5]["context"]["perception"]["state_history"]},{1})
                self.assertNotIn("B-private-persona",json.dumps(calls[1]["context"]))
                self.assertEqual([m["text"] for m in calls[5]["context"]["perception"]["messages"]],
                    ["一起合作。"])
                self.assertEqual(calls[6]["context"]["own_decisions"],[
                    {"tick":2,"organizer":"workshop","action":"decline","activity":None,"activity_status":None}])
                self.assertEqual(calls[6]["context"]["public_context"],"The room is available again.")
                self.assertEqual(calls[8]["context"]["perception"]["messages"],[])
                self.assertEqual(calls[8]["context"]["perception"]["memory_start_tick"],2)
                self.assertNotIn("fixture hidden reasoning",json.dumps(private))
                self.assertEqual([len(r["inference_traces"]) for r in private["rounds"]],[3,3,3])
                observer=SocietyObserver()
                observed=observer.refresh(journal)
                checkpoint.write_text(json.dumps({"journal":journal.to_dict(),"evidence":private}),encoding="utf-8")
                output=StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(["society","decision",str(checkpoint),"--tick","2","--actor","B"]),0)
                inspected=json.loads(output.getvalue())
                self.assertEqual(inspected["inference"]["input"],calls[5]["context"])
                self.assertEqual(inspected["inference"]["request_settings"],
                    {key:calls[5]["request"][key] for key in ("seed","temperature","max_tokens")})
                self.assertEqual(content_hash(inspected["inference"]["output"]),inspected["inference"]["decision_hash"])
                self.assertEqual(inspected["proposal"]["behavior"],1)
                self.assertIsNone(inspected["attendance"])
                self.assertEqual(inspected["journal_hash"],observed["frames"][2]["journal_hash"])
                self.assertNotIn("B-private-persona",json.dumps(observed))
                self.assertEqual(len(calls),9)
                altered=deepcopy(private["rounds"][1])
                altered["decision_audit"]["decisions"]["B"]["goal"]="different intention"
                altered["round_evidence_hash"]=content_hash({k:v for k,v in altered.items() if k!="round_evidence_hash"})
                with self.assertRaisesRegex(ValueError,"audit does not bind committed events"):
                    observer.personal_decision(journal,altered,actor="B")
                self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in observed["frames"]],[0,1,1,1])
                self.assertEqual(observed["frames"][1]["public_context"]["description"],"A shared room is available.")
                self.assertEqual(observed["frames"][2]["public_context"],None)
                self.assertEqual([d["action"] for d in observed["frames"][1]["institution_decisions"]],["offer"])
                self.assertEqual([d["action"] for d in observed["frames"][2]["institution_decisions"]],["decline"])
                self.assertEqual(observed["frames"][2]["institutional"],[])
                self.assertEqual([d["action"] for d in observed["frames"][3]["institution_decisions"]],["offer"])
                third=observed["frames"][3]["institutional"][0]
                self.assertEqual(third["invited"],["A"])
                self.assertEqual(third["capacity"],2)
                self.assertEqual(third["attended"],["A"])
                self.assertEqual(third["resource_used"],2)
                self.assertEqual(calls[8]["context"]["perception"]["opportunities"],[])
                # A can attend alone; B is a previous neighbor but is not an
                # eligible collaborator in this particular activity.
                self.assertEqual(private["rounds"][2]["decision_audit"]["decisions"]["A"]["collaborate_with"],[])
                self.assertEqual(private["rounds"][2]["decision_audit"]["realized_collaborations"],[])
                self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="B")
                    for f in observed["frames"]],[0,0,1,1])
                self.assertEqual(set(private["bodies"].values()),{"一起合作。"})
                profile=configuration["social_agents"]["workshop"]
                offer={"activity_type":"priority workshop",
                    "invitation":{"first":"B","additional":{"A":True}},
                    "capacity":2,"resource_budget":4,"resource_per_attendee":2}
                self.assertEqual(llm._social_offer({"opportunity":offer},["A","B"],profile)["invited"],["B","A"])
                invalid={**offer,"invitation":{"first":"B","additional":{"A":True,"B":True}}}
                with self.assertRaisesRegex(ValueError,"exactly cover other actors"):
                    llm._social_offer({"opportunity":invalid},["A","B"],profile)
                # Reject invalid institutional model output, retaining only the
                # prior successful observation head; no substitute policy.
                failing["tick"]=2
                rejected=_ExternalRun()
                provider=llm.LocalSocietyChat(server.server_port,alias,str(model))
                with self.assertRaisesRegex(ValueError,"exceeded declared institutional limits"):
                    llm.run_local_society(configuration,provider,publish=rejected.publish)
                retained,retained_evidence=rejected.checkpoint()
                self.assertEqual(max(r["occurred_at"] for r in retained.records),1)
                self.assertEqual(len(retained_evidence["rounds"]),1)
                self.assertEqual(retained_evidence["journal_hash"],retained.content_hash)
                failing["tick"]=None
                limited=deepcopy(configuration)
                limited["social_agents"]["workshop"]["capacity_limit"]=1
                limited_journal,limited_private=llm.run_local_society(limited,provider,steps=1)
                blocked=SocietyObserver().personal_decision(limited_journal,limited_private["rounds"][0],actor="B")
                self.assertEqual(blocked["proposal"]["activity"],blocked["attendance"]["activity"])
                self.assertEqual(blocked["attendance"]["status"],"absent")
                self.assertEqual(blocked["attendance"]["denial_reason"],"CAPACITY")
                self.assertIn(blocked["attendance"]["record_id"],[event["record_id"] for event in blocked["events"]])
                self.assertEqual(blocked["realized_collaborations"],[])
                failing["collaboration"]=True
                rejected=_ExternalRun()
                with self.assertRaisesRegex(ValueError,"invalid personal collaborate_with decision"):
                    llm.run_local_society(configuration,provider,publish=rejected.publish)
                retained,retained_evidence=rejected.checkpoint()
                self.assertEqual(max(r["occurred_at"] for r in retained.records),2)
                self.assertEqual(len(retained_evidence["rounds"]),2)
                self.assertEqual(retained_evidence["journal_hash"],retained.content_hash)
                print("AGENT_LOCAL_LLM_HTTP_JSON="+json.dumps({
                    "transport_fixture_not_model_inference":True,"completed_rounds":3,
                    "decisions":9,"explicit_decline_observed":True,"expired_memory_excluded":True,
                    "unused_capacity_preserved":True,"failed_round_not_committed":True,
                    "invalid_collaboration_rejected_without_commit":True,
                    "private_memory_and_social_context_separated":True,
                    "observer_journal_hash":journal.content_hash},sort_keys=True),flush=True)
            finally:
                server.shutdown()
                worker.join(timeout=10)


    def test_explicit_information_relay_and_behavior_feedback(self):
        from sociolab import agent_llm as llm,agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash

        actors="ABCD"
        text="An optional shared reading session."
        def message(target,act="statement",reference=None):
            return {"target":target,"text":text,"language":"en","topic":"reading",
                "act":act,"reference_record_id":reference}

        def idle(view):
            return {"activity":None,"behavior":view["behavior"],"goal":view["goal"],
                "collaborate_with":[],"withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}

        class Provider:
            identity={"scope":"DETERMINISTIC_RELAY_FIXTURE_NOT_MODEL_INFERENCE"}

            def __init__(self,limited=False):
                self.limited=limited

            def decide(self,role,subject,tick,context,schema):
                if role=="social":
                    invited={1:"ABD",2:"BCD",3:"CD",4:""}[tick]
                    capacity={1:3,2:1 if self.limited else 2,3:2,4:0}[tick]
                    value={"opportunity":None if not invited else {"activity_type":"reading",
                        "invitation":{"first":invited[0],"additional":{a:a in invited[1:]
                            for a in actors if a!=invited[0]}},
                        "capacity":capacity,"resource_budget":capacity,"resource_per_attendee":1}}
                elif role=="personal":
                    view=context["perception"]
                    actor=view["actor"]
                    value=idle(view)
                    if view["opportunities"]:
                        value["activity"]=view["opportunities"][0]["activity"]
                    # D independently expresses exactly the same words;
                    # it must never become A's relay ancestor.
                    if tick==1 and actor in "AD":
                        value["messages"]=[message("B" if actor=="A" else "A")]
                    received=[m for m in view["messages"] if m["target"]==actor]
                    if received and actor in "BCD":
                        value["behavior"]=1
                        value["goal"]="consider a reading session"
                    if received and (actor,tick) in (("B",2),("C",3)):
                        prior=received[-1]["speech_act_record_id"]
                        self_test.assertIn(prior,json.dumps(schema))
                        value["messages"]=[message("C" if actor=="B" else "D","forward",prior)]
                        if actor=="B":
                            value["messages"].append(message("D","forward",prior))
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        self_test=self
        config={"schema":llm.CONFIG,"run_id":"fictional-relay","rounds":4,
            "memory_ticks":4,"memory_recall":{"max_items":0,"max_bytes":0},
            "organization_advisor":False,"environment":{"mode":"scheduled","agenda":[None]*4},
            "population":{"mode":"scheduled","schedule":{}},
            "personal_agents":{a:{"behavior":0,"goal":"choose independently","persona":"fictional participant"} for a in actors},
            "social_agents":{"reading":{"charter":"voluntary contact","resource_limit":3,"capacity_limit":3}}}
        prefixes=[]
        journal,evidence=llm.run_local_society(config,Provider(),received_at=LATER,
            publish=lambda j,d:prefixes.append(j))
        report=SocietyObserver().refresh(journal)
        frames=report["frames"]
        a,b=frames[1]["speech_acts"]
        self.assertEqual((a["sender"],a["target"],b["sender"],b["target"]),("A","B","D","A"))
        self.assertEqual(a["content_hash"],b["content_hash"])
        self.assertEqual(frames[1]["phenomena"]["transitions"]["information_relays"],[])
        relays=[r for f in frames[2:] for r in f["phenomena"]["transitions"]["information_relays"]]
        self.assertEqual([r["forward_count"] for r in relays],[1,2])
        self.assertEqual([r["root_speech_act_record_id"] for r in relays],[a["speech_act_record_id"]]*2)
        self.assertEqual([(p["tick"],p["sender"],p["target"]) for p in relays[1]["path"]],
            [(1,"A","B"),(2,"B","C"),(3,"C","D")])
        self.assertEqual([p["act"] for p in relays[1]["path"]],["statement","forward","forward"])
        self.assertEqual(relays[1]["path"][1]["speech_act_record_id"],
            frames[3]["speech_acts"][0]["reference_record_id"])
        self.assertEqual(evidence["rounds"][1]["decision_audit"]["blocked_messages"][0]["target"],"D")
        self.assertEqual(len(evidence["bodies"]),1)
        self.assertEqual([[p["behavior"] for p in f["personal"]] for f in frames],
            [[0,0,0,0],[0,0,0,0],[0,1,0,0],[0,1,1,0],[0,1,1,1]])
        self.assertTrue(all(not f["graphs"]["relation"]["edges"] for f in frames))
        self.assertNotIn(text,json.dumps(report))
        catalog=experiments.discover_phenomena(journal)
        choices=[p for p in catalog["candidates"] if p["kind"]=="information_relays"]
        self.assertEqual([p["tick"] for p in choices],[2,3])
        selector={k:choices[1][k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selector)
        self.assertEqual(case["observation"],relays[1])
        self.assertEqual(case,experiments.select_phenomenon(prefixes[3],**selector))
        self.assertIn("Delivered information relay",render_society_html(report))
        # Only the receiving actor is authorized to relay the referenced
        # event, even if another actor independently used identical text.
        forged=journal.to_dict()
        forward=next(r for r in forged["records"] if r["kind"]=="speech_act.observed"
            and r["payload"]["act"]=="forward")
        forward["payload"]["reference_record_id"]=b["speech_act_record_id"]
        with self.assertRaisesRegex(ValueError,"exact received content"):
            EventDataset.from_mapping(forged)
        def institution(dataset,tick,context):
            return {"activity_type":"reading","invited":["B","C","D"],"capacity":2,
                "resource_budget":2,"resource_per_attendee":1}
        def altered(view):
            value=idle(view)
            value["activity"]=view["opportunities"][0]["activity"]
            value["messages"]=[{**message("C","forward",a["speech_act_record_id"]),"text":"Changed words"}]
            return value
        with self.assertRaisesRegex(ValueError,"exact received content"):
            society.advance_society(prefixes[1],{"reading":institution},
                {a:altered if a=="B" else idle for a in actors},
                bodies=evidence["bodies"],received_at=LATER)
        # Changing only the capacity prevents actual delivery and the
        # receiving agents' subsequent scripted feedback, not by a rule
        # that forces adoption, but because their local memory differs.
        limited,private=llm.run_local_society({**config,"run_id":"fictional-relay-limited"},
            Provider(limited=True),received_at=LATER)
        limited_report=SocietyObserver().refresh(limited)
        self.assertTrue(all(not f["phenomena"]["transitions"]["information_relays"]
            for f in limited_report["frames"][1:]))
        self.assertEqual([p["behavior"] for p in limited_report["frames"][-1]["personal"]],[0,1,0,0])
        self.assertEqual(len(private["rounds"][1]["decision_audit"]["blocked_messages"]),2)
        print("AGENT_INFORMATION_RELAY_JSON="+json.dumps({"actual_model_inference":False,
            "relays":relays,"final_behavior":[p["behavior"] for p in frames[-1]["personal"]],
            "limited_final_behavior":[p["behavior"] for p in limited_report["frames"][-1]["personal"]],
            "independent_equal_content_not_linked":True,"journal_hash":journal.content_hash},
            sort_keys=True),flush=True)


    def test_voluntary_norm_proposals_reception_and_contestation(self):
        from sociolab import agent_society as society,agent_experiments as experiments,agent_llm as llm
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        actors="ABCDE"
        words="We should leave a shared work table clean."
        journal=society.initialize_society("fictional-voluntary-norms",
            {a:{"behavior":0,"goal":"choose independently"} for a in actors},received_at=RECEIPT)
        observer=SocietyObserver()
        report=observer.refresh(journal)
        journals=[journal]
        audits=[]
        bodies={}

        def institution(dataset,tick,context):
            capacity=4 if tick==1 else 5
            return {"activity_type":"workshop","invited":list(actors),
                "capacity":capacity,"resource_budget":capacity,"resource_per_attendee":1}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            decision={"activity":view["opportunities"][0]["activity"],"behavior":view["behavior"],
                "goal":view["goal"],"collaborate_with":[],"withdraw_from":[],"messages":[],
                "trust_updates":{},"collective_proposal":None,"collective_responses":{},
                "collective_motion":None,"collective_votes":{}}
            def message(target,act,text=words,reference=None):
                decision["messages"].append({"target":target,"act":act,"text":text,"language":"en",
                    "topic":"shared workshop","reference_record_id":reference})
            def reference(sender,act):
                return next(m["speech_act_record_id"] for m in view["messages"]
                    if m["target"]==actor and m["sender"]==sender and m["act"]==act)
            if tick==1 and actor=="A":
                self.assertIn("norm_proposal",json.dumps(llm._personal_schema(view)))
                message("B","norm_proposal")
                message("E","norm_proposal")
            if tick==1 and actor=="D":
                message("A","norm_proposal")
            if tick==2 and actor=="B":
                root=reference("A","norm_proposal")
                message("C","forward",reference=root)
                message("A","endorse","I support that expectation.",root)
            if tick==3 and actor=="C":
                root=reference("B","forward")
                message("B","endorse","I agree.",root)
                message("D","restate","Leave tools in their labeled places.",root)
            if tick==3 and actor=="B":
                decision["behavior"]=1
            if tick==4 and actor=="C":
                message("B","disagree","That expectation is too broad.",reference("B","forward"))
            if tick==4 and actor=="D":
                message("C","endorse","I support the narrower wording.",reference("C","restate"))
            return decision

        for tick in range(1,6):
            journal,audit,bodies=society.advance_society(journal,{"work":institution},
                {a:personal for a in actors},bodies=bodies,received_at=LATER)
            journals.append(journal)
            audits.append(audit)
            report=observer.refresh(journal)
        frames=report["frames"]
        first=next(m for m in frames[1]["speech_acts"] if m["sender"]=="A")
        independent=next(m for m in frames[1]["speech_acts"] if m["sender"]=="D")
        root=first["speech_act_record_id"]
        other=independent["speech_act_record_id"]
        self.assertNotEqual(root,other)
        self.assertEqual(first["content_hash"],independent["content_hash"])
        self.assertEqual([m["target"] for m in audits[0]["blocked_messages"]],["E"])
        def profiles(tick):
            return frames[tick]["phenomena"]["state"]["information_profiles"]
        def profile(tick,key=root):
            return next(p for p in profiles(tick) if p["information_record_id"]==key)
        def scope(tick,key=root):
            return profile(tick,key)["scopes"][0]
        self.assertEqual(len(profiles(1)),2)
        self.assertEqual((profile(1)["root_act"],profile(1)["root_sender"],profile(1)["root_tick"]),
            ("norm_proposal","A",1))
        self.assertEqual([r["actor"] for r in profile(1)["receptions"]],["B"])
        self.assertEqual(scope(1)["groups"]["received_without_expression"],["B"])
        self.assertEqual(scope(1)["groups"]["endorse"],[])
        self.assertEqual([r["actor"] for r in profile(2)["receptions"]],["B","C"])
        self.assertEqual(scope(2)["groups"]["endorse"],["B"])
        self.assertIsNone(scope(2)["shared_expressed_stance"])
        self.assertEqual(scope(3)["groups"]["endorse"],["B","C"])
        self.assertEqual(scope(3)["shared_expressed_stance"],"endorse")
        self.assertIsNone(scope(3)["unanimous_expressed_stance"])
        self.assertEqual(scope(4)["groups"]["endorse"],["B"])
        self.assertEqual(scope(4)["groups"]["disagree"],["C"])
        self.assertIsNone(scope(4)["shared_expressed_stance"])
        self.assertEqual(scope(4,other)["groups"]["received_without_expression"],["A"])
        restated=next(p for p in profiles(4) if p["root_act"]=="restate")
        self.assertEqual(restated["root_sender"],"C")
        self.assertEqual(restated["scopes"][0]["groups"]["endorse"],["D"])
        self.assertEqual(profiles(5),profiles(4))
        self.assertTrue(all(not f["graphs"]["relation"]["edges"] and not f["graphs"]["trust"]["edges"]
            and not f["organization_network"]["nodes"] for f in frames))
        self.assertEqual([p["behavior"] for p in frames[4]["personal"]],[0,1,0,0,0])
        self.assertNotIn(words,json.dumps(report))
        self.assertEqual(SocietyObserver().refresh(journal),report)
        candidate=next(p for p in experiments.discover_phenomena(journal)["candidates"]
            if p["kind"]=="information_group_changes" and p["tick"]==4
            and p["observation"]["information_record_id"]==root)
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(case["observation"]["root_act"],"norm_proposal")
        self.assertEqual(case["observation"]["diverged_pairs"],[["B","C"]])
        self.assertEqual(case["before"],frames[0])
        self.assertEqual(case["intermediate_frames"],frames[1:4])
        self.assertEqual(case,experiments.select_phenomenon(journals[4],**selection))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-norm-contestation-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[0].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        html=render_society_html(report)
        self.assertIn("Norm proposal by",html)
        self.assertIn("Norm expression change",html)


    def test_norm_conduct_reports_and_feedback_with_committed_evidence(self):
        from sociolab import agent_society as society,agent_experiments as experiments,agent_llm as llm
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        actors="ABCD"
        words="We should participate and cooperate when invited."
        journal=society.initialize_society("fictional-norm-conduct",
            {a:{"behavior":0,"goal":"choose independently"} for a in actors},received_at=RECEIPT)
        observer=SocietyObserver()
        report=observer.refresh(journal)
        journals=[journal]
        bodies={}

        def institution(dataset,tick,context):
            return {"activity_type":"workshop","invited":list(actors),
                "capacity":4,"resource_budget":4,"resource_per_attendee":1}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            decision={"activity":None if (actor,tick)==("C",3) else view["opportunities"][0]["activity"],
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],"withdraw_from":[],
                "messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            def message(target,act,text,reference=None):
                decision["messages"].append({"target":target,"act":act,"text":text,"language":"en",
                    "topic":"workshop","reference_record_id":reference})
            def received(sender,act):
                return next(m for m in view["messages"] if m["target"]==actor and m["sender"]==sender and m["act"]==act)
            if tick==1 and actor=="A":
                message("B","norm_proposal",words)
                message("B","statement","We have four seats.")
            if tick==2 and actor=="B":
                message("C","forward",words,received("A","norm_proposal")["speech_act_record_id"])
            if tick==3 and actor in "AB":
                decision["collaborate_with"]=["A" if actor=="B" else "B"]
            if tick==4 and actor in "BC":
                norm=received("A","norm_proposal") if actor=="B" else received("B","forward")
                self.assertEqual(norm["root_act"],"norm_proposal")
                self.assertIn("norm_followed",json.dumps(llm._personal_schema(view)))
                if actor=="B":
                    message("A","norm_followed","I attended and cooperated.",norm["speech_act_record_id"])
                else:
                    message("B","norm_violated","I chose not to attend.",norm["speech_act_record_id"])
            if tick==5 and actor=="A":
                message("B","endorse","I support that reported conduct.",received("B","norm_followed")["speech_act_record_id"])
                decision["trust_updates"]={"B":3}
            if tick==5 and actor=="B":
                message("C","disagree","I do not support that reported conduct.",received("C","norm_violated")["speech_act_record_id"])
            if tick==6 and actor=="C":
                decision["behavior"]=2
                decision["goal"]="return to collaborative work"
            return decision

        for tick in range(1,8):
            journal,audit,bodies=society.advance_society(journal,{"work":institution},
                {a:personal for a in actors},bodies=bodies,received_at=LATER)
            journals.append(journal)
            report=observer.refresh(journal)
            if tick==3:
                def invalid(view):
                    value=personal(view)
                    statement=next(m for m in view["messages"] if m["act"]=="statement")
                    value["messages"][0]["reference_record_id"]=statement["speech_act_record_id"]
                    return value
                with self.assertRaisesRegex(ValueError,"exact received norm proposal"):
                    society.advance_society(journal,{"work":institution},
                        {a:invalid if a=="B" else personal for a in actors},bodies=bodies,received_at=LATER)
        frames=report["frames"]
        def changes(tick):
            return frames[tick]["phenomena"]["transitions"]["norm_conduct_feedback"]
        self.assertEqual([len(changes(t)) for t in range(1,8)],[0,0,0,2,2,2,0])
        followed,violated=[row["report"] for row in changes(4)]
        self.assertEqual([followed["message"]["act"],violated["message"]["act"]],
            ["norm_followed","norm_violated"])
        self.assertEqual(followed["norm"]["record_id"],violated["norm"]["record_id"])
        self.assertEqual([p["act"] for p in violated["norm"]["receipt_path"]],["norm_proposal","forward"])
        self.assertTrue(followed["norm"]["known_before_conduct_round"])
        self.assertTrue(violated["norm"]["known_before_conduct_round"])
        for row in (followed,violated):
            self.assertEqual(row["conduct"]["tick"],3)
            self.assertEqual(row["conduct"]["anchor"],frames[3]["journal_hash"])
            self.assertTrue(all(event in frames[3]["events"] for event in row["conduct"]["events"]))
            self.assertEqual(row["meaning"],"SELF_REPORT_NOT_AN_OBJECTIVE_NORM_JUDGMENT")
        self.assertEqual([e["payload"]["status"] for e in followed["conduct"]["events"]
            if e["kind"]=="participation.observed"],["attended"])
        self.assertTrue(any(e["kind"]=="interaction.observed" and e["payload"]["action"]=="cooperation"
            and e["payload"]["target"]=="A" for e in followed["conduct"]["events"]))
        self.assertEqual([e["payload"]["status"] for e in violated["conduct"]["events"]
            if e["kind"]=="participation.observed"],["absent"])
        self.assertFalse(any(e["kind"]=="interaction.observed" and e["payload"]["action"]=="cooperation"
            for e in violated["conduct"]["events"]))
        self.assertEqual([row["phase"] for row in changes(5)],["feedback","feedback"])
        approved,disapproved=changes(5)
        self.assertEqual(approved["report"],followed)
        self.assertEqual(disapproved["report"],violated)
        self.assertEqual([row["feedback"]["act"] for row in changes(5)],["endorse","disagree"])
        self.assertTrue(any(r["layer"]=="trust" and r["source"]=="A" and r["target"]=="B"
            for s in approved["actor_evolution"] for r in s["relationship_changes"]))
        self.assertEqual([row["phase"] for row in changes(6)],["feedback_next_round","feedback_next_round"])
        self.assertEqual(changes(6)[1]["feedback"],disapproved["feedback"])
        self.assertEqual(changes(6)[1]["actor_evolution"][0]["actor"],"C")
        self.assertEqual(changes(6)[1]["actor_evolution"][0]["personal_changes"]["behavior"]["after"],2)
        self.assertEqual([p["behavior"] for p in frames[5]["personal"]],[0,0,0,0])
        self.assertEqual(SocietyObserver().refresh(journal),report)
        self.assertNotIn(words,json.dumps(report))
        candidate=next(p for p in experiments.discover_phenomena(journal)["candidates"]
            if p["kind"]=="norm_conduct_feedback" and p["tick"]==6
            and p["observation"]["report"]["message"]["sender"]=="C")
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(case["before"],frames[0])
        self.assertEqual(case["intermediate_frames"],frames[1:6])
        self.assertEqual(case,experiments.select_phenomenon(journals[6],**selection))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-norm-conduct-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[0].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        forged=journal.to_dict()
        statement=next(m for m in frames[1]["speech_acts"] if m["act"]=="statement")
        row=next(r for r in forged["records"] if r["kind"]=="speech_act.observed"
            and r["payload"]["act"]=="norm_followed")
        row["payload"]["reference_record_id"]=statement["speech_act_record_id"]
        with self.assertRaisesRegex(ValueError,"exact received norm proposal"):
            EventDataset.from_mapping(forged)
        self.assertIn("Norm conduct",render_society_html(report))


    def test_explicit_norm_alternatives_support_and_relationship_evolution(self):
        from sociolab import agent_society as society,agent_experiments as experiments,agent_llm as llm
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        actors="ABCDE"
        original="Share all tools during collective work."
        alternative="Let people reserve their own tools."
        journal=society.initialize_society("fictional-norm-alternatives",
            {a:{"behavior":0,"goal":"choose independently"} for a in actors},received_at=RECEIPT)
        observer=SocietyObserver()
        report=observer.refresh(journal)
        journals=[journal]
        bodies={}

        def institution(dataset,tick,context):
            return {"activity_type":"workshop","invited":list(actors),
                "capacity":5,"resource_budget":5,"resource_per_attendee":1}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            decision={"activity":view["opportunities"][0]["activity"],"behavior":view["behavior"],
                "goal":view["goal"],"collaborate_with":[],"withdraw_from":[],"messages":[],
                "trust_updates":{},"collective_proposal":None,"collective_responses":{},
                "collective_motion":None,"collective_votes":{}}
            def message(target,act,text,ref=None):
                decision["messages"].append({"target":target,"act":act,"text":text,"language":"en",
                    "topic":"workshop","reference_record_id":ref})
            def received(sender,act,text=None):
                return next(m["speech_act_record_id"] for m in view["messages"]
                    if m["target"]==actor and m["sender"]==sender and m["act"]==act
                    and (text is None or m["text"]==text))
            if tick==1 and actor=="A":
                message("B","norm_proposal",original)
                message("B","statement","The workshop is open.")
            if tick==1 and actor=="D":
                message("E","norm_proposal",original)
            if tick==2 and actor=="B":
                self.assertIn("norm_alternative",json.dumps(llm._personal_schema(view)))
                ref=received("A","norm_proposal")
                message("C","forward",original,ref)
                message("C","norm_alternative",alternative,ref)
            if tick==3 and actor=="B":
                message("A","endorse","I support sharing.",received("A","norm_proposal"))
                decision["collaborate_with"]=["C"]
            if tick==3 and actor=="C":
                parent=received("B","forward",original)
                other=received("B","norm_alternative")
                message("D","forward",original,parent)
                message("D","forward",alternative,other)
                message("B","endorse","I support sharing.",parent)
                message("B","disagree","I oppose reservations.",other)
                decision["collaborate_with"]=["B"]
            if tick==4 and actor=="C":
                message("B","endorse","I also support reservations.",received("B","norm_alternative"))
            if tick==4 and actor=="D":
                message("C","endorse","I support reservations.",received("C","forward",alternative))
                message("C","disagree","I oppose unrestricted sharing.",received("C","forward",original))
                decision["collaborate_with"]=["B"]
            if tick==4 and actor=="B":
                decision["collaborate_with"]=["D"]
                decision["trust_updates"]={"D":3}
            if tick==5 and actor=="C":
                message("B","disagree","I no longer support unrestricted sharing.",received("B","forward",original))
            if tick==5 and actor=="B":
                decision["withdraw_from"]=["D"]
                decision["trust_updates"]={"D":0}
            if tick==5 and actor=="D":
                message("C","norm_followed","I reserved my tools.",received("C","forward",alternative))
            return decision

        for tick in range(1,7):
            journal,audit,bodies=society.advance_society(journal,{"work":institution},
                {a:personal for a in actors},bodies=bodies,received_at=LATER)
            journals.append(journal)
            report=observer.refresh(journal)
            if tick==1:
                def invalid(view):
                    value=personal(view)
                    statement=next(m for m in view["messages"] if m["act"]=="statement")
                    value["messages"][-1]["reference_record_id"]=statement["speech_act_record_id"]
                    return value
                with self.assertRaisesRegex(ValueError,"exact received norm proposal"):
                    society.advance_society(journal,{"work":institution},
                        {a:invalid if a=="B" else personal for a in actors},bodies=bodies,received_at=LATER)
        journal,audit,bodies=society.advance_population(journal,arrivals={},departures=["D"],
            bodies=bodies,received_at=LATER)
        report=observer.refresh(journal)
        journals.append(journal)
        frames=report["frames"]
        def changes(tick):
            return frames[tick]["phenomena"]["transitions"]["norm_alternative_changes"]
        def pair(tick):
            return frames[tick]["phenomena"]["state"]["norm_alternatives"][0]
        self.assertEqual([len(changes(t)) for t in range(1,8)],[0,1,1,1,1,0,1])
        root=next(m for m in frames[1]["speech_acts"] if m["act"]=="norm_proposal" and m["sender"]=="A")
        other=next(m for m in frames[2]["speech_acts"] if m["act"]=="norm_alternative")
        self.assertEqual(pair(2)["original"]["record_id"],root["speech_act_record_id"])
        self.assertEqual(pair(2)["alternative"]["record_id"],other["speech_act_record_id"])
        self.assertEqual(pair(3)["support_groups"]["original_only"],["B","C"])
        self.assertEqual(pair(4)["support_groups"]["original_only"],["B"])
        self.assertEqual(pair(4)["support_groups"]["both"],["C"])
        self.assertEqual(pair(4)["support_groups"]["alternative_only"],["D"])
        self.assertEqual(pair(4)["support_groups"]["no_definite_endorsement"],["A","E"])
        self.assertTrue(any(e["layer"]=="cooperation" and e["source"]=="B" and e["target"]=="C"
            and e["source_group"]=="original_only" and e["target_group"]=="both" for e in pair(4)["connections"]))
        self.assertTrue(any(e["layer"]=="trust" and e["source"]=="B" and e["target"]=="D"
            for e in pair(4)["connections"]))
        self.assertEqual(pair(5)["support_groups"]["alternative_only"],["C","D"])
        actual=changes(5)[0]["relationship_changes"]
        self.assertEqual([(r["layer"],r["source"],r["target"],r["after"]) for r in actual],
            [("cooperation","B","D",None),("trust","B","D",None)])
        self.assertTrue(all(r["evidence_record_ids"] for r in actual))
        self.assertEqual(changes(5)[0]["position_changes"][0]["actor"],"C")
        self.assertEqual(frames[5]["phenomena"]["transitions"]["norm_conduct_feedback"][0]["report"]["norm"]["record_id"],
            other["speech_act_record_id"])
        self.assertEqual(pair(5),pair(6))
        self.assertEqual(changes(7)[0]["population_departures"],["D"])
        self.assertEqual(changes(7)[0]["relationship_changes"],[])
        self.assertEqual(pair(7)["support_groups"]["alternative_only"],["C"])
        self.assertEqual(SocietyObserver().refresh(journal),report)
        self.assertNotIn(original,json.dumps(report))
        self.assertNotIn(alternative,json.dumps(report))
        candidate=next(p for p in experiments.discover_phenomena(journal)["candidates"]
            if p["kind"]=="norm_alternative_changes" and p["tick"]==5)
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(case["before"],frames[0])
        self.assertEqual(case["intermediate_frames"],frames[1:5])
        self.assertEqual(case,experiments.select_phenomenon(journals[5],**selection))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-norm-alternative-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[0].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        forged=journal.to_dict()
        statement=next(m for m in frames[1]["speech_acts"] if m["act"]=="statement")
        row=next(r for r in forged["records"] if r["kind"]=="speech_act.observed"
            and r["payload"]["act"]=="norm_alternative")
        row["payload"]["reference_record_id"]=statement["speech_act_record_id"]
        with self.assertRaisesRegex(ValueError,"exact received norm proposal"):
            EventDataset.from_mapping(forged)
        html=render_society_html(report)
        self.assertIn("Explicit norm alternatives",html)
        self.assertIn("Norm alternative evolution",html)
        original_study=_expressed_pair_trajectories(frames,root["speech_act_record_id"])
        alternative_study=_expressed_pair_trajectories(frames,other["speech_act_record_id"])
        original_pairs={tuple(row["actors"]):row["steps"] for row in original_study["pairs"]}
        bc=original_pairs["B","C"]
        bd=original_pairs["B","D"]
        self.assertEqual(bc[3]["comparison"],"same_definite_expression")
        self.assertEqual(bc[5]["comparison"],"opposed_definite_expressions")
        self.assertTrue(bc[3]["relationships"]["cooperation"])
        self.assertEqual(bc[3]["relationships"]["cooperation"],bc[5]["relationships"]["cooperation"])
        self.assertEqual(bd[4]["comparison"],"opposed_definite_expressions")
        self.assertTrue(bd[4]["relationships"]["cooperation"])
        self.assertTrue(bd[4]["relationships"]["trust"])
        self.assertEqual(bd[5]["comparison"],"opposed_definite_expressions")
        self.assertEqual(bd[5]["relationships"],{"cooperation":[],"trust":[]})
        self.assertEqual(len(bd[5]["transition_indices"]["relationship_changes"]),2)
        self.assertEqual(bd[7]["comparison"],"outside_population")
        group_steps=original_study["group_steps"]
        self.assertEqual(group_steps[0]["transition_indices"],{})
        self.assertIsNone(group_steps[0]["society_positions"])
        def component(tick,members):
            return next(row for row in group_steps[tick]["cooperation_components"] if row["members"]==members)
        self.assertEqual(component(3,["B","C"])["positions"]["endorse"],["B","C"])
        joined=component(4,["B","C","D"])
        self.assertEqual(joined["positions"]["endorse"],["B","C"])
        self.assertEqual(joined["positions"]["disagree"],["D"])
        self.assertEqual(component(5,["B","C"])["positions"]["endorse"],["B"])
        self.assertEqual(component(5,["B","C"])["positions"]["disagree"],["C"])
        self.assertEqual(component(5,["D"])["positions"]["disagree"],["D"])
        self.assertTrue(group_steps[4]["transition_indices"]["component_merges"])
        self.assertTrue(group_steps[5]["transition_indices"]["component_splits"])
        self.assertEqual(group_steps[5]["organizations"],[])
        delivery=next(r for r in group_steps[4]["delivered_interactions"]
            if r["source"]=="D" and r["target"]=="C" and r["act"]=="disagree")
        self.assertFalse(delivery["prior_context"]["same_component"])
        self.assertTrue(delivery["committed_context"]["same_component"])
        self.assertEqual(delivery["committed_context"]["position_comparison"],"opposed_definite_expressions")
        bd=[r for r in group_steps[4]["personal_boundary_edges"]
            if {r["edge"]["source"],r["edge"]["target"]}=={"B","D"}]
        self.assertEqual({row["layer"] for row in bd},{"cooperation","trust"})
        self.assertTrue(all(row["context"]["position_comparison"]=="opposed_definite_expressions" for row in bd))
        self.assertFalse(any({row["edge"]["source"],row["edge"]["target"]}=={"B","D"}
            for row in group_steps[5]["personal_boundary_edges"]))
        study={"actual_model_inference":False,"journal_hash":journal.content_hash,
            "original":original_study,"alternative":alternative_study,"selected_case_hash":case["case_hash"]}
        print("AGENT_NORM_EXPRESSION_RELATIONSHIP_JSON="+json.dumps(study,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            Path(output_dir).mkdir(parents=True,exist_ok=True)
            (Path(output_dir)/"norm-expression-relationships.json").write_text(
                json.dumps(study,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")


    def test_expressed_information_stances_restatement_and_revision(self):
        from sociolab import agent_llm as llm,agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash

        actors="ABCD"
        text="Consider a shared reading session."
        new_text="A shorter session might suit more people."
        def message(target,words,act,reference=None):
            return {"target":target,"text":words,"language":"en","topic":"reading",
                "act":act,"reference_record_id":reference}
        def idle(view):
            return {"activity":None,"behavior":view["behavior"],"goal":view["goal"],
                "collaborate_with":[],"withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}

        def personal(view,schema):
            actor,tick=view["actor"],view["tick"]
            value=idle(view)
            if view["opportunities"]:
                value["activity"]=view["opportunities"][0]["activity"]
            if tick==1 and actor=="A":
                value["messages"]=[message("B",text,"statement")]
            elif actor=="B" and tick in (2,4,5,7,8):
                original=next(m for m in view["messages"] if m["target"]=="B" and m["sender"]=="A")
                key=original["speech_act_record_id"]
                self.assertIn(key,json.dumps(schema))
                if tick==2:
                    value["messages"]=[message("A","I support this idea.","endorse",key),
                        message("C",original["text"],"forward",key),
                        message("D","I disagree.","disagree",key)]
                    value["collective_proposal"]={"name":"reading circle",
                        "charter":"Voluntary discussion without a required opinion","invitees":["C"]}
                elif tick in (4,7):
                    value["messages"]=[message("A","I disagree now.","disagree",key)]
                elif tick==8:
                    value["messages"]=[message("A","I support it again.","endorse",key)]
                else:
                    value["messages"]=[message("A","I support part of this.","endorse",key),
                        message("A","I am not sure.","uncertain",key),
                        message("A","I dispute the other part.","disagree",key)]
            elif actor=="C" and tick in (3,5):
                original=next(m for m in view["messages"] if m["target"]=="C" and m["act"]=="forward")
                key=original["speech_act_record_id"]
                self.assertIn(key,json.dumps(schema))
                value["messages"]=[message("B","I prefer a different plan.","disagree",key)]
                if tick==3:
                    value["messages"].append(message("D",new_text,"restate",key))
                    value["trust_updates"]={"B":1}
                    proposal=next(g for g in view["collectives"] if "accept" in g["allowed_responses"])
                    value["collective_responses"]={proposal["proposal_record_id"]:"accept"}
            elif actor=="D" and tick in (4,5):
                original=next(m for m in view["messages"] if m["target"]=="D" and m["act"]=="restate")
                key=original["speech_act_record_id"]
                self.assertIn(key,json.dumps(schema))
                if tick==4:
                    value["messages"]=[message("C","I support this shorter plan.","endorse",key)]
                    value["behavior"]=1
                else:
                    value["messages"]=[message("A",original["text"],"forward",key)]
            return value

        class Provider:
            identity={"scope":"DETERMINISTIC_EXPRESSED_STANCE_FIXTURE_NOT_MODEL_INFERENCE"}

            def decide(self,role,subject,tick,context,schema):
                if role=="social":
                    invited={1:"AB",2:"BCD",3:"CD",4:"",5:"AD",6:"",7:"",8:""}[tick]
                    value={"opportunity":None if not invited else {"activity_type":"reading",
                        "invitation":{"first":invited[0],"additional":{a:a in invited[1:]
                            for a in actors if a!=invited[0]}},
                        "capacity":2,"resource_budget":2,"resource_per_attendee":1}}
                elif role=="personal":
                    value=personal(context["perception"],schema)
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        config={"schema":llm.CONFIG,"run_id":"fictional-information-stances","rounds":9,
            "memory_ticks":9,"memory_recall":{"max_items":0,"max_bytes":0},
            "organization_advisor":False,"environment":{"mode":"scheduled","agenda":[None]*9},
            "population":{"mode":"scheduled","schedule":{"9":{"arrivals":{},"departures":["B"]}}},
            "personal_agents":{a:{"behavior":0,"goal":"choose independently","persona":"fictional participant"} for a in actors},
            "social_agents":{"reading":{"charter":"voluntary contact","resource_limit":2,"capacity_limit":2}}}
        prefixes=[]
        journal,evidence=llm.run_local_society(config,Provider(),received_at=LATER,
            publish=lambda j,d:prefixes.append(j))
        report=SocietyObserver().refresh(journal)
        frames=report["frames"]
        root=frames[1]["speech_acts"][0]["speech_act_record_id"]
        relay=next(m for m in frames[2]["speech_acts"] if m["act"]=="forward")
        restated=next(m for m in frames[3]["speech_acts"] if m["act"]=="restate")
        changed=lambda tick:frames[tick]["phenomena"]["transitions"]["information_stance_changes"]
        state=lambda tick:frames[tick]["phenomena"]["state"]["expressed_information_stances"]
        self.assertEqual(state(1),[])
        self.assertEqual(len(changed(2)),1)
        self.assertIsNone(changed(2)[0]["before"])
        self.assertEqual(changed(2)[0]["after"]["stances"],["endorse"])
        self.assertEqual(changed(2)[0]["information_record_id"],root)
        self.assertEqual([p["behavior"] for p in frames[2]["personal"]],[0,0,0,0])
        blocked=evidence["rounds"][1]["decision_audit"]["blocked_messages"]
        self.assertEqual([(m["target"],m["act"]) for m in blocked],[("D","disagree")])
        self.assertEqual([(r["actor"],r["stances"]) for r in state(2)],[("B",["endorse"])])
        c=changed(3)[0]
        self.assertEqual(c["actor"],"C")
        self.assertEqual(c["information_record_id"],root)
        self.assertEqual(c["after"]["stances"],["disagree"])
        self.assertEqual(c["after"]["expressions"][0]["reference_record_id"],relay["speech_act_record_id"])
        reformulations=frames[3]["phenomena"]["transitions"]["information_restatements"]
        self.assertEqual(len(reformulations),1)
        self.assertEqual(reformulations[0]["source_information_record_id"],root)
        self.assertEqual(reformulations[0]["speech_act_record_id"],restated["speech_act_record_id"])
        self.assertNotEqual(reformulations[0]["content_hash"],reformulations[0]["source_content_hash"])
        step=next(s for s in frames[3]["phenomena"]["transitions"]["actor_evolution"] if s["actor"]=="C")
        self.assertEqual(step["dimensions"],["behavior","relationships","organization"])
        self.assertEqual(step["personal_changes"],{})
        self.assertEqual(step["stance_changes"],[c])
        self.assertEqual([(r["source"],r["target"],r["after"]) for r in step["relationship_changes"]],
            [("C","B",1)])
        self.assertEqual([(r["actor"],r["after"]["stances"]) for r in changed(4)],
            [("B",["disagree"]),("D",["endorse"])])
        self.assertEqual(changed(4)[0]["before"]["stances"],["endorse"])
        self.assertEqual(changed(4)[1]["information_record_id"],restated["speech_act_record_id"])
        self.assertEqual(len(changed(5)),1)
        self.assertEqual(changed(5)[0]["actor"],"B")
        self.assertEqual(changed(5)[0]["after"]["stances"],["disagree","endorse","uncertain"])
        self.assertEqual(len(changed(5)[0]["after"]["expressions"]),3)
        self.assertEqual(next(r for r in state(5) if r["actor"]=="C")["tick"],5)
        self.assertEqual(changed(6),[])
        self.assertEqual(state(6),state(5))
        self.assertFalse(any(r["actor"]=="A" for r in state(6)))
        self.assertEqual(frames[5]["phenomena"]["transitions"]["information_relays"][0]["root_speech_act_record_id"],
            restated["speech_act_record_id"])
        self.assertTrue(all(not f["graphs"]["relation"]["edges"] and not f["graphs"]["conflict"]["edges"] for f in frames))
        self.assertEqual([p["behavior"] for p in frames[6]["personal"]],[0,0,0,1])
        self.assertEqual([p["actor"] for p in frames[9]["personal"]],["A","C","D"])
        self.assertEqual([p["behavior"] for p in frames[9]["personal"]],[0,0,1])
        self.assertNotIn(text,json.dumps(report))
        self.assertNotIn(new_text,json.dumps(report))
        self.assertEqual(SocietyObserver().refresh(EventDataset.from_mapping(journal.to_dict())),report)

        # Root-specific reception and expression partitions keep silence,
        # uncertain/mixed expressions and non-reception distinct.
        profiles=lambda tick:frames[tick]["phenomena"]["state"]["information_profiles"]
        def profile(tick,identity=root):
            return next(p for p in profiles(tick) if p["information_record_id"]==identity)
        def scope(tick,organization=None,identity=root):
            return next(s for s in profile(tick,identity)["scopes"] if s["organization"]==organization)
        group=next(g["proposal_record_id"] for g in frames[3]["collectives"] if g["name"]=="reading circle")
        self.assertEqual(profiles(1),[])
        self.assertEqual(profile(2)["receptions"],[
            {"actor":"B","tick":1,"speech_act_record_id":root},
            {"actor":"C","tick":2,"speech_act_record_id":relay["speech_act_record_id"]}])
        self.assertEqual(scope(2)["groups"],{"endorse":["B"],"disagree":[],"uncertain":[],
            "mixed":[],"received_without_expression":["C"],"no_observed_receipt":["A","D"]})
        self.assertIsNone(scope(2)["shared_expressed_stance"])
        self.assertEqual(scope(3,group)["members"],["B","C"])
        self.assertEqual(scope(3,group)["groups"]["endorse"],["B"])
        self.assertEqual(scope(3,group)["groups"]["disagree"],["C"])
        self.assertIsNone(scope(3,group)["unanimous_expressed_stance"])
        self.assertEqual(scope(4,group)["unanimous_expressed_stance"],"disagree")
        self.assertEqual(scope(4)["shared_expressed_stance"],"disagree")
        self.assertIsNone(scope(4)["unanimous_expressed_stance"])
        self.assertEqual(scope(5,group)["groups"]["mixed"],["B"])
        self.assertIsNone(scope(5,group)["unanimous_expressed_stance"])
        self.assertEqual(profiles(6),profiles(5))
        self.assertEqual(scope(5,identity=restated["speech_act_record_id"])["groups"]["received_without_expression"],["A"])
        self.assertEqual(scope(5,identity=restated["speech_act_record_id"])["groups"]["endorse"],["D"])
        self.assertEqual(scope(7,group)["unanimous_expressed_stance"],"disagree")
        self.assertIsNone(scope(8,group)["unanimous_expressed_stance"])
        changes=lambda tick:frames[tick]["phenomena"]["transitions"]["information_group_changes"]
        def group_change(tick,organization=None):
            return next(c for c in changes(tick) if c["information_record_id"]==root
                and c["organization"]==organization)
        self.assertEqual(group_change(4,group)["converged_pairs"],[["B","C"]])
        self.assertEqual(group_change(4,group)["members_added"],[])
        self.assertEqual(group_change(4,group)["members_removed"],[])
        self.assertEqual(group_change(8,group)["diverged_pairs"],[["B","C"]])
        self.assertEqual(changes(6),[])
        self.assertEqual(group_change(9)["members_removed"],["B"])
        self.assertEqual(group_change(9)["converged_pairs"],[])
        self.assertEqual(group_change(9)["diverged_pairs"],[])
        self.assertIsNone(group_change(9,group)["after"])
        self.assertEqual(group_change(9,group)["members_removed"],["B","C"])
        self.assertEqual(scope(9)["groups"]["disagree"],["C"])
        self.assertIsNone(scope(9)["shared_expressed_stance"])
        self.assertTrue(all(set(s["members"])==set().union(*map(set,s["groups"].values()))
            and sum(map(len,s["groups"].values()))==len(s["members"])
            for tick in range(10) for p in profiles(tick) for s in p["scopes"]))
        group_candidate=next(p for p in experiments.discover_phenomena(journal)["candidates"]
            if p["kind"]=="information_group_changes" and p["tick"]==4
            and p["observation"]["organization"]==group)
        group_selector={k:group_candidate[k] for k in ("tick","kind","index","anchor")}
        group_case=experiments.select_phenomenon(journal,**group_selector)
        self.assertEqual(group_case["observation"],group_change(4,group))
        self.assertEqual(group_case,experiments.select_phenomenon(prefixes[4],**group_selector))
        self.assertFalse(group_case["causal_effect_identified"])

        candidate=next(p for p in experiments.discover_phenomena(journal)["candidates"]
            if p["kind"]=="information_stance_changes" and p["tick"]==4 and p["observation"]["actor"]=="B")
        selector={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selector)
        self.assertEqual(case["observation"],changed(4)[0])
        self.assertEqual(case,experiments.select_phenomenon(prefixes[4],**selector))
        html=render_society_html(report)
        self.assertIn("Expressed stance change:",html)
        self.assertIn("Information restatement",html)
        self.assertIn("Latest delivered stance:",html)
        self.assertIn('id="information-profiles"',html)
        self.assertIn("Group expression change",html)

        # Same content or topic is not sufficient to claim reception.
        forged=journal.to_dict()
        row=next(r for r in forged["records"] if r["kind"]=="speech_act.observed" and r["payload"]["act"]=="restate")
        row["payload"]["reference_record_id"]=root
        with self.assertRaisesRegex(ValueError,"exact received message"):
            EventDataset.from_mapping(forged)
        prior_bodies={r["payload"]["content_hash"]:evidence["bodies"][r["payload"]["content_hash"]]
            for r in prefixes[1].records if r["kind"]=="content.observed"}
        def institution(dataset,tick,context):
            return {"activity_type":"reading","invited":["B","C"],"capacity":2,
                "resource_budget":2,"resource_per_attendee":1}
        def invalid_restate(view):
            value=idle(view)
            value["activity"]=view["opportunities"][0]["activity"]
            value["messages"]=[message("C",text,"restate",root)]
            return value
        with self.assertRaisesRegex(ValueError,"newly expressed content"):
            society.advance_society(prefixes[1],{"reading":institution},
                {a:invalid_restate if a=="B" else idle for a in actors},
                bodies=prior_bodies,received_at=LATER)
        def unauthorized(view):
            value=idle(view)
            value["activity"]=view["opportunities"][0]["activity"]
            value["messages"]=[message("B","I endorse this.","endorse",root)]
            return value
        with self.assertRaisesRegex(ValueError,"received prior message"):
            society.advance_society(prefixes[1],{"reading":institution},
                {a:unauthorized if a=="C" else idle for a in actors},
                bodies=prior_bodies,received_at=LATER)
        pair_study=_expressed_pair_trajectories(frames,root)
        bc=next(r["steps"] for r in pair_study["pairs"] if r["actors"]==["B","C"])
        self.assertEqual([bc[t]["comparison"] for t in (3,4,5,7,8,9)],
            ["opposed_definite_expressions","same_definite_expression","not_both_definite",
             "same_definite_expression","opposed_definite_expressions","outside_population"])
        self.assertEqual(len(bc[4]["transition_indices"]["information_group_changes"]),2)
        self.assertEqual(len(bc[8]["transition_indices"]["information_group_changes"]),2)
        self.assertTrue(all(not row["relationships"]["cooperation"] for row in bc))
        self.assertEqual(bc[3]["relationships"]["trust"],bc[8]["relationships"]["trust"])
        self.assertTrue(bc[3]["relationships"]["trust"])
        group_steps=pair_study["group_steps"]
        self.assertEqual(group_steps[0]["transition_indices"],{})
        def formed_scope(tick):
            row,=group_steps[tick]["organizations"]
            self.assertEqual(row["organization"],group)
            self.assertEqual(row["members"],["B","C"])
            self.assertEqual(row["observed_expression_scope"],scope(tick,group))
            self.assertEqual(sorted(c["members"] for c in row["component_memberships"]),[["B"],["C"]])
            return row
        self.assertEqual(formed_scope(3)["positions"]["endorse"],["B"])
        self.assertEqual(formed_scope(4)["positions"]["disagree"],["B","C"])
        self.assertEqual(formed_scope(5)["positions"]["mixed"],["B"])
        self.assertEqual(formed_scope(8)["positions"]["endorse"],["B"])
        self.assertEqual(group_steps[9]["organizations"],[])
        self.assertEqual(group_steps[9]["society_positions"]["disagree"],["C"])
        self.assertTrue(group_steps[9]["transition_indices"]["organization_status_changes"])
        self.assertEqual(group_steps[0]["delivered_interactions"],[])
        forwarded=next(r for r in group_steps[2]["delivered_interactions"]
            if r["speech_act_record_id"]==relay["speech_act_record_id"])
        self.assertFalse(forwarded["prior_context"]["same_component"])
        self.assertFalse(forwarded["committed_context"]["same_component"])
        self.assertFalse(any(r["target"]=="D" and r["act"]=="disagree"
            for r in group_steps[2]["delivered_interactions"]))
        admitted=next(r for r in group_steps[3]["delivered_interactions"]
            if r["source"]=="C" and r["target"]=="B" and r["act"]=="disagree")
        self.assertEqual(admitted["prior_context"]["shared_organizations"],[])
        self.assertEqual(admitted["committed_context"]["shared_organizations"],[group])
        self.assertFalse(admitted["committed_context"]["same_component"])
        repeated=next(r for r in group_steps[5]["delivered_interactions"]
            if r["source"]=="C" and r["target"]=="B" and r["act"]=="disagree")
        self.assertEqual(repeated["prior_context"]["source_position"],"disagree")
        self.assertEqual(repeated["committed_context"]["source_position"],"disagree")
        self.assertFalse(any(r["actor"]=="C" for r in changed(5)))
        self.assertEqual(group_steps[6]["delivered_interactions"],[])
        study={"actual_model_inference":False,"journal_hash":journal.content_hash,
            "original":pair_study,"restated":_expressed_pair_trajectories(frames,restated["speech_act_record_id"]),
            "group_case_hash":group_case["case_hash"],"stance_case_hash":case["case_hash"]}
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            Path(output_dir).mkdir(parents=True,exist_ok=True)
            (Path(output_dir)/"information-expression-relationships.json").write_text(
                json.dumps(study,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print("AGENT_INFORMATION_STANCE_JSON="+json.dumps({"actual_model_inference":False,
            "pair_trajectories":study,
            "original_information":root,"restated_information":restated["speech_act_record_id"],
            "stance_changes":[{"tick":tick,"changes":changed(tick)} for tick in range(1,10)],
            "group_changes":[{"tick":tick,"changes":changes(tick)} for tick in range(1,10)],
            "final_stances":state(9),"final_behavior":[p["behavior"] for p in frames[-1]["personal"]],
            "journal_hash":journal.content_hash},sort_keys=True),flush=True)


    def test_dialogue_trust_and_conflict_are_independent_observations(self):
        from sociolab import agent_society as society, agent_observer as observation
        from sociolab.agent_observer_html import render_society_html
        actors=("A","B","C")
        journal=society.initialize_society("fictional-dialogue",
            {a:{"behavior":0,"goal":"explore cooperation"} for a in actors},received_at=RECEIPT)
        bodies={}
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]
        def institution(dataset,tick,context):
            if tick not in (1,4):
                return None
            return {"activity_type":"discussion","invited":list(actors),"capacity":2,
                "resource_budget":4,"resource_per_attendee":2}
        def message(target,text,topic,act,reference_record_id=None):
            return {"target":target,"text":text,"language":"en","topic":topic,"act":act,"reference_record_id":reference_record_id}
        def policy(view):
            actor,tick=view["actor"],view["tick"]
            chosen=view["opportunities"][0]["activity"] if view["opportunities"] else None
            result={"activity":chosen,"behavior":view["behavior"],"goal":view["goal"],
                "collaborate_with":[],"withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor=="A":
                result["messages"]=[message("B","Build a shared tool?","tool","proposal"),
                    message("B","Meet every morning?","schedule","proposal"),
                    message("C","Join the discussion?","tool","proposal")]
                result["trust_updates"]={"B":2,"C":4}
            elif tick==2 and actor=="B":
                self.assertEqual(view["neighbors"],[])
                self.assertEqual(view["contacts"],["A"])
                proposals={m["topic"]:m for m in view["messages"] if m["act"]=="proposal"}
                result["messages"]=[message("A","Build a smaller tool first.","tool","counterproposal",
                        proposals["tool"]["speech_act_record_id"]),
                    message("A","I decline the daily meeting.","schedule","reject",
                        proposals["schedule"]["speech_act_record_id"])]
                result["trust_updates"]={"A":3}
            elif tick==3 and actor=="A":
                self.assertEqual(view["trust"],{"B":2})
                proposal=next(m for m in view["messages"] if m["act"]=="counterproposal")
                result["messages"]=[message("B","Agreed on the smaller tool.","tool","accept",
                    proposal["speech_act_record_id"])]
                result["trust_updates"]={"B":4}
            elif tick==3 and actor=="B":
                self.assertEqual(view["trust"],{"A":3})
                result["messages"]=[message("A","I dispute the earlier schedule.","schedule","conflict")]
                result["trust_updates"]={"A":0}
            elif tick==4 and actor in ("A","B"):
                result["collaborate_with"]=["B" if actor=="A" else "A"]
            return result
        policies={a:policy for a in actors}
        for tick in range(1,5):
            journal,audit,bodies=society.advance_society(journal,{"discussion":institution},policies,
                bodies=bodies,received_at=LATER)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            if tick==1:
                # A syntactically valid response by B cannot reference an
                # unknown proposal; reject before committing the next tick.
                def forged(view):
                    decision=policy(view)
                    decision["messages"][0]["reference_record_id"]="agent:0:0"
                    return decision
                before=journal.content_hash
                with self.assertRaisesRegex(ValueError,"received prior proposal"):
                    society.advance_society(journal,{"discussion":institution},{**policies,"B":forged},
                        bodies=bodies,received_at=LATER)
                self.assertEqual(journal.content_hash,before)
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0,0,0,0,1])
        self.assertEqual([len(f["graphs"]["trust"]["edges"]) for f in frames],[0,1,2,1,1])
        self.assertEqual([len(f["graphs"]["conflict"]["edges"]) for f in frames],[0,0,0,1,0])
        self.assertEqual([[m["act"] for m in f["speech_acts"]] for f in frames],
            [[],["proposal","proposal"],["counterproposal","reject"],["accept","conflict"],[]])
        self.assertEqual(audits[0]["blocked_messages"][0]["target"],"C")
        self.assertEqual(audits[0]["blocked_trust_updates"],[
            {"source":"A","target":"C","strength":4,"reason":"NO_REALIZED_CONTACT"}])
        self.assertEqual(len(frames[3]["trust_changes"]["removed"]),1)
        self.assertEqual(len(frames[3]["trust_changes"]["reweighted"]),1)
        self.assertEqual([(e["source"],e["target"],e["strength"]) for e in frames[4]["graphs"]["trust"]["edges"]],
            [("A","B",4)])
        self.assertNotIn("Join the discussion?",bodies.values())
        self.assertNotIn("Build a shared tool?",json.dumps(report,ensure_ascii=False))
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        altered=journal.to_dict()
        reply=next(r for r in altered["records"] if r["kind"]=="speech_act.observed" and r["payload"]["act"]=="accept")
        reply["payload"]["reference_record_id"]=frames[1]["speech_acts"][0]["speech_act_record_id"]
        with self.assertRaisesRegex(ValueError,"reverse the proposal endpoints"):
            EventDataset.from_mapping(altered)
        html=render_society_html(report)
        self.assertIn("Dialogue and negotiation",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE","actual_model_inference":False,
            "ticks":[f["tick"] for f in frames],
            "cooperation_edges":[len(f["graphs"]["relation"]["edges"]) for f in frames],
            "trust_edges":[len(f["graphs"]["trust"]["edges"]) for f in frames],
            "conflict_edges":[len(f["graphs"]["conflict"]["edges"]) for f in frames],
            "speech_acts":[[m["act"] for m in f["speech_acts"]] for f in frames],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_DIALOGUE_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"dialogue"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")



    def test_informal_cooperation_circle_structural_lifecycle(self):
        from itertools import combinations
        from sociolab import agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        actors="ABCDEFGH"
        journal=society.initialize_society("fictional-cooperation-circles",
            {a:{"behavior":0,"goal":"voluntary cooperation"} for a in actors},received_at=RECEIPT)
        bodies={}
        observer=SocietyObserver()
        report=observer.refresh(journal)
        journals=[journal]
        def clique(members):
            return set(combinations(sorted(members),2))
        initial=clique("ABCD")|clique("EFGH")|{("D","E")}
        rearranged=clique("ABEF")|clique("CDGH")|{("D","E")}
        rewired=rearranged-{("A","B")}
        departed={edge for edge in rewired if "A" not in edge}
        overlapping=departed|{("B","D")}
        targets={1:initial,2:initial,3:initial|{("C","F")},4:initial,
            5:rearranged,6:rewired,8:overlapping,
            9:overlapping-{("B","D"),("B","E"),("B","F")},10:set(),11:clique("CDGH"),12:clique("CDGH")}

        for tick in range(1,13):
            active=sorted(p["actor"] for p in report["frames"][-1]["personal"])
            if tick==7:
                journal,audit,bodies=society.advance_population(journal,arrivals={},departures=["A"],
                    bodies=bodies,received_at=LATER)
            else:
                def institution(dataset,tick,context):
                    return {"activity_type":"shared work","invited":active,
                        "capacity":len(active),"resource_budget":len(active),"resource_per_attendee":1}
                def personal(view):
                    actor=view["actor"]
                    desired={other for edge in targets[tick] if actor in edge for other in edge if other!=actor}
                    return {"activity":view["opportunities"][0]["activity"],
                        "behavior":view["behavior"],"goal":view["goal"],
                        "collaborate_with":sorted(desired),"withdraw_from":sorted(set(view["neighbors"])-desired),
                        "messages":[],"trust_updates":{},"collective_proposal":None,
                        "collective_responses":{},"collective_motion":None,"collective_votes":{}}
                journal,audit,bodies=society.advance_society(journal,{"work":institution},
                    {a:personal for a in active},bodies=bodies,received_at=LATER)
            journals.append(journal)
            report=observer.refresh(journal)

        frames=report["frames"]
        def circles(tick):
            return frames[tick]["phenomena"]["state"]["cooperation_circles"]
        def rosters(tick):
            return ["".join(c["members"]) for c in circles(tick)]
        def changes(tick):
            return frames[tick]["phenomena"]["transitions"]["cooperation_circle_changes"]
        self.assertEqual([rosters(t) for t in range(10)],[[],["ABCD","EFGH"],["ABCD","EFGH"],
            ["ABCDEFGH"],["ABCD","EFGH"],["ABEF","CDGH"],["ABEF","CDGH"],
            ["BEF","CDGH"],["BDEF","CDGH"],["CDGH"]])
        self.assertEqual([c["kind"] for c in changes(1)],["formed","formed"])
        self.assertEqual(changes(2),[])
        self.assertEqual([c["same_roster_since_tick"] for c in circles(2)],[1,1])
        self.assertEqual([c["kind"] for t in range(3,10) for c in changes(t)],
            ["merged","split","reorganized","rewired","membership_changed","membership_changed","disappeared"])
        self.assertEqual(frames[1]["phenomena"]["state"]["components"],[list(actors)])
        self.assertEqual(len(changes(5)[0]["overlaps"]),4)
        self.assertTrue(all(len(o["shared_members"])==2 for o in changes(5)[0]["overlaps"]))
        self.assertEqual(circles(6)[0]["same_roster_since_tick"],5)
        self.assertEqual(len(circles(6)[0]["ties"]),5)
        self.assertEqual(changes(7)[0]["population_departures"],["A"])
        self.assertEqual(set(circles(8)[0]["members"])&set(circles(8)[1]["members"]),{"D"})
        self.assertEqual(circles(9)[0]["same_roster_since_tick"],5)
        self.assertTrue(all(not frame["organization_network"]["nodes"] for frame in frames))
        self.assertEqual(SocietyObserver().refresh(journal),report)
        candidate=next(c for c in experiments.discover_phenomena(journal)["candidates"]
            if c["tick"]==5 and c["kind"]=="cooperation_circle_changes")
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(experiments.select_phenomenon(journals[5],**selection),case)
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-circle-reorganization-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[4].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        selector={"tick":12,"kind":"structure_sequence","index":0,
            "anchor":frames[12]["journal_hash"],"start_tick":0}
        trajectory=experiments.select_phenomenon(journal,**selector)
        trace=trajectory["observation"]
        steps={s["tick"]:s for s in trace["steps"]}
        self.assertEqual(trace["seed"]["tick"],1)
        self.assertEqual(steps[1]["tracked_members"],list("ABCD"))
        self.assertEqual(steps[2]["phase"],"unchanged")
        self.assertEqual(steps[3]["structural_change_kinds"],["merged"])
        self.assertEqual(steps[3]["tracked_members"],list(actors))
        self.assertEqual(steps[4]["structural_change_kinds"],["split"])
        self.assertEqual(steps[5]["structural_change_kinds"],["reorganized"])
        self.assertEqual(steps[6]["structural_change_kinds"],["rewired"])
        self.assertEqual(steps[7]["population_departures"],["A"])
        self.assertEqual(steps[9]["tracked_members"],list("CDGH"))
        self.assertEqual(trace["disappearance"],{"tick":10,"anchor":frames[10]["journal_hash"]})
        self.assertEqual(steps[10]["phase"],"disappeared")
        self.assertEqual(rosters(11),["CDGH"])
        self.assertEqual(steps[11]["phase"],"after_disappearance")
        self.assertEqual(steps[11]["structures"],[])
        self.assertEqual(steps[12]["transition_indices"]["cooperation_circle_changes"],[])
        clipped={**selector,"tick":9,"anchor":frames[9]["journal_hash"]}
        self.assertEqual(experiments.select_phenomenon(journal,**clipped),
            experiments.select_phenomenon(journals[9],**clipped))
        with self.assertRaisesRegex(ValueError,"nonempty structural seed"):
            experiments.select_phenomenon(journal,**{**selector,"index":9999})
        html=render_society_html(report)
        self.assertIn("Cooperation circle",html)
        self.assertIn("--kind structure_sequence",html)

    def test_organization_formation_context_and_preproposal_experiment(self):
        from sociolab import agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        actors="ABCDE"
        journal=society.initialize_society("fictional-organization-formation-context",
            {a:{"behavior":0,"goal":"explore cooperation"} for a in actors},received_at=RECEIPT)
        bodies={}
        observer=SocietyObserver()
        journals=[journal]
        report=observer.refresh(journal)
        def institution(dataset,tick,context):
            return {"activity_type":"shared work","invited":list(actors),
                "capacity":5,"resource_budget":5,"resource_per_attendee":1}
        def personal(view):
            actor,tick=view["actor"],view["tick"]
            neighbors=set("ABC")-{actor} if actor in "ABC" else set()
            if tick>=3:
                if actor=="B":
                    neighbors.discard("C")
                elif actor=="C":
                    neighbors.discard("B")
            value={"activity":view["opportunities"][0]["activity"],
                "behavior":view["behavior"],"goal":view["goal"],
                "collaborate_with":sorted(neighbors),"withdraw_from":sorted(set(view["neighbors"])-neighbors),
                "messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==2 and actor=="A":
                value["collective_proposal"]={"name":"studio","charter":"Voluntary shared work","invitees":["B","C"]}
            if tick==2 and actor=="D":
                value["collective_proposal"]={"name":"pair","charter":"Independent cooperation agreement","invitees":["E"]}
            if tick==2 and actor=="C":
                value["goal"]="consider a studio"
            if (tick,actor) in ((3,"B"),(3,"E"),(4,"C")):
                group=next(g for g in view["collectives"] if "accept" in g["allowed_responses"])
                value["collective_responses"]={group["proposal_record_id"]:"accept"}
                if actor=="B":
                    value["goal"]="join voluntarily"
            return value
        policies={a:personal for a in actors}
        for tick in range(1,6):
            journal,audit,bodies=society.advance_society(journal,{"work":institution},policies,
                bodies=bodies,received_at=LATER)
            journals.append(journal)
            report=observer.refresh(journal)
        frames=report["frames"]
        formations=lambda t:frames[t]["phenomena"]["transitions"]["organization_formations"]
        self.assertEqual([len(formations(t)) for t in range(1,6)],[0,0,1,1,0])
        pair=formations(3)[0]
        studio=formations(4)[0]
        self.assertEqual(pair["founders"],["D","E"])
        self.assertEqual(pair["before_proposal"]["circles"],[])
        self.assertEqual(pair["before_proposal"]["founder_ties"],[])
        self.assertEqual(studio["founders"],["A","B","C"])
        self.assertEqual((studio["proposal_tick"],studio["formation_tick"]),(2,4))
        context=studio["before_proposal"]
        self.assertEqual(context["anchor"],frames[1]["journal_hash"])
        self.assertEqual(context["circles"][0]["shared_members"],["A","B","C"])
        self.assertEqual(context["circles"][0]["founders_outside_circle"],[])
        self.assertEqual(len(context["founder_ties"]),3)
        self.assertEqual(studio["before_formation"]["circles"],[])
        self.assertEqual(studio["at_formation"]["circles"],[])
        self.assertEqual(len(studio["before_formation"]["founder_ties"]),2)
        self.assertEqual([(a["tick"],a["actor"]) for a in studio["acceptances"]],[(3,"B"),(4,"C")])
        self.assertEqual([a["phase"] for a in studio["coattendance"]],
            ["before_proposal","proposal_round","pending_commitment","formation_round"])
        self.assertTrue(all(a["founders_attending"]==["A","B","C"] for a in studio["coattendance"]))
        self.assertEqual([(g["tick"],g["actor"]) for g in studio["founder_goal_changes"]],[(2,"C"),(3,"B")])
        for a in studio["coattendance"]:
            by_id={e["record_id"]:e for e in frames[a["tick"]]["events"]}
            self.assertEqual(by_id[a["opportunity_record_id"]]["kind"],"activity.opportunity.observed")
            self.assertEqual([by_id[key]["payload"]["actor"] for key in a["attendance_record_ids"]],a["founders_attending"])
            self.assertTrue(all(by_id[key]["payload"]["status"]=="attended" for key in a["attendance_record_ids"]))
        for a in studio["acceptances"]:
            by_id={e["record_id"]:e for e in frames[a["tick"]]["events"]}
            self.assertEqual(by_id[a["record_id"]]["payload"]["proposal_record_id"],studio["proposal_record_id"])
            self.assertEqual(by_id[a["record_id"]]["payload"]["response"],"accept")
        self.assertEqual(SocietyObserver().refresh(journal),report)
        candidate=next(c for c in experiments.discover_phenomena(journal)["candidates"]
            if c["kind"]=="organization_formations" and c["tick"]==4)
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(case,experiments.select_phenomenon(journals[4],**selection))
        self.assertEqual(case["before"],frames[1])
        self.assertEqual(case["intermediate_frames"],frames[2:4])
        self.assertEqual(case["after"],frames[4])
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-preproposal-formation-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[1].records)
        self.assertEqual(inherited,{})
        self.assertEqual(lineage["start_tick"],1)
        self.assertFalse(lineage["future_source_records_inherited"])
        # An alternative round can choose not to propose either organization.
        def decline(view):
            return {**personal(view),"collective_proposal":None}
        alternative,_,_=society.advance_society(fork,{"work":institution},
            {a:decline for a in actors},bodies=inherited,received_at=LATER)
        self.assertEqual(SocietyObserver().refresh(alternative)["frames"][-1]["collectives"],[])
        self.assertIn("Voluntary organization formation",render_society_html(report))

    def test_collective_formation_requires_independent_commitments(self):
        from sociolab import agent_society as society, agent_observer as observation
        from sociolab.agent_observer_html import render_society_html
        actors=("A","B","C","D")
        journal=society.initialize_society("fictional-collective-formation",
            {a:{"behavior":0,"goal":"explore voluntary group membership"} for a in actors},
            received_at=RECEIPT)
        bodies={}
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]
        def institution(dataset,tick,context):
            if tick!=1:
                return None
            return {"activity_type":"open discussion","invited":list(actors),
                "capacity":3,"resource_budget":3,"resource_per_attendee":1}
        def policy(view):
            actor,tick=view["actor"],view["tick"]
            group_by_name={g["name"]:g for g in view["collectives"]}
            decision={"activity":view["opportunities"][0]["activity"] if view["opportunities"] else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1:
                proposals={
                    "A":{"name":"studio","charter":"Build tools together by voluntary agreement.","invitees":["B","C"]},
                    "B":{"name":"blocked","charter":"A group requiring a denied contact.","invitees":["D"]},
                    "C":{"name":"meeting","charter":"Meet every morning.","invitees":["A","B"]}}
                decision["collective_proposal"]=proposals.get(actor)
            elif tick==2:
                if actor=="B":
                    group=group_by_name["studio"]
                    self.assertEqual(group["status"],"pending")
                    self.assertEqual(group["allowed_responses"],["accept","reject"])
                    meeting=group_by_name["meeting"]
                    decision["collective_responses"]={group["proposal_record_id"]:"accept",
                        meeting["proposal_record_id"]:"accept"}
                elif actor=="A":
                    group=group_by_name["meeting"]
                    decision["collective_responses"]={group["proposal_record_id"]:"reject"}
                elif actor=="D":
                    self.assertEqual(view["collectives"],[])
            elif tick==3 and actor=="C":
                group=group_by_name["studio"]
                self.assertEqual(group["consents"],{"A":"accepted","B":"accepted","C":"pending"})
                self.assertNotIn("meeting",group_by_name)
                decision["collective_responses"]={group["proposal_record_id"]:"accept"}
            elif tick==4 and actor=="B":
                group=group_by_name["studio"]
                self.assertEqual(group["members"],["A","B","C"])
                self.assertEqual(group["allowed_responses"],["withdraw"])
                decision["collective_responses"]={group["proposal_record_id"]:"withdraw"}
            elif tick==5 and actor=="A":
                group=group_by_name["studio"]
                self.assertEqual(group["members"],["A","C"])
                decision["collective_responses"]={group["proposal_record_id"]:"withdraw"}
            elif tick==5 and actor=="B":
                self.assertEqual(view["collectives"],[])
            return decision
        policies={a:policy for a in actors}
        for tick in range(1,6):
            journal,audit,bodies=society.advance_society(journal,{"discussion":institution},policies,
                bodies=bodies,received_at=LATER)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            if tick==1:
                studio=next(g for g in frames[1]["collectives"] if g["name"]=="studio")
                def outsider(view):
                    decision=policy(view)
                    decision["collective_responses"]={studio["proposal_record_id"]:"accept"}
                    return decision
                before=journal.content_hash
                with self.assertRaisesRegex(ValueError,"collective response is not eligible"):
                    society.advance_society(journal,{"discussion":institution},{**policies,"D":outsider},
                        bodies=bodies,received_at=LATER)
                self.assertEqual(journal.content_hash,before)
            elif tick==3:
                studio=next(g for g in frames[3]["collectives"] if g["name"]=="studio")
                def repeat_accept(view):
                    decision=policy(view)
                    decision["collective_responses"]={studio["proposal_record_id"]:"accept"}
                    return decision
                before=journal.content_hash
                with self.assertRaisesRegex(ValueError,"collective response is not eligible"):
                    society.advance_society(journal,{"discussion":institution},{**policies,"B":repeat_accept},
                        bodies=bodies,received_at=LATER)
                self.assertEqual(journal.content_hash,before)
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0]*6)
        groups=[{g["name"]:g for g in f["collectives"]} for f in frames]
        self.assertEqual(set(groups[1]),{"studio","meeting"})
        self.assertEqual(audits[0]["blocked_collective_proposals"][0]["unreachable"],["D"])
        self.assertEqual([g["studio"]["status"] for g in groups[1:]],
            ["pending","pending","formed","formed","dissolved"])
        self.assertEqual([g["studio"]["members"] for g in groups[1:]],
            [[],[],["A","B","C"],["A","C"],[]])
        self.assertEqual(groups[2]["meeting"]["status"],"cancelled")
        self.assertEqual(groups[2]["meeting"]["consents"],{"A":"rejected","B":"accepted","C":"accepted"})
        self.assertEqual(len(groups[2]["meeting"]["response_records"]),2)
        self.assertEqual(groups[2]["meeting"]["members"],[])
        self.assertEqual(groups[3]["studio"]["formed_tick"],3)
        formations=[f for frame in frames[1:] for f in frame["phenomena"]["transitions"]["organization_formations"]]
        self.assertEqual([f["name"] for f in formations],["studio"])
        self.assertEqual(formations[0]["before_proposal"]["circles"],[])
        self.assertEqual(groups[5]["studio"]["closed_tick"],5)
        self.assertEqual(len(groups[5]["studio"]["response_records"]),4)
        self.assertEqual(bodies,{})
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        self.assertEqual(society.observe_society(journal,3)["collectives"],frames[3]["collectives"])
        corrupted=journal.to_dict()
        response=next(r for r in corrupted["records"] if r["kind"]=="collective.response.observed")
        response["payload"]["actor"]="D"
        with self.assertRaisesRegex(ValueError,"named participant"):
            EventDataset.from_mapping(corrupted)
        html=render_society_html(report)
        self.assertIn("Voluntary collectives",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE","actual_model_inference":False,
            "ticks":[f["tick"] for f in frames],"cooperation_edges":[len(f["graphs"]["relation"]["edges"]) for f in frames],
            "formed_collectives":[sum(g["status"]=="formed" for g in f["collectives"]) for f in frames],
            "studio_status":["not_proposed"]+[g["studio"]["status"] for g in groups[1:]],
            "studio_members":[[]]+[g["studio"]["members"] for g in groups[1:]],
            "blocked_proposals":len(audits[0]["blocked_collective_proposals"]),
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_COLLECTIVE_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"collectives"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")



    def test_collective_governance_and_persistent_resources(self):
        from sociolab import agent_society as society, agent_observer as observation
        from sociolab.agent_observer_html import render_society_html
        actors=("A","B","C","D")
        journal=society.initialize_society("fictional-collective-governance",
            {a:{"behavior":0,"goal":"organize a voluntary workshop"} for a in actors},
            received_at=RECEIPT)
        bodies={}
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]

        def institution(dataset,tick,context):
            self.assertEqual(tick,1)
            return {"activity_type":"introduction","invited":list(actors),
                "capacity":3,"resource_budget":3,"resource_per_attendee":1}

        def policy(view):
            actor,tick=view["actor"],view["tick"]
            groups=view["collectives"]
            options=view["opportunities"]
            decision={"activity":options[0]["activity"] if options else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},
                "collective_motion":None,"collective_votes":{}}
            if tick==1 and actor=="A":
                decision["collective_proposal"]={"name":"studio","charter":"Run shared workshops.",
                    "invitees":["B","C"]}
            if actor=="D":
                self.assertEqual(groups,[])
                if tick>1:
                    self.assertEqual(options,[])
                return decision
            if tick==2 and actor in ("B","C"):
                group=groups[0]
                decision["collective_responses"]={group["proposal_record_id"]:"accept"}
            if tick in (3,4,8,10,12,15):
                proposers={3:("A","B"),4:("A",),8:("B",),10:("C",),
                    12:("A",),15:("A",)}[tick]
                if actor in proposers:
                    group=groups[0]
                    self.assertTrue(group["can_propose_motion"])
                    decision["collective_motion"]={
                        "proposal_record_id":group["proposal_record_id"],"kind":"activity",
                        "terms":{"activity_type":{3:"competing idea",4:"shared studio",
                            8:"rejected activity",10:"membership changed",
                            12:"second studio",15:"unfunded activity"}[tick],
                            "capacity":2 if tick>=12 else 3,
                            "resource_budget":{3:4,4:4,8:4,10:4,12:3,15:5}[tick],
                            "resource_per_attendee":1 if tick>=12 else 2}}
                    if tick in (12,15):
                        self.assertEqual(group["members"],["A","C"])
                        self.assertEqual(group["treasury"]["available"],4 if tick==12 else 3)
            if tick in (5,6,9,11,13,16):
                ballot={5:{"A":(True,4),"B":(True,3)},
                    6:{"C":(True,1)},9:{"A":(False,0),"B":(True,2)},
                    11:{"A":(True,2),"B":(True,2),"C":(True,2)},
                    13:{"A":(True,0),"C":(True,0)},
                    16:{"A":(True,1),"C":(True,0)}}[tick]
                if actor in ballot:
                    group=groups[0]
                    ids=group["allowed_motion_votes"]
                    self.assertEqual(len(ids),1)
                    approve,units=ballot[actor]
                    decision["collective_votes"]={ids[0]:{"approve":approve,"resource_units":units}}
                if tick==11 and actor=="B":
                    group=groups[0]
                    decision["collective_responses"]={group["proposal_record_id"]:"withdraw"}
            if tick==7:
                self.assertEqual(len(options),1)
                self.assertTrue(options[0]["organizer"].startswith("@collective:"))
                self.assertEqual(options[0]["resource_budget"],4)
                self.assertEqual(options[0]["invited"],["A","B","C"])
                if actor in ("A","B"):
                    decision["collaborate_with"]=["B" if actor=="A" else "A"]
            elif tick==14 and actor in ("A","C"):
                self.assertEqual(len(options),1)
                self.assertTrue(options[0]["organizer"].startswith("@collective:"))
                self.assertEqual(options[0]["invited"],["A","C"])
                self.assertEqual(options[0]["resource_budget"],3)
                self.assertEqual(groups[0]["treasury"]["reserved"],3)
                if actor=="C":
                    decision["activity"]=None
            elif tick>1:
                self.assertEqual(options,[])
            if tick==17 and actor=="A":
                decision["collective_responses"]={groups[0]["proposal_record_id"]:"withdraw"}
            if tick==18:
                self.assertEqual(groups,[])
            return decision

        policies={a:policy for a in actors}
        for tick in range(1,19):
            institutions={"discussion":institution} if tick==1 else {}
            journal,audit,bodies=society.advance_society(journal,institutions,policies,
                bodies=bodies,received_at=LATER)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            before=journal.content_hash
            if tick==4:
                group=frames[4]["collectives"][0]
                motion_id=group["motions"][0]["motion_record_id"]
                def outsider(view):
                    decision=policy(view)
                    decision["collective_votes"]={motion_id:{"approve":True,"resource_units":1}}
                    return decision
                with self.assertRaisesRegex(ValueError,"collective vote is not eligible"):
                    society.advance_society(journal,{}, {**policies,"D":outsider},
                        bodies=bodies,received_at=LATER)
                self.assertEqual(journal.content_hash,before)
            if tick==5:
                def repeated_vote(view):
                    decision=policy(view)
                    decision["collective_votes"]={motion_id:{"approve":True,"resource_units":1}}
                    return decision
                with self.assertRaisesRegex(ValueError,"collective vote is not eligible"):
                    society.advance_society(journal,{}, {**policies,"A":repeated_vote},
                        bodies=bodies,received_at=LATER)
                self.assertEqual(journal.content_hash,before)
            if tick==6:
                with self.assertRaisesRegex(ValueError,"reserved for collectives"):
                    society.advance_society(journal,{"@collective:spoof":institution},policies,
                        bodies=bodies,received_at=LATER)
                self.assertEqual(journal.content_hash,before)

        groups=[f["collectives"][0] if f["collectives"] else None for f in frames]
        self.assertEqual(groups[2]["status"],"formed")
        self.assertEqual(groups[3]["motions"],[])
        self.assertEqual(len(audits[2]["blocked_collective_motions"]),2)
        self.assertTrue(all(m["reason"]=="CONCURRENT_MOTIONS"
            for m in audits[2]["blocked_collective_motions"]))
        self.assertEqual(groups[4]["motions"][0]["status"],"pending")
        self.assertEqual(groups[5]["motions"][0]["status"],"pending")
        self.assertEqual(groups[6]["motions"][0]["status"],"approved")
        self.assertEqual(groups[6]["motions"][0]["terms"]["resource_budget"],4)
        self.assertEqual(groups[6]["motions"][0]["credited_units"],8)
        self.assertEqual(groups[6]["treasury"],{"contributed":8,"spent":0,"reserved":4,"transferred_in":0,"transferred_out":0,
            "balance":8,"available":4,"frozen":False})
        self.assertEqual(groups[7]["motions"][0]["status"],"executed")
        self.assertEqual(groups[7]["motions"][0]["executed_tick"],7)
        self.assertEqual(groups[7]["motions"][0]["activity"],frames[7]["institutional"][0]["activity"])
        self.assertEqual(frames[7]["institutional"][0]["attended"],["A","B"])
        self.assertEqual(frames[7]["institutional"][0]["resource_used"],4)
        self.assertEqual(frames[7]["institutional"][0]["resource_remaining"],0)
        self.assertEqual(groups[7]["treasury"],{"contributed":8,"spent":4,"reserved":0,"transferred_in":0,"transferred_out":0,
            "balance":4,"available":4,"frozen":False})
        self.assertEqual(audits[6]["activities"][0]["denied"],[
            {"actor":"C","reason":"RESOURCE_BUDGET"}])
        feedback=lambda tick:frames[tick]["phenomena"]["transitions"]["organization_activity_feedback"]
        self.assertEqual([f["tick"] for f in frames[1:] if feedback(f["tick"])],[7,8,14,15])
        first=feedback(7)[0]
        self.assertEqual(first["phase"],"execution")
        self.assertEqual(first["execution"]["authority_kind"],"activity")
        self.assertEqual(first["execution"]["authority_record_id"],groups[7]["motions"][0]["motion_record_id"])
        self.assertEqual(first["execution"]["execution_record_id"],groups[7]["motions"][0]["execution_record_id"])
        self.assertEqual([(m["actor"],m["attendance"]) for m in first["execution"]["members"]],
            [("A","attended"),("B","attended"),("C","not_attended")])
        self.assertEqual([(r["source"],r["target"]) for r in first["execution"]["cooperation_actions"]],
            [("A","B"),("B","A")])
        relation=first["relationship_changes"][0]
        self.assertEqual((relation["source"],relation["target"],relation["attendance_context"]),
            ("A","B","both_attended"))
        self.assertEqual(relation["shared_organizations"],[groups[7]["proposal_record_id"]])
        self.assertEqual(first["party_structure"][0]["before"]["cooperation_ties"],[])
        self.assertEqual(len(first["party_structure"][0]["after"]["cooperation_ties"]),1)
        self.assertEqual(feedback(8)[0]["phase"],"next_round")
        self.assertEqual(feedback(8)[0]["execution"],first["execution"])
        self.assertEqual(feedback(8)[0]["relationship_changes"],[])
        self.assertEqual(feedback(14)[0]["execution"]["attended"],["A"])
        self.assertEqual(feedback(14)[0]["execution"]["cooperation_actions"],[])
        self.assertEqual(feedback(14)[0]["relationship_changes"],[])
        self.assertEqual(groups[9]["motions"][1]["status"],"rejected")
        self.assertEqual(groups[11]["motions"][2]["status"],"cancelled_membership")
        self.assertEqual(groups[11]["members"],["A","C"])
        self.assertEqual(len(groups[11]["motions"][2]["votes"]),3)
        self.assertEqual(groups[9]["treasury"],groups[7]["treasury"])
        self.assertEqual(groups[11]["treasury"],groups[7]["treasury"])
        self.assertEqual(groups[13]["motions"][3]["status"],"approved")
        self.assertEqual(groups[13]["motions"][3]["credited_units"],0)
        self.assertEqual(groups[13]["treasury"],{"contributed":8,"spent":4,"reserved":3,"transferred_in":0,"transferred_out":0,
            "balance":4,"available":1,"frozen":False})
        self.assertEqual(groups[14]["motions"][3]["status"],"executed")
        self.assertEqual(groups[14]["motions"][3]["resource_used"],1)
        self.assertEqual(frames[14]["institutional"][0]["attended"],["A"])
        self.assertEqual(frames[14]["institutional"][0]["resource_remaining"],2)
        self.assertEqual(groups[14]["treasury"],{"contributed":8,"spent":5,"reserved":0,"transferred_in":0,"transferred_out":0,
            "balance":3,"available":3,"frozen":False})
        self.assertEqual(groups[16]["motions"][4]["status"],"unfunded")
        self.assertEqual(groups[16]["motions"][4]["credited_units"],0)
        self.assertEqual(groups[16]["treasury"],groups[14]["treasury"])
        self.assertEqual(groups[17]["status"],"dissolved")
        self.assertEqual(groups[18]["treasury"],{"contributed":8,"spent":5,"reserved":0,"transferred_in":0,"transferred_out":0,
            "balance":3,"available":0,"frozen":True})
        for group in groups[1:]:
            account=group["treasury"]
            self.assertEqual(account["contributed"]+account["transferred_in"]-account["transferred_out"]-account["spent"],account["balance"])
            self.assertLessEqual(account["reserved"],account["balance"])
        self.assertEqual([len(f["institutional"]) for f in frames],
            [int(i in (1,7,14)) for i in range(19)])
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],
            [0]*7+[1]*12)
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        self.assertEqual(society.observe_society(journal,6)["collectives"],frames[6]["collectives"])
        corrupted=journal.to_dict()
        offer=next(r for r in corrupted["records"] if r["kind"]=="activity.opportunity.observed"
            and r["payload"]["organizer"].startswith("@collective:"))
        offer["payload"]["resource_budget"]+=1
        with self.assertRaisesRegex(ValueError,"collective offer differs"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        corrupted=journal.to_dict()
        attendance=next(r for r in corrupted["records"] if r["kind"]=="participation.observed"
            and r["occurred_at"]==7 and r["payload"]["actor"]=="C")
        attendance["payload"]["status"]="attended"
        with self.assertRaisesRegex(ValueError,"collective attendance exceeds"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))

        html=render_society_html(report)
        self.assertIn("Collective governance",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE","actual_model_inference":False,
            "ticks":[f["tick"] for f in frames],
            "cooperation_edges":[len(f["graphs"]["relation"]["edges"]) for f in frames],
            "collective_activity_counts":[sum(p["organizer"].startswith("@collective:")
                for p in f["institutional"]) for f in frames],
            "members":[g["members"] if g else [] for g in groups],
            "motions":[[m["status"] for m in g["motions"]] if g else [] for g in groups],
            "approved_units":groups[7]["motions"][0]["terms"]["resource_budget"],
            "resource_used":frames[7]["institutional"][0]["resource_used"],
            "treasury":[g["treasury"] if g else None for g in groups],
            "total_contributed":groups[-1]["treasury"]["contributed"],
            "total_spent":groups[-1]["treasury"]["spent"],
            "frozen_balance":groups[-1]["treasury"]["balance"],
            "blocked_concurrent_motions":len(audits[2]["blocked_collective_motions"]),
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_TREASURY_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"governance"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")



    def test_collective_constitution_and_governance_rule_evolution(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm, agent_experiments as experiments
        from sociolab.agent_observer_html import render_society_html
        actors=("A","B","C","D")
        journal=society.initialize_society("fictional-organizational-constitution",
            {a:{"behavior":0,"goal":"explore voluntary governance"} for a in actors},
            received_at=RECEIPT)
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]
        journals=[journal]
        bodies={}
        norm="We should build public tools together."
        alternative="We should reserve the tools for members."

        def institution(dataset,tick,context):
            self.assertEqual(tick,1)
            return {"activity_type":"founding discussion","invited":list(actors),
                "capacity":3,"resource_budget":3,"resource_per_attendee":1}

        def policy(view):
            actor,tick=view["actor"],view["tick"]
            groups=view["collectives"]
            options=view["opportunities"]
            result={"activity":options[0]["activity"] if options else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},
                "collective_motion":None,"collective_votes":{}}
            def message(target,act,text,reference=None):
                result["messages"].append({"target":target,"act":act,"text":text,"language":"en",
                    "topic":"tools","reference_record_id":reference})
            def received(sender,act):
                return next(m["speech_act_record_id"] for m in view["messages"]
                    if m["target"]==actor and m["sender"]==sender and m["act"]==act)
            if tick==1 and actor=="A":
                message("B","norm_proposal",norm)
                result["collective_proposal"]={"name":"studio","charter":"Share a workbench.",
                    "invitees":["B","C"]}
            if tick==1 and actor=="C":
                message("B","statement","We have a workbench.")
            if tick==2 and actor=="B":
                reference=received("A","norm_proposal")
                message("A","norm_alternative",alternative,reference)
                message("C","forward",norm,reference)
            if tick==3 and actor in "BC":
                sender,act=("A","norm_proposal") if actor=="B" else ("B","forward")
                message(sender,"endorse","I support building public tools.",received(sender,act))
            if tick==8 and actor=="B":
                message("A","endorse","I still support building public tools.",received("A","norm_proposal"))
            if tick==9 and actor in "BC":
                sender,act=("A","norm_proposal") if actor=="B" else ("B","forward")
                message(sender,"disagree","I no longer support that norm.",received(sender,act))
            if tick==11 and actor=="B":
                result["goal"]="continue voluntary collaboration"
            if tick==7 and actor=="B":
                result["behavior"]=1
                result["goal"]="build public tools"
            if actor=="D":
                self.assertEqual(groups,[])
                if tick>1:
                    self.assertEqual(options,[])
                return result
            if tick==2 and actor in ("B","C"):
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if tick in (3,5,7,11,13,15) and actor=={3:"A",5:"B",7:"A",11:"C",13:"B",15:"A"}[tick]:
                group=groups[0]
                self.assertTrue(group["can_propose_motion"])
                if tick in (3,5,11,13):
                    terms={"charter":{3:"Unadopted charter.",5:"Build public tools.",
                        11:"Unadopted exclusive purpose.",13:"Maintain shared tools."}[tick],
                        "activity_rule":"unanimous" if tick==13 else "majority",
                        "norm_reference_record_id":({3:lambda:received("B","norm_alternative"),
                            5:lambda:received("A","norm_proposal"),11:lambda:received("B","forward"),
                            13:lambda:None}[tick]())}
                    if terms["norm_reference_record_id"] is not None:
                        self.assertIn(terms["norm_reference_record_id"],json.dumps(llm._personal_schema(view)))
                    kind="constitution"
                else:
                    terms={"activity_type":"tool workshop","capacity":3,
                        "resource_budget":4,"resource_per_attendee":2}
                    kind="activity"
                result["collective_motion"]={"proposal_record_id":group["proposal_record_id"],
                    "kind":kind,"terms":terms}
            ballots={4:{"A":(True,0),"B":(True,0),"C":(False,0)},
                6:{"A":(True,0),"B":(True,0),"C":(True,0)},
                8:{"A":(True,2),"B":(True,2)},
                9:{"C":(False,0)},
                12:{"A":(True,0),"B":(True,0),"C":(False,0)},
                14:{"A":(True,0),"B":(True,0),"C":(True,0)},
                16:{"A":(True,2),"B":(True,2),"C":(False,0)}}
            if actor in ballots.get(tick,{}):
                group=groups[0]
                ids=group["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                approve,units=ballots[tick][actor]
                result["collective_votes"]={ids[0]:{"approve":approve,"resource_units":units}}
            if tick==10:
                self.assertEqual(len(options),1)
                self.assertEqual(options[0]["resource_budget"],4)
                self.assertEqual(options[0]["invited"],["A","B","C"])
                if actor=="C":
                    result["activity"]=None
                else:
                    result["collaborate_with"]=["B" if actor=="A" else "A"]
                    if actor=="B":
                        result["behavior"]=2
            elif tick>1:
                self.assertEqual(options,[])
            return result

        policies={a:policy for a in actors}
        for tick in range(1,18):
            journal,audit,bodies=society.advance_society(journal,
                {"discussion":institution} if tick==1 else {},policies,
                bodies=bodies,received_at=LATER)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            journals.append(journal)
            if tick==2:
                def wrong_reference(view):
                    result=policy(view)
                    result["collective_motion"]["terms"]["norm_reference_record_id"]=next(
                        m["speech_act_record_id"] for m in frames[1]["speech_acts"] if m["act"]=="statement")
                    return result
                with self.assertRaisesRegex(ValueError,"exact earlier received norm proposal"):
                    society.advance_society(journal,{}, {**policies,"A":wrong_reference},
                        bodies=bodies,received_at=LATER)
            if tick==5:
                motion_id=frames[5]["collectives"][0]["motions"][-1]["motion_record_id"]
                def pledged_constitution(view):
                    result=policy(view)
                    result["collective_votes"]={motion_id:{"approve":True,"resource_units":1}}
                    return result
                before=journal.content_hash
                with self.assertRaisesRegex(ValueError,"constitution votes cannot pledge resources"):
                    society.advance_society(journal,{}, {**policies,"A":pledged_constitution},
                        bodies=bodies,received_at=LATER)
                self.assertEqual(journal.content_hash,before)

        groups=[f["collectives"][0] if f["collectives"] else None for f in frames]
        founding=groups[1]["constitution_record_id"]
        self.assertEqual(groups[4]["motions"][0]["status"],"rejected")
        self.assertEqual(groups[4]["constitution_record_id"],founding)
        self.assertEqual(groups[4]["charter"],"Share a workbench.")
        amended=groups[6]["motions"][1]["motion_record_id"]
        self.assertEqual(groups[6]["motions"][1]["status"],"adopted")
        self.assertEqual(groups[6]["constitution_record_id"],amended)
        self.assertEqual(groups[6]["activity_rule"],"majority")
        self.assertEqual(groups[6]["charter"],"Build public tools.")
        self.assertEqual(groups[7]["motions"][2]["constitution_record_id"],amended)
        self.assertEqual(groups[7]["motions"][2]["approval_rule"],"majority")
        self.assertEqual(groups[8]["motions"][2]["status"],"pending")
        self.assertEqual(groups[8]["treasury"]["contributed"],0)
        self.assertEqual(groups[9]["motions"][2]["status"],"approved")
        self.assertEqual(groups[9]["treasury"]["reserved"],4)
        self.assertEqual(groups[10]["motions"][2]["status"],"executed")
        self.assertEqual(frames[10]["institutional"][0]["attended"],["A","B"])
        self.assertEqual(groups[10]["treasury"]["spent"],4)
        self.assertEqual(groups[10]["treasury"]["balance"],0)
        self.assertEqual(groups[11]["motions"][3]["approval_rule"],"unanimous")
        self.assertEqual(groups[12]["motions"][3]["status"],"rejected")
        self.assertEqual(groups[12]["constitution_record_id"],amended)
        self.assertEqual(groups[12]["activity_rule"],"majority")
        restored=groups[14]["motions"][4]["motion_record_id"]
        self.assertEqual(groups[14]["constitution_record_id"],restored)
        self.assertEqual(groups[14]["activity_rule"],"unanimous")
        self.assertEqual(groups[14]["charter"],"Maintain shared tools.")
        self.assertEqual(groups[15]["motions"][5]["approval_rule"],"unanimous")
        self.assertEqual(groups[16]["motions"][5]["status"],"rejected")
        self.assertEqual(groups[17]["treasury"],groups[10]["treasury"])
        self.assertEqual([c["record_id"] for c in groups[17]["constitution_history"]],
            [founding,amended,restored])
        self.assertEqual([c["effective_tick"] for c in groups[17]["constitution_history"]],[1,6,14])
        self.assertEqual([len(f["institutional"]) for f in frames],
            [int(i in (1,10)) for i in range(18)])
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0]*10+[1]*8)
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        self.assertEqual(society.observe_society(journal,8)["collectives"],frames[8]["collectives"])
        corrupted=journal.to_dict()
        motion=next(r for r in corrupted["records"] if r["kind"]=="collective.motion.observed"
            and r["payload"]["kind"]=="activity" and r["occurred_at"]==7)
        motion["payload"]["constitution_record_id"]=founding
        motion["payload"]["approval_rule"]="unanimous"
        with self.assertRaisesRegex(ValueError,"governing constitution and approval rule"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))

        def institutional(tick):
            return frames[tick]["phenomena"]["state"]["norm_institutionalizations"]
        def institutional_changes(tick):
            return frames[tick]["phenomena"]["transitions"]["norm_institutionalization_changes"]
        self.assertEqual(institutional(2),[])
        self.assertEqual(institutional(3)[0]["status"],"pending")
        self.assertEqual(institutional(3)[0]["norm"]["root_act"],"norm_alternative")
        self.assertFalse(institutional(3)[0]["governing"])
        self.assertEqual(institutional(4)[0]["status"],"rejected")
        self.assertFalse(institutional(4)[0]["governing"])
        self.assertEqual(institutional(6)[1]["status"],"adopted")
        self.assertTrue(institutional(6)[1]["governing"])
        self.assertEqual(institutional(6)[1]["motion_record_id"],amended)
        self.assertEqual(set(institutional(6)[1]["votes"]),{"A","B","C"})
        self.assertTrue(all(v["approve"] for v in institutional(6)[1]["votes"].values()))
        follow=next(c for c in institutional_changes(7) if c["phase"]=="adoption_next_round")
        self.assertEqual(follow["after"],institutional(7)[1])
        self.assertTrue(any(s["actor"]=="B" and s["personal_changes"]["behavior"]["after"]==1
            for s in follow["member_evolution"]))
        activity=next(c for c in institutional_changes(10) if c["phase"]=="activity_execution")
        self.assertEqual(activity["after"]["motion_record_id"],amended)
        self.assertEqual(activity["activity_feedback"]["execution"]["attended"],["A","B"])
        self.assertEqual(activity["activity_feedback"]["execution"]["authority_record_id"],
            groups[10]["motions"][2]["motion_record_id"])
        self.assertTrue(any(r["layer"]=="cooperation" and r["source"]=="A" and r["target"]=="B"
            for r in activity["relationship_changes"]))
        self.assertTrue(any(c["phase"]=="activity_next_round" for c in institutional_changes(11)))
        self.assertEqual(institutional(12)[2]["norm"]["receipt_path"][-1]["act"],"forward")
        self.assertEqual(institutional(12)[2]["status"],"rejected")
        self.assertTrue(institutional(12)[1]["governing"])
        self.assertFalse(institutional(14)[1]["governing"])
        self.assertEqual(institutional(14)[1]["current_constitution_record_id"],restored)
        self.assertEqual(institutional_changes(17),[])
        transitions=frames[10]["phenomena"]["transitions"]
        cross,=transitions["cross_layer_evolution"]
        refs=cross["transition_indices"]
        self.assertEqual(cross["dimensions"],["behavior","relationships","organization"])
        self.assertEqual(cross["actors"],["A","B"])
        self.assertEqual(cross["organizations"],[groups[10]["proposal_record_id"]])
        self.assertEqual(cross["context_start_tick"],0)
        self.assertEqual([transitions["actor_evolution"][i]["actor"] for i in refs["actor_evolution"]],["B"])
        self.assertEqual([transitions["norm_institutionalization_changes"][i] for i in
            refs["norm_institutionalization_changes"]],[activity])
        self.assertEqual(cross["norm_record_ids"],[activity["norm"]["record_id"]])
        self.assertEqual(refs["organization_structure_changes"],[])
        self.assertEqual(frames[7]["phenomena"]["transitions"]["cross_layer_evolution"],[])
        self.assertEqual(frames[11]["phenomena"]["transitions"]["cross_layer_evolution"],[])
        candidates=experiments.discover_phenomena(journal)["candidates"]
        candidate=next(c for c in candidates if c["kind"]=="norm_institutionalization_changes"
            and c["tick"]==10 and c["observation"]["phase"]=="activity_execution")
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(case["observation"],activity)
        self.assertEqual(case["before"],frames[0])
        linked=next(c for c in candidates if c["kind"]=="cross_layer_evolution" and c["tick"]==10)
        linked_selector={k:linked[k] for k in ("tick","kind","index","anchor")}
        linked_case=experiments.select_phenomenon(journal,**linked_selector)
        self.assertEqual(linked_case["observation"],cross)
        self.assertEqual(linked_case["before"],frames[0])
        self.assertEqual(linked_case,experiments.select_phenomenon(journals[10],**linked_selector))
        sequence=experiments.select_phenomenon(journal,tick=17,kind="cross_layer_sequence",
            index=0,anchor=frames[17]["journal_hash"],start_tick=0)["observation"]
        steps={s["tick"]:s for s in sequence["steps"]}
        self.assertEqual(sequence["seed"]["tick"],10)
        self.assertEqual(sequence["seed"]["norm_record_ids"],cross["norm_record_ids"])
        self.assertEqual(steps[0]["organizations"],[])
        self.assertEqual(steps[7]["phase"],"before_seed")
        self.assertTrue(steps[7]["transition_indices"]["actor_evolution"])
        self.assertEqual(steps[10]["relationship_status"],"positive_tie")
        linked_feedback=steps[11]["transition_indices"]["organization_activity_feedback"]
        self.assertEqual([frames[11]["phenomena"]["transitions"]["organization_activity_feedback"][i]["phase"]
            for i in linked_feedback],["next_round"])
        self.assertTrue(any(r["governing"] for r in steps[11]["norm_authority_context"]))
        self.assertFalse(any(r["governing"] for r in steps[14]["norm_authority_context"]))
        self.assertEqual(steps[14]["organizations"][0]["constitution_record_id"],restored)
        self.assertEqual(case["intermediate_frames"],frames[1:10])
        self.assertEqual(case,experiments.select_phenomenon(journals[10],**selection))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-norm-institutionalization-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[0].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        forged=journal.to_dict()
        motion=next(r for r in forged["records"] if r["kind"]=="collective.motion.observed"
            and r["occurred_at"]==5)
        motion["payload"]["terms"]["norm_reference_record_id"]=next(
            m["speech_act_record_id"] for m in frames[1]["speech_acts"] if m["act"]=="statement")
        with self.assertRaisesRegex(ValueError,"exact earlier received norm proposal"):
            EventDataset.from_mapping(forged)
        html=render_society_html(report)
        self.assertIn("Norm institutionalization",html)
        self.assertIn("Group / charter / rule",html)
        self.assertIn("Norm persistence and institutional evolution",html)
        self.assertIn("--kind norm_sequence",html)
        root=next(m["speech_act_record_id"] for m in frames[1]["speech_acts"] if m["act"]=="norm_proposal")
        def norm_index(tick):
            roots=sorted(p["information_record_id"] for p in frames[tick]["phenomena"]["state"]["information_profiles"]
                if p["root_act"] in society.NORM_PROPOSAL_ACTS)
            return roots.index(root)
        selector={"tick":17,"kind":"norm_sequence","index":norm_index(17),
            "anchor":frames[17]["journal_hash"],"start_tick":0}
        interval=experiments.select_phenomenon(journal,**selector)
        observed=interval["observation"]
        steps={s["tick"]:s for s in observed["steps"]}
        self.assertEqual(observed["norm"]["record_id"],root)
        self.assertEqual(list(steps),list(range(18)))
        self.assertIsNone(steps[0]["profile"])
        self.assertIsNone(steps[0]["communication_quiet"])
        self.assertEqual(steps[1]["delivered_norm_record_ids"],[root])
        self.assertTrue(steps[4]["communication_quiet"])
        self.assertFalse(steps[8]["communication_quiet"])
        self.assertEqual([r["actor"] for r in steps[8]["expressions"]],["B"])
        self.assertEqual(steps[8]["group_changes"],[])
        self.assertEqual(steps[9]["profile"]["scopes"][0]["groups"]["endorse"],[])
        self.assertEqual(steps[9]["profile"]["scopes"][0]["groups"]["disagree"],["B","C"])
        self.assertTrue(steps[10]["communication_quiet"])
        self.assertEqual(steps[10]["governing_motion_record_ids"],[amended])
        self.assertTrue(any(r["phase"]=="activity_execution" for r in steps[10]["institutional_changes"]))
        self.assertEqual(steps[14]["governing_motion_record_ids"],[])
        self.assertIsNotNone(steps[17]["profile"])
        self.assertTrue(steps[17]["communication_quiet"])
        span,=observed["authority_intervals"]
        self.assertEqual((span["motion_record_id"],span["start_tick"],span["end_tick_exclusive"]),
            (amended,6,14))
        self.assertEqual(span["end_reason"],"constitution_replaced")
        self.assertEqual(span["replacement_constitution_record_id"],restored)
        self.assertEqual(span["end_anchor"],frames[14]["journal_hash"])
        clipped_selector={**selector,"tick":13,"index":norm_index(13),
            "anchor":frames[13]["journal_hash"],"start_tick":7}
        clipped=experiments.select_phenomenon(journal,**clipped_selector)
        self.assertEqual(clipped,experiments.select_phenomenon(journals[13],**clipped_selector))
        span,=clipped["observation"]["authority_intervals"]
        self.assertTrue(span["already_governing_at_baseline"])
        self.assertEqual((span["adopted_tick"],span["start_tick"],span["end_tick_exclusive"]),(6,7,None))
        self.assertEqual(clipped["observation"]["steps"][0]["expressions"],[])
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,interval,
            run_id="fictional-norm-persistence-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[0].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        with self.assertRaisesRegex(ValueError,"observed end-frame norm"):
            experiments.select_phenomenon(journal,**{**selector,"index":9999})
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE","actual_model_inference":False,
            "ticks":[f["tick"] for f in frames],
            "activity_rules":[g["activity_rule"] if g else None for g in groups],
            "charters":[g["charter"] if g else None for g in groups],
            "constitution_history":groups[-1]["constitution_history"],
            "motions":[{"kind":m["kind"],"status":m["status"],"rule":m["approval_rule"]}
                for m in groups[-1]["motions"]],
            "collective_activity_counts":[sum(p["organizer"].startswith("@collective:")
                for p in f["institutional"]) for f in frames],
            "treasury":groups[-1]["treasury"],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_CONSTITUTION_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"constitution"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_bilateral_organization_agreements_and_transfer_conservation(self):
        from sociolab import agent_society as society, agent_observer as observation
        from sociolab.agent_observer_html import render_society_html
        actors=("A","B","C","D")
        journal=society.initialize_society("fictional-bilateral-organizations",
            {a:{"behavior":0,"goal":"voluntary cooperation"} for a in actors},received_at=RECEIPT)
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]
        bodies={}

        def institution(dataset,tick,context):
            return {"activity_type":"founding discussion","invited":list(actors),
                "capacity":4,"resource_budget":4,"resource_per_attendee":1}

        def policy(view):
            actor,tick=view["actor"],view["tick"]
            groups=view["collectives"]
            result={"activity":view["opportunities"][0]["activity"] if tick==1 else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},
                "collective_motion":None,"collective_votes":{}}
            if tick==1 and actor in ("A","C"):
                result["collective_proposal"]={"name":"studio" if actor=="A" else "library",
                    "charter":"Voluntary resource sharing","invitees":["B" if actor=="A" else "D"]}
            if tick==2 and actor in ("B","D"):
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if tick==3 and actor=="A":
                result["collective_motion"]={"proposal_record_id":groups[0]["proposal_record_id"],
                    "kind":"activity","terms":{"activity_type":"treasury funding","capacity":2,
                        "resource_budget":0,"resource_per_attendee":1}}
            if tick in (6,13,17,19) and actor=="A":
                peer=groups[0]["agreement_options"]["counterparties"][0]["proposal_record_id"]
                result["collective_motion"]={"proposal_record_id":groups[0]["proposal_record_id"],
                    "kind":"agreement_offer","terms":{"counterparty":peer,"purpose":"share tools",
                        "resource_units":{6:3,13:99,17:2,19:1}[tick]}}
            if tick in (8,15,21) and actor=="C":
                offers=groups[0]["agreement_options"]["accept"]
                self.assertEqual(len(offers),1)
                result["collective_motion"]={"proposal_record_id":groups[0]["proposal_record_id"],
                    "kind":"agreement_accept","terms":{"offer_record_id":offers[0]["offer_record_id"]}}
            if tick==11 and actor=="C":
                ends=groups[0]["agreement_options"]["end"]
                self.assertEqual(len(ends),1)
                result["collective_motion"]={"proposal_record_id":groups[0]["proposal_record_id"],
                    "kind":"agreement_end","terms":{"offer_record_id":ends[0]["offer_record_id"]}}
            ballots={4:("A","B"),7:("A","B"),9:("C",),10:("D",),12:("C","D"),
                14:("A","B"),16:("C","D"),18:("A","B"),20:("A","B"),22:("C","D")}
            if actor in ballots.get(tick,()):
                ids=groups[0]["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                result["collective_votes"]={ids[0]:{"approve":not(tick==18 and actor=="B"),
                    "resource_units":(6 if actor=="A" else 4) if tick==4 else 0}}
            if tick==22 and actor=="B":
                result["collective_responses"]={groups[0]["proposal_record_id"]:"withdraw"}
            return result

        policies={a:policy for a in actors}
        for tick in range(1,23):
            journal,audit,bodies=society.advance_society(journal,
                {"discussion":institution} if tick==1 else {},policies,bodies=bodies,received_at=LATER)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            if tick==7:
                offer=frames[-1]["organization_network"]["agreements"][0]["offer_record_id"]
                def unauthorized(view):
                    result=policy(view)
                    result["collective_motion"]={"proposal_record_id":view["collectives"][0]["proposal_record_id"],
                        "kind":"agreement_accept","terms":{"offer_record_id":offer}}
                    return result
                with self.assertRaisesRegex(ValueError,"not authorized for the prior offer"):
                    society.advance_society(journal,{}, {**policies,"A":unauthorized},bodies=bodies,received_at=LATER)
            if tick==8:
                def pledged(view):
                    result=policy(view)
                    next(iter(result["collective_votes"].values()))["resource_units"]=1
                    return result
                with self.assertRaisesRegex(ValueError,"agreement votes cannot pledge"):
                    society.advance_society(journal,{}, {**policies,"C":pledged},bodies=bodies,received_at=LATER)

        def groups(tick):
            return {g["name"]:g for g in frames[tick]["collectives"]}
        self.assertEqual(len(frames[2]["organization_network"]["memberships"]),4)
        self.assertEqual(groups(5)["studio"]["treasury"]["balance"],10)
        self.assertEqual(frames[7]["organization_network"]["agreements"][0]["status"],"offered")
        self.assertEqual(groups(9)["studio"]["treasury"]["balance"],10)
        self.assertEqual(groups(9)["library"]["treasury"]["balance"],0)
        self.assertEqual(len(frames[9]["organization_network"]["edges"]),0)
        self.assertEqual(groups(10)["studio"]["treasury"]["balance"],7)
        self.assertEqual(groups(10)["library"]["treasury"]["balance"],3)
        self.assertEqual(frames[10]["organization_network"]["resource_flows"][0]["units"],3)
        self.assertEqual(frames[12]["organization_network"]["resource_flows"],
            frames[10]["organization_network"]["resource_flows"])
        self.assertEqual(len(frames[10]["organization_network"]["edges"]),1)
        self.assertEqual(frames[7]["phenomena"]["transitions"]["organization_pair_changes"],[])
        pair=frames[10]["phenomena"]["transitions"]["organization_pair_changes"][0]
        self.assertEqual(pair["changed_layers"],["agreements","resource_flows"])
        self.assertEqual(pair["after"]["agreements"],frames[10]["organization_network"]["edges"])
        self.assertEqual(pair["after"]["resource_flows"],frames[10]["organization_network"]["resource_flows"])
        self.assertEqual(pair["relationship_changes"],[])
        ended=frames[12]["phenomena"]["transitions"]["organization_pair_changes"][0]
        self.assertEqual(ended["changed_layers"],["agreements"])
        self.assertEqual(ended["after"]["resource_flows"],pair["after"]["resource_flows"])
        self.assertEqual(ended["after"]["agreements"],[])
        self.assertEqual(frames[12]["organization_network"]["agreements"][0]["status"],"terminated")
        self.assertEqual(len(frames[12]["organization_network"]["edges"]),0)
        self.assertEqual([a["status"] for a in frames[22]["organization_network"]["agreements"]],
            ["terminated","unfunded","rejected","cancelled_membership"])
        self.assertEqual(groups(22)["studio"]["treasury"]["available"],0)
        self.assertEqual(groups(22)["studio"]["treasury"]["balance"],7)
        self.assertEqual(groups(22)["library"]["treasury"]["balance"],3)
        for frame in frames:
            accounts=[g["treasury"] for g in frame["collectives"]]
            self.assertEqual(sum(a["transferred_in"] for a in accounts),sum(a["transferred_out"] for a in accounts))
            self.assertEqual(sum(a["balance"] for a in accounts),sum(a["contributed"]-a["spent"] for a in accounts))
            self.assertTrue(all(a["balance"]>=a["reserved"]>=0 for a in accounts))
            self.assertEqual(frame["graphs"]["relation"]["edges"],[])
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        from sociolab import agent_experiments as experiments
        interval=experiments.select_phenomenon(journal,tick=22,kind="organization_sequence",
            index=0,anchor=frames[22]["journal_hash"],start_tick=5)
        steps={s["tick"]:s for s in interval["observation"]["steps"]}
        self.assertEqual(steps[5]["agreement_changes"],[])
        self.assertEqual(steps[7]["agreements"][0]["status"],"offered")
        self.assertEqual(steps[7]["agreement_changes"][0]["resource_transferred_delta"],0)
        acceptance=next(m for g in steps[8]["governance"] for m in g["motions"] if m["kind"]=="agreement_accept")
        self.assertEqual(acceptance["terms"]["offer_record_id"],steps[7]["agreements"][0]["offer_record_id"])
        self.assertEqual(steps[10]["agreement_changes"][0]["resource_transferred_delta"],3)
        self.assertEqual(steps[11]["agreement_changes"],[])
        self.assertEqual(steps[12]["agreement_changes"][0]["after_status"],"terminated")
        self.assertEqual(steps[12]["agreement_changes"][0]["resource_transferred_delta"],0)
        self.assertEqual(steps[5]["formal_cooperation_changes"],[])
        self.assertEqual(steps[10]["formal_cooperation"]["resource_flows"],frames[10]["organization_network"]["resource_flows"])
        transfer,=steps[10]["formal_cooperation_changes"]
        self.assertEqual(transfer["kind"],"resource_flows")
        self.assertIsNone(transfer["before"])
        self.assertEqual(transfer["after"]["units"],3)
        self.assertEqual(steps[12]["formal_cooperation_changes"],[])
        self.assertEqual(steps[22]["formal_cooperation"]["resource_flows"],steps[10]["formal_cooperation"]["resource_flows"])
        self.assertEqual(sum(r["resource_transferred_delta"] for s in steps.values()
            for r in s["agreement_changes"]),3)
        self.assertEqual([a["status"] for a in steps[22]["agreements"]],
            ["terminated","unfunded","rejected","cancelled_membership"])
        self.assertEqual(steps[22]["historical_members"],list(actors))
        self.assertEqual(steps[22]["former_members"],["A","B"])
        self.assertEqual([p["actor"] for p in steps[22]["personal"]],list(actors))
        corrupted=journal.to_dict()
        motion=next(r for r in corrupted["records"] if r["kind"]=="collective.motion.observed"
            and r["payload"]["kind"]=="agreement_accept")
        motion["payload"]["terms"]["offer_record_id"]=motion["record_id"]
        with self.assertRaises(ValueError):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        html=render_society_html(report)
        self.assertIn("Organization network and agreements",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE",
            "actual_model_inference":False,"ticks":[f["tick"] for f in frames],
            "active_edges":[len(f["organization_network"]["edges"]) for f in frames],
            "agreements":frames[-1]["organization_network"]["agreements"],
            "accounts":{name:g["treasury"] for name,g in groups(22).items()},
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_AGREEMENTS_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"agreements"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_cross_organization_norm_exposure_and_independent_institutionalization(self):
        from sociolab import agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        actors="ABCDEFGH"
        leaders="ACEG"
        followers=dict(zip("BDFH",leaders))
        norm="Share the workshop tools."
        alternative="Reserve tools for members."
        journal=society.initialize_society("fictional-cross-organization-norms",
            {a:{"behavior":0,"goal":"choose independently"} for a in actors},received_at=RECEIPT)
        observer=SocietyObserver()
        report=observer.refresh(journal)
        journals=[journal]
        bodies={}

        def institution(dataset,tick,context):
            return {"activity_type":"workshop","invited":list(actors),
                "capacity":8,"resource_budget":8,"resource_per_attendee":1}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            own={g["name"]:g for g in view["collectives"]}
            outside={g["name"]:g for g in view["membership_options"]}
            choice={"activity":view["opportunities"][0]["activity"],"behavior":view["behavior"],
                "goal":view["goal"],"collaborate_with":[],"withdraw_from":[],"messages":[],
                "trust_updates":{},"collective_proposal":None,"collective_responses":{},
                "collective_motion":None,"collective_votes":{}}
            def ref(sender,act,text):
                return next(m["speech_act_record_id"] for m in view["messages"]
                    if m["target"]==actor and m["sender"]==sender and m["act"]==act and m["text"]==text)
            def message(target,act,text,reference=None):
                choice["messages"].append({"target":target,"act":act,"text":text,"language":"en",
                    "topic":"tools","reference_record_id":reference})
            def motion(group,kind,terms):
                choice["collective_motion"]={"proposal_record_id":group["proposal_record_id"],"kind":kind,"terms":terms}
            def constitution(group,charter,reference):
                motion(group,"constitution",{"charter":charter,"activity_rule":"unanimous",
                    "norm_reference_record_id":reference})
            if tick==1 and actor in leaders:
                choice["collective_proposal"]={"name":actor,"charter":"Voluntary workshop",
                    "invitees":[next(f for f,a in followers.items() if a==actor)]}
            if tick==2 and actor in followers:
                choice["collective_responses"]={own[followers[actor]]["proposal_record_id"]:"accept"}
            if (actor,tick)==("A",3):
                message("B","norm_proposal",norm)
            if (actor,tick)==("B",4):
                message("C","forward",norm,ref("A","norm_proposal",norm))
                choice["collaborate_with"]=["C"]
            if (actor,tick)==("C",4):
                choice["collaborate_with"]=["B"]
            if (actor,tick)==("B",5):
                constitution(own["A"],"Tools are available to workshop participants.",ref("A","norm_proposal",norm))
            if (actor,tick)==("C",5):
                reference=ref("B","forward",norm)
                constitution(own["C"],"Share all workshop tools.",reference)
                message("D","forward",norm,reference)
                message("E","forward",norm,reference)
            if (actor,tick)==("E",6):
                reference=ref("C","forward",norm)
                constitution(own["E"],"Members share tools by request.",reference)
                message("F","forward",norm,reference)
            if (actor,tick)==("C",7):
                message("D","norm_alternative",alternative,ref("B","forward",norm))
            if (actor,tick)==("D",8):
                constitution(own["C"],"Members may reserve tools.",ref("C","norm_alternative",alternative))
            if (actor,tick)==("E",10):
                constitution(own["E"],"Use a rotating workshop schedule.",None)
            if (actor,tick)==("C",11):
                choice["collective_responses"]={outside["G"]["proposal_record_id"]:"apply"}
            if (actor,tick)==("G",12):
                group=own["G"]
                application=next(r for r in group["admission_options"]["applications"] if r["candidate"]=="C")
                motion(group,"membership_admit",{"application_record_id":application["record_id"]})
            if (actor,tick)==("C",14):
                self.assertEqual(set(own),{"C","G"})
                message("H","forward",norm,ref("B","forward",norm))
            if (actor,tick)==("C",15):
                choice["collective_responses"]={own["G"]["proposal_record_id"]:"withdraw"}
            ballots={6:"ABCD",7:"EF",9:"CD",11:"EF",13:"GH"}
            if actor in ballots.get(tick,""):
                group=next(g for g in own.values() if g["allowed_motion_votes"])
                self.assertEqual(len(group["allowed_motion_votes"]),1)
                choice["collective_votes"]={group["allowed_motion_votes"][0]:{
                    "approve":(actor,tick)!=("D",6),"resource_units":0}}
            return choice

        for tick in range(1,17):
            journal,audit,bodies=society.advance_society(journal,{"work":institution},
                {a:personal for a in actors},bodies=bodies,received_at=LATER)
            journals.append(journal)
            report=observer.refresh(journal)
        frames=report["frames"]
        ids={n["name"]:n["id"] for n in frames[2]["organization_network"]["nodes"]}
        root=frames[3]["speech_acts"][0]["speech_act_record_id"]
        other=frames[7]["speech_acts"][0]["speech_act_record_id"]
        def state(tick,key=root):
            return next(r for r in frames[tick]["phenomena"]["state"]["norm_organization_diffusion"]
                if r["norm"]["record_id"]==key)
        def changes(tick,key=root):
            return [r for r in frames[tick]["phenomena"]["transitions"]["norm_organization_diffusion_changes"]
                if r["norm"]["record_id"]==key]
        def organization(tick,name,key=root):
            return next(r for r in state(tick,key)["organizations"] if r["organization"]==ids[name])
        def governing(tick,key=root):
            return {r["organization"] for r in state(tick,key)["governing_organizations"]}
        self.assertEqual(frames[2]["phenomena"]["state"]["norm_organization_diffusion"],[])
        self.assertEqual(organization(3,"A")["current_received_members"],["B"])
        self.assertEqual(organization(3,"A")["first_affiliated_delivery"]["cross_organization_pairs"],[])
        delivered=changes(4)[0]["deliveries"][0]
        self.assertEqual((delivered["sender"],delivered["target"]),("B","C"))
        self.assertEqual(delivered["cross_organization_pairs"],[[ids["A"],ids["C"]]])
        self.assertEqual(delivered["affiliation_tick"],3)
        self.assertEqual(organization(4,"C")["first_affiliated_delivery"],delivered)
        self.assertEqual(organization(5,"E")["first_affiliated_delivery"]["sender"],"C")
        self.assertEqual([m["status"] for m in organization(5,"C")["motions"]],["pending"])
        self.assertEqual([m["status"] for m in organization(6,"C")["motions"]],["rejected"])
        self.assertEqual(governing(6),{ids["A"]})
        self.assertEqual(governing(7),{ids["A"],ids["E"]})
        self.assertEqual(governing(9,other),{ids["C"]})
        self.assertEqual(state(9)["linked_alternative_authorities"][0]["norm_record_id"],other)
        self.assertEqual(state(9)["linked_alternative_authorities"][0]["governing_organizations"],
            state(9,other)["governing_organizations"])
        self.assertEqual(governing(11),{ids["A"]})
        self.assertEqual([m["status"] for m in organization(11,"E")["motions"]],["adopted"])
        self.assertFalse(organization(11,"E")["motions"][0]["governing"])
        # Joining with a prior receipt creates exposure, not a new message.
        joined=changes(13)[0]
        self.assertEqual(joined["deliveries"],[])
        self.assertEqual([(m["person"],m["organization"],m["receipt"]["tick"])
            for m in joined["membership_exposure"]],[("C",ids["G"],4)])
        self.assertEqual(organization(13,"G")["current_received_members"],["C"])
        self.assertIsNone(organization(13,"G")["first_affiliated_delivery"])
        # The dual member can speak across an organization pair while
        # also sharing a membership with the recipient.
        dual=changes(14)[0]["deliveries"][0]
        self.assertEqual(dual["source_organizations"],sorted([ids["C"],ids["G"]]))
        self.assertEqual(dual["target_organizations"],[ids["G"]])
        self.assertEqual(dual["shared_organizations"],[ids["G"]])
        self.assertEqual(dual["cross_organization_pairs"],[[ids["C"],ids["G"]]])
        self.assertEqual(organization(14,"G")["first_affiliated_delivery"],dual)
        self.assertEqual(organization(15,"G")["current_received_members"],["H"])
        self.assertEqual(changes(15)[0]["deliveries"],[])
        self.assertEqual(organization(15,"G")["first_affiliated_delivery"],dual)
        self.assertEqual(changes(16),[])
        from itertools import combinations
        pairs=list(combinations(sorted(ids.values()),2))
        def pair_steps(a,b):
            case=experiments._case(report,16,"organization_sequence",
                pairs.index(tuple(sorted((ids[a],ids[b])))),frames[16]["journal_hash"],start_tick=2)
            return {s["tick"]:s for s in case["observation"]["steps"]}
        ac,cg=pair_steps("A","C"),pair_steps("C","G")
        def norm_step(steps,tick,key=root):
            row=next(r for r in steps[tick]["pair_norm_changes"] if r["norm"]["record_id"]==key)
            canonical=frames[tick]["phenomena"]["transitions"]["norm_organization_diffusion_changes"][row["transition_index"]]
            self.assertEqual(row["norm"],canonical["norm"])
            for entry in row["organizations"]:
                for side in ("before","after"):
                    source=canonical[side]
                    expected=None if source is None else next((r for r in source["organizations"]
                        if r["organization"]==entry["organization"]),None)
                    self.assertEqual(entry[side],expected)
            return row
        self.assertEqual(ac[2]["pair_norm_changes"],[])
        self.assertEqual(cg[2]["pair_norm_changes"],[])
        self.assertEqual(norm_step(ac,4)["deliveries"],[delivered])
        self.assertEqual(norm_step(ac,5)["deliveries"],[])
        authority={r["organization"]:r["after"] for r in norm_step(ac,6)["organizations"]}
        self.assertTrue(any(m["governing"] for m in authority[ids["A"]]["motions"]))
        self.assertEqual([m["status"] for m in authority[ids["C"]]["motions"]],["rejected"])
        self.assertFalse(any(m["governing"] for m in authority[ids["C"]]["motions"]))
        self.assertEqual(norm_step(ac,9,other)["norm"]["alternative_to"],root)
        carried=norm_step(cg,13)
        self.assertEqual(carried["deliveries"],[])
        self.assertEqual(carried["membership_exposure"],joined["membership_exposure"])
        self.assertEqual(norm_step(cg,14)["deliveries"],[dual])
        self.assertEqual(norm_step(cg,15)["deliveries"],[])
        self.assertEqual(cg[16]["pair_norm_changes"],[])
        self.assertTrue(all(not f["organization_network"]["edges"] and not f["organization_network"]["alliances"]
            for f in frames))
        self.assertEqual(SocietyObserver().refresh(journal),report)
        candidates=experiments.discover_phenomena(journal)["candidates"]
        candidate=next(c for c in candidates if c["kind"]=="norm_organization_diffusion_changes"
            and c["tick"]==13 and c["observation"]["norm"]["record_id"]==root)
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(case["observation"],joined)
        self.assertEqual(case["before"],frames[2])
        self.assertEqual(case["intermediate_frames"],frames[3:13])
        self.assertEqual(case,experiments.select_phenomenon(journals[13],**selection))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-cross-organization-norm-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[2].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        self.assertNotIn(norm,json.dumps(report))
        html=render_society_html(report)
        self.assertIn("Cross-organization norm evolution",html)
        self.assertIn("Norm exchange, carried receipts and independent authority",html)


    def test_organization_member_cooperation_structure_lifecycle(self):
        from sociolab import agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        actors="ABCDEFGH"
        leaders="ACEG"
        followers=dict(zip("BDFH",leaders))
        journal=society.initialize_society("fictional-organization-structures",
            {a:{"behavior":0,"goal":"choose voluntary collaborators"} for a in actors},received_at=RECEIPT)
        observer=SocietyObserver()
        report=observer.refresh(journal)
        journals=[journal]
        bodies={}
        # The agents choose actual partners. The observer never assigns
        # group-level edges or modifies the organizations' authority.
        initial={("A","C"),("E","G")}
        merged=initial|{("C","E")}
        rearranged={("A","E"),("C","G")}
        linked=rearranged|{("A","G")}
        targets={1:set(),2:set(),3:initial,4:merged,5:initial,6:rearranged,
            7:linked,8:linked|{("C","E")},9:set(),10:set()}

        def institution(dataset,tick,context):
            return {"activity_type":"shared workshop","invited":list(actors),
                "capacity":8,"resource_budget":8,"resource_per_attendee":1}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            desired={other for edge in targets[tick] if actor in edge for other in edge if other!=actor}
            decision={"activity":view["opportunities"][0]["activity"],"behavior":view["behavior"],
                "goal":view["goal"],"collaborate_with":sorted(desired),
                "withdraw_from":sorted(set(view["neighbors"])-desired),"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==4 and actor in "CF":
                decision["behavior"]=1
            if tick==6 and actor=="C":
                decision["goal"]="choose new partners"
            if tick==10 and actor in "EF":
                decision["behavior"]=2
            if tick==1 and actor in leaders:
                decision["collective_proposal"]={"name":actor+" workshop","charter":"Voluntary work",
                    "invitees":[next(f for f,a in followers.items() if a==actor)]}
            if tick==2 and actor in followers:
                decision["collective_responses"]={view["collectives"][0]["proposal_record_id"]:"accept"}
            return decision

        for tick in range(1,11):
            journal,audit,bodies=society.advance_society(journal,{"work":institution},
                {a:personal for a in actors},bodies=bodies,received_at=LATER)
            journals.append(journal)
            report=observer.refresh(journal)
        frames=report["frames"]
        ids={n["id"]:n["name"][0] for n in frames[2]["organization_network"]["nodes"]}
        def structure(tick):
            return frames[tick]["phenomena"]["state"]["organization_structure"]["member_cooperation"]
        def groups(tick):
            return sorted("".join(sorted(ids[a] for a in c["members"])) for c in structure(tick)["components"])
        def changes(tick):
            return frames[tick]["phenomena"]["transitions"]["organization_structure_changes"]
        self.assertEqual([groups(t) for t in range(11)],[[],[],[],["AC","EG"],["ACEG"],
            ["AC","EG"],["AE","CG"],["ACEG"],["ACEG"],[],[]])
        self.assertEqual([len(structure(t)["isolated_organizations"]) for t in range(11)],
            [0,0,4,0,0,0,0,0,0,4,4])
        self.assertEqual([c["kind"] for t in range(1,11) for c in changes(t)],
            ["formed","formed","merged","split","reorganized","merged","rewired","disappeared"])
        self.assertTrue(all(c["layer"]=="member_cooperation" for t in range(1,11) for c in changes(t)))
        self.assertEqual(len(changes(6)[0]["overlaps"]),4)
        self.assertTrue(all(len(row["shared_members"])==1 for row in changes(6)[0]["overlaps"]))
        self.assertEqual(len(changes(6)[0]["pair_changes"]),4)
        self.assertTrue(all(row["relationship_changes"] for row in changes(6)[0]["pair_changes"]))
        self.assertEqual(len(structure(4)["bridge_pairs"]),3)
        self.assertEqual(len(structure(4)["articulation_organizations"]),2)
        self.assertEqual(structure(8)["bridge_pairs"],[])
        self.assertEqual(structure(8)["components"][0]["same_roster_since_tick"],7)
        self.assertEqual(changes(10),[])
        from itertools import combinations
        pair=sorted(key for key,name in ids.items() if name in "AG")
        pairs=list(combinations(sorted(ids),2))
        selected=experiments._case(report,10,"organization_sequence",pairs.index(tuple(pair)),
            frames[10]["journal_hash"],start_tick=2)
        pair_steps={s["tick"]:s for s in selected["observation"]["steps"]}
        states=[pair_steps[t]["organization_network_context"]["member_cooperation"] for t in range(2,11)]
        self.assertEqual([r["connectivity"] for r in states],
            ["disconnected","disconnected","indirect","disconnected","disconnected",
             "direct","direct","disconnected","disconnected"])
        self.assertIsNone(states[0]["connectivity_change"])
        self.assertEqual(states[0]["structure_transition_indices"],[])
        self.assertEqual(states[2]["connectivity_change"],{"before":"disconnected","after":"indirect"})
        self.assertEqual(states[2]["structure_transition_indices"],[0])
        self.assertNotIn(pair,states[2]["components"][0]["ties"])
        self.assertEqual(len(states[2]["components"][0]["ties"]),3)
        self.assertIsNone(states[6]["connectivity_change"])
        self.assertEqual(states[6]["structure_transition_indices"],[0])
        self.assertIn(pair,states[6]["components"][0]["ties"])
        self.assertIsNone(states[-1]["connectivity_change"])
        self.assertEqual(states[-1]["structure_transition_indices"],[])
        for step in pair_steps.values():
            for layer in ("formal_cooperation","shared_membership"):
                row=step["organization_network_context"][layer]
                self.assertEqual(row["connectivity"],"disconnected")
                self.assertIsNone(row["connectivity_change"])
                self.assertEqual(row["structure_transition_indices"],[])
        transitions=frames[4]["phenomena"]["transitions"]
        cross,=transitions["cross_layer_evolution"]
        refs=cross["transition_indices"]
        self.assertEqual(cross["actors"],["C","E"])
        self.assertEqual(cross["context_start_tick"],3)
        self.assertEqual([transitions["actor_evolution"][i]["actor"] for i in refs["actor_evolution"]],["C"])
        self.assertEqual([transitions["organization_structure_changes"][i]["kind"]
            for i in refs["organization_structure_changes"]],["merged"])
        self.assertEqual(refs["norm_institutionalization_changes"],[])
        self.assertEqual(cross["norm_record_ids"],[])
        self.assertEqual(frames[3]["phenomena"]["transitions"]["cross_layer_evolution"],[])
        self.assertEqual(frames[5]["phenomena"]["transitions"]["cross_layer_evolution"],[])
        for frame in frames:
            state=frame["phenomena"]["state"]["organization_structure"]
            self.assertEqual(state["formal_cooperation"]["components"],[])
            self.assertEqual(state["shared_membership"]["components"],[])
            self.assertEqual(frame["organization_network"]["alliances"],[])
        self.assertEqual(SocietyObserver().refresh(journal),report)
        candidate=next(c for c in experiments.discover_phenomena(journal)["candidates"]
            if c["tick"]==6 and c["kind"]=="organization_structure_changes")
        selection={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selection)
        self.assertEqual(case["observation"],changes(6)[0])
        cross_candidate=next(c for c in experiments.discover_phenomena(journal)["candidates"]
            if c["tick"]==4 and c["kind"]=="cross_layer_evolution")
        cross_selection={k:cross_candidate[k] for k in ("tick","kind","index","anchor")}
        cross_case=experiments.select_phenomenon(journal,**cross_selection)
        self.assertEqual(cross_case["observation"],cross)
        self.assertEqual(cross_case["before"],frames[3])
        self.assertEqual(cross_case,experiments.select_phenomenon(journals[4],**cross_selection))
        html=render_society_html(report)
        self.assertIn("Cross-layer evolution",html)
        self.assertIn("Independent network projections (direct, indirect, disconnected, inactive)",html)
        selector={"tick":10,"kind":"cross_layer_sequence","index":0,
            "anchor":frames[10]["journal_hash"],"start_tick":3}
        trajectory=experiments.select_phenomenon(journal,**selector)
        observed=trajectory["observation"]
        steps={s["tick"]:s for s in observed["steps"]}
        self.assertEqual(observed["seed"]["tick"],4)
        self.assertEqual(observed["seed"]["actors"],["C","E"])
        self.assertEqual(list(steps),list(range(3,11)))
        self.assertEqual(steps[3]["phase"],"baseline")
        self.assertEqual(steps[3]["transition_indices"],{})
        self.assertEqual(steps[4]["phase"],"seed")
        self.assertEqual(steps[4]["relationship_status"],"positive_tie")
        self.assertEqual(steps[5]["relationship_status"],"no_positive_tie")
        refs=steps[5]["transition_indices"]
        self.assertEqual([frames[5]["phenomena"]["transitions"]["organization_structure_changes"][i]["kind"]
            for i in refs["organization_structure_changes"]],["split"])
        self.assertEqual(steps[6]["transition_indices"]["relationship_changes"],[])
        self.assertTrue(steps[6]["other_incident_relationship_indices"])
        self.assertEqual(steps[8]["relationship_status"],"positive_tie")
        self.assertEqual(steps[9]["relationship_status"],"no_positive_tie")
        refs=steps[10]["transition_indices"]
        self.assertEqual([frames[10]["phenomena"]["transitions"]["actor_evolution"][i]["actor"]
            for i in refs["actor_evolution"]],["E"])
        self.assertEqual(refs["relationship_changes"],[])
        self.assertEqual(refs["organization_structure_changes"],[])
        self.assertEqual(steps[10]["phase"],"follow_up")
        clipped={**selector,"tick":8,"anchor":frames[8]["journal_hash"]}
        self.assertEqual(experiments.select_phenomenon(journal,**clipped),
            experiments.select_phenomenon(journals[8],**clipped))
        fork,_,lineage=experiments.fork_phenomenon_experiment(journal,trajectory,
            run_id="fictional-cross-layer-sequence-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[3].records)
        self.assertFalse(lineage["future_source_records_inherited"])
        with self.assertRaisesRegex(ValueError,"seed before the end tick"):
            experiments.select_phenomenon(journal,**{**selector,"index":9999})
        macro_selector={"tick":10,"kind":"structure_sequence","index":0,
            "anchor":frames[10]["journal_hash"],"start_tick":2}
        macro=experiments.select_phenomenon(journal,**macro_selector)
        trace=macro["observation"]
        steps={s["tick"]:s for s in trace["steps"]}
        self.assertEqual(trace["seed"]["layer"],"member_cooperation")
        self.assertEqual(trace["seed"]["tick"],3)
        self.assertEqual(steps[4]["structural_change_kinds"],["merged"])
        self.assertEqual(set(steps[4]["tracked_members"]),set(ids))
        self.assertEqual(steps[4]["transition_indices"]["cross_layer_evolution"],[0])
        self.assertEqual(steps[5]["structural_change_kinds"],["split"])
        self.assertEqual(steps[6]["structural_change_kinds"],["reorganized"])
        self.assertEqual(steps[8]["structural_change_kinds"],["rewired"])
        self.assertEqual(steps[9]["phase"],"disappeared")
        self.assertEqual(steps[10]["phase"],"after_disappearance")
        refs=steps[10]["transition_indices"]
        self.assertEqual([frames[10]["phenomena"]["transitions"]["actor_evolution"][i]["actor"]
            for i in refs["actor_evolution"]],["E","F"])
        self.assertEqual(refs["relationship_changes"],[])
        self.assertEqual(trace["disappearance"]["tick"],9)
        fork,_,lineage=experiments.fork_phenomenon_experiment(journal,macro,
            run_id="fictional-macro-structure-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[2].records)
        self.assertFalse(lineage["future_source_records_inherited"])
        self.assertIn("--kind cross_layer_sequence",render_society_html(report))
        self.assertEqual(experiments.select_phenomenon(journals[6],**selection),case)
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-organization-reorganization-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[5].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        self.assertIn("Organization structure",render_society_html(report))


    def test_organization_stances_multilateral_alliances_and_behavior_feedback(self):
        from sociolab import agent_society as society, agent_observer as observation
        from sociolab.agent_observer_html import render_society_html
        from sociolab import agent_llm as llm
        actors=("A","B","C","D","E","F")
        journal=society.initialize_society("fictional-organizational-alliances",
            {a:{"behavior":0,"goal":"observe social change"} for a in actors},received_at=RECEIPT)
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]
        bodies={}

        def institution(dataset,tick,context):
            return {"activity_type":"founding discussion","invited":list(actors),
                "capacity":6,"resource_budget":6,"resource_per_attendee":1}

        def policy(view):
            actor,tick=view["actor"],view["tick"]
            groups=view["collectives"]
            result={"activity":view["opportunities"][0]["activity"] if tick==1 else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor in ("A","C","E"):
                result["collective_proposal"]={"name":{"A":"studio","C":"library","E":"guild"}[actor],
                    "charter":"Shared public resources","invitees":[{"A":"B","C":"D","E":"F"}[actor]]}
            if tick==2 and actor in ("B","D","F"):
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if tick>=3 and groups:
                group=groups[0]
                options=group["organization_relation_options"]
                kind=None
                terms=None
                if actor=="A" and tick in (3,11,15):
                    kind="alliance_offer"
                    terms={"counterparties":options["alliance_counterparties"],
                        "purpose":{3:"share knowledge",11:"second invitation",15:"third invitation"}[tick]}
                if (actor,tick) in (("C",5),("E",7),("C",13),("E",13),("E",9)):
                    kind={5:"alliance_accept",7:"alliance_accept",9:"alliance_exit",
                        13:"alliance_accept" if actor=="C" else "alliance_decline"}[tick]
                    self.assertEqual(len(options[kind]),1)
                    terms={"offer_record_id":options[kind][0]["offer_record_id"]}
                if (actor,tick) in (("E",5),("C",7)):
                    relation="competition" if actor=="E" else "conflict"
                    target_name="studio" if actor=="E" else "guild"
                    target=next(p["id"] for p in view["organization_context"]["organizations"] if p["name"]==target_name)
                    self.assertIn(target,options["stance_targets"][relation])
                    kind="stance_declare"
                    terms={"counterparty":target,"relation":relation,"purpose":"different priorities"}
                if (actor,tick) in (("C",9),("E",11)):
                    kind="stance_end"
                    terms={"declaration_record_id":options["stance_end"][0]["declaration_record_id"]}
                if kind:
                    result["collective_motion"]={"proposal_record_id":group["proposal_record_id"],
                        "kind":kind,"terms":terms}
                    schema=llm._personal_schema(view)
                    self.assertIn(kind,json.dumps(schema))
                ballots={4:"AB",6:"CDEF",8:"CDEF",10:"CDEF",12:"ABEF",14:"CDEF",16:"AB"}
                if actor in ballots.get(tick,""):
                    ids=group["allowed_motion_votes"]
                    self.assertEqual(len(ids),1)
                    result["collective_votes"]={ids[0]:{"approve":True,"resource_units":0}}
                if actor=="D" and tick==17:
                    result["collective_responses"]={group["proposal_record_id"]:"withdraw"}
            if actor=="A" and view["organization_context"]["alliances"]:
                result["behavior"]=2
                result["goal"]="respond to observed coalition"
            return result

        policies={a:policy for a in actors}
        for tick in range(1,19):
            journal,audit,bodies=society.advance_society(journal,
                {"discussion":institution} if tick==1 else {},policies,bodies=bodies,received_at=LATER)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            if tick==4:
                def unauthorized(view):
                    result=policy(view)
                    result["collective_motion"]={"proposal_record_id":view["collectives"][0]["proposal_record_id"],
                        "kind":"alliance_accept","terms":{"offer_record_id":
                            frames[-1]["organization_network"]["alliances"][0]["offer_record_id"]}}
                    return result
                with self.assertRaisesRegex(ValueError,"not eligible at the prior committed tick"):
                    society.advance_society(journal,{}, {**policies,"A":unauthorized},
                        bodies=bodies,received_at=LATER)

        networks=[f["organization_network"] for f in frames]
        self.assertEqual(networks[4]["alliances"][0]["status"],"offered")
        self.assertEqual(len(networks[6]["alliances"][0]["authorizations"]),2)
        self.assertEqual(networks[6]["alliance_memberships"],[])
        self.assertEqual(len(networks[6]["stance_edges"]),1)
        self.assertEqual(networks[8]["alliances"][0]["status"],"active")
        self.assertEqual(len(networks[8]["alliance_memberships"]),3)
        self.assertEqual({s["relation"] for s in networks[8]["stance_edges"]},{"competition","conflict"})
        pairs=frames[8]["phenomena"]["transitions"]["organization_pair_changes"]
        self.assertEqual(len(pairs),3)
        self.assertTrue(all(p["after"]["alliances"]==[networks[8]["alliances"][0]["offer_record_id"]]
            and not p["after"]["personal_connections"] and not p["relationship_changes"] for p in pairs))
        conflict=next(p for p in pairs if any(s["relation"]=="conflict" for s in p["after"]["stances"]))
        self.assertEqual(conflict["changed_layers"],["stances","alliances"])
        ended=next(p for p in frames[10]["phenomena"]["transitions"]["organization_pair_changes"]
            if p["organizations"]==conflict["organizations"])
        self.assertEqual(ended["after"]["alliances"],[])
        self.assertEqual(ended["after"]["stances"],[])
        self.assertEqual(ended["relationship_changes"],[])
        from sociolab import agent_experiments as experiments
        from itertools import combinations
        ordered_pairs=list(combinations(sorted(n["id"] for n in networks[2]["nodes"]),2))
        chosen=tuple(conflict["organizations"])
        interval=experiments.select_phenomenon(journal,tick=12,kind="organization_sequence",
            index=ordered_pairs.index(chosen),anchor=frames[12]["journal_hash"],start_tick=2)
        steps={s["tick"]:s for s in interval["observation"]["steps"]}
        self.assertIsNone(steps[2]["pair_context"])
        self.assertEqual(steps[8]["pair_change"],conflict)
        self.assertEqual(steps[8]["pair_context"]["alliances"],[networks[8]["alliances"][0]["offer_record_id"]])
        self.assertIsNone(steps[9]["pair_change"])
        self.assertEqual(steps[9]["pair_context"],steps[8]["pair_context"])
        self.assertEqual(steps[10]["pair_change"],ended)
        self.assertIsNone(steps[10]["pair_context"])
        self.assertEqual(steps[8]["formal_cooperation"]["alliances"],[networks[8]["alliances"][0]])
        self.assertEqual(steps[8]["formal_cooperation"]["stances"],[s for s in networks[8]["stances"]
            if {s["source"],s["target"]}==set(chosen)])
        self.assertEqual(steps[9]["formal_cooperation_changes"],[])
        self.assertEqual(steps[10]["formal_cooperation"]["alliances"],[networks[10]["alliances"][0]])
        self.assertEqual(steps[10]["formal_cooperation"]["alliances"][0]["status"],"active")
        self.assertFalse(set(chosen)<=set(steps[10]["formal_cooperation"]["alliances"][0]["members"]))
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="A")
            for f in frames[:10]],[0]*9+[2])
        self.assertEqual(networks[10]["alliances"][0]["status"],"active")
        self.assertEqual(len(networks[10]["alliance_memberships"]),2)
        self.assertEqual(networks[10]["alliances"][0]["departures"][0]["reason"],"authorized_exit")
        self.assertEqual([s["relation"] for s in networks[10]["stance_edges"]],["competition"])
        self.assertEqual(networks[12]["stance_edges"],[])
        self.assertEqual(networks[14]["alliances"][1]["status"],"declined")
        self.assertEqual(len(networks[14]["alliances"][1]["authorizations"]),1)
        self.assertEqual(networks[16]["alliances"][2]["status"],"offered")
        self.assertEqual(networks[17]["alliances"][2]["status"],"cancelled_authority")
        self.assertEqual(networks[17]["alliances"][0]["status"],"terminated")
        self.assertEqual(networks[17]["alliances"][0]["departures"][-1]["reason"],"dissolution")
        self.assertEqual(networks[17]["alliance_memberships"],[])
        def formal(tick):
            return frames[tick]["phenomena"]["state"]["organization_structure"]["formal_cooperation"]
        def structure_changes(tick):
            return frames[tick]["phenomena"]["transitions"]["organization_structure_changes"]
        self.assertEqual(formal(6)["components"],[])
        self.assertEqual(len(formal(6)["isolated_organizations"]),3)
        self.assertEqual(len(formal(8)["components"]),1)
        self.assertEqual(len(formal(8)["components"][0]["ties"]),3)
        self.assertEqual(formal(8)["bridge_pairs"],[])
        self.assertEqual([c["kind"] for c in structure_changes(8)],["formed"])
        self.assertEqual(structure_changes(9),[])
        self.assertEqual([c["kind"] for c in structure_changes(10)],["membership_changed"])
        self.assertEqual(len(formal(10)["bridge_pairs"]),1)
        self.assertEqual([c["kind"] for c in structure_changes(17)],["disappeared"])
        self.assertEqual(structure_changes(17)[0]["organizations_dissolved"],
            [next(n["id"] for n in networks[17]["nodes"] if n["name"]=="library")])
        self.assertTrue(all(not f["phenomena"]["state"]["organization_structure"]["member_cooperation"]["components"]
            for f in frames))
        for f in frames:
            self.assertEqual(f["graphs"]["relation"]["edges"],[])
            self.assertEqual(f["organization_network"]["edges"],[])
            self.assertEqual(f["organization_network"]["resource_flows"],[])
            self.assertTrue(all(g["treasury"]["balance"]==0 for g in f["collectives"]))
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        corrupted=journal.to_dict()
        motion=next(r for r in corrupted["records"] if r["kind"]=="collective.motion.observed"
            and r["payload"]["kind"]=="alliance_accept")
        motion["payload"]["terms"]["offer_record_id"]=motion["record_id"]
        with self.assertRaises(ValueError):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        html=render_society_html(report)
        self.assertIn("Multilateral alliances",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE",
            "actual_model_inference":False,"ticks":[f["tick"] for f in frames],
            "alliance_membership_counts":[len(n["alliance_memberships"]) for n in networks],
            "stance_counts":[len(n["stance_edges"]) for n in networks],
            "actor_a_behavior":[next(p["behavior"] for p in f["personal"] if p["actor"]=="A") for f in frames],
            "alliances":networks[-1]["alliances"],"stances":networks[-1]["stances"],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_ORGANIZATION_RELATIONS_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"organization-relations"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_joint_activities_authorized_resources_and_realized_coevolution(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm
        from sociolab.agent_observer_html import render_society_html
        actors=("A","B","C","D","E","F")
        journal=society.initialize_society("fictional-joint-activities",
            {a:{"behavior":0,"goal":"choose voluntary opportunities"} for a in actors},received_at=RECEIPT)
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]
        bodies={}

        def institution(dataset,tick,context):
            return {"activity_type":"founding discussion","invited":list(actors),
                "capacity":6,"resource_budget":6,"resource_per_attendee":1}

        def policy(view):
            actor,tick=view["actor"],view["tick"]
            groups=view["collectives"]
            opportunities=view["opportunities"]
            result={"activity":opportunities[0]["activity"] if tick==1 else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor in "ACE":
                result["collective_proposal"]={"name":{"A":"studio","C":"library","E":"guild"}[actor],
                    "charter":"Share learning opportunities","invitees":[{"A":"B","C":"D","E":"F"}[actor]]}
            if tick==2 and actor in "BDF":
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if tick>=3 and groups:
                group=groups[0]
                group_id=group["proposal_record_id"]
                organizations={p["name"]:p["id"] for p in view["organization_context"]["organizations"]}
                joint=group["joint_activity_options"]
                relations=group["organization_relation_options"]
                kind=None
                terms=None
                if tick==3 and actor in "ACE":
                    kind="activity"
                    terms={"activity_type":"funding","capacity":2,"resource_budget":0,"resource_per_attendee":1}
                if (actor,tick)==("A",6):
                    kind="agreement_offer"
                    terms={"counterparty":organizations["library"],"purpose":"joint workshops","resource_units":0}
                if (actor,tick)==("E",6):
                    kind="alliance_offer"
                    terms={"counterparties":relations["alliance_counterparties"],"purpose":"cooperative learning"}
                if (actor,tick) in (("A",8),("C",10)):
                    kind="alliance_accept"
                    terms={"offer_record_id":relations[kind][0]["offer_record_id"]}
                if (actor,tick)==("C",8):
                    kind="agreement_accept"
                    terms={"offer_record_id":group["agreement_options"]["accept"][0]["offer_record_id"]}
                if (actor,tick) in (("A",10),("E",15),("A",20),("A",24),("A",28)):
                    kind="joint_activity_offer"
                    n=2 if tick==10 else 3
                    relation=next(r for r in joint["relations"] if len(r["parties"])==n)
                    allocations={p:0 for p in relation["parties"]}
                    if tick==10:
                        allocations.update({organizations["studio"]:4,organizations["library"]:2})
                    elif tick==20:
                        allocations[organizations["studio"]]=100
                    else:
                        allocations.update({p:2 for p in allocations})
                    terms={"relation_record_id":relation["relation_record_id"],"activity_type":{
                        10:"bilateral workshop",15:"alliance forum",20:"unfunded workshop",
                        24:"declined forum",28:"invalidated forum"}[tick],
                        "capacity":3,"resource_per_attendee":2,"allocations":allocations}
                if (actor,tick) in (("C",12),("A",17),("C",17),("C",22),("E",22),("E",26),("C",30)):
                    kind="joint_activity_accept"
                    self.assertEqual(len(joint[kind]),1)
                    terms={"offer_record_id":joint[kind][0]["offer_record_id"]}
                if (actor,tick)==("C",26):
                    kind="joint_activity_decline"
                    terms={"offer_record_id":joint[kind][0]["offer_record_id"]}
                if (actor,tick)==("E",30):
                    kind="alliance_exit"
                    terms={"offer_record_id":relations[kind][0]["offer_record_id"]}
                if kind:
                    result["collective_motion"]={"proposal_record_id":group_id,"kind":kind,"terms":terms}
                    self.assertIn(kind,json.dumps(llm._personal_schema(view)))
                ballots={4:"ABCDEF",7:"ABEF",9:"ABCD",11:"ABCD",13:"CD",
                    16:"EF",18:"ABCD",21:"AB",23:"CDEF",25:"AB",27:"CDEF",
                    29:"AB",31:"CDEF"}
                if actor in ballots.get(tick,""):
                    ids=group["allowed_motion_votes"]
                    self.assertEqual(len(ids),1)
                    result["collective_votes"]={ids[0]:{"approve":True,
                        "resource_units":{"A":5,"B":5,"C":4,"D":4,"E":3,"F":3}[actor] if tick==4 else 0}}
            if tick==14 and actor in "ABCD":
                self.assertEqual(len(opportunities),1)
                self.assertEqual(opportunities[0]["invited"],["A","B","C","D"])
                if actor in "AC":
                    result["activity"]=opportunities[0]["activity"]
                    result["collaborate_with"]=["C" if actor=="A" else "A"]
            if tick==14 and actor in "EF":
                self.assertEqual(opportunities,[])
            if tick==19:
                self.assertEqual(len(opportunities),1)
                self.assertEqual(opportunities[0]["invited"],list(actors))
            if tick==15 and actor=="C":
                settled=[a for a in view["organization_context"]["joint_activities"]
                    if a["status"]=="executed" and actor in a["attended"]]
                self.assertEqual(len(settled),1)
                result["behavior"]=3
                result["goal"]="continue cross-organization cooperation"
            return result

        policies={a:policy for a in actors}
        for tick in range(1,33):
            journal,audit,bodies=society.advance_society(journal,
                {"discussion":institution} if tick==1 else {},policies,bodies=bodies,received_at=LATER)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            if tick==11:
                offer=frames[-1]["organization_network"]["joint_activities"][0]["offer_record_id"]
                def outsider(view):
                    result=policy(view)
                    result["collective_motion"]={"proposal_record_id":view["collectives"][0]["proposal_record_id"],
                        "kind":"joint_activity_accept","terms":{"offer_record_id":offer}}
                    return result
                with self.assertRaisesRegex(ValueError,"joint activity motion is not eligible"):
                    society.advance_society(journal,{}, {**policies,"E":outsider},bodies=bodies,received_at=LATER)

        def accounts(tick):
            return {g["name"]:g["treasury"] for g in frames[tick]["collectives"]}
        def joint(tick):
            return frames[tick]["organization_network"]["joint_activities"]
        self.assertEqual(joint(11)[0]["status"],"offered")
        self.assertEqual(accounts(11)["studio"]["reserved"],0)
        self.assertEqual(joint(13)[0]["status"],"approved")
        self.assertEqual(accounts(13)["studio"]["reserved"],4)
        self.assertEqual(accounts(13)["library"]["reserved"],2)
        self.assertEqual(joint(14)[0]["status"],"executed")
        self.assertEqual(joint(14)[0]["attended"],["A","C"])
        self.assertEqual(joint(14)[0]["resource_used"],4)
        self.assertEqual(accounts(14)["studio"]["spent"],3)
        self.assertEqual(accounts(14)["library"]["spent"],1)
        self.assertEqual(accounts(14)["studio"]["balance"],7)
        self.assertEqual(accounts(14)["library"]["balance"],7)
        self.assertEqual(accounts(14)["guild"]["balance"],6)
        self.assertEqual(joint(18)[1]["status"],"approved")
        self.assertEqual(sum(a["reserved"] for a in accounts(18).values()),6)
        self.assertEqual(joint(19)[1]["status"],"executed")
        self.assertEqual(joint(19)[1]["attended"],[])
        self.assertEqual(joint(19)[1]["resource_used"],0)
        feedback=lambda tick:frames[tick]["phenomena"]["transitions"]["organization_activity_feedback"]
        cross=feedback(14)[0]
        self.assertEqual(cross["execution"]["authority_kind"],"joint_activity_offer")
        self.assertEqual(cross["execution"]["attended"],["A","C"])
        self.assertEqual(len(cross["execution"]["organizations"]),2)
        self.assertEqual(cross["relationship_changes"][0]["shared_organizations"],[])
        self.assertEqual(cross["relationship_changes"][0]["attendance_context"],"both_attended")
        pair=next(p for p in frames[14]["phenomena"]["transitions"]["organization_pair_changes"]
            if p["organizations"]==cross["execution"]["organizations"])
        connection=next(e for e in pair["after"]["personal_connections"]
            if e["layer"]=="cooperation" and (e["source"],e["target"])==("A","C"))
        self.assertEqual(len(connection["source_organizations"]),1)
        self.assertEqual(len(connection["target_organizations"]),1)
        self.assertNotEqual(connection["source_organizations"],connection["target_organizations"])
        self.assertTrue(any(e["layer"]=="cooperation" and (e["source"],e["target"])==("A","C")
            and e["evidence_record_ids"] for e in pair["relationship_changes"]))
        self.assertEqual([p["after"]["cooperation_ties"] for p in cross["party_structure"]],[[],[]])
        structures=frames[14]["phenomena"]["state"]["organization_structure"]
        self.assertEqual(len(structures["formal_cooperation"]["components"][0]["members"]),3)
        self.assertEqual(structures["member_cooperation"]["components"][0]["members"],pair["organizations"])
        self.assertEqual(structures["member_cooperation"]["components"][0]["ties"],[pair["organizations"]])
        changes=frames[14]["phenomena"]["transitions"]["organization_structure_changes"]
        self.assertEqual([(c["layer"],c["kind"]) for c in changes],[("member_cooperation","formed")])
        self.assertEqual(changes[0]["pair_changes"],[pair])
        later=feedback(15)[0]
        self.assertEqual(later["phase"],"next_round")
        self.assertEqual(later["execution"]["tick"],14)
        self.assertEqual(later["member_changes"][0]["actor"],"C")
        self.assertEqual(later["member_changes"][0]["attendance"],"attended")
        self.assertEqual(later["member_changes"][0]["personal_changes"]["behavior"]["after"],3)
        empty=feedback(19)[0]
        self.assertEqual(empty["execution"]["status"],"cancelled")
        self.assertEqual(empty["execution"]["attended"],[])
        self.assertEqual(empty["execution"]["resource_used"],0)
        self.assertEqual(empty["execution"]["cooperation_actions"],[])
        self.assertEqual(feedback(20)[0]["execution"],empty["execution"])
        self.assertEqual([f["tick"] for f in frames[21:] if feedback(f["tick"])],[])
        from sociolab import agent_experiments as experiments
        candidate=next(c for c in experiments.discover_phenomena(journal)["candidates"]
            if c["kind"]=="organization_activity_feedback" and c["tick"]==15)
        case=experiments.select_phenomenon(journal,**{k:candidate[k] for k in ("tick","kind","index","anchor")})
        self.assertEqual(case["observation"],later)
        self.assertEqual(case["before"],frames[13])
        self.assertEqual(case["intermediate_frames"],[frames[14]])
        self.assertEqual(case["after"],frames[15])
        from itertools import combinations
        parties=cross["execution"]["organizations"]
        pairs=list(combinations(sorted(g["proposal_record_id"] for g in frames[13]["collectives"]
            if g["status"]=="formed"),2))
        # Select the existing committed interval, without another replay.
        pair_case=experiments._case(report,32,"organization_sequence",pairs.index(tuple(parties)),
            frames[32]["journal_hash"],start_tick=13)
        pair_steps={s["tick"]:s for s in pair_case["observation"]["steps"]}
        self.assertEqual(pair_steps[13]["formal_cooperation_changes"],[])
        self.assertEqual(pair_steps[13]["formal_cooperation"]["joint_activities"],[joint(13)[0]])
        for tick,step in pair_steps.items():
            network=frames[tick]["organization_network"]
            self.assertEqual(step["formal_cooperation"]["joint_activities"],
                [r for r in network["joint_activities"] if set(parties)<=r["allocations"].keys()])
            for layer,row in step["organization_network_context"].items():
                canonical=frames[tick]["phenomena"]["state"]["organization_structure"][layer]
                self.assertEqual(row["components"],[r for r in canonical["components"] if set(parties).intersection(r["members"])])
                self.assertEqual(row["isolated_organizations"],[r for r in canonical["isolated_organizations"] if r in parties])
        settled=pair_steps[14]["formal_cooperation"]["joint_activities"][0]
        self.assertEqual(settled["charges"],joint(14)[0]["charges"])
        self.assertEqual(sorted(settled["charges"].values()),[1,3])
        self.assertEqual(sum(settled["charges"].values()),settled["resource_used"])
        change,=pair_steps[14]["formal_cooperation_changes"]
        self.assertEqual((change["kind"],change["before"]["status"],change["after"]["status"]),
            ("joint_activities","approved","executed"))
        forum=pair_steps[19]["formal_cooperation"]["joint_activities"][1]
        self.assertEqual(len(forum["allocations"]),3)
        self.assertEqual(sum(forum["charges"].values()),0)
        self.assertEqual(pair_steps[32]["formal_cooperation"]["joint_activities"],joint(32))
        self.assertEqual(pair_steps[32]["formal_cooperation"]["resource_flows"],[])
        self.assertEqual(pair_steps[32]["member_relationships"]["cooperation"],frames[32]["graphs"]["relation"]["edges"])
        self.assertEqual(pair_steps[13]["pair_connection_changes"],[])
        connection,=pair_steps[14]["pair_connection_changes"]
        self.assertEqual((connection["layer"],connection["source"],connection["target"]),("cooperation","A","C"))
        self.assertIsNone(connection["before_edge"])
        self.assertIsNone(connection["before_context"])
        self.assertEqual(connection["after_edge"],frames[14]["graphs"]["relation"]["edges"][0])
        self.assertEqual(connection["relationship_change"],next(r for r in
            frames[14]["phenomena"]["transitions"]["relationship_changes"]
            if (r["layer"],r["source"],r["target"])==("cooperation","A","C")))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-joint-activity-feedback-fork",bodies=bodies)
        self.assertEqual(fork.records,journal.records[:frames[13]["receipt_cutoff"]])
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        self.assertEqual(accounts(19),accounts(14))
        self.assertEqual([a["status"] for a in joint(32)],
            ["executed","executed","unfunded","declined","cancelled_relation"])
        self.assertEqual(accounts(32),accounts(14))
        self.assertEqual([f["tick"] for f in frames if any(i["organizer"].startswith("@collective:joint:")
            for i in f["institutional"])],[14,19])
        for f in frames:
            current=[g["treasury"] for g in f["collectives"]]
            self.assertEqual(sum(a["balance"] for a in current),sum(a["contributed"]-a["spent"] for a in current))
            self.assertTrue(all(a["balance"]>=a["reserved"]>=0 for a in current))
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0]*14+[1]*19)
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="C")
            for f in frames],[0]*15+[3]*18)
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        corrupted=journal.to_dict()
        offer=next(r for r in corrupted["records"] if r["kind"]=="activity.opportunity.observed"
            and r["payload"]["organizer"].startswith("@collective:joint:"))
        offer["payload"]["resource_budget"]+=1
        with self.assertRaisesRegex(ValueError,"collective offer differs"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        html=render_society_html(report)
        self.assertIn("Cross-organization joint activities",html)
        self.assertIn("Formal relations, resource flows and joint settlements",html)
        self.assertIn("Collective activity feedback",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE",
            "actual_model_inference":False,"ticks":[f["tick"] for f in frames],
            "activities":joint(32),"accounts":accounts(32),
            "personal_edges":[len(f["graphs"]["relation"]["edges"]) for f in frames],
            "actor_c_behavior":[next(p["behavior"] for p in f["personal"] if p["actor"]=="C") for f in frames],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_JOINT_ACTIVITIES_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"joint-activities"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("organization-pair-case.json",pair_case),
                    ("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_organization_strategy_advice_authority_and_realized_feedback(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash
        actors=("A","B","C","D","E")
        observer=observation.SocietyObserver()
        frames=[]
        advisor_calls=[]

        def advisor(view):
            advisor_calls.append((view["tick"],view["name"]))
            self.assertNotIn("messages",view)
            self.assertNotIn("member_goals",view)
            self.assertEqual(sum(b["count"] for b in view["member_behavior_counts"]),len(view["members"]))
            advice=None
            if view["name"]=="studio":
                if view["tick"] in (6,9):
                    funding=view["recent_motions"][0]
                    self.assertEqual(funding["status"],"executed")
                    self.assertEqual(funding["resource_used"],2)
                    self.assertEqual(view["treasury"]["available"],4)
                    advice={"goal":"expand" if view["tick"]==6 else "cooperate",
                        "strategy":"increase outreach" if view["tick"]==6 else "seek a bilateral agreement",
                        "rationale":"observed two voluntary attendees"}
                elif view["tick"]==16:
                    self.assertEqual(view["current_strategy"]["goal"],"cooperate")
                    self.assertEqual(view["treasury"]["available"],2)
                    self.assertEqual(view["organization_context"]["resource_flows"][0]["units"],2)
                    advice={"goal":"conserve","strategy":"retain resources",
                        "rationale":"observed a settled transfer"}
            return {"recommendation":advice,"delegated_activity":None,"delegated_negotiation":None}

        def policy(view):
            actor,tick=view["actor"],view["tick"]
            groups=view["collectives"]
            opportunities=view["opportunities"]
            result={"activity":opportunities[0]["activity"] if tick==1 else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor in "AD":
                result["collective_proposal"]={"name":"studio" if actor=="A" else "library",
                    "charter":"Voluntary learning","invitees":["B","C"] if actor=="A" else ["E"]}
            if tick==2 and actor in "BCE":
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if tick>=3 and groups:
                group=groups[0]
                group_id=group["proposal_record_id"]
                kind=None
                terms=None
                if actor=="A" and tick==3:
                    kind="activity"
                    terms={"activity_type":"funding discussion","capacity":3,
                        "resource_budget":2,"resource_per_attendee":1}
                if actor=="A" and tick in (7,10,17):
                    self.assertTrue(group["strategy_advice_eligible"])
                    advice=group["strategy_advice"]
                    self.assertEqual(advice["tick"],tick-1)
                    kind="strategy"
                    terms={**advice["recommendation"],"prior_strategy_record_id":advice["prior_strategy_record_id"],
                        "advice_record_id":advice["record_id"]}
                    self.assertIn(advice["record_id"],json.dumps(llm._personal_schema(view)))
                if actor=="A" and tick==12:
                    self.assertEqual(group["strategy_history"][-1]["goal"],"cooperate")
                    kind="agreement_offer"
                    terms={"counterparty":group["agreement_options"]["counterparties"][0]["proposal_record_id"],
                        "purpose":"share learning resources","resource_units":2}
                if actor=="D" and tick==14:
                    kind="agreement_accept"
                    terms={"offer_record_id":group["agreement_options"]["accept"][0]["offer_record_id"]}
                if actor=="A" and tick==20:
                    kind="strategy"
                    terms={"goal":"sustain","strategy":"continue on the remaining budget",
                        "rationale":"members withdrew; retain available units",
                        "prior_strategy_record_id":group["strategy_history"][-1]["record_id"],
                        "advice_record_id":None}
                if kind:
                    result["collective_motion"]={"proposal_record_id":group_id,"kind":kind,"terms":terms}
                ballots={4:"ABC",8:"ABC",11:"ABC",13:"ABC",15:"DE",18:"ABC",21:"AC"}
                if actor in ballots.get(tick,""):
                    ids=group["allowed_motion_votes"]
                    self.assertEqual(len(ids),1)
                    result["collective_votes"]={ids[0]:{"approve":not(tick==8 and actor=="B"),
                        "resource_units":2 if tick==4 else 0}}
                if (actor,tick) in (("B",18),("C",22)):
                    result["collective_responses"]={group_id:"withdraw"}
            if tick==5 and actor in "AB":
                result["activity"]=opportunities[0]["activity"]
            if tick==12 and actor=="D":
                studio=next(g for g in view["organization_context"]["organizations"] if g["name"]=="studio")
                self.assertEqual(studio["strategy"]["goal"],"cooperate")
                result["behavior"]=2
            return result

        class ScriptedProvider:
            identity={"scope":"DETERMINISTIC_FIXTURE_NOT_MODEL_INFERENCE"}
            def decide(self,role,subject,tick,context,schema):
                if role=="organization":
                    value=advisor(context)
                elif role=="personal":
                    value=policy(context["perception"])
                elif role=="social":
                    value={"opportunity":{"activity_type":"founding discussion",
                        "invitation":{"first":"A","additional":{a:True for a in actors[1:]}},
                        "capacity":5,"resource_budget":5,"resource_per_attendee":1} if tick==1 else None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,
                    "decision_hash":content_hash(value)}

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"population":{"mode":"scheduled","schedule":{}},"run_id":"fictional-organizational-strategy",
            "rounds":23,"organization_advisor":True,"memory_ticks":3,"environment":{"mode":"scheduled","agenda":[None]*23},
            "personal_agents":{a:{"behavior":0,"goal":"choose independently","persona":"fictional participant"}
                for a in actors},
            "social_agents":{"discussion":{"charter":"voluntary founding discussion","resource_limit":5,"capacity_limit":5}}}
        policies={a:policy for a in actors}

        published_bodies={}
        def publish(journal,private):
            published_bodies.update(private["bodies"])
            frame=observer.refresh(journal)["frames"][-1]
            frames.append(frame)
            tick=frame["tick"]
            if tick==6:
                def changed_advice(view):
                    result=policy(view)
                    result["collective_motion"]["terms"]["goal"]="not the actual advice"
                    return result
                with self.assertRaisesRegex(ValueError,"exact current eligible advice"):
                    society.advance_society(journal,{}, {**policies,"A":changed_advice},
                        bodies=published_bodies,received_at=LATER)
            if tick==10:
                def pledge(view):
                    result=policy(view)
                    next(iter(result["collective_votes"].values()))["resource_units"]=1
                    return result
                with self.assertRaisesRegex(ValueError,"strategy votes cannot pledge"):
                    society.advance_society(journal,{}, {**policies,"A":pledge},
                        bodies=published_bodies,received_at=LATER)

        journal,private=llm.run_local_society(config,ScriptedProvider(),received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(frames),24)
        def group(tick,name="studio"):
            return next(g for g in frames[tick]["collectives"] if g["name"]==name)
        self.assertEqual(group(6)["strategy_history"],[])
        self.assertEqual(group(6)["strategy_advice"]["recommendation"]["goal"],"expand")
        self.assertEqual(group(8)["motions"][-1]["status"],"rejected")
        self.assertEqual(group(10)["strategy_history"],[])
        self.assertEqual(group(11)["strategy_history"][0]["goal"],"cooperate")
        self.assertEqual(group(11)["strategy_history"][0]["effective_tick"],11)
        self.assertEqual(group(11)["strategy_history"][0]["advice_record_id"],group(9)["strategy_advice"]["record_id"])
        self.assertEqual(len(group(11)["strategy_history"][0]["vote_record_ids"]),3)
        self.assertEqual(group(11)["treasury"],group(5)["treasury"])
        self.assertEqual(len(frames[15]["organization_network"]["edges"]),1)
        self.assertEqual(group(15)["treasury"]["balance"],2)
        self.assertEqual(group(15,"library")["treasury"]["balance"],2)
        self.assertEqual(group(18)["motions"][-1]["status"],"cancelled_membership")
        self.assertEqual(group(18)["members"],["A","C"])
        self.assertEqual([v["goal"] for v in group(21)["strategy_history"]],["cooperate","sustain"])
        self.assertEqual(group(21)["strategy_history"][-1]["prior_strategy_record_id"],
            group(11)["strategy_history"][0]["record_id"])
        self.assertEqual(group(21)["treasury"],group(15)["treasury"])
        self.assertEqual(group(23)["status"],"dissolved")
        self.assertEqual(group(23)["strategy_history"],group(21)["strategy_history"])
        self.assertNotIn((23,"studio"),advisor_calls)
        self.assertEqual(len(frames[23]["organization_network"]["edges"]),0)
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="D")
            for f in frames],[0]*12+[2]*12)
        self.assertTrue(all(not f["graphs"]["relation"]["edges"] for f in frames))
        traces=[t for rnd in private["rounds"] for t in rnd["inference_traces"] if t["role"]=="organization"]
        self.assertEqual(len(traces),41)
        self.assertEqual(len(traces),len(advisor_calls))
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        corrupted=journal.to_dict()
        advice=next(r for r in corrupted["records"] if r["kind"]=="collective.strategy.advised"
            and r["occurred_at"]==9 and r["payload"]["recommendation"] is not None)
        advice["payload"]["electorate"]=["A","C"]
        with self.assertRaises(ValueError):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        html=render_society_html(report)
        self.assertIn("Organizational strategy evolution",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE",
            "actual_model_inference":False,"ticks":[f["tick"] for f in frames],
            "strategies":group(23)["strategy_history"],"advisor_calls":len(advisor_calls),
            "organization_relation_counts":[len(f["organization_network"]["edges"]) for f in frames],
            "actor_d_behavior":[next(p["behavior"] for p in f["personal"] if p["actor"]=="D") for f in frames],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_ORGANIZATION_STRATEGY_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"organization-strategy"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",private)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_strategy_bound_delegated_activities_and_authority_lifecycle(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash
        actors=("A","B","C","D")
        observer=observation.SocietyObserver()
        frames=[]

        def action(allowed,*,budget,invited=("A","C"),activity_type=None):
            return {"mandate_record_id":allowed["mandate_record_id"],
                "opportunity":{"activity_type":activity_type or allowed["activity_type"],
                    "invited":list(invited),"capacity":len(invited),"resource_budget":budget,
                    "resource_per_attendee":2}}

        def organization(view):
            tick=view["tick"]
            allowed=view["delegation"]
            chosen=None
            if tick in (10,11,12,15,16):
                self.assertIsNotNone(allowed)
                chosen=action(allowed,budget=4 if tick==10 else 2,
                    invited=("A","B") if tick==10 else ("A","C"))
                if tick==11:
                    self.assertEqual(allowed["remaining_budget"],2)
                    self.assertEqual(allowed["remaining_actions"],2)
                if tick==12:
                    self.assertEqual(allowed["remaining_budget"],2)
                    self.assertEqual(allowed["remaining_actions"],1)
            if tick in (9,13,14,17,18,20,21,23,24,27,28,31):
                # Ratification and authority changes are not visible until
                # the next committed round.
                self.assertIsNone(allowed)
            return {"recommendation":None,"delegated_activity":chosen,"delegated_negotiation":None}

        def personal(view):
            tick,actor=view["tick"],view["actor"]
            groups=view["collectives"]
            options=view["opportunities"]
            choice={"activity":options[0]["activity"] if tick==1 else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor=="A":
                choice["collective_proposal"]={"name":"studio","charter":"Voluntary learning",
                    "invitees":["B","C"]}
            if tick==2 and actor in "BC":
                choice["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if groups:
                g=groups[0]
                gid=g["proposal_record_id"]
                kind=None
                terms=None
                if actor=="A":
                    if tick==3:
                        kind="activity"
                        terms={"activity_type":"funding","capacity":3,"resource_budget":0,"resource_per_attendee":1}
                    elif tick in (6,25):
                        kind="strategy"
                        terms={"goal":"learn together" if tick==6 else "preserve resources",
                            "strategy":"hold workshops" if tick==6 else "conserve resources",
                            "rationale":"member decision",
                            "prior_strategy_record_id":g["strategy_history"][-1]["record_id"] if g["strategy_history"] else None,
                            "advice_record_id":None}
                    elif tick in (8,13,17,20,23,27):
                        kind="mandate_grant"
                        strategy=g["delegation_options"]["grant_strategy_record_id"]
                        self.assertIsNotNone(strategy)
                        terms={"strategy_record_id":strategy,"activity_type":"workshop","max_capacity":2,
                            "max_activity_budget":4 if tick==8 else 2,"total_budget":6 if tick==8 else 2,
                            "max_actions":3 if tick==8 else 4,
                            "duration_ticks":{8:8,13:4,17:1,20:4,23:4,27:4}[tick]}
                    elif tick==15:
                        kind="mandate_revoke"
                        terms={"mandate_record_id":g["delegation_options"]["revoke_mandate_record_id"]}
                    elif tick==29:
                        kind="constitution"
                        terms={"charter":"Voluntary learning and conservation","activity_rule":"unanimous",
                            "norm_reference_record_id":None}
                if kind:
                    choice["collective_motion"]={"proposal_record_id":gid,"kind":kind,"terms":terms}
                    self.assertIn(kind,json.dumps(llm._personal_schema(view)))
                ballots={4:"ABC",7:"ABC",9:"ABC",14:"ABC",16:"ABC",18:"ABC",
                    21:"ABC",24:"AC",26:"AC",28:"AC",30:"AC"}
                if actor in ballots.get(tick,""):
                    ids=g["allowed_motion_votes"]
                    self.assertEqual(len(ids),1)
                    choice["collective_votes"]={ids[0]:{"approve":True,"resource_units":4 if tick==4 else 0}}
                if (tick,actor)==(22,"B"):
                    choice["collective_responses"]={gid:"withdraw"}
            if tick in (10,11,12,15,16) and options:
                self.assertEqual(len(options),1)
                self.assertTrue(options[0]["organizer"].startswith("@collective:delegated:"))
                if tick==10 and actor in "AB":
                    choice["activity"]=options[0]["activity"]
                    choice["collaborate_with"]=["B" if actor=="A" else "A"]
                elif tick in (12,16) and actor=="C":
                    choice["activity"]=options[0]["activity"]
            if actor=="D" and tick>1:
                self.assertEqual(options,[])
            if actor=="B" and tick==11:
                self.assertIn("A",view["neighbors"])
                choice["behavior"]=2
            return choice

        class ScriptedProvider:
            identity={"scope":"DETERMINISTIC_FIXTURE_NOT_MODEL_INFERENCE"}
            def decide(self,role,subject,tick,context,schema):
                if role=="organization":
                    value=organization(context)
                    if value["delegated_activity"] is not None:
                        self_id=value["delegated_activity"]["mandate_record_id"]
                        if self_id not in json.dumps(schema):
                            raise AssertionError("mandate omitted from action schema")
                elif role=="personal":
                    value=personal(context["perception"])
                elif role=="social":
                    value={"opportunity":{"activity_type":"founding discussion",
                        "invitation":{"first":"A","additional":{a:True for a in actors[1:]}},
                        "capacity":4,"resource_budget":4,"resource_per_attendee":1} if tick==1 else None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"population":{"mode":"scheduled","schedule":{}},"run_id":"fictional-organizational-delegation","rounds":31,
            "organization_advisor":True,"memory_ticks":2,"environment":{"mode":"scheduled","agenda":[None]*31},
            "personal_agents":{a:{"behavior":0,"goal":"choose voluntarily","persona":"fictional participant"}
                for a in actors},"social_agents":{"discussion":{"charter":"founding discussion",
                    "resource_limit":4,"capacity_limit":4}}}
        policies={a:personal for a in actors}

        published_bodies={}
        def publish(journal,private):
            published_bodies.update(private["bodies"])
            frame=observer.refresh(journal)["frames"][-1]
            frames.append(frame)
            tick=frame["tick"]
            if tick in (9,10):
                def denied(view):
                    allowed=view["delegation"]
                    return {"recommendation":None,"delegated_negotiation":None,"delegated_activity":action(allowed,
                        budget=5 if tick==9 else 3)}
                with self.assertRaisesRegex(ValueError,"exceeds the prior committed mandate"):
                    society.advance_society(journal,{},policies,bodies=published_bodies,
                        received_at=LATER,organization_policy=denied)
            if tick==9:
                for kwargs in ({"budget":2,"invited":("A","D")},{"budget":2,"activity_type":"different activity"}):
                    def denied(view):
                        return {"recommendation":None,"delegated_negotiation":None,"delegated_activity":action(view["delegation"],**kwargs)}
                    with self.assertRaisesRegex(ValueError,"exceeds the prior committed mandate"):
                        society.advance_society(journal,{},policies,bodies=published_bodies,
                            received_at=LATER,organization_policy=denied)
            if tick in (12,16,19,22,26,30):
                previous=[m for m in frame["collectives"][0]["motions"] if m["kind"]=="mandate_grant"][-1]
                def stale(view):
                    self.assertIsNone(view["delegation"])
                    return {"recommendation":None,"delegated_negotiation":None,"delegated_activity":action({
                        "mandate_record_id":previous["motion_record_id"],
                        "activity_type":previous["terms"]["activity_type"]},budget=0,invited=("A",))}
                with self.assertRaisesRegex(ValueError,"exceeds the prior committed mandate"):
                    society.advance_society(journal,{},policies,bodies=published_bodies,
                        received_at=LATER,organization_policy=stale)
            if tick==8:
                def pledge(view):
                    result=personal(view)
                    next(iter(result["collective_votes"].values()))["resource_units"]=1
                    return result
                with self.assertRaisesRegex(ValueError,"mandate votes cannot pledge"):
                    society.advance_society(journal,{}, {**policies,"A":pledge},
                        bodies=published_bodies,received_at=LATER)

        journal,private=llm.run_local_society(config,ScriptedProvider(),received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(frames),32)
        def group(tick):
            return frames[tick]["collectives"][0]
        def mandates(tick):
            return [m for m in group(tick)["motions"] if m["kind"]=="mandate_grant"]
        self.assertEqual(group(5)["treasury"]["balance"],12)
        self.assertEqual(mandates(9)[0]["status"],"active")
        self.assertEqual(group(9)["treasury"]["reserved"],0)
        self.assertEqual(group(10)["treasury"]["balance"],8)
        self.assertEqual(group(11)["treasury"],group(10)["treasury"])
        self.assertEqual(group(12)["treasury"]["balance"],6)
        self.assertEqual(mandates(12)[0]["status"],"exhausted")
        self.assertEqual(mandates(12)[0]["spent_units"],6)
        self.assertEqual([v["resource_used"] for v in mandates(12)[0]["delegated_executions"]],[4,0,2])
        feedback=lambda tick:frames[tick]["phenomena"]["transitions"]["organization_activity_feedback"]
        delegated=[item for tick in range(1,32) for item in feedback(tick)
            if item["phase"]=="execution" and item["execution"]["authority_kind"]=="mandate_grant"]
        self.assertEqual([item["execution"]["tick"] for item in delegated],[10,11,12,15,16])
        self.assertEqual(delegated[0]["execution"]["authority_record_id"],mandates(9)[0]["motion_record_id"])
        self.assertEqual(delegated[0]["execution"]["attended"],["A","B"])
        self.assertEqual(delegated[1]["execution"]["status"],"cancelled")
        self.assertEqual(delegated[1]["execution"]["cooperation_actions"],[])
        later=next(item for item in feedback(11) if item["phase"]=="next_round")
        self.assertEqual(later["execution"],delegated[0]["execution"])
        self.assertEqual(later["member_changes"][0]["actor"],"B")
        self.assertEqual(later["member_changes"][0]["personal_changes"]["behavior"]["after"],2)
        self.assertEqual(delegated[2]["execution"]["attended"],["C"])
        self.assertEqual(delegated[2]["execution"]["cooperation_actions"],[])
        self.assertEqual(group(16)["treasury"]["balance"],4)
        self.assertEqual(mandates(16)[1]["status"],"revoked")
        self.assertEqual(mandates(16)[1]["spent_units"],2)
        self.assertEqual(len(mandates(16)[1]["delegated_executions"]),2)
        self.assertIsNotNone(mandates(16)[1]["revocation_record_id"])
        self.assertEqual(mandates(19)[2]["status"],"expired")
        self.assertEqual(mandates(22)[3]["status"],"cancelled_authority")
        self.assertEqual(group(22)["members"],["A","C"])
        self.assertEqual(mandates(26)[4]["status"],"cancelled_authority")
        self.assertEqual(mandates(30)[5]["status"],"cancelled_authority")
        self.assertEqual(group(31)["treasury"],group(16)["treasury"])
        self.assertEqual([f["tick"] for f in frames if any(i["organizer"].startswith("@collective:delegated:")
            for i in f["institutional"])],[10,11,12,15,16])
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0]*10+[1]*22)
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="B")
            for f in frames],[0]*11+[2]*21)
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        corrupted=journal.to_dict()
        advice=next(r for r in corrupted["records"] if r["kind"]=="collective.strategy.advised"
            and r["occurred_at"]==10)
        advice["payload"]["delegated_activity"]["opportunity"]["resource_budget"]=5
        with self.assertRaisesRegex(ValueError,"exceeds the prior committed mandate"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        corrupted=journal.to_dict()
        offer=next(r for r in corrupted["records"] if r["kind"]=="activity.opportunity.observed"
            and r["payload"]["organizer"].startswith("@collective:delegated:"))
        offer["payload"]["resource_budget"]=5
        with self.assertRaisesRegex(ValueError,"collective offer differs"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        html=render_society_html(report)
        self.assertIn("Delegated organizational activities",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE",
            "actual_model_inference":False,"ticks":[f["tick"] for f in frames],
            "mandates":[{"id":m["motion_record_id"],"status":m["status"],"spent":m["spent_units"],
                "executions":m["delegated_executions"]} for m in mandates(31)],
            "balance":group(31)["treasury"]["balance"],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_ORGANIZATION_DELEGATION_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"organization-delegation"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",private)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_delegated_bilateral_negotiations_and_joint_activity_settlement(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash
        actors=("A","B","C","D")
        observer=observation.SocietyObserver()
        frames=[]

        def decision(allowed,kind,terms):
            return {"mandate_record_id":allowed["mandate_record_id"],"kind":kind,"terms":terms}

        def organization(view):
            tick,name,allowed=view["tick"],view["name"],view["negotiation"]
            action=None
            if (name,tick) in (("studio",10),("studio",15),("studio",16),("library",20)):
                self.assertIsNotNone(allowed)
                action=decision(allowed,"agreement_offer",{"counterparty":allowed["counterparties"][0],
                    "purpose":"share tools","resource_units":{10:3,15:1,16:0,20:1}[tick]})
            elif name=="library" and tick in (11,17):
                offers=allowed["choices"]["agreement_accept"]
                self.assertEqual(len(offers),1)
                action=decision(allowed,"agreement_accept",{"offer_record_id":offers[0]["offer_record_id"]})
            elif name=="studio" and tick==12:
                relations=allowed["choices"]["joint_activity_offer"]
                self.assertEqual(len(relations),1)
                action=decision(allowed,"joint_activity_offer",{"relation_record_id":relations[0]["relation_record_id"],
                    "activity_type":"workshop","capacity":3,"resource_per_attendee":2,
                    "allocations":{allowed["organization"]:4,allowed["counterparties"][0]:2}})
            elif name=="library" and tick==13:
                offers=allowed["choices"]["joint_activity_accept"]
                self.assertEqual(len(offers),1)
                action=decision(allowed,"joint_activity_accept",{"offer_record_id":offers[0]["offer_record_id"]})
            elif name=="library" and tick==18:
                offers=allowed["choices"]["agreement_end"]
                self.assertEqual(len(offers),1)
                action=decision(allowed,"agreement_end",{"offer_record_id":offers[0]["offer_record_id"]})
            if name=="studio" and tick in (9,14,17,18,22):
                self.assertIsNone(allowed)
            if name=="library" and tick in (9,21,22):
                self.assertIsNone(allowed)
            return {"recommendation":None,"delegated_activity":None,"delegated_negotiation":action}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            groups,opportunities=view["collectives"],view["opportunities"]
            result={"activity":opportunities[0]["activity"] if tick==1 else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor in "AC":
                result["collective_proposal"]={"name":"studio" if actor=="A" else "library",
                    "charter":"Voluntary cooperation","invitees":["B" if actor=="A" else "D"]}
            if tick==2 and actor in "BD":
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if groups and actor in "AC":
                g=groups[0]
                kind=None
                terms=None
                if tick==3:
                    kind="activity"
                    terms={"activity_type":"funding","capacity":2,"resource_budget":0,"resource_per_attendee":1}
                elif tick==6:
                    kind="strategy"
                    terms={"goal":"cooperate","strategy":"share resources and activities",
                        "rationale":"member choice","prior_strategy_record_id":None,"advice_record_id":None}
                elif tick==8:
                    kind="negotiation_grant"
                    options=g["negotiation_options"]
                    terms={"strategy_record_id":options["grant_strategy_record_id"],
                        "counterparties":options["counterparties"],
                        "allowed_kinds":list(society.collectives.organization_negotiation.ACTIONS),
                        "joint_activity_type":"workshop","max_capacity":3,
                        "max_commitment":5 if actor=="A" else 4,"total_commitment":8 if actor=="A" else 4,
                        "max_actions":5,"duration_ticks":10 if actor=="A" else 12}
                elif tick==16 and actor=="A":
                    kind="negotiation_revoke"
                    terms={"mandate_record_id":g["negotiation_options"]["revoke_mandate_record_id"]}
                if kind:
                    result["collective_motion"]={"proposal_record_id":g["proposal_record_id"],"kind":kind,"terms":terms}
                    self.assertIn(kind,json.dumps(llm._personal_schema(view)))
            if groups and (tick in (4,7,9) or tick==17 and actor in "AB"):
                ids=groups[0]["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                result["collective_votes"]={ids[0]:{"approve":True,"resource_units":5 if tick==4 else 0}}
            if tick==14:
                self.assertEqual(len(opportunities),1)
                self.assertTrue(opportunities[0]["organizer"].startswith("@collective:joint:"))
                if actor in "AC":
                    result["activity"]=opportunities[0]["activity"]
                    result["collaborate_with"]=["C" if actor=="A" else "A"]
            if tick==15 and actor=="C":
                self.assertIn("A",view["neighbors"])
                result["behavior"]=2
            return result

        class ScriptedProvider:
            identity={"scope":"DETERMINISTIC_FIXTURE_NOT_MODEL_INFERENCE"}
            def decide(self,role,subject,tick,context,schema):
                if role=="organization":
                    value=organization(context)
                    action=value["delegated_negotiation"]
                    if action is not None:
                        self_id=action["mandate_record_id"]
                        if self_id not in json.dumps(schema) or action["kind"] not in json.dumps(schema):
                            raise AssertionError("negotiation omitted from constrained schema")
                elif role=="personal":
                    value=personal(context["perception"])
                elif role=="social":
                    value={"opportunity":{"activity_type":"founding discussion",
                        "invitation":{"first":"A","additional":{a:True for a in actors[1:]}},
                        "capacity":4,"resource_budget":4,"resource_per_attendee":1} if tick==1 else None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"population":{"mode":"scheduled","schedule":{}},"run_id":"fictional-delegated-bilateral-cooperation","rounds":22,
            "organization_advisor":True,"memory_ticks":2,"environment":{"mode":"scheduled","agenda":[None]*22},
            "personal_agents":{a:{"behavior":0,"goal":"choose voluntarily","persona":"fictional participant"}
                for a in actors},"social_agents":{"discussion":{"charter":"founding discussion",
                    "resource_limit":4,"capacity_limit":4}}}
        policies={a:personal for a in actors}

        published_bodies={}
        def publish(journal,private):
            published_bodies.update(private["bodies"])
            frame=observer.refresh(journal)["frames"][-1]
            frames.append(frame)
            tick=frame["tick"]
            if tick in (9,15,17):
                grant=next(m for g in frame["collectives"] if g["name"]=="studio"
                    for m in g["motions"] if m["kind"]=="negotiation_grant")
                for units,counterparty in ([(6,grant["terms"]["counterparties"][0]), (1,grant["proposal_record_id"])]
                        if tick==9 else [(1 if tick==15 else 0,grant["terms"]["counterparties"][0])]):
                    def invalid(view):
                        action=None
                        if view["name"]=="studio":
                            action={"mandate_record_id":grant["motion_record_id"],"kind":"agreement_offer",
                                "terms":{"counterparty":counterparty,"purpose":"out of scope","resource_units":units}}
                        return {"recommendation":None,"delegated_activity":None,"delegated_negotiation":action}
                    with self.assertRaisesRegex(ValueError,"exceeds the prior committed mandate"):
                        society.advance_society(journal,{},policies,bodies=published_bodies,
                            received_at=LATER,organization_policy=invalid)

        journal,private=llm.run_local_society(config,ScriptedProvider(),received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(frames),23)
        def group(tick,name):
            return next(g for g in frames[tick]["collectives"] if g["name"]==name)
        def grant(tick,name):
            return next(m for m in group(tick,name)["motions"] if m["kind"]=="negotiation_grant")
        def balances(tick):
            return [group(tick,n)["treasury"]["balance"] for n in ("studio","library")]
        def agreements(tick):
            return frames[tick]["organization_network"]["agreements"]
        def joint(tick):
            return frames[tick]["organization_network"]["joint_activities"]
        self.assertEqual(balances(9),[10,10])
        self.assertEqual(balances(10),[10,10])
        self.assertEqual(agreements(10)[0]["status"],"offered")
        self.assertEqual(agreements(10)[0]["resource_transferred"],0)
        self.assertEqual(balances(11),[7,13])
        self.assertEqual(agreements(11)[0]["status"],"active")
        self.assertEqual(agreements(11)[0]["resource_transferred"],3)
        self.assertEqual(joint(12)[0]["status"],"offered")
        self.assertEqual([group(12,n)["treasury"]["reserved"] for n in ("studio","library")],[0,0])
        self.assertEqual(joint(13)[0]["status"],"approved")
        self.assertEqual([group(13,n)["treasury"]["reserved"] for n in ("studio","library")],[4,2])
        self.assertEqual(balances(14),[4,12])
        self.assertEqual(joint(14)[0]["resource_used"],4)
        self.assertEqual(joint(14)[0]["charges"],{group(14,"studio")["proposal_record_id"]:3,
            group(14,"library")["proposal_record_id"]:1})
        self.assertEqual(joint(14)[0]["attended"],["A","C"])
        self.assertEqual(grant(15,"studio")["committed_units"],8)
        self.assertEqual(len(grant(15,"studio")["negotiation_actions"]),3)
        self.assertEqual(len(grant(16,"studio")["negotiation_actions"]),3)
        self.assertIsNone(group(16,"studio")["strategy_advice"]["negotiation_motion_record_id"])
        self.assertEqual(grant(17,"studio")["status"],"revoked")
        self.assertEqual([a["status"] for a in agreements(17)],["active","cancelled_authority"])
        self.assertEqual(balances(17),[4,12])
        self.assertEqual(agreements(18)[0]["status"],"terminated")
        self.assertEqual(agreements(20)[-1]["status"],"offered")
        self.assertEqual(grant(21,"library")["status"],"expired")
        self.assertEqual(agreements(21)[-1]["status"],"cancelled_authority")
        self.assertEqual(balances(22),[4,12])
        self.assertEqual(grant(22,"library")["committed_units"],3)
        self.assertEqual(len(grant(22,"library")["negotiation_actions"]),5)
        delegated=[m for g in frames[22]["collectives"] for m in g["motions"] if m["authority"] is not None]
        self.assertEqual(len(delegated),8)
        self.assertTrue(all(m["proposer"] is None and not m["votes"] for m in delegated))
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0]*14+[1]*9)
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="C")
            for f in frames],[0]*15+[2]*8)
        for frame in frames:
            accounts=[g["treasury"] for g in frame["collectives"]]
            self.assertEqual(sum(a["transferred_in"] for a in accounts),sum(a["transferred_out"] for a in accounts))
            self.assertEqual(sum(a["balance"] for a in accounts),sum(a["contributed"]-a["spent"] for a in accounts))
            self.assertTrue(all(a["balance"]>=a["reserved"]>=0 for a in accounts))
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        corrupted=journal.to_dict()
        motion=next(r for r in corrupted["records"] if r["kind"]=="collective.motion.observed"
            and r["payload"]["authority"] is not None)
        motion["payload"]["authority"]["mandate_record_id"]=grant(22,"library")["motion_record_id"]
        with self.assertRaises(ValueError):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        html=render_society_html(report)
        self.assertIn("Organization negotiation mandates",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE","actual_model_inference":False,
            "ticks":[f["tick"] for f in frames],"balances":[balances(t) for t in range(len(frames))
                if t>=2],"agreements":agreements(22),"joint_activities":joint(22),
            "grants":[{"name":n,"status":grant(22,n)["status"],"committed_units":grant(22,n)["committed_units"],
                "actions":grant(22,n)["negotiation_actions"]} for n in ("studio","library")],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_ORGANIZATION_NEGOTIATION_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"organization-negotiation"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",private)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_scoped_delegated_alliances_stances_and_multilateral_activity(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash
        actors=tuple("ABCDEFGH")
        names={"A":"studio","C":"library","E":"guild","G":"outsider"}
        partner={"A":"B","C":"D","E":"F","G":"H"}
        observer=observation.SocietyObserver()
        frames=[]

        def decision(allowed,kind,terms):
            return {"mandate_record_id":allowed["mandate_record_id"],"kind":kind,"terms":terms}

        def organization(view):
            tick,name,allowed=view["tick"],view["name"],view["negotiation"]
            action=None
            ids={g["name"]:g["id"] for g in view["organization_context"]["organizations"]}
            if name=="outsider":
                self.assertIsNone(allowed)
            if allowed is not None:
                self.assertNotIn(ids["outsider"],allowed["counterparties"])
            if name=="studio" and tick in (10,17,19):
                peers=allowed["choices"]["alliance_offer"][0]["counterparties"]
                self.assertEqual(set(peers),{ids["library"],ids["guild"]})
                action=decision(allowed,"alliance_offer",{"counterparties":peers,
                    "purpose":{10:"learning alliance",17:"declined alternative",19:"pending alternative"}[tick]})
            elif name=="library" and tick in (11,18,20) or name=="guild" and tick==12:
                offers=allowed["choices"]["alliance_accept"]
                self.assertEqual(len(offers),1)
                action=decision(allowed,"alliance_accept",{"offer_record_id":offers[0]["offer_record_id"]})
            elif (name,tick) in (("guild",10),("library",12)):
                relation,target=("competition",ids["studio"]) if name=="guild" else ("conflict",ids["guild"])
                self.assertIn({"counterparty":target,"relation":relation},allowed["choices"]["stance_declare"])
                action=decision(allowed,"stance_declare",{"counterparty":target,
                    "relation":relation,"purpose":"different priorities"})
            elif name=="studio" and tick==13:
                relations=allowed["choices"]["joint_activity_offer"]
                self.assertEqual(len(relations),1)
                relation=relations[0]
                self.assertEqual(set(relation["parties"]),{ids["studio"],ids["library"],ids["guild"]})
                action=decision(allowed,"joint_activity_offer",{"relation_record_id":relation["relation_record_id"],
                    "activity_type":"workshop","capacity":3,"resource_per_attendee":2,
                    "allocations":{ids["studio"]:3,ids["library"]:2,ids["guild"]:1}})
            elif name in ("library","guild") and tick==14:
                offers=allowed["choices"]["joint_activity_accept"]
                self.assertEqual(len(offers),1)
                action=decision(allowed,"joint_activity_accept",{"offer_record_id":offers[0]["offer_record_id"]})
            elif name=="guild" and tick==16:
                offers=allowed["choices"]["alliance_exit"]
                self.assertEqual(len(offers),1)
                action=decision(allowed,"alliance_exit",{"offer_record_id":offers[0]["offer_record_id"]})
            elif name in ("library","guild") and tick==17:
                stances=allowed["choices"]["stance_end"]
                self.assertEqual(len(stances),1)
                action=decision(allowed,"stance_end",{"declaration_record_id":stances[0]["declaration_record_id"]})
            elif name=="guild" and tick==18:
                offers=allowed["choices"]["alliance_decline"]
                self.assertEqual(len(offers),1)
                action=decision(allowed,"alliance_decline",{"offer_record_id":offers[0]["offer_record_id"]})
            if name=="guild" and tick>=19 or name=="library" and tick>=21 or name=="studio" and tick>=22:
                self.assertIsNone(allowed)
            return {"recommendation":None,"delegated_activity":None,"delegated_negotiation":action}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            groups,opportunities=view["collectives"],view["opportunities"]
            result={"activity":opportunities[0]["activity"] if tick==1 else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor in names:
                result["collective_proposal"]={"name":names[actor],
                    "charter":"Voluntary collective learning","invitees":[partner[actor]]}
            if tick==2 and actor in "BDFH":
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            if groups and actor in "ACE":
                g=groups[0]
                kind=None
                terms=None
                if tick==3:
                    kind="activity"
                    terms={"activity_type":"funding","capacity":2,"resource_budget":0,"resource_per_attendee":1}
                elif tick==6:
                    kind="strategy"
                    terms={"goal":"cooperate","strategy":"negotiate shared opportunities",
                        "rationale":"member choice","prior_strategy_record_id":None,"advice_record_id":None}
                elif tick==8:
                    kind="negotiation_grant"
                    options=g["negotiation_options"]
                    outsider=next(p["id"] for p in view["organization_context"]["organizations"] if p["name"]=="outsider")
                    peers=[p for p in options["counterparties"] if p!=outsider]
                    self.assertEqual(len(peers),2)
                    terms={"strategy_record_id":options["grant_strategy_record_id"],"counterparties":peers,
                        "allowed_kinds":list(society.collectives.organization_negotiation.ACTIONS),
                        "joint_activity_type":"workshop","max_capacity":6,"max_commitment":3,
                        "total_commitment":6,"max_actions":8,"duration_ticks":{"A":12,"C":11,"E":9}[actor]}
                if kind:
                    result["collective_motion"]={"proposal_record_id":g["proposal_record_id"],"kind":kind,"terms":terms}
                    self.assertIn(kind,json.dumps(llm._personal_schema(view)))
            if groups and actor in "ABCDEF" and tick in (4,7,9):
                ids=groups[0]["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                result["collective_votes"]={ids[0]:{"approve":True,"resource_units":3 if tick==4 else 0}}
            if tick==15:
                if actor in "GH":
                    self.assertEqual(opportunities,[])
                else:
                    self.assertEqual(len(opportunities),1)
                    self.assertTrue(opportunities[0]["organizer"].startswith("@collective:joint:"))
                    self.assertEqual(opportunities[0]["invited"],list("ABCDEF"))
                    if actor in "AC":
                        result["activity"]=opportunities[0]["activity"]
                        result["collaborate_with"]=["C" if actor=="A" else "A"]
            if tick==16 and actor=="C":
                self.assertIn("A",view["neighbors"])
                result["behavior"]=2
                result["goal"]="continue realized cross-organization cooperation"
            return result

        class ScriptedProvider:
            identity={"scope":"DETERMINISTIC_FIXTURE_NOT_MODEL_INFERENCE"}
            def decide(self,role,subject,tick,context,schema):
                if role=="organization":
                    value=organization(context)
                    action=value["delegated_negotiation"]
                    if action is not None:
                        encoded=json.dumps(schema)
                        if action["mandate_record_id"] not in encoded or action["kind"] not in encoded:
                            raise AssertionError("delegated action omitted from constrained schema")
                elif role=="personal":
                    value=personal(context["perception"])
                elif role=="social":
                    value={"opportunity":{"activity_type":"founding discussion",
                        "invitation":{"first":"A","additional":{a:True for a in actors[1:]}},
                        "capacity":8,"resource_budget":8,"resource_per_attendee":1} if tick==1 else None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"population":{"mode":"scheduled","schedule":{}},"run_id":"fictional-multilateral-organization-negotiation","rounds":22,
            "organization_advisor":True,"memory_ticks":2,"environment":{"mode":"scheduled","agenda":[None]*22},
            "personal_agents":{a:{"behavior":0,"goal":"choose voluntarily","persona":"fictional participant"}
                for a in actors},"social_agents":{"discussion":{"charter":"founding discussion",
                    "resource_limit":8,"capacity_limit":8}}}
        policies={a:personal for a in actors}

        published_bodies={}
        def publish(journal,private):
            published_bodies.update(private["bodies"])
            frame=observer.refresh(journal)["frames"][-1]
            frames.append(frame)
            tick=frame["tick"]
            if tick in (9,12):
                def invalid(view):
                    value={"recommendation":None,"delegated_activity":None,"delegated_negotiation":None}
                    if view["name"]=="studio":
                        allowed=view["negotiation"]
                        ids={g["name"]:g["id"] for g in view["organization_context"]["organizations"]}
                        if tick==9:
                            value["delegated_negotiation"]=decision(allowed,"alliance_offer",
                                {"counterparties":[ids["library"],ids["outsider"]],"purpose":"outside scope"})
                        else:
                            relation=allowed["choices"]["joint_activity_offer"][0]
                            value["delegated_negotiation"]=decision(allowed,"joint_activity_offer",
                                {"relation_record_id":relation["relation_record_id"],"activity_type":"workshop",
                                    "capacity":3,"resource_per_attendee":1,
                                    "allocations":{ids["studio"]:1,ids["library"]:1,ids["outsider"]:1}})
                    return value
                before=journal.content_hash
                with self.assertRaisesRegex(ValueError,"exceeds the prior committed mandate"):
                    society.advance_society(journal,{},policies,bodies=published_bodies,
                        received_at=LATER,organization_policy=invalid)
                self.assertEqual(journal.content_hash,before)

        journal,private=llm.run_local_society(config,ScriptedProvider(),received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(frames),23)
        def network(tick):
            return frames[tick]["organization_network"]
        def group(tick,name):
            return next(g for g in frames[tick]["collectives"] if g["name"]==name)
        def grant(tick,name):
            return next(m for m in group(tick,name)["motions"] if m["kind"]=="negotiation_grant")
        def balances(tick):
            return [group(tick,n)["treasury"]["balance"] for n in ("studio","library","guild","outsider")]
        self.assertEqual(network(10)["alliances"][0]["status"],"offered")
        self.assertEqual(len(network(11)["alliances"][0]["authorizations"]),2)
        self.assertEqual(network(11)["alliance_memberships"],[])
        self.assertEqual(network(12)["alliances"][0]["status"],"active")
        self.assertEqual(len(network(12)["alliance_memberships"]),3)
        self.assertEqual({v["relation"] for v in network(12)["stance_edges"]},{"competition","conflict"})
        self.assertEqual(balances(13),[6,6,6,0])
        self.assertEqual(network(13)["joint_activities"][0]["status"],"offered")
        self.assertEqual([group(13,n)["treasury"]["reserved"] for n in ("studio","library","guild")],[0,0,0])
        self.assertEqual(network(14)["joint_activities"][0]["status"],"approved")
        self.assertEqual([group(14,n)["treasury"]["reserved"] for n in ("studio","library","guild")],[3,2,1])
        joint=network(15)["joint_activities"][0]
        self.assertEqual(joint["attended"],["A","C"])
        self.assertEqual(joint["resource_used"],4)
        self.assertEqual(joint["charges"],{group(15,"studio")["proposal_record_id"]:2,
            group(15,"library")["proposal_record_id"]:1,group(15,"guild")["proposal_record_id"]:1})
        self.assertEqual(balances(15),[4,5,5,0])
        self.assertEqual(len(network(16)["alliance_memberships"]),2)
        departure=network(16)["alliances"][0]["departures"][0]
        self.assertEqual(departure["organization"],group(16,"guild")["proposal_record_id"])
        self.assertEqual(departure["reason"],"authorized_exit")
        self.assertEqual(len(departure["evidence_record_ids"]),2)
        self.assertEqual(network(17)["stance_edges"],[])
        self.assertEqual(network(18)["alliances"][1]["status"],"declined")
        self.assertEqual(len(network(18)["alliances"][1]["authorizations"]),1)
        self.assertEqual(network(19)["alliances"][2]["status"],"offered")
        self.assertEqual(network(20)["alliances"][2]["status"],"cancelled_authority")
        self.assertEqual(len(network(20)["alliances"][2]["authorizations"]),2)
        self.assertEqual(network(22)["alliances"][0]["status"],"active")
        self.assertEqual(len(network(22)["alliance_memberships"]),2)
        self.assertEqual([grant(22,n)["status"] for n in ("studio","library","guild")],["expired"]*3)
        self.assertEqual([grant(22,n)["committed_units"] for n in ("studio","library","guild")],[3,2,1])
        self.assertEqual(balances(22),[4,5,5,0])
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0]*15+[1]*8)
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="C")
            for f in frames],[0]*16+[2]*7)
        for f in frames:
            accounts=[g["treasury"] for g in f["collectives"]]
            self.assertEqual(sum(a["balance"] for a in accounts),sum(a["contributed"]-a["spent"] for a in accounts))
            self.assertTrue(all(a["balance"]>=a["reserved"]>=0 for a in accounts))
            self.assertEqual(f["organization_network"]["edges"],[])
            self.assertEqual(f["organization_network"]["resource_flows"],[])
        motions=[m for g in frames[22]["collectives"] for m in g["motions"] if m["authority"] is not None]
        self.assertTrue(all(m["proposer"] is None and not m["votes"] for m in motions))
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        corrupted=journal.to_dict()
        motion=next(r for r in corrupted["records"] if r["kind"]=="collective.motion.observed"
            and r["payload"]["kind"]=="alliance_accept" and r["payload"]["authority"] is not None)
        motion["payload"]["authority"]["mandate_record_id"]=grant(22,"studio")["motion_record_id"]
        with self.assertRaises(ValueError):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(corrupted))
        html=render_society_html(report)
        self.assertIn("Organization negotiation mandates",html)
        summary={"decision_source":"DETERMINISTIC_FICTIONAL_POLICY_FIXTURE","actual_model_inference":False,
            "ticks":[f["tick"] for f in frames],"alliances":network(22)["alliances"],
            "stances":network(22)["stances"],"joint_activities":network(22)["joint_activities"],
            "alliance_membership_counts":[len(network(i)["alliance_memberships"]) for i in range(23)],
            "stance_counts":[len(network(i)["stance_edges"]) for i in range(23)],
            "balances":balances(22),"journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_MULTILATERAL_NEGOTIATION_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"multilateral-negotiation"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("fixture-private-evidence.json",private)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_open_workspace_reactive_agent_experiment(self):
        from random import Random
        from sociolab import agent_llm as llm,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash

        path=Path(__file__).resolve().parents[1]/"examples/agent-society/local-llm.open-workspace.json"
        config=json.loads(path.read_text(encoding="utf-8"))
        # Test-only, state-reactive choices. No target graph, organization
        # count, desired phenomenon, or tick-indexed action schedule.
        class ReactiveProvider:
            identity={"scope":"SEEDED_REACTIVE_FIXTURE_NOT_MODEL_INFERENCE","seed":27}
            def __init__(self):
                self.random=Random(self.identity["seed"])

            def decide(self,role,subject,tick,context,schema):
                rng=self.random
                if role=="environment":
                    usage={a["organizer"]:a for a in context["prior_external_activities"]}
                    limits={}
                    for name,ceiling in sorted(context["institution_ceilings"].items()):
                        old=usage.get(name)
                        used=0 if old is None else old["resource_used"]
                        resource=min(ceiling["resource_limit"],max(1,used+rng.randrange(1,4)))
                        capacity=min(ceiling["capacity_limit"],max(1,resource))
                        limits[name]={"resource_limit":resource,"capacity_limit":capacity}
                    value={"public_context":"Shared space availability is reconsidered after observed use.",
                        "institution_limits":limits}
                elif role=="social":
                    actors=context["actors"]
                    capacity=context["capacity_limit"]
                    budget=context["resource_limit"]
                    opportunity=None
                    if capacity and budget and rng.random()<0.85:
                        # Invitations depend on the public network and local
                        # choices, rather than a predetermined group layout.
                        degree={a:0 for a in actors}
                        for a,b in context["cooperation_edges"]:
                            degree[a]+=1
                            degree[b]+=1
                        first=min(actors,key=lambda a:(degree[a],rng.random()))
                        additional={a:rng.random()<0.8 for a in actors if a!=first}
                        opportunity={"activity_type":subject+" activity",
                            "invitation":{"first":first,"additional":additional},
                            "capacity":capacity,"resource_budget":budget,"resource_per_attendee":1}
                    value={"opportunity":opportunity}
                elif role=="personal":
                    view=context["perception"]
                    actor=view["actor"]
                    options=view["opportunities"]
                    neighbors=set(view["neighbors"])
                    contacts=set(view["contacts"])
                    groups=view["collectives"]
                    option=rng.choice(options) if options and rng.random()<0.85 else None
                    invited=set() if option is None else set(option["invited"])-{actor}
                    collaborators=[a for a in sorted(invited)
                        if rng.random()<(0.85 if a in neighbors else 0.45)]
                    withdrawal=[a for a in sorted(neighbors)
                        if a not in collaborators and rng.random()<0.12]
                    value={"activity":None if option is None else option["activity"],
                        "behavior":max(0,min(4,view["behavior"]+(1 if neighbors else -1))),
                        "goal":view["goal"],"collaborate_with":collaborators,
                        "withdraw_from":withdrawal,"messages":[],"trust_updates":{},
                        "collective_proposal":None,"collective_responses":{},
                        "collective_motion":None,"collective_votes":{}}
                    peers=sorted(contacts|invited)
                    if peers and rng.random()<0.45:
                        target=rng.choice(peers)
                        received=[m for m in view["messages"] if m["target"]==actor
                            and m["root_act"] in llm.society.NORM_PROPOSAL_ACTS]
                        if received and rng.random()<0.6:
                            source=rng.choice(received)
                            message={"act":rng.choice(("endorse","disagree","uncertain")),
                                "text":"My present view of the shared expectation.",
                                "topic":source["topic"],"reference_record_id":source["speech_act_record_id"]}
                        else:
                            message={"act":"norm_proposal","text":"Discuss how to share available resources.",
                                "topic":"shared resources","reference_record_id":None}
                        value["messages"]=[{"target":target,"language":"en",**message}]
                    if peers and rng.random()<0.4:
                        target=rng.choice(peers)
                        value["trust_updates"]={target:2 if target in neighbors else 1}
                    if not groups and neighbors and rng.random()<0.35:
                        value["collective_proposal"]={"name":"work group "+actor,
                            "charter":"Voluntary shared work","invitees":[rng.choice(sorted(neighbors))]}
                    for g in groups:
                        allowed=g["allowed_responses"]
                        if "accept" in allowed:
                            value["collective_responses"][g["proposal_record_id"]]=(
                                "accept" if rng.random()<0.75 else "reject")
                        elif "withdraw" in allowed and rng.random()<0.05:
                            value["collective_responses"][g["proposal_record_id"]]="withdraw"
                        for motion in g["allowed_motion_votes"]:
                            approve=rng.random()<0.8
                            value["collective_votes"][motion]={"approve":approve,
                                "resource_units":1 if approve else 0}
                    possible=[g for g in groups if g["can_propose_motion"]]
                    if possible and rng.random()<0.3:
                        g=rng.choice(possible)
                        value["collective_motion"]={"proposal_record_id":g["proposal_record_id"],
                            "kind":"activity","terms":{"activity_type":"member work",
                                "capacity":2,"resource_budget":2,"resource_per_attendee":1}}
                elif role=="organization":
                    value={"recommendation":None,"delegated_activity":None,"delegated_negotiation":None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        observer=SocietyObserver()
        published=[]
        def publish(journal,delta):
            frame=observer.refresh(journal)["frames"][-1]
            self.assertEqual(frame["journal_hash"],delta["journal_hash"])
            self.assertEqual(frame["tick"],delta["tick"])
            published.append(frame)
        journal,evidence=llm.run_local_society(config,ReactiveProvider(),
            received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(published),config["rounds"]+1)
        self.assertEqual(report["frames"],published)
        self.assertEqual(SocietyObserver().refresh(journal),report)
        def observed_case(branch,**selector):
            # The independent replay comparison has already checked these
            # exact committed frames. Select using the one case projection.
            return experiments._case({"dataset_id":branch["run_id"],"frames":branch["frames"]},**selector)
        self.assertEqual(evidence["provider"],ReactiveProvider.identity)
        catalog=experiments.discover_phenomena(journal)
        # S3f.2 is a researcher-selected study of an actually observed
        # S3f.1 case, not an expected topology for arbitrary agent runs.
        # CI #219, exact source HEAD 94e9267e: at T9 D accepts A's
        # pending group while withdrawing their personal cooperation.
        candidate=next(c for c in catalog["candidates"]
            if c["tick"]==9 and c["kind"]=="cross_layer_evolution"
            and c["observation"]["relationship"]["layer"]=="cooperation"
            and c["observation"]["actors"]==["A","D"])
        selector={k:candidate[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selector)
        self.assertEqual(case["before"]["tick"],8)
        group=next(g for g in case["before"]["collectives"]
            if g["proposer"]=="A" and g["status"]=="pending")
        group_id=group["proposal_record_id"]
        self.assertIn(group_id,case["observation"]["organizations"])
        self.assertTrue(any(g["proposal_record_id"]==group_id and g["status"]=="formed"
            for g in case["after"]["collectives"]))
        self.assertTrue(any(r["kind"]=="relation.changed" and r["payload"]["layer"]=="cooperation"
            and {r["payload"]["source"],r["payload"]["target"]}=={"A","D"}
            and r["payload"]["strength"]==0 for r in case["after"]["events"]))
        # Hold the last observed external opportunity ceilings fixed for
        # both branches. The existing scenario executor does not run an
        # adaptive environment policy. Change only D's first consent;
        # subsequent choices respond to each branch's own observations.
        # Per-role/subject/tick seeds avoid shared mutable random state
        # and different numbers of calls shifting other actors' draws.
        from sociolab import agent_society as society
        baseline=case["before"]
        ceilings=baseline["environment"]["institution_limits"]
        first_tick=baseline["tick"]+1
        def scenario(run_id,description,intervention,*,seed=27):
            provider=ReactiveProvider()
            # Both external institutions read the same immutable prior
            # journal. Keep one local incremental public replay per run.
            public_replay=society.SocietyReplay()
            def decide(role,subject,tick,context):
                provider.random=Random("workspace-case-"+str(seed)+":"+role+":"+subject+":"+str(tick))
                return provider.decide(role,subject,tick,context,None)[0]
            def personal(view):
                actor,tick=view["actor"],view["tick"]
                value=decide("personal",actor,tick,{"perception":view})
                intervention(view,value)
                return value
            def social(name):
                def offer(dataset,tick,context):
                    observed=public_replay.observe(dataset,tick-1)
                    actors=sorted(observed["behavior"])
                    limits=ceilings[name]
                    value=decide("social",name,tick,{"actors":actors,
                        "cooperation_edges":sorted([sorted(edge)
                            for edge in observed["relation"].to_graph().edges]),
                        **limits})
                    return llm._social_offer(value,actors,limits)
                return offer
            return {"run_id":run_id,"description":description,
                "social_policies":{name:social(name) for name in ceilings},
                "personal_policies":{a:personal for a in config["personal_agents"]},
                "organization_policy":None}
        def consent_scenario(consent):
            def intervention(view,value):
                if view["actor"]=="D" and view["tick"]==first_tick:
                    value["collective_responses"][group_id]=consent
            return scenario("workspace-consent-"+consent,
                "D "+consent+"s the pending proposal by A in the first round; subsequent choices are reactive",
                intervention)
        specs=[consent_scenario("accept"),consent_scenario("reject")]
        parent_hash=journal.content_hash
        artifacts,comparison=experiments.run_phenomenon_scenarios(journal,case,
            bodies=evidence["bodies"],scenarios=specs,rounds=6,received_at=LATER)
        saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(journal,case,
            scenarios=saved,rounds=6),comparison)
        self.assertEqual(journal.content_hash,parent_hash)
        # Compare the actual committed organization projections and execution
        # observations. No particular follow-up result is a policy target.
        divergence=comparison["divergence"]
        inherited=set(divergence["shared_prefix"]["organizations"])
        for row,left,right in zip(divergence["aligned"],comparison["scenarios"][0]["frames"],
                comparison["scenarios"][1]["frames"]):
            pair=row["pairs"][0]["differences"]
            structure_differences={d["layer"]:d for d in pair["organization_structures"]}
            for layer in left["phenomena"]["state"]["organization_structure"]:
                values=[]
                for frame in (left,right):
                    formed={g["proposal_record_id"] for g in frame["collectives"]
                        if g["status"]=="formed" and g["proposal_record_id"] in inherited}
                    structure=frame["phenomena"]["state"]["organization_structure"][layer]
                    components=sorted([sorted(formed.intersection(c["members"]))
                        for c in structure["components"] if formed.intersection(c["members"])]
                        + [[key] for key in structure["isolated_organizations"] if key in formed])
                    values.append({"formed_organizations":sorted(formed),"components":components,
                        "ties":sorted(t for c in structure["components"] for t in c["ties"] if set(t)<=formed)})
                self.assertEqual(structure_differences.get(layer),None if values[0]==values[1] else
                    {"layer":layer,"left":values[0],"right":values[1]})
            for frame,local in zip((left,right),row["branch_local_observations"]):
                feedback=frame["phenomena"]["transitions"]["organization_activity_feedback"]
                self.assertEqual([r["execution_record_id"] for r in local["organization_execution_refs"]],
                    [a["execution"]["execution_record_id"] for a in feedback if a["phase"]=="execution"])
                for ref in local["organization_execution_refs"]:
                    self.assertEqual(feedback[ref["transition_index"]]["execution"]["authority_record_id"],
                        ref["authority_record_id"])
            # Empty follow-up feedback is not a second execution, and
            # identical outcome values are not evidence of a shared ID.
            for diff in pair["organization_activities"]:
                for side,frame in (("left",left),("right",right)):
                    expected=[a["execution"] for a in frame["phenomena"]["transitions"]["organization_activity_feedback"]
                        if a["phase"]=="execution" and diff["record_id"] in a["execution"]["organizations"]]
                    actual=diff[side] or []
                    self.assertEqual(sorted((a["status"],a["resource_used"]) for a in actual),
                        sorted((a["status"],a["resource_used"]) for a in expected))
        branch_summaries=[]
        for consent,artifact,branch in zip(("accept","reject"),artifacts,comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],baseline["journal_hash"])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            self.assertEqual(len(branch["frames"]),7)
            self.assertEqual(artifact["journal"].records[:baseline["receipt_cutoff"]],
                journal.records[:baseline["receipt_cutoff"]])
            self.assertTrue(any(r["kind"]=="collective.response.observed"
                and r["payload"]["actor"]=="D" and r["payload"]["proposal_record_id"]==group_id
                and r["payload"]["response"]==consent for r in branch["frames"][1]["events"]))
            branch_summaries.append({"run_id":artifact["run_id"],
                "journal_hash":artifact["journal"].content_hash,
                "ticks":[frame["tick"] for frame in branch["frames"]],
                "group_status":[next(g["status"] for g in frame["collectives"]
                    if g["proposal_record_id"]==group_id) for frame in branch["frames"]],
                "AD_cooperation":[any({r["source"],r["target"]}=={"A","D"}
                    for r in frame["graphs"]["relation"]["edges"]) for frame in branch["frames"]],
                "cooperation_edges":[len(frame["graphs"]["relation"]["edges"]) for frame in branch["frames"]],
                "trust_edges":[len(frame["graphs"]["trust"]["edges"]) for frame in branch["frames"]],
                "formed_organizations":[sum(g["status"]=="formed" for g in frame["collectives"])
                    for frame in branch["frames"]]})
        study={"actual_model_inference":False,"source_case":selector,"case_hash":case["case_hash"],
            "source_prefix_hash":baseline["journal_hash"],"source_journal_hash":parent_hash,
            "group_id":group_id,"fixed_external_ceilings":ceilings,
            "intervention":"one first-round consent by D; later state-reactive decisions",
            "randomness":"independent provider state, matched role/subject/tick seeds",
            "comparison_hash":comparison["comparison_hash"],"branches":branch_summaries}
        print("AGENT_WORKSPACE_CONSENT_STUDY_JSON="+json.dumps(study,sort_keys=True),flush=True)
        # S3f.4 follows the actually observed dual membership and D's
        # T12 proposal in the accepted branch (CI #223). Fork that branch,
        # not the original open-workspace journal or its later decisions.
        from itertools import combinations
        source=artifacts[0]["journal"]
        source_bodies=artifacts[0]["bodies"]
        source_hash=source.content_hash
        source_frames={frame["tick"]:frame for frame in comparison["scenarios"][0]["frames"]}
        at11=source_frames[11]
        groups=sorted(g["proposal_record_id"] for g in at11["collectives"] if g["status"]=="formed")
        memberships=sorted(g["proposal_record_id"] for g in at11["collectives"]
            if g["status"]=="formed" and "D" in g["members"])
        self.assertEqual(len(memberships),2)
        self.assertIn(group_id,memberships)
        other_group=next(g for g in memberships if g!=group_id)
        self.assertEqual({g["proposal_record_id"]:g["members"] for g in at11["collectives"]
            if g["proposal_record_id"] in memberships},{group_id:["A","D"],other_group:["C","D"]})
        pair_index=list(combinations(groups,2)).index(tuple(memberships))
        membership_case=observed_case(comparison["scenarios"][0],tick=14,kind="organization_sequence",
            index=pair_index,anchor=source_frames[14]["journal_hash"],start_tick=11)
        self.assertEqual(membership_case["before"]["journal_hash"],at11["journal_hash"])
        self.assertEqual(membership_case["observation"]["organizations"],memberships)
        proposal=next(e for e in source_frames[12]["events"] if e["kind"]=="collective.motion.observed"
            and e["payload"]["proposer"]=="D" and e["payload"]["proposal_record_id"]==group_id
            and e["payload"]["kind"]=="activity")
        terms=proposal["payload"]["terms"]
        def motion_scenario(target,label):
            def intervention(view,value):
                if view["actor"]=="D" and view["tick"]==12:
                    # Vary only the organization targeted by D's activity
                    # proposal. No vote, attendance, spending or outcome
                    # is imposed. Subsequent decisions remain reactive.
                    value["collective_motion"]={"proposal_record_id":target,"kind":"activity","terms":dict(terms)}
            return scenario("workspace-dual-membership-"+label,
                "D proposes the observed activity in "+label+" at T12; subsequent choices are reactive",
                intervention)
        membership_artifacts,membership_comparison=experiments.run_phenomenon_scenarios(source,membership_case,
            bodies=source_bodies,scenarios=[motion_scenario(group_id,"AD"),motion_scenario(other_group,"CD")],
            rounds=5,received_at=LATER)
        membership_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in membership_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(source,membership_case,
            scenarios=membership_saved,rounds=5),membership_comparison)
        self.assertEqual(source.content_hash,source_hash)
        membership_branches=[]
        for target,artifact,branch in zip((group_id,other_group),membership_artifacts,
                membership_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],at11["journal_hash"])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            self.assertEqual(artifact["journal"].records[:at11["receipt_cutoff"]],source.records[:at11["receipt_cutoff"]])
            self.assertEqual(len(branch["frames"]),6)
            motion=next(e for e in branch["frames"][1]["events"]
                if e["kind"]=="collective.motion.observed" and e["payload"]["proposer"]=="D")
            self.assertEqual(motion["payload"]["proposal_record_id"],target)
            self.assertEqual(motion["payload"]["terms"],terms)
            resource_case=observed_case(branch,tick=16,
                kind="organization_sequence",index=pair_index,anchor=branch["frames"][-1]["journal_hash"],start_tick=11)
            resource_steps={s["tick"]:s for s in resource_case["observation"]["steps"]}
            self.assertEqual(resource_steps[11]["governance"],[])
            self.assertEqual(resource_steps[11]["activity_feedback"],[])
            for step,frame in zip(resource_steps.values(),branch["frames"]):
                for g in step["organizations"]:
                    self.assertEqual(g["treasury"],next(v["treasury"] for v in frame["collectives"]
                        if v["proposal_record_id"]==g["id"]))
                members={r["actor"]:r for r in step["member_commitments"]}
                self.assertEqual(set(members),set(step["historical_members"]))
                for actor,row in members.items():
                    self.assertEqual(row["affiliations"],sorted(m["organization"] for m in
                        frame["organization_network"]["memberships"] if m["person"]==actor))
                    if step["tick"]==11:
                        self.assertIsNone(row["prior_affiliations"])
                        self.assertEqual(row["pair_ballots"],[])
                        self.assertEqual(row["pair_credited_contributions"],[])
                        self.assertEqual(row["participation"],[])
                        continue
                    prior=branch["frames"][step["tick"]-12]
                    self.assertEqual(row["prior_affiliations"],sorted(m["organization"] for m in
                        prior["organization_network"]["memberships"] if m["person"]==actor))
                    owners={m["motion_record_id"]:g["proposal_record_id"] for g in frame["collectives"]
                        for m in g["motions"] if g["proposal_record_id"] in memberships}
                    expected=[{"organization":owners[e["payload"]["motion_record_id"]],"record_id":e["record_id"],**e["payload"]}
                        for e in frame["events"] if e["kind"]=="collective.vote.observed"
                        and e["payload"]["actor"]==actor and e["payload"]["motion_record_id"] in owners]
                    self.assertCountEqual(row["pair_ballots"],expected)
                    expected_credits=[{"organization":g["organization"],"motion_record_id":m["motion_record_id"],**v}
                        for g in step["governance"] for m in g["motions"] for v in m["credited_contributions"] if v["actor"]==actor]
                    self.assertEqual(row["pair_credited_contributions"],expected_credits)
                    offers={a["activity"]:a for a in frame["institutional"]}
                    executions={r["execution"]["activity"]:r["execution"] for r in
                        frame["phenomena"]["transitions"]["organization_activity_feedback"] if r["phase"]=="execution"}
                    events=[e for e in frame["events"] if e["kind"]=="participation.observed" and e["payload"]["actor"]==actor]
                    self.assertEqual([r["attendance_record_id"] for r in row["participation"]],[e["record_id"] for e in events])
                    self.assertLessEqual(sum(r["status"]=="attended" for r in row["participation"]),1)
                    for r,e in zip(row["participation"],events):
                        offer=offers[e["payload"]["activity"]]
                        execution=executions.get(offer["activity"])
                        self.assertEqual((r["activity"],r["status"]),(offer["activity"],e["payload"]["status"]))
                        self.assertEqual(r["resource_used_for_attendance"],offer["resource_per_attendee"] if r["status"]=="attended" else 0)
                        self.assertEqual(r["organizations"],[] if execution is None else execution["organizations"])
                        self.assertEqual(r["authority_record_id"],None if execution is None else execution["authority_record_id"])
                if step["tick"]==11:
                    continue
                self.assertEqual(step["activity_feedback"],[a for a in frame["phenomena"]["transitions"]["organization_activity_feedback"]
                    if set(memberships).intersection(a["execution"]["organizations"])])
                for g in step["governance"]:
                    for m in g["motions"]:
                        self.assertEqual(sum(v["resource_units"] for v in m["credited_contributions"]),
                            m["credited_units_delta"])
                        self.assertEqual(m["new_votes"],[{"record_id":e["record_id"],**e["payload"]}
                            for e in frame["events"] if e["kind"]=="collective.vote.observed"
                            and e["payload"]["motion_record_id"]==m["motion_record_id"]])
            funding=next(m for g in resource_steps[13]["governance"] if g["organization"]==target
                for m in g["motions"] if m["motion_record_id"]==motion["record_id"])
            self.assertEqual(funding["credited_units_delta"],2)
            self.assertEqual(sum(v["resource_units"] for v in funding["credited_contributions"] if v["actor"]=="D"),1)
            execution=next(a for a in resource_steps[14]["activity_feedback"]
                if a["phase"]=="execution" and a["execution"]["authority_record_id"]==motion["record_id"])
            self.assertEqual(execution["execution"]["organizations"],[target])
            self.assertEqual(execution["execution"]["resource_used"],1 if target==group_id else 0)
            self.assertEqual(execution["execution"]["attended"],["A"] if target==group_id else [])
            d13=next(r for r in resource_steps[13]["member_commitments"] if r["actor"]=="D")
            credit=next(r for r in d13["pair_credited_contributions"] if r["motion_record_id"]==motion["record_id"])
            self.assertEqual((credit["organization"],credit["resource_units"]),(target,1))
            d14=next(r for r in resource_steps[14]["member_commitments"] if r["actor"]=="D")
            attendance=next(r for r in d14["participation"] if r["authority_record_id"]==motion["record_id"])
            self.assertEqual((attendance["status"],attendance["resource_used_for_attendance"]),("absent",0))
            self.assertEqual(attendance["organizations"],[target])
            self.assertEqual(d14["affiliations"],memberships)
            self.assertIn("Individual ballots, credited resources and participation",render_society_html(membership_comparison))
            rows=[]
            for frame in branch["frames"]:
                group_rows=[g for g in frame["collectives"] if g["proposal_record_id"] in memberships]
                events=frame["events"] if frame["tick"]>11 else []
                votes=[{"record_id":e["record_id"],**e["payload"]} for e in events
                    if e["kind"]=="collective.vote.observed" and e["payload"]["actor"]=="D"]
                activity_feedback=frame["phenomena"]["transitions"]["organization_activity_feedback"]
                executions=[a["execution"] for a in activity_feedback if frame["tick"]>11
                    and a["phase"]=="execution" and set(a["execution"]["organizations"]).intersection(memberships)]
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "D_memberships":sorted(g["proposal_record_id"] for g in group_rows
                        if g["status"]=="formed" and "D" in g["members"]),
                    "organizations":[{"record_id":g["proposal_record_id"],"status":g["status"],
                        "members":g["members"],"treasury":g["treasury"]} for g in group_rows],
                    "D_votes":votes,"executions":executions,
                    "D_cooperation":sorted({r["target"] if r["source"]=="D" else r["source"]
                        for r in frame["graphs"]["relation"]["edges"] if "D" in (r["source"],r["target"])}),
                    "D_directed_trust":[r for r in frame["graphs"]["trust"]["edges"]
                        if "D" in (r["source"],r["target"])],
                    "pair_context":next((p["context"] for p in frame["phenomena"]["state"]["organization_pair_contexts"]
                        if p["organizations"]==memberships),None)})
            membership_branches.append({"run_id":artifact["run_id"],"target":target,
                "motion_record_id":motion["record_id"],"journal_hash":artifact["journal"].content_hash,
                "steps":rows})
        membership_study={"actual_model_inference":False,"source_journal_hash":source_hash,
            "source_run_id":comparison["scenarios"][0]["run_id"],"case_hash":membership_case["case_hash"],
            "source_prefix_hash":at11["journal_hash"],"source_proposal_record_id":proposal["record_id"],
            "organizations":memberships,"actor":"D","fixed_external_ceilings":ceilings,
            "intervention":"target organization of D's first-round activity proposal; subsequent choices reactive",
            "comparison_hash":membership_comparison["comparison_hash"],"branches":membership_branches}
        print("AGENT_WORKSPACE_MEMBERSHIP_STUDY_JSON="+json.dumps(membership_study,sort_keys=True),flush=True)
        # S3f.6: start from the actual CD branch, in which the cancelled
        # activity left two available units. The observed T16 expression
        # change by C supplies an exact anchored T15 prefix; it does not
        # imply that C's expression caused the opportunity for negotiation.
        negotiation_source=membership_artifacts[1]["journal"]
        negotiation_bodies=membership_artifacts[1]["bodies"]
        negotiation_source_hash=negotiation_source.content_hash
        negotiation_frames={frame["tick"]:frame for frame in membership_comparison["scenarios"][1]["frames"]}
        before_negotiation=negotiation_frames[15]
        at16=negotiation_frames[16]
        selected=next(i for i,row in enumerate(at16["phenomena"]["transitions"]["information_stance_changes"])
            if row["actor"]=="C" and row["information_record_id"]=="agent:10:23")
        negotiation_case=observed_case(membership_comparison["scenarios"][1],tick=16,
            kind="information_stance_changes",index=selected,anchor=at16["journal_hash"])
        self.assertEqual(negotiation_case["before"],before_negotiation)
        self.assertEqual(negotiation_case["observation"]["before"]["stances"],["endorse"])
        self.assertEqual(negotiation_case["observation"]["after"]["stances"],["disagree"])
        initial_groups={g["proposal_record_id"]:g for g in before_negotiation["collectives"]}
        self.assertEqual(initial_groups[other_group]["treasury"]["available"],2)
        self.assertEqual(initial_groups[group_id]["treasury"]["available"],0)
        self.assertTrue(all(initial_groups[key]["status"]=="formed" for key in memberships))
        self.assertFalse(before_negotiation["organization_network"]["agreements"])
        agreement_terms={"counterparty":group_id,"purpose":"Share unused workspace resources",
            "resource_units":1}
        def negotiation_scenario(propose):
            def intervention(view,value):
                actor,tick=view["actor"],view["tick"]
                own={g["proposal_record_id"]:g for g in view["collectives"]}
                # Both branches use the same typed, reactive voting policy.
                # An agreement vote is independent consent, not a pledge.
                for g in own.values():
                    for m in g["motions"]:
                        mid=m["motion_record_id"]
                        if mid in value["collective_votes"] and m["kind"] in society.collectives.AGREEMENT_KINDS:
                            value["collective_votes"][mid]["resource_units"]=0
                # The named receiving member may initiate acceptance of a
                # positive offered allocation when no other motion is chosen.
                # D cannot authorize both organizations merely by belonging to both.
                target=own.get(group_id)
                if actor=="A" and target is not None and target["can_propose_motion"] and value["collective_motion"] is None:
                    offers=[r for r in target["agreement_options"]["accept"]
                        if r["source"]==other_group and r["resource_units"]>0]
                    if offers:
                        value["collective_motion"]={"proposal_record_id":group_id,
                            "kind":"agreement_accept","terms":{"offer_record_id":offers[0]["offer_record_id"]}}
                if actor=="D" and tick==16:
                    self.assertTrue(own[other_group]["can_propose_motion"])
                    value["collective_motion"]={"proposal_record_id":other_group,
                        "kind":"agreement_offer","terms":dict(agreement_terms)} if propose else None
            label="offer" if propose else "retain"
            return scenario("workspace-negotiation-"+label,
                "D proposes one-unit resource sharing from CD to AD" if propose else
                "D makes no first-round resource-sharing proposal",intervention)
        negotiation_artifacts,negotiation_comparison=experiments.run_phenomenon_scenarios(
            negotiation_source,negotiation_case,bodies=negotiation_bodies,
            scenarios=[negotiation_scenario(True),negotiation_scenario(False)],rounds=7,received_at=LATER)
        negotiation_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")}
            for a in negotiation_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(negotiation_source,negotiation_case,
            scenarios=negotiation_saved,rounds=7),negotiation_comparison)
        self.assertEqual(negotiation_source.content_hash,negotiation_source_hash)
        negotiation_branches=[]
        for propose,artifact,branch in zip((True,False),negotiation_artifacts,negotiation_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],before_negotiation["journal_hash"])
            self.assertEqual(artifact["journal"].records[:before_negotiation["receipt_cutoff"]],
                negotiation_source.records[:before_negotiation["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            self.assertEqual(len(branch["frames"]),8)
            first_motions=[e for e in branch["frames"][1]["events"] if e["kind"]=="collective.motion.observed"
                and e["payload"]["proposer"]=="D" and e["payload"]["kind"]=="agreement_offer"]
            self.assertEqual(len(first_motions),int(propose))
            if propose:
                self.assertEqual(first_motions[0]["payload"]["proposal_record_id"],other_group)
                self.assertEqual(first_motions[0]["payload"]["terms"],agreement_terms)
            baseline_groups=sorted(g["proposal_record_id"] for g in branch["frames"][0]["collectives"]
                if g["status"]=="formed")
            negotiation_interval=observed_case(branch,tick=22,
                kind="organization_sequence",index=list(combinations(baseline_groups,2)).index(tuple(memberships)),
                anchor=branch["frames"][-1]["journal_hash"],start_tick=15)
            observed_steps={s["tick"]:s for s in negotiation_interval["observation"]["steps"]}
            self.assertEqual(observed_steps[15]["agreement_changes"],[])
            self.assertEqual(observed_steps[15]["historical_members"],["A","C","D"])
            if propose:
                # Verify the previously observed CI #229 trajectory, not
                # a target imposed on the simulated agents.
                self.assertEqual([observed_steps[t]["agreements"][0]["status"] for t in range(16,23)],
                    ["pending","offered","offered","active","active","terminated_dissolution","terminated_dissolution"])
                self.assertEqual(observed_steps[19]["agreement_changes"][0]["resource_transferred_delta"],1)
                self.assertEqual(observed_steps[21]["agreement_changes"][0]["resource_transferred_delta"],0)
                self.assertEqual(observed_steps[22]["agreements"][0]["resource_transferred"],1)
                self.assertEqual(observed_steps[22]["agreement_changes"],[])
            else:
                self.assertTrue(all(not step["agreements"] for step in observed_steps.values()))
            self.assertEqual(observed_steps[22]["former_members"],["A","C","D"])
            self.assertEqual([p["actor"] for p in observed_steps[22]["personal"]],["A","C","D"])
            self.assertTrue(any(r["source"]=="D" and r["target"]=="C" and r["strength"]==2
                for r in observed_steps[22]["member_relationships"]["trust"]))
            self.assertFalse(any("D" in (r["source"],r["target"])
                for r in observed_steps[22]["member_relationships"]["cooperation"]))
            rows=[]
            for frame in branch["frames"]:
                network=frame["organization_network"]
                groups_by_id={g["proposal_record_id"]:g for g in frame["collectives"]}
                accounts=[g["treasury"] for g in groups_by_id.values()]
                self.assertEqual(sum(a["transferred_in"] for a in accounts),
                    sum(a["transferred_out"] for a in accounts))
                self.assertEqual(sum(a["balance"] for a in accounts),
                    sum(a["contributed"]-a["spent"] for a in accounts))
                agreements=[a for a in network["agreements"] if {a["source"],a["target"]}==set(memberships)]
                motions={m["motion_record_id"]:m for g in groups_by_id.values() for m in g["motions"]}
                for agreement in agreements:
                    offer=motions[agreement["offer_record_id"]]
                    if agreement["resource_transferred"]>0:
                        accepted=motions[agreement["acceptance_record_id"]]
                        self.assertEqual(accepted["kind"],"agreement_accept")
                        self.assertEqual(accepted["terms"]["offer_record_id"],agreement["offer_record_id"])
                        self.assertEqual(accepted["proposal_record_id"],agreement["target"])
                        for motion in (offer,accepted):
                            self.assertEqual(set(motion["votes"]),set(motion["electorate"]))
                            self.assertTrue(all(v["approve"] and v["resource_units"]==0
                                for v in motion["votes"].values()))
                change=frame["phenomena"]["transitions"] if frame["tick"]>15 else None
                votes=[{"record_id":e["record_id"],**e["payload"]} for e in frame["events"]
                    if change is not None and e["kind"]=="collective.vote.observed"
                    and motions[e["payload"]["motion_record_id"]]["kind"] in society.collectives.AGREEMENT_KINDS]
                self.assertTrue(all(v["resource_units"]==0 for v in votes))
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "organizations":[{"record_id":key,"status":groups_by_id[key]["status"],
                        "members":groups_by_id[key]["members"],"treasury":groups_by_id[key]["treasury"]}
                        for key in memberships],
                    "agreements":agreements,"agreement_votes":votes,
                    "resource_flows":[r for r in network["resource_flows"]
                        if {r["source"],r["target"]}==set(memberships)],
                    "pair_context":next((r["context"] for r in frame["phenomena"]["state"]["organization_pair_contexts"]
                        if r["organizations"]==memberships),None),
                    "D_cooperation":sorted({r["target"] if r["source"]=="D" else r["source"]
                        for r in frame["graphs"]["relation"]["edges"] if "D" in (r["source"],r["target"])}),
                    "D_directed_trust":[r for r in frame["graphs"]["trust"]["edges"]
                        if "D" in (r["source"],r["target"])],
                    "pair_changes":[] if change is None else [r for r in change["organization_pair_changes"]
                        if r["organizations"]==memberships]})
            negotiation_branches.append({"run_id":artifact["run_id"],"journal_hash":artifact["journal"].content_hash,
                "initial_offer_record_ids":[e["record_id"] for e in first_motions],"steps":rows})
        negotiation_study={"actual_model_inference":False,"source_journal_hash":negotiation_source_hash,
            "source_prefix_hash":before_negotiation["journal_hash"],"case_hash":negotiation_case["case_hash"],
            "organizations":memberships,"actor":"D","offer_terms":agreement_terms,
            "fixed_external_ceilings":ceilings,"comparison_hash":negotiation_comparison["comparison_hash"],
            "intervention":"D initiates an offer or abstains; independent votes and local response policies",
            "branches":negotiation_branches}
        print("AGENT_WORKSPACE_NEGOTIATION_STUDY_JSON="+json.dumps(negotiation_study,sort_keys=True),flush=True)
        # S3f.8: the realized offer branch loses CD at T21 and AD at T22.
        # Select that last dissolution; independently reexecute T22 with
        # the same policies, then vary only D's existing trust toward C.
        reconstruction_source=negotiation_artifacts[0]["journal"]
        reconstruction_source_hash=reconstruction_source.content_hash
        historical_frames=negotiation_comparison["scenarios"][0]["frames"]
        at21,at22=historical_frames[-2:]
        self.assertEqual((at21["tick"],at22["tick"]),(21,22))
        selected=next(i for i,row in enumerate(at22["phenomena"]["transitions"]["organization_changes"])
            if row["kind"]=="organization_status" and row["identity"]==group_id
            and row["before"]=="formed" and row["after"]=="dissolved")
        reconstruction_case=observed_case(negotiation_comparison["scenarios"][0],tick=22,
            kind="organization_changes",index=selected,anchor=at22["journal_hash"])
        self.assertEqual(reconstruction_case["before"],at21)
        cohort={"A","C","D"}
        original_ids={g["proposal_record_id"] for g in at22["collectives"]}
        def reconstruction_scenario(withdraw):
            spec=negotiation_scenario(True)
            spec["run_id"]="workspace-reconstruction-"+("withdraw" if withdraw else "retain")
            spec["description"]=("D withdraws existing directed trust toward C" if withdraw else
                "D makes no update to existing directed trust toward C") + " at T23 after dissolution"
            original=spec["personal_policies"]["D"]
            def personal(view):
                value=original(view)
                if view["tick"]==23:
                    self.assertEqual(view["trust"]["C"],2)
                    value["trust_updates"].pop("C",None)
                    if withdraw:
                        value["trust_updates"]["C"]=0
                return value
            spec["personal_policies"]["D"]=personal
            return spec
        reconstruction_rounds=8
        reconstruction_artifacts,reconstruction_comparison=experiments.run_phenomenon_scenarios(
            reconstruction_source,reconstruction_case,bodies=negotiation_artifacts[0]["bodies"],
            scenarios=[reconstruction_scenario(False),reconstruction_scenario(True)],
            rounds=reconstruction_rounds,received_at=LATER)
        reconstruction_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")}
            for a in reconstruction_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(reconstruction_source,reconstruction_case,
            scenarios=reconstruction_saved,rounds=reconstruction_rounds),reconstruction_comparison)
        self.assertEqual(reconstruction_source.content_hash,reconstruction_source_hash)
        reconstruction_branches=[]
        for withdraw,artifact,branch in zip((False,True),reconstruction_artifacts,
                reconstruction_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],at21["journal_hash"])
            self.assertEqual(artifact["journal"].records[:at21["receipt_cutoff"]],
                reconstruction_source.records[:at21["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            self.assertEqual([frame["tick"] for frame in branch["frames"]],list(range(21,30)))
            # The common reexecuted round must reproduce the observed
            # structural starting point; it is not inherited future data.
            replay22=branch["frames"][1]
            def old_groups(frame):
                return {g["proposal_record_id"]:(g["status"],g["members"],g["treasury"])
                    for g in frame["collectives"] if g["proposal_record_id"] in memberships}
            self.assertEqual(old_groups(replay22),old_groups(at22))
            self.assertTrue(all(status=="dissolved" for status,_,_ in old_groups(replay22).values()))
            for layer in ("relation","trust"):
                def edge_values(frame):
                    return [(e["source"],e["target"],e["strength"])
                        for e in frame["graphs"][layer]["edges"]]
                self.assertEqual(edge_values(replay22),edge_values(at22))
            at23=branch["frames"][2]
            dc=[e["strength"] for e in at23["graphs"]["trust"]["edges"]
                if e["source"]=="D" and e["target"]=="C"]
            self.assertEqual(dc,[] if withdraw else [2])
            rows=[]
            for frame in branch["frames"][1:]:
                transitions=frame["phenomena"]["transitions"]
                # Observe actual social state, not a reconstructed successor
                # identity or a required recovery of the original groups.
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "personal":[p for p in frame["personal"] if p["actor"] in cohort],
                    "cooperation":[e for e in frame["graphs"]["relation"]["edges"]
                        if {e["source"],e["target"]}&cohort],
                    "directed_trust":[e for e in frame["graphs"]["trust"]["edges"]
                        if {e["source"],e["target"]}&cohort],
                    "former_organizations":[g for g in frame["collectives"]
                        if g["proposal_record_id"] in memberships],
                    "new_organizations":[g for g in frame["collectives"]
                        if g["proposal_record_id"] not in original_ids],
                    "organization_changes":transitions["organization_changes"],
                    "membership_changes":transitions["organization_membership_changes"],
                    "organization_formations":transitions["organization_formations"],
                    "norm_group_changes":transitions["information_group_changes"],
                    "norm_stance_changes":transitions["information_stance_changes"],
                    "norm_alternative_changes":transitions["norm_alternative_changes"],
                    "norm_institutionalization_changes":transitions["norm_institutionalization_changes"],
                    "norm_organization_diffusion_changes":transitions["norm_organization_diffusion_changes"]})
            # The existing historical pair case now follows the observed
            # cohort into other affiliations, with exact prior receipt
            # evidence. Use T15 when both original groups were formed.
            pair_ids=sorted(n["id"] for n in before_negotiation["organization_network"]["nodes"]
                if n["status"]=="formed")
            reconstruction_interval=experiments.select_phenomenon(artifact["journal"],tick=29,
                kind="organization_sequence",index=list(combinations(pair_ids,2)).index(tuple(memberships)),
                anchor=branch["frames"][-1]["journal_hash"],start_tick=15)
            selected_steps=reconstruction_interval["observation"]["steps"]
            selected_frames=[reconstruction_interval["before"],*reconstruction_interval["intermediate_frames"],
                reconstruction_interval["after"]]
            self.assertEqual([s["tick"] for s in selected_steps],list(range(15,30)))
            for step,frame in zip(selected_steps,selected_frames):
                scope=set(step["historical_members"])
                self.assertEqual(step["other_member_affiliations"],[
                    m for m in frame["organization_network"]["memberships"]
                    if m["person"] in scope and m["organization"] not in memberships])
                if frame["tick"]==15:
                    self.assertEqual(step["other_member_membership_changes"],[])
                    self.assertEqual(step["other_member_formation_refs"],[])
                    self.assertEqual(step["other_member_norm_exposures"],[])
                    continue
                transitions=frame["phenomena"]["transitions"]
                self.assertEqual(step["other_member_membership_changes"],[
                    m for m in transitions["organization_membership_changes"]
                    if m["person"] in scope and m["organization"] not in memberships])
                self.assertEqual([r["transition_index"] for r in step["other_member_formation_refs"]],
                    [i for i,f in enumerate(transitions["organization_formations"])
                        if f["organization"] not in memberships and scope.intersection(f["founders"])])
                for ref in step["other_member_formation_refs"]:
                    f=transitions["organization_formations"][ref["transition_index"]]
                    self.assertEqual((ref["organization"],ref["founders"],ref["proposal_record_id"]),
                        (f["organization"],f["founders"],f["proposal_record_id"]))
                expected=[{"transition_index":i,"norm_record_id":r["norm"]["record_id"],**e}
                    for i,r in enumerate(transitions["norm_organization_diffusion_changes"])
                    for e in r["membership_exposure"]
                    if e["person"] in scope and e["organization"] not in memberships]
                self.assertEqual(step["other_member_norm_exposures"],expected)
            # CI #233's realized CE formation, not a prescribed policy
            # outcome: C brings earlier receipts from the dissolved groups.
            final=selected_steps[-1]
            self.assertEqual(final["historical_members"],["A","C","D"])
            self.assertEqual(final["former_members"],["A","C","D"])
            formed=next(r for r in final["other_member_formation_refs"]
                if r["organization"]=="agent:28:21")
            self.assertEqual(formed["founders"],["C","E"])
            self.assertTrue(any(m["person"]=="C" and m["organization"]==formed["organization"]
                for m in final["other_member_affiliations"]))
            exposures=[e for e in final["other_member_norm_exposures"]
                if e["organization"]==formed["organization"]]
            self.assertEqual([(e["person"],e["norm_record_id"],e["receipt"]["tick"]) for e in exposures],
                [("C","agent:10:23",10),("C","agent:18:22",18)])
            self.assertEqual(final["member_relationships"]["cooperation"],[])
            html=render_society_html(reconstruction_comparison)
            self.assertIn("Other affiliations and prior norm receipts",html)
            reconstruction_branches.append({"run_id":artifact["run_id"],
                "journal_hash":artifact["journal"].content_hash,"steps":rows})
        reconstruction_study={"actual_model_inference":False,
            "source_journal_hash":reconstruction_source_hash,
            "source_prefix_hash":at21["journal_hash"],"source_dissolution_anchor":at22["journal_hash"],
            "case_hash":reconstruction_case["case_hash"],"comparison_hash":reconstruction_comparison["comparison_hash"],
            "former_members":sorted(cohort),"former_organizations":memberships,
            "fixed_external_ceilings":ceilings,"intervention_tick":23,
            "intervention":"D retains or withdraws its existing trust toward C; no imposed cooperation, membership or norm",
            "branches":reconstruction_branches}
        print("AGENT_WORKSPACE_RECONSTRUCTION_STUDY_JSON="+json.dumps(reconstruction_study,sort_keys=True),flush=True)
        # S3f.10: CI #235 observed C and E form an organization at T29,
        # with C's earlier receipt of D's norm and no receipt by E.
        # Fork the entire formation episode (T27 prefix), then vary the
        # first communication after formation, not the formation itself.
        transfer_source=reconstruction_artifacts[0]["journal"]
        transfer_source_hash=transfer_source.content_hash
        transfer_frames={f["tick"]:f for f in reconstruction_comparison["scenarios"][0]["frames"]}
        transfer_root="agent:18:22"
        ce_id="agent:28:21"
        formation_index=next(i for i,f in enumerate(transfer_frames[29]["phenomena"]["transitions"]["organization_formations"])
            if f["organization"]==ce_id)
        transfer_case=observed_case(reconstruction_comparison["scenarios"][0],tick=29,
            kind="organization_formations",index=formation_index,anchor=transfer_frames[29]["journal_hash"])
        self.assertEqual(transfer_case["before"],transfer_frames[27])
        def transfer_scenario(forward):
            spec=reconstruction_scenario(False)
            spec["run_id"]="workspace-norm-transfer-"+("forward" if forward else "silent")
            spec["description"]="C forwards the earlier D norm to E at T30" if forward else "C sends no message at T30"
            for actor in spec["personal_policies"]:
                original=spec["personal_policies"][actor]
                def personal(view,original=original):
                    value=original(view)
                    actor,tick=view["actor"],view["tick"]
                    groups=view["collectives"]
                    # Constitution votes express independent consent,
                    # not contributions. Preserve the existing vote draw.
                    for g in groups:
                        for motion in g["motions"]:
                            mid=motion["motion_record_id"]
                            if motion["kind"]=="constitution" and mid in value["collective_votes"]:
                                value["collective_votes"][mid]["resource_units"]=0
                    if actor=="C" and tick==30:
                        self.assertIn("E",view["contacts"])
                        self.assertTrue(any(g["proposal_record_id"]==ce_id for g in groups))
                        source=next(m for m in view["messages"] if m["target"]=="C"
                            and m["speech_act_record_id"]==transfer_root)
                        value["messages"]=[{"target":"E","act":"forward","text":source["text"],
                            "language":source["language"],"topic":source["topic"],
                            "reference_record_id":transfer_root}] if forward else []
                    if actor=="E" and tick>30:
                        # An actual receipt can open an independently
                        # authorized proposal. Neither a membership nor
                        # an observed receipt changes the charter itself.
                        receipt=next((m for m in view["messages"] if m["target"]=="E"
                            and m["sender"]=="C" and m["act"]=="forward"
                            and m["reference_record_id"]==transfer_root),None)
                        group=next((g for g in groups if g["proposal_record_id"]==ce_id
                            and g["can_propose_motion"]),None)
                        if (receipt is not None and group is not None
                                and value["collective_motion"] is None
                                and not any(m["kind"]=="constitution" for m in group["motions"])):
                            value["collective_motion"]={"proposal_record_id":ce_id,"kind":"constitution",
                                "terms":{"charter":"Members discuss how to share available resources.",
                                    "activity_rule":"unanimous",
                                    "norm_reference_record_id":receipt["speech_act_record_id"]}}
                    return value
                spec["personal_policies"][actor]=personal
            return spec
        transfer_rounds=8
        transfer_artifacts,transfer_comparison=experiments.run_phenomenon_scenarios(
            transfer_source,transfer_case,bodies=reconstruction_artifacts[0]["bodies"],
            scenarios=[transfer_scenario(True),transfer_scenario(False)],rounds=transfer_rounds,received_at=LATER)
        transfer_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in transfer_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(transfer_source,transfer_case,
            scenarios=transfer_saved,rounds=transfer_rounds),transfer_comparison)
        self.assertEqual(transfer_source.content_hash,transfer_source_hash)
        transfer_branches=[]
        for forward,artifact,branch in zip((True,False),transfer_artifacts,transfer_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],transfer_frames[27]["journal_hash"])
            self.assertEqual(artifact["journal"].records[:transfer_frames[27]["receipt_cutoff"]],
                transfer_source.records[:transfer_frames[27]["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            frames={f["tick"]:f for f in branch["frames"]}
            self.assertEqual(sorted(frames),list(range(27,36)))
            formed=next(g for g in frames[29]["collectives"] if g["proposal_record_id"]==ce_id)
            self.assertEqual((formed["status"],formed["members"]),("formed",["C","E"]))
            baseline_profile=next(p for p in frames[29]["phenomena"]["state"]["information_profiles"]
                if p["information_record_id"]==transfer_root)
            self.assertIn("C",{r["actor"] for r in baseline_profile["receptions"]})
            self.assertNotIn("E",{r["actor"] for r in baseline_profile["receptions"]})
            forwarded=[m for m in frames[30]["speech_acts"] if m["sender"]=="C"
                and m["target"]=="E" and m["act"]=="forward" and m["reference_record_id"]==transfer_root]
            self.assertEqual(len(forwarded),int(forward))
            if forward:
                relay=next(r for r in frames[30]["phenomena"]["transitions"]["information_relays"]
                    if r["path"][-1]["speech_act_record_id"]==forwarded[0]["speech_act_record_id"])
                self.assertEqual(relay["root_speech_act_record_id"],transfer_root)
            root_ids=sorted(p["information_record_id"] for p in frames[35]["phenomena"]["state"]["information_profiles"]
                if p["root_act"] in society.NORM_PROPOSAL_ACTS)
            interval=observed_case(branch,tick=35,kind="norm_sequence",
                index=root_ids.index(transfer_root),anchor=frames[35]["journal_hash"],start_tick=29)
            rows=[]
            for step in interval["observation"]["steps"]:
                frame=frames[step["tick"]]
                state=frame["phenomena"]["state"]
                group=next(g for g in frame["collectives"] if g["proposal_record_id"]==ce_id)
                institutions=[r for r in state["norm_institutionalizations"]
                    if r["organization"]==ce_id and r["norm"]["record_id"]==transfer_root]
                for record in institutions:
                    self.assertEqual(record["proposer"],"E")
                    self.assertEqual(record["norm"]["received_record_id"],forwarded[0]["speech_act_record_id"])
                    self.assertTrue(all(v["resource_units"]==0 for v in record["votes"].values()))
                    if record["approved_tick"] is not None:
                        self.assertEqual(set(record["votes"]),set(record["electorate"]))
                        self.assertTrue(all(v["approve"] for v in record["votes"].values()))
                    self.assertEqual(record["governing"],group["status"]=="formed"
                        and group["constitution_record_id"]==record["motion_record_id"])
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "organization":group,"norm_profile":step["profile"],
                    "delivered_norm_record_ids":step["delivered_norm_record_ids"],
                    "expressions":step["expressions"],"alternative_record_ids":step["alternative_record_ids"],
                    "diffusion_changes":step["diffusion_changes"],"institutional_changes":step["institutional_changes"],
                    "institutions":institutions,
                    "personal":[p for p in frame["personal"] if p["actor"] in ("C","E")],
                    "cooperation":[e for e in frame["graphs"]["relation"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))],
                    "directed_trust":[e for e in frame["graphs"]["trust"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))]})
            transfer_branches.append({"run_id":artifact["run_id"],"journal_hash":artifact["journal"].content_hash,
                "forwarded_record_ids":[m["speech_act_record_id"] for m in forwarded],
                "authority_intervals":interval["observation"]["authority_intervals"],"steps":rows})
        transfer_study={"actual_model_inference":False,"source_journal_hash":transfer_source_hash,
            "source_prefix_hash":transfer_frames[27]["journal_hash"],"source_formation_anchor":transfer_frames[29]["journal_hash"],
            "case_hash":transfer_case["case_hash"],"comparison_hash":transfer_comparison["comparison_hash"],
            "organization":ce_id,"root":transfer_root,"intervention_tick":30,"fixed_external_ceilings":ceilings,
            "intervention":"C forwards exact received D norm to E or sends no message; independent receipt-based E proposal and votes",
            "branches":transfer_branches}
        print("AGENT_WORKSPACE_NORM_TRANSFER_STUDY_JSON="+json.dumps(transfer_study,sort_keys=True),flush=True)
        # S3f.11: in CI #237 the actual norm-linked proposal by E
        # receives C's approval and E's rejection at T34. Select the
        # observed norm interval starting immediately before those votes.
        authorization_source=transfer_artifacts[0]["journal"]
        authorization_source_hash=authorization_source.content_hash
        authorization_frames={f["tick"]:f for f in transfer_comparison["scenarios"][0]["frames"]}
        pending=next(r for r in authorization_frames[33]["phenomena"]["state"]["norm_institutionalizations"]
            if r["organization"]==ce_id and r["norm"]["record_id"]==transfer_root)
        motion_id=pending["motion_record_id"]
        self.assertEqual((pending["proposer"],pending["status"]),("E","pending"))
        rejected=next(r for r in authorization_frames[34]["phenomena"]["state"]["norm_institutionalizations"]
            if r["motion_record_id"]==motion_id)
        self.assertEqual(rejected["status"],"rejected")
        self.assertTrue(rejected["votes"]["C"]["approve"])
        self.assertFalse(rejected["votes"]["E"]["approve"])
        roots=sorted(p["information_record_id"] for p in authorization_frames[35]["phenomena"]["state"]["information_profiles"]
            if p["root_act"] in society.NORM_PROPOSAL_ACTS)
        authorization_case=observed_case(transfer_comparison["scenarios"][0],tick=35,
            kind="norm_sequence",index=roots.index(transfer_root),
            anchor=authorization_frames[35]["journal_hash"],start_tick=33)
        self.assertEqual(authorization_case["before"],authorization_frames[33])
        def authorization_scenario(approve):
            spec=transfer_scenario(True)
            spec["run_id"]="workspace-norm-authorization-"+("approve" if approve else "reject")
            spec["description"]="E "+("approves" if approve else "rejects")+" its pending norm-linked constitution at T34"
            original=spec["personal_policies"]["E"]
            def personal(view):
                value=original(view)
                if view["tick"]==34:
                    group=next(g for g in view["collectives"] if g["proposal_record_id"]==ce_id)
                    self.assertIn(motion_id,group["allowed_motion_votes"])
                    value["collective_votes"][motion_id]={"approve":approve,"resource_units":0}
                return value
            spec["personal_policies"]["E"]=personal
            return spec
        authorization_rounds=8
        authorization_artifacts,authorization_comparison=experiments.run_phenomenon_scenarios(
            authorization_source,authorization_case,bodies=transfer_artifacts[0]["bodies"],
            scenarios=[authorization_scenario(True),authorization_scenario(False)],
            rounds=authorization_rounds,received_at=LATER)
        authorization_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")}
            for a in authorization_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(authorization_source,authorization_case,
            scenarios=authorization_saved,rounds=authorization_rounds),authorization_comparison)
        self.assertEqual(authorization_source.content_hash,authorization_source_hash)
        authorization_branches=[]
        for approve,artifact,branch in zip((True,False),authorization_artifacts,authorization_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],authorization_frames[33]["journal_hash"])
            self.assertEqual(artifact["journal"].records[:authorization_frames[33]["receipt_cutoff"]],
                authorization_source.records[:authorization_frames[33]["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            frames={f["tick"]:f for f in branch["frames"]}
            self.assertEqual(sorted(frames),list(range(33,42)))
            ballot=next(e for e in frames[34]["events"] if e["kind"]=="collective.vote.observed"
                and e["payload"]["motion_record_id"]==motion_id and e["payload"]["actor"]=="E")
            self.assertEqual((ballot["payload"]["approve"],ballot["payload"]["resource_units"]),(approve,0))
            root_ids=sorted(p["information_record_id"] for p in frames[41]["phenomena"]["state"]["information_profiles"]
                if p["root_act"] in society.NORM_PROPOSAL_ACTS)
            interval=observed_case(branch,tick=41,kind="norm_sequence",
                index=root_ids.index(transfer_root),anchor=frames[41]["journal_hash"],start_tick=33)
            rows=[]
            for step in interval["observation"]["steps"]:
                frame=frames[step["tick"]]
                group=next(g for g in frame["collectives"] if g["proposal_record_id"]==ce_id)
                authority=next(r for r in frame["phenomena"]["state"]["norm_institutionalizations"]
                    if r["motion_record_id"]==motion_id)
                self.assertEqual(authority["governing"],group["status"]=="formed"
                    and group["constitution_record_id"]==motion_id)
                if authority["approved_tick"] is not None:
                    self.assertEqual(set(authority["votes"]),set(authority["electorate"]))
                    self.assertTrue(all(v["approve"] and v["resource_units"]==0
                        for v in authority["votes"].values()))
                change=frame["phenomena"]["transitions"] if frame["tick"]>33 else None
                feedback=[] if change is None else [a for a in change["organization_activity_feedback"]
                    if ce_id in a["execution"]["organizations"]]
                all_motions={m["motion_record_id"]:m for g in frame["collectives"] for m in g["motions"]}
                executions=[]
                for item in feedback:
                    execution=item["execution"]
                    governing_record=all_motions[execution["authority_record_id"]]["constitution_record_id"]
                    # Link to the actual authorization of each activity,
                    # not to a constitution merely present in this frame.
                    executions.append({"constitution_record_id":governing_record,
                        "uses_selected_constitution":governing_record==motion_id,"observation":item})
                linked=[r["activity_feedback"] for r in step["institutional_changes"]
                    if r["after"]["motion_record_id"]==motion_id and r["activity_feedback"] is not None]
                self.assertEqual(linked,[r["observation"] for r in executions if r["uses_selected_constitution"]])
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "organization":group,"selected_authority":authority,
                    "activity_feedback":executions,"norm_profile":step["profile"],
                    "expressions":step["expressions"],"institutional_changes":step["institutional_changes"],
                    "diffusion_changes":step["diffusion_changes"],
                    "personal":[p for p in frame["personal"] if p["actor"] in ("C","E")],
                    "cooperation":[e for e in frame["graphs"]["relation"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))],
                    "directed_trust":[e for e in frame["graphs"]["trust"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))]})
            authorization_branches.append({"run_id":artifact["run_id"],"journal_hash":artifact["journal"].content_hash,
                "intervention_vote_record_id":ballot["record_id"],
                "authority_intervals":interval["observation"]["authority_intervals"],"steps":rows})
        authorization_study={"actual_model_inference":False,"source_journal_hash":authorization_source_hash,
            "source_prefix_hash":authorization_frames[33]["journal_hash"],
            "observed_rejection_anchor":authorization_frames[34]["journal_hash"],
            "case_hash":authorization_case["case_hash"],"comparison_hash":authorization_comparison["comparison_hash"],
            "organization":ce_id,"root":transfer_root,"motion_record_id":motion_id,
            "fixed_external_ceilings":ceilings,"intervention_tick":34,
            "intervention":"E approves or rejects its pending constitution; other votes and later decisions remain reactive",
            "branches":authorization_branches}
        print("AGENT_WORKSPACE_NORM_AUTHORIZATION_STUDY_JSON="+json.dumps(authorization_study,sort_keys=True),flush=True)
        # S3f.12: CI #239 observes actual adoption versus rejection, but
        # the earlier local policy ignores charter language. Reuse the
        # same committed perceptions with an explicit study-only preference.
        feedback_source=authorization_artifacts[0]["journal"]
        feedback_source_hash=feedback_source.content_hash
        feedback_frames={f["tick"]:f for f in authorization_comparison["scenarios"][0]["frames"]}
        approved=next(g for g in feedback_frames[34]["collectives"] if g["proposal_record_id"]==ce_id)
        self.assertEqual(approved["constitution_record_id"],motion_id)
        feedback_roots=sorted(p["information_record_id"] for p in feedback_frames[35]["phenomena"]["state"]["information_profiles"]
            if p["root_act"] in society.NORM_PROPOSAL_ACTS)
        feedback_case=observed_case(authorization_comparison["scenarios"][0],tick=35,kind="norm_sequence",
            index=feedback_roots.index(transfer_root),anchor=feedback_frames[35]["journal_hash"],start_tick=33)
        self.assertEqual(feedback_case["before"],feedback_frames[33])
        discussion="resource-sharing discussion"
        feedback_traces={}
        def feedback_scenario(approve):
            spec=authorization_scenario(approve)
            spec["run_id"]="workspace-charter-feedback-"+("approve" if approve else "reject")
            spec["description"]="E "+("approves" if approve else "rejects")+"; both runs consider current charter in local activity choices"
            trace=[]
            feedback_traces[spec["run_id"]]=trace
            for actor in ("C","E"):
                original=spec["personal_policies"][actor]
                def personal(view,original=original):
                    actor,tick=view["actor"],view["tick"]
                    group=next((g for g in view["collectives"] if g["proposal_record_id"]==ce_id
                        and g["status"]=="formed" and actor in g["members"]),None)
                    charter=None if group is None else group["charter"]
                    # An explicit, narrow interpretation for this seeded
                    # experiment, not a production natural-language parser.
                    prefers_discussion=charter is not None and "discuss" in charter.lower() and "resources" in charter.lower()
                    preferred=[o for o in view["opportunities"] if prefers_discussion
                        and o["organizer"]==society.collectives.ORGANIZER_PREFIX+ce_id
                        and o["activity_type"]==discussion]
                    # Focus the local policy on the relevant actual invitation
                    # if present. Its ordinary decision can still decline.
                    scoped={**view,"opportunities":preferred} if preferred else view
                    value=original(scoped)
                    motion=value["collective_motion"]
                    if (prefers_discussion and motion is not None
                            and motion["proposal_record_id"]==ce_id and motion["kind"]=="activity"):
                        # Preserve independently chosen proposal, capacity
                        # and budget; only the purpose reflects the charter.
                        motion["terms"]["activity_type"]=discussion
                    trace.append({"actor":actor,"tick":tick,
                        "constitution_record_id":None if group is None else group["constitution_record_id"],
                        "charter":charter,"prefers_discussion":prefers_discussion,
                        "focused_opportunities":[o["activity"] for o in preferred],
                        "selected_activity":value["activity"],"chosen_motion":value["collective_motion"]})
                    return value
                spec["personal_policies"][actor]=personal
            return spec
        feedback_rounds=10
        feedback_artifacts,feedback_comparison=experiments.run_phenomenon_scenarios(
            feedback_source,feedback_case,bodies=authorization_artifacts[0]["bodies"],
            scenarios=[feedback_scenario(True),feedback_scenario(False)],rounds=feedback_rounds,received_at=LATER)
        feedback_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in feedback_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(feedback_source,feedback_case,
            scenarios=feedback_saved,rounds=feedback_rounds),feedback_comparison)
        self.assertEqual(feedback_source.content_hash,feedback_source_hash)
        feedback_branches=[]
        for approve,artifact,branch in zip((True,False),feedback_artifacts,feedback_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],feedback_frames[33]["journal_hash"])
            self.assertEqual(artifact["journal"].records[:feedback_frames[33]["receipt_cutoff"]],
                feedback_source.records[:feedback_frames[33]["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            frames={f["tick"]:f for f in branch["frames"]}
            self.assertEqual(sorted(frames),list(range(33,44)))
            trace=feedback_traces[artifact["run_id"]]
            self.assertEqual(len(trace),2*feedback_rounds)
            audits={a["tick"]:a for a in artifact["audits"]}
            ballot=next(e for e in frames[34]["events"] if e["kind"]=="collective.vote.observed"
                and e["payload"]["motion_record_id"]==motion_id and e["payload"]["actor"]=="E")
            self.assertEqual((ballot["payload"]["approve"],ballot["payload"]["resource_units"]),(approve,0))
            for item in trace:
                actor,tick=item["actor"],item["tick"]
                group=next(g for g in frames[tick-1]["collectives"] if g["proposal_record_id"]==ce_id)
                member=group["status"]=="formed" and actor in group["members"]
                self.assertEqual(item["constitution_record_id"],group["constitution_record_id"] if member else None)
                self.assertEqual(item["charter"],group["charter"] if member else None)
                actual=audits[tick]["decisions"][actor]
                self.assertEqual(item["selected_activity"],actual["activity"])
                self.assertEqual(item["chosen_motion"],actual["collective_motion"])
                if item["focused_opportunities"]:
                    self.assertIn(actual["activity"],[None,*item["focused_opportunities"]])
                motion=actual["collective_motion"]
                if (item["prefers_discussion"] and motion is not None
                        and motion["proposal_record_id"]==ce_id and motion["kind"]=="activity"):
                    self.assertEqual(motion["terms"]["activity_type"],discussion)
            root_ids=sorted(p["information_record_id"] for p in frames[43]["phenomena"]["state"]["information_profiles"]
                if p["root_act"] in society.NORM_PROPOSAL_ACTS)
            interval=observed_case(branch,tick=43,kind="norm_sequence",
                index=root_ids.index(transfer_root),anchor=frames[43]["journal_hash"],start_tick=33)
            rows=[]
            for step in interval["observation"]["steps"]:
                frame=frames[step["tick"]]
                group=next(g for g in frame["collectives"] if g["proposal_record_id"]==ce_id)
                transitions=frame["phenomena"]["transitions"] if frame["tick"]>33 else None
                activities=[] if transitions is None else [a for a in transitions["organization_activity_feedback"]
                    if ce_id in a["execution"]["organizations"]]
                motions={m["motion_record_id"]:m for g in frame["collectives"] for m in g["motions"]}
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "status":group["status"],"members":group["members"],"charter":group["charter"],
                    "constitution_record_id":group["constitution_record_id"],"treasury":group["treasury"],
                    "motions":group["motions"],
                    "activity_feedback":[{"constitution_record_id":motions[a["execution"]["authority_record_id"]]["constitution_record_id"],
                        "observation":a} for a in activities],
                    "expressions":step["expressions"],"governing_motion_record_ids":step["governing_motion_record_ids"],
                    "personal":[p for p in frame["personal"] if p["actor"] in ("C","E")],
                    "cooperation":[e for e in frame["graphs"]["relation"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))],
                    "directed_trust":[e for e in frame["graphs"]["trust"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))]})
            feedback_branches.append({"run_id":artifact["run_id"],"journal_hash":artifact["journal"].content_hash,
                "authority_intervals":interval["observation"]["authority_intervals"],"decision_context":trace,"steps":rows})
        feedback_study={"actual_model_inference":False,"source_journal_hash":feedback_source_hash,
            "source_prefix_hash":feedback_frames[33]["journal_hash"],"source_adoption_anchor":feedback_frames[34]["journal_hash"],
            "case_hash":feedback_case["case_hash"],"comparison_hash":feedback_comparison["comparison_hash"],
            "organization":ce_id,"root":transfer_root,"motion_record_id":motion_id,
            "fixed_external_ceilings":ceilings,"intervention_tick":34,
            "intervention":"E approves or rejects; both runs use the same current-charter-sensitive activity preference",
            "branches":feedback_branches}
        print("AGENT_WORKSPACE_CHARTER_FEEDBACK_STUDY_JSON="+json.dumps(feedback_study,sort_keys=True),flush=True)
        # S3f.13 follows CI #241's realized joint attendance without
        # cooperation. A new expressed alternative is a local research
        # intervention, not a change to the committed constitution.
        revision_source=feedback_artifacts[0]["journal"]
        revision_source_hash=revision_source.content_hash
        revision_frames={f["tick"]:f for f in feedback_comparison["scenarios"][0]["frames"]}
        execution_index=next(i for i,r in enumerate(revision_frames[42]["phenomena"]["transitions"]["organization_activity_feedback"])
            if r["phase"]=="execution" and ce_id in r["execution"]["organizations"])
        revision_case=observed_case(feedback_comparison["scenarios"][0],tick=42,
            kind="organization_activity_feedback",index=execution_index,anchor=revision_frames[42]["journal_hash"])
        self.assertEqual(revision_case["before"],revision_frames[41])
        observed_execution=revision_case["observation"]["execution"]
        self.assertEqual(observed_execution["attended"],["C","E"])
        self.assertEqual(observed_execution["cooperation_actions"],[])
        alternative_text="Members may choose independent resource work and meet only when useful."
        def revision_scenario(express):
            spec=feedback_scenario(True)
            spec["run_id"]="workspace-conduct-revision-"+("alternative" if express else "silent")
            spec["description"]="E expresses an alternative after joint attendance" if express else "E remains silent after joint attendance"
            original_e=spec["personal_policies"]["E"]
            original_c=spec["personal_policies"]["C"]
            def personal_e(view):
                value=original_e(view)
                if view["tick"]==43:
                    group=next(g for g in view["collectives"] if g["proposal_record_id"]==ce_id)
                    self.assertEqual(group["constitution_record_id"],motion_id)
                    self.assertTrue(any(m["motion_record_id"]==observed_execution["authority_record_id"]
                        and m["status"]=="executed" for m in group["motions"]))
                    self.assertNotIn("C",view["neighbors"])
                    self.assertIn("C",view["contacts"])
                    receipt=next(m for m in view["messages"] if m["target"]=="E"
                        and m["sender"]=="C" and m["act"]=="forward"
                        and m["reference_record_id"]==transfer_root)
                    value["messages"]=[{"target":"C","act":"norm_alternative",
                        "text":alternative_text,"language":receipt["language"],"topic":receipt["topic"],
                        "reference_record_id":receipt["speech_act_record_id"]}] if express else []
                return value
            def personal_c(view):
                value=original_c(view)
                if view["tick"]>43:
                    receipt=next((m for m in view["messages"] if m["target"]=="C"
                        and m["sender"]=="E" and m["act"]=="norm_alternative"
                        and m["text"]==alternative_text),None)
                    group=next((g for g in view["collectives"] if g["proposal_record_id"]==ce_id
                        and g["can_propose_motion"]),None)
                    # Independent proposal only if the local policy has
                    # no competing motion. Votes remain independently sampled.
                    if (receipt is not None and group is not None
                            and value["collective_motion"] is None
                            and not any(m["kind"]=="constitution"
                                and m["terms"]["norm_reference_record_id"]==receipt["speech_act_record_id"]
                                for m in group["motions"])):
                        value["collective_motion"]={"proposal_record_id":ce_id,"kind":"constitution",
                            "terms":{"charter":alternative_text,"activity_rule":"unanimous",
                                "norm_reference_record_id":receipt["speech_act_record_id"]}}
                return value
            spec["personal_policies"]["E"]=personal_e
            spec["personal_policies"]["C"]=personal_c
            return spec
        revision_rounds=8
        revision_artifacts,revision_comparison=experiments.run_phenomenon_scenarios(
            revision_source,revision_case,bodies=feedback_artifacts[0]["bodies"],
            scenarios=[revision_scenario(True),revision_scenario(False)],
            rounds=revision_rounds,received_at=LATER)
        revision_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in revision_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(revision_source,revision_case,
            scenarios=revision_saved,rounds=revision_rounds),revision_comparison)
        self.assertEqual(revision_source.content_hash,revision_source_hash)
        revision_branches=[]
        for express,artifact,branch in zip((True,False),revision_artifacts,revision_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],revision_frames[41]["journal_hash"])
            self.assertEqual(artifact["journal"].records[:revision_frames[41]["receipt_cutoff"]],
                revision_source.records[:revision_frames[41]["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            frames={f["tick"]:f for f in branch["frames"]}
            self.assertEqual(sorted(frames),list(range(41,50)))
            execution=next(r["execution"] for r in frames[42]["phenomena"]["transitions"]["organization_activity_feedback"]
                if r["phase"]=="execution" and ce_id in r["execution"]["organizations"])
            for key in ("authority_record_id","activity_type","attended","resource_used","cooperation_actions"):
                self.assertEqual(execution[key],observed_execution[key])
            alternatives=[m for m in frames[43]["speech_acts"] if m["sender"]=="E"
                and m["target"]=="C" and m["act"]=="norm_alternative"]
            self.assertEqual(len(alternatives),int(express))
            alternative_id=alternatives[0]["speech_act_record_id"] if alternatives else None
            if express:
                # The forward is in the inherited journal, outside this
                # aligned interval; the new profile links the original root.
                profile=next(p for p in frames[43]["phenomena"]["state"]["information_profiles"]
                    if p["information_record_id"]==alternative_id)
                self.assertEqual(profile["alternative_to"],transfer_root)
                self.assertIn("C",{r["actor"] for r in profile["receptions"]})
            roots=sorted(p["information_record_id"] for p in frames[49]["phenomena"]["state"]["information_profiles"]
                if p["root_act"] in society.NORM_PROPOSAL_ACTS)
            original_interval=observed_case(branch,tick=49,kind="norm_sequence",
                index=roots.index(transfer_root),anchor=frames[49]["journal_hash"],start_tick=41)
            alternative_interval=observed_case(branch,tick=49,kind="norm_sequence",
                index=roots.index(alternative_id),anchor=frames[49]["journal_hash"],start_tick=41) if express else None
            rows=[]
            for tick,frame in sorted(frames.items()):
                group=next(g for g in frame["collectives"] if g["proposal_record_id"]==ce_id)
                state=frame["phenomena"]["state"]
                institutions=[r for r in state["norm_institutionalizations"] if r["organization"]==ce_id]
                revisions=[r for r in institutions if alternative_id is not None and r["norm"]["record_id"]==alternative_id]
                for record in revisions:
                    self.assertEqual(record["proposer"],"C")
                    self.assertEqual(record["norm"]["received_record_id"],alternative_id)
                    self.assertTrue(all(v["resource_units"]==0 for v in record["votes"].values()))
                    if record["approved_tick"] is not None:
                        self.assertEqual(set(record["votes"]),set(record["electorate"]))
                        self.assertTrue(all(v["approve"] for v in record["votes"].values()))
                    self.assertEqual(record["governing"],group["status"]=="formed"
                        and group["constitution_record_id"]==record["motion_record_id"])
                transitions=frame["phenomena"]["transitions"] if tick>41 else None
                rows.append({"tick":tick,"anchor":frame["journal_hash"],"organization":group,
                    "norm_institutionalizations":institutions,
                    "norm_profiles":[p for p in state["information_profiles"]
                        if p["information_record_id"] in (transfer_root,alternative_id)],
                    "activity_feedback":[] if transitions is None else [r for r in transitions["organization_activity_feedback"]
                        if ce_id in r["execution"]["organizations"]],
                    "personal":[p for p in frame["personal"] if p["actor"] in ("C","E")],
                    "cooperation":[e for e in frame["graphs"]["relation"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))],
                    "directed_trust":[e for e in frame["graphs"]["trust"]["edges"]
                        if {"C","E"}.intersection((e["source"],e["target"]))]})
            # Validate the linked-norm projection against both realized
            # root selections, with no inferred support or succession.
            original_steps={s["tick"]:s for s in original_interval["observation"]["steps"]}
            other_steps={} if alternative_interval is None else {
                s["tick"]:s for s in alternative_interval["observation"]["steps"]}
            for tick,frame in sorted(frames.items()):
                state=frame["phenomena"]["state"]
                change=frame["phenomena"]["transitions"] if tick>41 else None
                expected_pairs=[(i,p) for i,p in enumerate(state["norm_alternatives"])
                    if transfer_root in (p["original"]["record_id"],p["alternative"]["record_id"])]
                observed_pairs=original_steps[tick]["linked_norm_pairs"]
                self.assertEqual([r["state_index"] for r in observed_pairs],[i for i,_ in expected_pairs])
                for observed,(i,pair) in zip(observed_pairs,expected_pairs):
                    original,alternative=pair["original"]["record_id"],pair["alternative"]["record_id"]
                    self.assertEqual((observed["original_record_id"],observed["alternative_record_id"]),
                        (original,alternative))
                    self.assertEqual(observed["positions"],pair["positions"])
                    self.assertEqual(observed["support_groups"],pair["support_groups"])
                    roots={original,alternative}
                    self.assertEqual([(r["norm_record_id"],r["motion_record_id"],r["governing"],
                        r["organization_status"]) for r in observed["authorities"]],
                        [(r["norm"]["record_id"],r["motion_record_id"],r["governing"],r["organization_status"])
                            for r in state["norm_institutionalizations"] if r["norm"]["record_id"] in roots])
                    self.assertEqual(observed["alternative_change_indices"],[] if change is None else [
                        j for j,r in enumerate(change["norm_alternative_changes"])
                        if r["alternative"]["record_id"]==alternative])
                    self.assertEqual(observed["institutional_change_indices"],[] if change is None else [
                        j for j,r in enumerate(change["norm_institutionalization_changes"])
                        if r["norm"]["record_id"] in roots])
                    if alternative==alternative_id:
                        self.assertIn(observed,other_steps[tick]["linked_norm_pairs"])
            # These are observed facts from CI #243, not desired
            # outcomes imposed on the agents.
            if express:
                self.assertEqual(original_steps[42]["linked_norm_pairs"],[])
                at45=next(r for r in original_steps[45]["linked_norm_pairs"]
                    if r["alternative_record_id"]==alternative_id)
                self.assertEqual([(r["norm_record_id"],r["governing"]) for r in at45["authorities"]
                    if r["organization"]==ce_id],[(transfer_root,False),(alternative_id,True)])
                at49=next(r for r in original_steps[49]["linked_norm_pairs"]
                    if r["alternative_record_id"]==alternative_id)
                self.assertTrue(all(not r["governing"] and r["organization_status"]=="dissolved"
                    for r in at49["authorities"] if r["organization"]==ce_id))
                self.assertTrue(any(p["actor"]=="C" for p in at49["positions"]))
                prior_span=next(r for r in original_interval["observation"]["authority_intervals"]
                    if r["organization"]==ce_id and r["motion_record_id"]==motion_id)
                next_span=next(r for r in alternative_interval["observation"]["authority_intervals"]
                    if r["organization"]==ce_id)
                self.assertEqual((prior_span["end_reason"],prior_span["end_tick_exclusive"],
                    prior_span["replacement_constitution_record_id"]),
                    ("constitution_replaced",45,next_span["motion_record_id"]))
                self.assertEqual((next_span["start_tick"],next_span["end_tick_exclusive"],
                    next_span["end_reason"],next_span["replacement_constitution_record_id"]),
                    (45,47,"organization_dissolved",None))
            else:
                span=next(r for r in original_interval["observation"]["authority_intervals"]
                    if r["organization"]==ce_id and r["motion_record_id"]==motion_id)
                self.assertEqual((span["end_tick_exclusive"],span["end_reason"],
                    span["replacement_constitution_record_id"]),(47,"organization_dissolved",None))
            self.assertIn("Linked alternative positions and authority",
                render_society_html(revision_comparison))
            revision_branches.append({"run_id":artifact["run_id"],"journal_hash":artifact["journal"].content_hash,
                "alternative_record_id":alternative_id,
                "original_authority_intervals":original_interval["observation"]["authority_intervals"],
                "alternative_authority_intervals":[] if alternative_interval is None else alternative_interval["observation"]["authority_intervals"],
                "steps":rows})
        revision_study={"actual_model_inference":False,"source_journal_hash":revision_source_hash,
            "source_prefix_hash":revision_frames[41]["journal_hash"],"source_execution_anchor":revision_frames[42]["journal_hash"],
            "case_hash":revision_case["case_hash"],"comparison_hash":revision_comparison["comparison_hash"],
            "organization":ce_id,"original_root":transfer_root,"source_execution":observed_execution,
            "intervention_tick":43,"fixed_external_ceilings":ceilings,
            "intervention":"E expresses an alternative to the earlier norm or remains silent; C may independently propose a revision",
            "branches":revision_branches}
        print("AGENT_WORKSPACE_CONDUCT_REVISION_STUDY_JSON="+json.dumps(revision_study,sort_keys=True),flush=True)
        # S3f.15: CI #245 observes the alternative norm after C-E
        # dissolution, in C's other affiliations, but not received by A.
        # Select C's actual T49 expression change and replay that round.
        diffusion_source=revision_artifacts[0]["journal"]
        diffusion_source_hash=diffusion_source.content_hash
        diffusion_frames={f["tick"]:f for f in revision_comparison["scenarios"][0]["frames"]}
        carried_root=revision_branches[0]["alternative_record_id"]
        destination_id="agent:40:29"
        source_profile=next(p for p in diffusion_frames[49]["phenomena"]["state"]["information_profiles"]
            if p["information_record_id"]==carried_root)
        source_scope=next(s for s in source_profile["scopes"] if s["organization"]==destination_id)
        self.assertEqual(source_scope["members"],["A","C"])
        self.assertIn("C",source_scope["groups"]["uncertain"])
        self.assertIn("A",source_scope["groups"]["no_observed_receipt"])
        stance_index=next(i for i,r in enumerate(diffusion_frames[49]["phenomena"]["transitions"]["information_stance_changes"])
            if r["actor"]=="C" and r["information_record_id"]==carried_root)
        diffusion_case=observed_case(revision_comparison["scenarios"][0],tick=49,
            kind="information_stance_changes",index=stance_index,anchor=diffusion_frames[49]["journal_hash"])
        self.assertEqual(diffusion_case["before"],diffusion_frames[48])
        def diffusion_scenario(forward):
            spec=revision_scenario(True)
            spec["run_id"]="workspace-post-dissolution-norm-"+("forward" if forward else "silent")
            spec["description"]="C forwards the carried alternative to A at T50" if forward else "C sends no message at T50"
            original_c=spec["personal_policies"]["C"]
            original_a=spec["personal_policies"]["A"]
            def personal_c(view):
                value=original_c(view)
                if view["tick"]==50:
                    self.assertIn("A",view["contacts"])
                    self.assertTrue(any(g["proposal_record_id"]==destination_id and g["status"]=="formed"
                        for g in view["collectives"]))
                    self.assertFalse(any(g["proposal_record_id"]==ce_id for g in view["collectives"]))
                    receipt=next(m for m in view["messages"] if m["target"]=="C"
                        and m["speech_act_record_id"]==carried_root)
                    value["messages"]=[{"target":"A","act":"forward","text":receipt["text"],
                        "language":receipt["language"],"topic":receipt["topic"],
                        "reference_record_id":carried_root}] if forward else []
                return value
            def personal_a(view):
                value=original_a(view)
                if view["tick"]>50:
                    receipt=next((m for m in view["messages"] if m["target"]=="A"
                        and m["sender"]=="C" and m["act"]=="forward"
                        and m["reference_record_id"]==carried_root),None)
                    group=next((g for g in view["collectives"] if g["proposal_record_id"]==destination_id
                        and g["can_propose_motion"]),None)
                    # The receiving organization must authorize its own
                    # proposal. Keep its current activity approval rule.
                    if (receipt is not None and group is not None
                            and value["collective_motion"] is None
                            and not any(m["kind"]=="constitution"
                                and m["terms"]["norm_reference_record_id"]==receipt["speech_act_record_id"]
                                for m in group["motions"])):
                        value["collective_motion"]={"proposal_record_id":destination_id,"kind":"constitution",
                            "terms":{"charter":receipt["text"],"activity_rule":group["activity_rule"],
                                "norm_reference_record_id":receipt["speech_act_record_id"]}}
                return value
            spec["personal_policies"]["C"]=personal_c
            spec["personal_policies"]["A"]=personal_a
            return spec
        diffusion_rounds=8
        diffusion_artifacts,diffusion_comparison=experiments.run_phenomenon_scenarios(
            diffusion_source,diffusion_case,bodies=revision_artifacts[0]["bodies"],
            scenarios=[diffusion_scenario(True),diffusion_scenario(False)],rounds=diffusion_rounds,received_at=LATER)
        diffusion_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in diffusion_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(diffusion_source,diffusion_case,
            scenarios=diffusion_saved,rounds=diffusion_rounds),diffusion_comparison)
        self.assertEqual(diffusion_source.content_hash,diffusion_source_hash)
        diffusion_branches=[]
        for forward,artifact,branch in zip((True,False),diffusion_artifacts,diffusion_comparison["scenarios"]):
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],diffusion_frames[48]["journal_hash"])
            self.assertEqual(artifact["journal"].records[:diffusion_frames[48]["receipt_cutoff"]],
                diffusion_source.records[:diffusion_frames[48]["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            frames={f["tick"]:f for f in branch["frames"]}
            self.assertEqual(sorted(frames),list(range(48,57)))
            replay49=next(p for p in frames[49]["phenomena"]["state"]["information_profiles"]
                if p["information_record_id"]==carried_root)
            self.assertEqual(replay49["receptions"],source_profile["receptions"])
            self.assertEqual(next(s for s in replay49["scopes"] if s["organization"]==destination_id),source_scope)
            delivered=[m for m in frames[50]["speech_acts"] if m["sender"]=="C" and m["target"]=="A"
                and m["act"]=="forward" and m["reference_record_id"]==carried_root]
            self.assertEqual(len(delivered),int(forward))
            receipt_id=delivered[0]["speech_act_record_id"] if forward else None
            if forward:
                relay=next(r for r in frames[50]["phenomena"]["transitions"]["information_relays"]
                    if r["path"][-1]["speech_act_record_id"]==receipt_id)
                self.assertEqual(relay["root_speech_act_record_id"],carried_root)
                self.assertEqual([r["speech_act_record_id"] for r in relay["path"]],[carried_root,receipt_id])
            end_roots=sorted(p["information_record_id"] for p in frames[56]["phenomena"]["state"]["information_profiles"]
                if p["root_act"] in society.NORM_PROPOSAL_ACTS)
            interval=observed_case(branch,tick=56,kind="norm_sequence",
                index=end_roots.index(carried_root),anchor=frames[56]["journal_hash"],start_tick=48)
            rows=[]
            for step in interval["observation"]["steps"]:
                frame=frames[step["tick"]]
                state=frame["phenomena"]["state"]
                groups={g["proposal_record_id"]:g for g in frame["collectives"]}
                old,destination=groups[ce_id],groups[destination_id]
                self.assertEqual(old["status"],"dissolved")
                institutions=[r for r in state["norm_institutionalizations"]
                    if r["norm"]["record_id"]==carried_root]
                self.assertTrue(all(not r["governing"] for r in institutions if r["organization"]==ce_id))
                for record in institutions:
                    if record["organization"]!=destination_id:
                        continue
                    self.assertIsNotNone(receipt_id)
                    self.assertEqual(record["proposer"],"A")
                    self.assertEqual(record["norm"]["received_record_id"],receipt_id)
                    self.assertTrue(all(v["resource_units"]==0 for v in record["votes"].values()))
                    if record["approved_tick"] is not None:
                        self.assertEqual(set(record["votes"]),set(record["electorate"]))
                        self.assertTrue(all(v["approve"] for v in record["votes"].values()))
                    self.assertEqual(record["governing"],destination["status"]=="formed"
                        and destination["constitution_record_id"]==record["motion_record_id"])
                profile=step["profile"]
                if frame["tick"]==50:
                    self.assertEqual("A" in {r["actor"] for r in profile["receptions"]},forward)
                transitions=frame["phenomena"]["transitions"] if frame["tick"]>48 else None
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "receipts":profile["receptions"],"scopes":profile["scopes"],
                    "delivered_norm_record_ids":step["delivered_norm_record_ids"],"expressions":step["expressions"],
                    "diffusion_changes":step["diffusion_changes"],"institutional_changes":step["institutional_changes"],
                    "linked_norm_pairs":step["linked_norm_pairs"],"institutions":institutions,
                    "destination":{"status":destination["status"],"members":destination["members"],
                        "constitution_record_id":destination["constitution_record_id"],"motions":destination["motions"]},
                    "affiliations":[m for m in frame["organization_network"]["memberships"] if m["person"] in ("A","C","E")],
                    "personal":[p for p in frame["personal"] if p["actor"] in ("A","C","E")],
                    "cooperation":[e for e in frame["graphs"]["relation"]["edges"]
                        if {"A","C","E"}.intersection((e["source"],e["target"]))],
                    "directed_trust":[e for e in frame["graphs"]["trust"]["edges"]
                        if {"A","C","E"}.intersection((e["source"],e["target"]))],
                    "activity_feedback":[] if transitions is None else [r for r in transitions["organization_activity_feedback"]
                        if destination_id in r["execution"]["organizations"]]})
            # Validate the existing timeline's selected-root context
            # against actual observations from CI #247, including the
            # receiving organization's loss and persistence of receipts.
            steps={s["tick"]:s for s in interval["observation"]["steps"]}
            for tick,frame in sorted(frames.items()):
                step=steps[tick]
                state=frame["phenomena"]["state"]
                root=next(p for p in state["information_profiles"]
                    if p["information_record_id"]==carried_root)
                recipients={r["actor"] for r in root["receptions"]}
                expected=next((r for r in state["norm_organization_diffusion"]
                    if r["norm"]["record_id"]==carried_root),None)
                self.assertEqual(step["organization_diffusion"],expected)
                context=step["recipient_context"]
                self.assertEqual(context["personal"],[p for p in frame["personal"] if p["actor"] in recipients])
                self.assertEqual(context["affiliations"],[m for m in frame["organization_network"]["memberships"]
                    if m["person"] in recipients])
                for layer,graph in (("cooperation","relation"),("trust","trust")):
                    self.assertEqual(context[layer],[r for r in frame["graphs"][graph]["edges"]
                        if recipients.intersection((r["source"],r["target"]))])
            self.assertEqual(steps[48]["diffusion_changes"],[])
            self.assertEqual({p["actor"] for p in steps[48]["recipient_context"]["personal"]},{"C"})
            at50=next(r for r in steps[50]["organization_diffusion"]["organizations"]
                if r["organization"]==destination_id)
            self.assertEqual(at50["current_received_members"],["A","C"] if forward else ["C"])
            self.assertEqual(at50["organization_status"],"formed")
            self.assertEqual(at50["motions"],[])
            if forward:
                delivery=next(d for r in steps[50]["diffusion_changes"] for d in r["deliveries"]
                    if d["speech_act_record_id"]==receipt_id)
                self.assertEqual((delivery["sender"],delivery["target"]),("C","A"))
                self.assertIn(destination_id,delivery["shared_organizations"])
            # The later actual dissolution removes organizational scope,
            # not personal receipt. No successor authority is inferred.
            at56=steps[56]
            organizations={r["organization"]:r for r in at56["organization_diffusion"]["organizations"]}
            self.assertEqual(organizations[destination_id]["organization_status"],"dissolved")
            self.assertEqual(organizations[destination_id]["current_received_members"],[])
            self.assertIsNone(organizations[destination_id]["current_expression_groups"])
            self.assertEqual(organizations[ce_id]["organization_status"],"dissolved")
            self.assertEqual(at56["organization_diffusion"]["governing_organizations"],[])
            self.assertEqual({p["actor"] for p in at56["recipient_context"]["personal"]},
                {"A","C"} if forward else {"C"})
            self.assertEqual(at56["recipient_context"]["affiliations"],
                [{"person":"C","organization":"agent:39:21"}])
            self.assertIn("Recipient context and organization diffusion",
                render_society_html(diffusion_comparison))
            diffusion_branches.append({"run_id":artifact["run_id"],"journal_hash":artifact["journal"].content_hash,
                "forwarded_record_id":receipt_id,"authority_intervals":interval["observation"]["authority_intervals"],
                "steps":rows})
        diffusion_study={"actual_model_inference":False,"source_journal_hash":diffusion_source_hash,
            "source_prefix_hash":diffusion_frames[48]["journal_hash"],"source_stance_anchor":diffusion_frames[49]["journal_hash"],
            "case_hash":diffusion_case["case_hash"],"comparison_hash":diffusion_comparison["comparison_hash"],
            "dissolved_organization":ce_id,"destination":destination_id,"root":carried_root,
            "intervention_tick":50,"fixed_external_ceilings":ceilings,
            "intervention":"C forwards the exact carried alternative to A or sends no message; A may independently propose a revision",
            "branches":diffusion_branches}
        # Keep detailed evidence in the artifact. The CI log gives only
        # a compact actual trajectory, avoiding repeated full snapshots.
        print("AGENT_WORKSPACE_POST_DISSOLUTION_NORM_JSON="+json.dumps({
            **{k:v for k,v in diffusion_study.items() if k!="branches"},
            "branches":[{"run_id":b["run_id"],"journal_hash":b["journal_hash"],
                "forwarded_record_id":b["forwarded_record_id"],"authority_intervals":b["authority_intervals"],
                "steps":[{"tick":s["tick"],"anchor":s["anchor"],"receipts":s["receipts"],
                    "expressions":s["expressions"],"destination":s["destination"],"affiliations":s["affiliations"],
                    "personal":s["personal"],"cooperation":s["cooperation"],
                    "activities":[{"phase":r["phase"],"execution":r["execution"]} for r in s["activity_feedback"]]}
                    for s in b["steps"]]} for b in diffusion_branches]},sort_keys=True),flush=True)
        # S3f.17: switch from individual scheduled interventions to a
        # longer open continuation from the actual T54 historical state.
        # Neither policy uses a named actor, group, norm, or target round.
        autonomous_source=diffusion_artifacts[0]["journal"]
        autonomous_source_hash=autonomous_source.content_hash
        autonomous_frames={f["tick"]:f for f in diffusion_comparison["scenarios"][0]["frames"]}
        roots=sorted(p["information_record_id"] for p in autonomous_frames[56]["phenomena"]["state"]["information_profiles"]
            if p["root_act"] in society.NORM_PROPOSAL_ACTS)
        autonomous_case=observed_case(diffusion_comparison["scenarios"][0],tick=56,kind="norm_sequence",
            index=roots.index(carried_root),anchor=autonomous_frames[56]["journal_hash"],start_tick=54)
        self.assertEqual(autonomous_case["before"],autonomous_frames[54])
        def autonomous_scenario(seed):
            def react(view,value):
                actor=view["actor"]
                rng=Random("workspace-autonomous-"+str(seed)+":"+actor+":"+str(view["tick"]))
                neighbors=set(view["neighbors"])
                option=next((o for o in view["opportunities"] if o["activity"]==value["activity"]),None)
                invited=set() if option is None else set(option["invited"])-{actor}
                # Trust is a local preference, not an automatic edge.
                # A realized tie still requires both agents' choices and attendance.
                value["collaborate_with"]=[a for a in sorted(invited)
                    if rng.random()<min(0.9,0.30+0.10*view["trust"].get(a,0)+0.25*(a in neighbors))]
                value["withdraw_from"]=[a for a in value["withdraw_from"] if a not in value["collaborate_with"]]
                received=[m for m in view["messages"] if m["target"]==actor
                    and m["root_act"] in society.NORM_PROPOSAL_ACTS]
                peers=sorted(set(view["contacts"])|invited)
                sent={(m["reference_record_id"],m["target"]) for m in view["messages"]
                    if m["sender"]==actor and m["act"]=="forward"}
                relay_options=[(m,target) for m in received for target in peers
                    if target!=m["sender"] and (m["speech_act_record_id"],target) not in sent]
                if relay_options and rng.random()<0.25:
                    message,target=rng.choice(relay_options)
                    value["messages"]=[{"target":target,"act":"forward","text":message["text"],
                        "language":message["language"],"topic":message["topic"],
                        "reference_record_id":message["speech_act_record_id"]}]
                # Choose a local institutional proposal from actual receipts,
                # not from a researcher-selected destination or norm.
                candidates=[(g,m) for g in view["collectives"] if g["can_propose_motion"]
                    for m in received if len(m["text"].encode("utf-8"))<=1024
                    and m["text"]==m["text"].strip() and m["text"]!=g["charter"]
                    and not any(r["kind"]=="constitution"
                        and r["terms"]["norm_reference_record_id"]==m["speech_act_record_id"]
                        for r in g["motions"])]
                if value["collective_motion"] is None and candidates and rng.random()<0.25:
                    group,message=rng.choice(candidates)
                    value["collective_motion"]={"proposal_record_id":group["proposal_record_id"],
                        "kind":"constitution","terms":{"charter":message["text"],
                            "activity_rule":group["activity_rule"],"norm_reference_record_id":message["speech_act_record_id"]}}
                for group in view["collectives"]:
                    for motion in group["motions"]:
                        mid=motion["motion_record_id"]
                        if motion["kind"]!="activity" and mid in value["collective_votes"]:
                            value["collective_votes"][mid]["resource_units"]=0
            return scenario("workspace-autonomous-"+str(seed),
                "Open state-reactive continuation with independent seed "+str(seed),react,seed=seed)
        autonomous_seeds=(27,71,101,149)
        autonomous_rounds=32
        autonomous_artifacts,autonomous_comparison=experiments.run_phenomenon_scenarios(
            autonomous_source,autonomous_case,bodies=diffusion_artifacts[0]["bodies"],
            scenarios=[autonomous_scenario(seed) for seed in autonomous_seeds],
            rounds=autonomous_rounds,received_at=LATER)
        autonomous_saved=[{k:a[k] for k in ("run_id","description","journal","lineage")}
            for a in autonomous_artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(autonomous_source,autonomous_case,
            scenarios=autonomous_saved,rounds=autonomous_rounds),autonomous_comparison)
        self.assertEqual(autonomous_source.content_hash,autonomous_source_hash)
        autonomous_branches=[]
        autonomous_observed_cases={}
        for seed,artifact,branch in zip(autonomous_seeds,autonomous_artifacts,
                autonomous_comparison["scenarios"],strict=True):
            baseline=autonomous_frames[54]
            self.assertEqual(artifact["lineage"]["source_prefix_hash"],baseline["journal_hash"])
            self.assertEqual(artifact["journal"].records[:baseline["receipt_cutoff"]],
                autonomous_source.records[:baseline["receipt_cutoff"]])
            self.assertFalse(artifact["lineage"]["future_source_records_inherited"])
            self.assertEqual([f["tick"] for f in branch["frames"]],
                list(range(baseline["tick"],baseline["tick"]+autonomous_rounds+1)))
            # Describe actual realized histories only. No minimum number of
            # relays, formations, amendments or cooperation ties is required.
            rows=[]
            for frame in branch["frames"]:
                state=frame["phenomena"]["state"]
                change=frame["phenomena"]["transitions"] if frame["tick"]>54 else None
                profile=next(p for p in state["information_profiles"] if p["information_record_id"]==carried_root)
                rows.append({"tick":frame["tick"],"anchor":frame["journal_hash"],
                    "personal":[{"actor":p["actor"],"behavior":p["behavior"],
                        "cooperation_degree":p["cooperation_degree"]} for p in frame["personal"]],
                    "cooperation":[[r["source"],r["target"],r["strength"]] for r in frame["graphs"]["relation"]["edges"]],
                    "trust":[[r["source"],r["target"],r["strength"]] for r in frame["graphs"]["trust"]["edges"]],
                    "formed_organizations":[{"record_id":g["proposal_record_id"],"members":g["members"],
                        "constitution_record_id":g["constitution_record_id"]} for g in frame["collectives"] if g["status"]=="formed"],
                    "carried_norm_receipts":profile["receptions"],
                    "norm_roots":sum(p["root_act"] in society.NORM_PROPOSAL_ACTS for p in state["information_profiles"]),
                    "norm_authorities":[{"root":r["norm"]["record_id"],"organization":r["organization"],
                        "motion_record_id":r["motion_record_id"]} for r in state["norm_institutionalizations"] if r["governing"]],
                    "observed_changes":{} if change is None else {
                        kind:len(change[kind]) for kind in ("relationship_changes","organization_changes",
                            "organization_formations","information_relays","information_stance_changes",
                            "norm_alternative_changes","norm_institutionalization_changes",
                            "norm_organization_diffusion_changes","cross_layer_evolution")},
                    "formation_refs":[] if change is None else [
                        {"index":i,"record_id":r["proposal_record_id"],"founders":r["founders"]}
                        for i,r in enumerate(change["organization_formations"])],
                    "relay_refs":[] if change is None else [
                        {"index":i,"root":r["root_speech_act_record_id"],"path":r["path"]}
                        for i,r in enumerate(change["information_relays"])],
                    "institutional_refs":[] if change is None else [
                        {"index":i,"root":r["norm"]["record_id"],"organization":r["after"]["organization"],
                            "motion_record_id":r["after"]["motion_record_id"],"phase":r["phase"],
                            "status":r["after"]["status"],"governing":r["after"]["governing"]}
                        for i,r in enumerate(change["norm_institutionalization_changes"])]})
            # Select evidence only after the continuation executes. No
            # particular relay, formation or adoption is required to occur.
            selected=[]
            branch_frames=branch["frames"]
            end=branch_frames[-1]
            def retain(frame,kind,index,start_tick=None):
                selector={"tick":frame["tick"],"kind":kind,"index":index,"anchor":frame["journal_hash"]}
                if start_tick is not None:
                    selector["start_tick"]=start_tick
                item=observed_case(branch,**selector)
                self.assertEqual(item["dataset_id"],artifact["run_id"])
                self.assertEqual(item["after"],frame)
                self.assertFalse(item["future_frames_included"])
                self.assertFalse(item["message_bodies_exported"])
                selected.append(item)
                return item
            # Compare the same inherited organization identities in both
            # independent realized histories. Select all formed baseline
            # pairs in this small study, without requiring any divergence.
            baseline_pair_cases=[]
            inherited_organizations=sorted(g["proposal_record_id"]
                for g in branch_frames[0]["collectives"] if g["status"]=="formed")
            self.assertEqual(inherited_organizations,sorted(g["proposal_record_id"]
                for g in baseline["collectives"] if g["status"]=="formed"))
            for index,pair in enumerate(combinations(inherited_organizations,2)):
                item=retain(end,"organization_sequence",index,start_tick=branch_frames[0]["tick"])
                observed=item["observation"]
                self.assertEqual(item["before"],branch_frames[0])
                self.assertEqual(observed["organizations"],list(pair))
                self.assertEqual([(s["tick"],s["anchor"]) for s in observed["steps"]],
                    [(f["tick"],f["journal_hash"]) for f in branch_frames])
                # The pair context disappears after dissolution, but
                # actual ties of the observed members may persist.
                for step,frame in zip(observed["steps"],branch_frames):
                    cohort=set(step["historical_members"])
                    for layer,graph in (("cooperation","relation"),("trust","trust")):
                        self.assertEqual(step["member_relationships"][layer],
                            [edge for edge in frame["graphs"][graph]["edges"]
                                if cohort.intersection((edge["source"],edge["target"]))])
                baseline_pair_cases.append({"organizations":list(pair),"case_hash":item["case_hash"],
                    "steps":[{"tick":s["tick"],"anchor":s["anchor"],
                        "organization_statuses":[{"organization":g["id"],"status":g["status"]}
                            for g in s["organizations"]],
                        "shared_members":s["roster_overlap"]["shared"],
                        "network_connectivity":{layer:r["connectivity"]
                            for layer,r in s["organization_network_context"].items()},
                        "personal_connections":[] if s["pair_context"] is None else
                            s["pair_context"]["personal_connections"],
                        "pair_connection_changes":s["pair_connection_changes"],
                        "historical_members":s["historical_members"],
                        "member_relationships":s["member_relationships"],
                        "norm_transition_indices":[r["transition_index"] for r in s["pair_norm_changes"]]}
                        for s in observed["steps"]]})
            # Follow actual former members into later, independently formed
            # organizations. Overlap is an observation, never succession.
            regrouping_cases=[]
            dissolved={}
            first=branch_frames[0]["tick"]
            for previous,frame in zip(branch_frames,branch_frames[1:]):
                prior_groups={g["proposal_record_id"]:g for g in previous["collectives"]}
                for group in frame["collectives"]:
                    key=group["proposal_record_id"]
                    prior=prior_groups.get(key)
                    if prior is None or prior["status"]!="formed" or group["status"]!="dissolved":
                        continue
                    self.assertEqual(group["closed_tick"],frame["tick"])
                    dissolved[key]={"organization":key,"last_formed_tick":previous["tick"],
                        "last_formed_anchor":previous["journal_hash"],"former_roster":prior["members"],
                        "closed_tick":frame["tick"],"closed_anchor":frame["journal_hash"]}
                for index,formation in enumerate(frame["phenomena"]["transitions"]["organization_formations"]):
                    founders=set(formation["founders"])
                    earlier=[(key,row,sorted(founders.intersection(row["former_roster"])))
                        for key,row in sorted(dissolved.items())
                        if row["closed_tick"]<frame["tick"] and founders.intersection(row["former_roster"])]
                    # Formation cases require the complete preproposal
                    # baseline; this study is bounded by the retained window.
                    if not earlier or formation["proposal_tick"]<=first:
                        continue
                    item=retain(frame,"organization_formations",index)
                    self.assertEqual(item["observation"],formation)
                    self.assertEqual(item["before"],branch_frames[formation["proposal_tick"]-1-first])
                    sources=[]
                    for key,closure,overlap in earlier:
                        cohort=set(closure["former_roster"])
                        trajectory=[]
                        for observed in branch_frames[closure["last_formed_tick"]-first:frame["tick"]-first+1]:
                            trajectory.append({"tick":observed["tick"],"anchor":observed["journal_hash"],
                                "personal":[p for p in observed["personal"] if p["actor"] in cohort],
                                "affiliations":[m for m in observed["organization_network"]["memberships"]
                                    if m["person"] in cohort],
                                "relationships":{layer:[edge for edge in observed["graphs"][graph]["edges"]
                                    if cohort.intersection((edge["source"],edge["target"]))]
                                    for layer,graph in (("cooperation","relation"),("trust","trust"))}})
                        sources.append({**closure,"overlapping_founders":overlap,"trajectory":trajectory})
                    # Observe the original founders throughout the proposal,
                    # formation and subsequent rounds, even if they withdraw
                    # or the new organization itself later dissolves.
                    organization=formation["organization"]
                    proposal_tick=formation["proposal_tick"]
                    formed_tick=frame["tick"]
                    start=proposal_tick-1
                    followup=[]
                    for observed in branch_frames[start-first:]:
                        at=observed["tick"]
                        group=next((g for g in observed["collectives"]
                            if g["proposal_record_id"]==organization),None)
                        if at<proposal_tick:
                            self.assertIsNone(group)
                        else:
                            self.assertIsNotNone(group)
                        if at==formed_tick:
                            self.assertEqual(group["status"],"formed")
                            self.assertEqual(set(group["members"]),founders)
                        actual_members=sorted(m["person"] for m in observed["organization_network"]["memberships"]
                            if m["organization"]==organization)
                        state=observed["phenomena"]["state"]
                        changes=observed["phenomena"]["transitions"] if at>start else None
                        refs={} if changes is None else {
                            "actor_evolution":[i for i,row in enumerate(changes["actor_evolution"])
                                if row["actor"] in founders],
                            "relationship_changes":[i for i,row in enumerate(changes["relationship_changes"])
                                if founders.intersection((row["source"],row["target"]))],
                            "organization_membership_changes":[i for i,row in enumerate(changes["organization_membership_changes"])
                                if row["organization"]==organization or row["person"] in founders],
                            "norm_institutionalization_changes":[i for i,row in enumerate(changes["norm_institutionalization_changes"])
                                if row["after"]["organization"]==organization]}
                        followup.append({"tick":at,"anchor":observed["journal_hash"],
                            "phase":("before_proposal" if at<proposal_tick else "formation" if at==formed_tick
                                else "pending_formation" if at<formed_tick else "after_formation"),
                            "founder_states":[{"actor":p["actor"],"behavior":p["behavior"],
                                "goal":p["goal"],"cooperation_degree":p["cooperation_degree"]}
                                for p in observed["personal"] if p["actor"] in founders],
                            "founder_affiliations":[m for m in observed["organization_network"]["memberships"]
                                if m["person"] in founders],
                            "founder_relationships":{layer:[edge for edge in observed["graphs"][graph]["edges"]
                                if founders.intersection((edge["source"],edge["target"]))]
                                for layer,graph in (("cooperation","relation"),("trust","trust"))},
                            "organization_status":None if group is None else group["status"],
                            "members":actual_members,
                            "constitution_record_id":None if group is None else group["constitution_record_id"],
                            "norm_authorities":[{"root":row["norm"]["record_id"],
                                "motion_record_id":row["motion_record_id"],"status":row["status"],
                                "governing":row["governing"]} for row in state["norm_institutionalizations"]
                                if row["organization"]==organization],
                            "transition_indices":refs})
                    self.assertEqual([(row["tick"],row["anchor"]) for row in followup],
                        [(observed["tick"],observed["journal_hash"]) for observed in branch_frames[start-first:]])
                    self.assertEqual(followup[formed_tick-start]["anchor"],item["anchor"])
                    regrouping_cases.append({"organization":organization,
                        "proposal_tick":proposal_tick,"formation_tick":formed_tick,
                        "formation_anchor":frame["journal_hash"],"transition_index":index,
                        "founders":formation["founders"],"case_hash":item["case_hash"],
                        "previously_dissolved_organizations":sources,
                        "formation_followup":followup})
            relay=next(((f,i,r) for f in branch_frames[1:]
                for i,r in enumerate(f["phenomena"]["transitions"]["information_relays"])
                if r["root_speech_act_record_id"]==carried_root and r["forward_count"]>=2),None)
            if relay is not None:
                frame,index,record=relay
                item=retain(frame,"information_relays",index)
                self.assertEqual(item["observation"],record)
            # Independent organizations can have identical rosters.
            # Follow their actual identities, not a roster-derived identity.
            end_groups={g["proposal_record_id"]:g for g in end["collectives"]}
            same_roster=None
            for frame in branch_frames[1:-2]:
                formed=sorted((g for g in frame["collectives"] if g["status"]=="formed"),
                    key=lambda g:g["proposal_record_id"])
                pairs=list(combinations(formed,2))
                found=next(((i,a,b) for i,(a,b) in enumerate(pairs)
                    if a["members"]==b["members"] and
                    {end_groups[g["proposal_record_id"]]["status"] for g in (a,b)}=={"formed","dissolved"}),None)
                if found is not None:
                    same_roster=(frame,*found)
                    break
            if same_roster is not None:
                frame,index,left,right=same_roster
                item=retain(end,"organization_sequence",index,start_tick=frame["tick"])
                ids=[left["proposal_record_id"],right["proposal_record_id"]]
                self.assertEqual(item["observation"]["organizations"],ids)
                steps=item["observation"]["steps"]
                self.assertEqual([g["members"] for g in steps[0]["organizations"]],
                    [left["members"],right["members"]])
                self.assertEqual([g["status"] for g in steps[-1]["organizations"]],
                    [end_groups[key]["status"] for key in ids])
                # Validate the same actual pair without requiring another
                # continuation or a specific survival outcome in new runs.
                histories={key:set() for key in ids}
                by_tick={f["tick"]:f for f in branch_frames}
                for step in steps:
                    observation=by_tick[step["tick"]]
                    actual={g["proposal_record_id"]:g for g in observation["collectives"]}
                    active={p["actor"] for p in observation["personal"]}
                    rosters=[]
                    for party in step["organizations"]:
                        key=party["id"]
                        group=actual[key]
                        current=set(group["members"])
                        histories[key].update(current)
                        rosters.append(current)
                        self.assertEqual(party["historical_members"],sorted(histories[key]))
                        self.assertEqual(party["former_members"],sorted((histories[key]-current)&active))
                        for field in ("proposer","proposed_tick","formed_tick","closed_tick","consents",
                                "response_records","charter","activity_rule","constitution_record_id",
                                "constitution_history","treasury"):
                            self.assertEqual(party[field],group[field])
                        self.assertEqual(party["norm_authorities"],[r for r in
                            observation["phenomena"]["state"]["norm_institutionalizations"]
                            if r["organization"]==key])
                    a,b=rosters
                    self.assertEqual(step["roster_overlap"],{"shared":sorted(a&b),
                        "left_only":sorted(a-b),"right_only":sorted(b-a),
                        "identical_nonempty":bool(a) and a==b})
                self.assertTrue(steps[0]["roster_overlap"]["identical_nonempty"])
                self.assertFalse(steps[-1]["roster_overlap"]["identical_nonempty"])
                print("AGENT_WORKSPACE_OVERLAPPING_ORGANIZATIONS_JSON="+json.dumps({
                    "run_id":artifact["run_id"],"journal_hash":artifact["journal"].content_hash,
                    "case_hash":item["case_hash"],"organizations":ids,
                    "steps":[{"tick":s["tick"],"anchor":s["anchor"],
                        "organizations":s["organizations"],"roster_overlap":s["roster_overlap"],
                        "membership_changes":s["membership_changes"],"governance":s["governance"],
                        "member_relationships":s["member_relationships"],
                        "member_commitments":s["member_commitments"]}
                        for s in steps]},sort_keys=True),flush=True)
            adoption=next(((f,r) for f in branch_frames[1:]
                for r in f["phenomena"]["transitions"]["norm_institutionalization_changes"]
                if r["phase"]=="institutional_state" and r["after"]["governing"]
                and r["after"]["approved_tick"]==f["tick"]),None)
            if adoption is not None:
                frame,record=adoption
                roots=sorted(p["information_record_id"] for p in end["phenomena"]["state"]["information_profiles"]
                    if p["root_act"] in society.NORM_PROPOSAL_ACTS)
                item=retain(end,"norm_sequence",roots.index(record["norm"]["record_id"]),
                    start_tick=min(frame["tick"]-1,end["tick"]-2))
                self.assertTrue(any(r["motion_record_id"]==record["after"]["motion_record_id"]
                    and r["start_tick"]==frame["tick"] for r in item["observation"]["authority_intervals"]))
            # Follow every actor observed with simultaneous memberships,
            # including their single-membership and unaffiliated rounds.
            # Membership is not evidence of attendance or a particular vote.
            def affiliations(frame):
                by_actor={}
                for row in frame["organization_network"]["memberships"]:
                    by_actor.setdefault(row["person"],[]).append(row["organization"])
                return {actor:sorted(groups) for actor,groups in by_actor.items()}
            affiliation_frames=[affiliations(frame) for frame in branch_frames]
            multi_actors=sorted({actor for mapping in affiliation_frames
                for actor,groups in mapping.items() if len(groups)>1})
            multi_trajectories={actor:[] for actor in multi_actors}
            for offset,observed in enumerate(branch_frames):
                current_affiliations=affiliation_frames[offset]
                previous_affiliations=None if offset==0 else affiliation_frames[offset-1]
                personal={p["actor"]:p for p in observed["personal"]}
                changes=observed["phenomena"]["transitions"] if offset else None
                motions={m["motion_record_id"]:(g["proposal_record_id"],m)
                    for g in observed["collectives"] for m in g["motions"]}
                offers={activity["activity"]:activity for activity in observed["institutional"]}
                executions={} if changes is None else {
                    row["execution"]["activity"]:row["execution"]
                    for row in changes["organization_activity_feedback"] if row["phase"]=="execution"}
                events=[] if changes is None else observed["events"]
                for actor in multi_actors:
                    ballots=[]
                    participation=[]
                    for event in events:
                        record=event["payload"]
                        if record.get("actor")!=actor:
                            continue
                        if event["kind"]=="collective.vote.observed":
                            organization,motion=motions[record["motion_record_id"]]
                            ballots.append({"record_id":event["record_id"],"organization":organization,
                                "vote":record,"motion_status":motion["status"],
                                "motion_credited_units":motion["credited_units"]})
                        elif event["kind"]=="participation.observed":
                            offer=offers[record["activity"]]
                            execution=executions.get(record["activity"])
                            participation.append({"record_id":event["record_id"],"activity":record["activity"],
                                "organizer":offer["organizer"],"opportunity_record_id":offer["evidence_record_id"],
                                "status":record["status"],
                                "organizations":[] if execution is None else execution["organizations"],
                                "execution_record_id":None if execution is None else execution["execution_record_id"],
                                "authority_record_id":None if execution is None else execution["authority_record_id"]})
                    self.assertLessEqual(sum(p["status"]=="attended" for p in participation),1)
                    actor_state=personal.get(actor)
                    refs={} if changes is None else {
                        "actor_evolution":[i for i,row in enumerate(changes["actor_evolution"])
                            if row["actor"]==actor],
                        "relationship_changes":[i for i,row in enumerate(changes["relationship_changes"])
                            if actor in (row["source"],row["target"])],
                        "organization_membership_changes":[i for i,row in enumerate(changes["organization_membership_changes"])
                            if row["person"]==actor]}
                    multi_trajectories[actor].append({"tick":observed["tick"],"anchor":observed["journal_hash"],
                        "active":actor_state is not None,
                        "behavior":None if actor_state is None else actor_state["behavior"],
                        "goal":None if actor_state is None else actor_state["goal"],
                        "cooperation_degree":None if actor_state is None else actor_state["cooperation_degree"],
                        "prior_affiliations":None if previous_affiliations is None else previous_affiliations.get(actor,[]),
                        "affiliations":current_affiliations.get(actor,[]),
                        "relationships":{layer:[edge for edge in observed["graphs"][graph]["edges"]
                            if actor in (edge["source"],edge["target"])]
                            for layer,graph in (("cooperation","relation"),("trust","trust"))},
                        "ballots":ballots,"participation":participation,"transition_indices":refs})
            multi_affiliation_study=[{"actor":actor,"steps":multi_trajectories[actor]} for actor in multi_actors]
            for entry in multi_affiliation_study:
                self.assertEqual([(row["tick"],row["anchor"]) for row in entry["steps"]],
                    [(f["tick"],f["journal_hash"]) for f in branch_frames])
                self.assertTrue(any(len(row["affiliations"])>1 for row in entry["steps"]))
            # Study changed personal cooperation edges, not inferred
            # organization ties. Include their whole observed trajectory.
            changed_pairs=sorted({(row["source"],row["target"])
                for observed in branch_frames[1:]
                for row in observed["phenomena"]["transitions"]["relationship_changes"]
                if row["layer"]=="cooperation"})
            cooperation_restructuring=[]
            for pair in changed_pairs:
                trajectory=[]
                last_positive_tick=None
                for offset,observed in enumerate(branch_frames):
                    people={p["actor"]:p for p in observed["personal"]}
                    edge=next((e for e in observed["graphs"]["relation"]["edges"]
                        if tuple(sorted((e["source"],e["target"])))==pair),None)
                    endpoint_affiliations={actor:affiliation_frames[offset].get(actor,[]) for actor in pair}
                    left,right=(endpoint_affiliations[actor] for actor in pair)
                    transition=None
                    if offset:
                        changes=observed["phenomena"]["transitions"]["relationship_changes"]
                        match=next(((i,row) for i,row in enumerate(changes)
                            if row["layer"]=="cooperation" and (row["source"],row["target"])==pair),None)
                        if match is not None:
                            index,record=match
                            prior_edge=trajectory[-1]["edge"]
                            before=None if prior_edge is None else prior_edge["strength"]
                            after=None if edge is None else edge["strength"]
                            self.assertEqual((record["before"],record["after"]),(before,after))
                            item=retain(observed,"relationship_changes",index)
                            self.assertEqual(item["observation"],record)
                            self.assertEqual(item["before"],branch_frames[offset-1])
                            kind=("reappeared_in_window" if last_positive_tick is not None else "appeared_in_window") if before is None else (
                                "lost" if after is None else "strength_changed")
                            transition={"kind":kind,"index":index,"case_hash":item["case_hash"],
                                "evidence_record_ids":record["evidence_record_ids"],
                                "previous_positive_tick":last_positive_tick,
                                "prior_affiliations":trajectory[-1]["affiliations"]}
                    trajectory.append({"tick":observed["tick"],"anchor":observed["journal_hash"],
                        "endpoint_states":[{"actor":actor,"active":actor in people,
                            "behavior":people[actor]["behavior"] if actor in people else None,
                            "goal":people[actor]["goal"] if actor in people else None}
                            for actor in pair],
                        "edge":edge,"affiliations":endpoint_affiliations,
                        "shared_organizations":sorted(set(left).intersection(right)),
                        "cross_organization_assignments":[{"source_organization":a,"target_organization":b}
                            for a in left for b in right if a!=b],
                        "transition":transition})
                    if edge is not None:
                        last_positive_tick=observed["tick"]
                cooperation_restructuring.append({"actors":list(pair),"steps":trajectory})
            # Preserve actual network structure rather than infer a
            # community or an organization from graph connectivity.
            network_trajectory=[]
            structure_kinds=("component_splits","component_merges","cooperation_circle_changes",
                "articulation_gained","articulation_lost","isolated_gained","isolated_lost")
            for offset,observed in enumerate(branch_frames):
                state=observed["phenomena"]["state"]
                changes=observed["phenomena"]["transitions"] if offset else None
                components=state["components"]
                org_context=[]
                for group in observed["collectives"]:
                    if group["status"]!="formed":
                        continue
                    key=group["proposal_record_id"]
                    members={m["person"] for m in observed["organization_network"]["memberships"]
                        if m["organization"]==key}
                    contexts=[{"component_index":i,"members":sorted(members.intersection(component))}
                        for i,component in enumerate(components) if members.intersection(component)]
                    org_context.append({"organization":key,"members":sorted(members),
                        "component_memberships":contexts})
                refs={}
                if changes is not None:
                    for kind in structure_kinds:
                        refs[kind]=[]
                        for index,record in enumerate(changes[kind]):
                            entry={"index":index}
                            # Reuse the ordinary anchored case for a
                            # structural transition; keep other references
                            # resolvable in the exact source frame.
                            if kind in ("component_splits","component_merges","cooperation_circle_changes"):
                                item=retain(observed,kind,index)
                                self.assertEqual(item["observation"],record)
                                self.assertEqual(item["before"],branch_frames[offset-1])
                                entry["case_hash"]=item["case_hash"]
                            refs[kind].append(entry)
                    refs["relationship_changes"]=[{"index":i} for i,row in
                        enumerate(changes["relationship_changes"]) if row["layer"]=="cooperation"]
                    refs["organization_membership_changes"]=[{"index":i} for i in
                        range(len(changes["organization_membership_changes"]))]
                network_trajectory.append({"tick":observed["tick"],"anchor":observed["journal_hash"],
                    "components":components,"bridges":state["bridges"],
                    "articulation_points":state["articulation_points"],
                    "isolated_actors":state["isolated_actors"],
                    "cooperation_circles":state["cooperation_circles"],
                    "organization_component_context":org_context,"transition_refs":refs})
            # Observe the same inherited information identity in both
            # continuations, independently of cooperation connectivity.
            information_network_trajectory=[]
            def delivery_context(offset,sender,target):
                observation=branch_frames[offset]
                components=observation["phenomena"]["state"]["components"]
                source_component=next((c for c in components if sender in c),None)
                target_component=next((c for c in components if target in c),None)
                return {"tick":observation["tick"],"anchor":observation["journal_hash"],
                    "source_component":source_component,"target_component":target_component,
                    "same_component":None if source_component is None or target_component is None else
                        source_component==target_component,
                    "cooperation_edge":next((e for e in observation["graphs"]["relation"]["edges"]
                        if {e["source"],e["target"]}=={sender,target}),None),
                    "trust_edges":[e for e in observation["graphs"]["trust"]["edges"]
                        if {e["source"],e["target"]}=={sender,target}],
                    "source_affiliations":affiliation_frames[offset].get(sender,[]),
                    "target_affiliations":affiliation_frames[offset].get(target,[])}
            for offset,observed in enumerate(branch_frames):
                state=observed["phenomena"]["state"]
                profile=next(p for p in state["information_profiles"]
                    if p["information_record_id"]==carried_root)
                receipts={r["actor"]:r for r in profile["receptions"]}
                components=state["components"]
                distribution=[{"component_index":i,"recipients":[receipts[a] for a in component if a in receipts]}
                    for i,component in enumerate(components)]
                self.assertEqual(sorted(r["actor"] for c in distribution for r in c["recipients"]),
                    sorted(receipts))
                changes=observed["phenomena"]["transitions"] if offset else None
                deliveries=[]
                if changes is not None:
                    for i,row in enumerate(changes["information_relays"]):
                        if row["root_speech_act_record_id"]!=carried_root:
                            continue
                        hop=row["path"][-1]
                        self.assertEqual(hop["tick"],observed["tick"])
                        item=next((case for case in selected if case["kind"]=="information_relays"
                            and case["tick"]==observed["tick"] and case["index"]==i),None)
                        if item is None:
                            item=retain(observed,"information_relays",i)
                        self.assertEqual(item["observation"],row)
                        self.assertEqual(item["before"],branch_frames[offset-1])
                        sender,target=hop["sender"],hop["target"]
                        deliveries.append({"index":i,"case_hash":item["case_hash"],
                            "speech_act_record_id":hop["speech_act_record_id"],
                            "sender":sender,"target":target,"path":row["path"],
                            "prior_network":delivery_context(offset-1,sender,target),
                            "committed_network":delivery_context(offset,sender,target)})
                information_network_trajectory.append({"tick":observed["tick"],"anchor":observed["journal_hash"],
                    "norm_record_id":carried_root,"receptions_by_component":distribution,
                    "expression_scopes":profile["scopes"],
                    "governing_organizations":[{"organization":row["organization"],
                        "motion_record_id":row["motion_record_id"]}
                        for row in state["norm_institutionalizations"]
                        if row["norm"]["record_id"]==carried_root and row["governing"]],
                    "deliveries":deliveries})
            longitudinal_order = _longitudinal_social_order(branch_frames)
            by_tick = {frame["tick"]: frame for frame in branch_frames}
            for intervals in longitudinal_order["structure_intervals"].values():
                covered_ticks = []
                for interval in intervals:
                    start, end_tick = interval["start_tick"], interval["end_tick"]
                    covered_ticks.extend(range(start, end_tick + 1))
                    self.assertEqual(interval["start_anchor"], by_tick[start]["journal_hash"])
                    self.assertEqual(interval["end_anchor"], by_tick[end_tick]["journal_hash"])
                    self.assertEqual(interval["starts_at_baseline"], start == baseline["tick"])
                    self.assertEqual(interval["ends_at_final_observation"], end_tick == end["tick"])
                self.assertEqual(covered_ticks, list(by_tick))
                for left, right in zip(intervals, intervals[1:]):
                    self.assertNotEqual(left["configuration"], right["configuration"])
            component_intervals = longitudinal_order["structure_intervals"]["personal_cooperation_components"]
            self.assertEqual([interval["configuration"] for interval in component_intervals
                for _ in range(interval["start_tick"], interval["end_tick"] + 1)],
                [row["components"] for row in network_trajectory])

            terminal_groups = {group["proposal_record_id"]: group for group in end["collectives"]}
            self.assertEqual({row["organization"] for row in longitudinal_order["new_organizations"]},
                {key for key, group in terminal_groups.items()
                 if group["formed_tick"] is not None and group["formed_tick"] > baseline["tick"]})
            for history in longitudinal_order["new_organizations"]:
                group = terminal_groups[history["organization"]]
                self.assertEqual(history["formation"]["tick"], group["formed_tick"])
                closed = history["dissolution"]
                self.assertEqual(None if closed is None else closed["tick"], group["closed_tick"])
                for adoption in history["norm_adoptions"]:
                    observed = by_tick[adoption["tick"]]
                    self.assertTrue(any(row["governing"] and row["organization"] == history["organization"]
                        and row["motion_record_id"] == adoption["motion_record_id"]
                        for row in observed["phenomena"]["state"]["norm_institutionalizations"]))
                for activity in history["authorized_activities"]:
                    observed = by_tick[activity["tick"]]
                    self.assertTrue(any(event["kind"] == "collective.motion.executed"
                        and event["record_id"] == activity["execution_record_id"] for event in observed["events"]))
            post_dissolution_norms = _post_dissolution_norm_trajectories(branch_frames, regrouping_cases,
                longitudinal_order["new_organizations"])
            self.assertCountEqual(
                [(row["dissolution"]["tick"], row["ended_motion_record_id"]) for row in post_dissolution_norms],
                [(frame["tick"], change["after"]["motion_record_id"])
                 for frame in branch_frames[1:]
                 for change in frame["phenomena"]["transitions"]["norm_institutionalization_changes"]
                 if change["phase"] == "institutional_state" and change["before"] is not None
                 and change["before"]["governing"] and change["after"]["organization_status"] == "dissolved"])
            formation_cases = {row["case_hash"]: row for row in selected if row["kind"] == "organization_formations"}
            for trajectory in post_dissolution_norms:
                closure = trajectory["dissolution"]
                motion = trajectory["ended_motion_record_id"]
                steps = trajectory["steps"]
                self.assertEqual([(row["tick"], row["anchor"]) for row in steps],
                    [(tick, by_tick[tick]["journal_hash"]) for tick in range(closure["tick"] - 1, end["tick"] + 1)])
                self.assertEqual(steps[0]["delivered_norm_record_ids"], [])
                self.assertIn(motion, steps[0]["governing_motion_record_ids"])
                self.assertTrue(all(motion not in row["governing_motion_record_ids"] for row in steps[1:]))
                ended = next(row for row in trajectory["authority_intervals"] if row["motion_record_id"] == motion)
                self.assertEqual((ended["end_reason"], ended["end_tick_exclusive"], ended["end_anchor"]),
                    ("organization_dissolved", closure["tick"], closure["anchor"]))
                for authorization in trajectory["later_authorizations"]:
                    self.assertGreater(authorization["start_tick"], closure["tick"])
                    self.assertNotEqual(authorization["organization"], trajectory["dissolved_organization"])
                for formation in trajectory["later_formation_cases"]:
                    case = formation_cases[formation["case_hash"]]
                    self.assertEqual((formation["tick"], formation["anchor"]), (case["tick"], case["anchor"]))
                    self.assertEqual(formation["overlapping_founders"], sorted(set(trajectory["former_members"])
                        .intersection(case["observation"]["founders"])))
            connectivity_transitions = _whole_population_cooperation_transitions(branch_frames, selected)
            expected_boundaries = []
            for interval in component_intervals:
                if len(interval["configuration"]) != 1:
                    continue
                if not interval["starts_at_baseline"]:
                    expected_boundaries.append((interval["start_tick"], True))
                if not interval["ends_at_final_observation"]:
                    expected_boundaries.append((interval["end_tick"] + 1, False))
            self.assertEqual([(row["tick"], row["connected"]) for row in connectivity_transitions],
                expected_boundaries)
            relationship_cases = {row["case_hash"]: row for row in selected if row["kind"] == "relationship_changes"}
            for row in connectivity_transitions:
                tick = row["tick"]
                previous, current = by_tick[tick - 1], by_tick[tick]
                self.assertEqual((row["previous_anchor"], row["anchor"]),
                    (previous["journal_hash"], current["journal_hash"]))
                connected_frame = current if row["connected"] else previous
                disconnected_partition = row["components_before"] if row["connected"] else row["components_after"]
                components = [set(component) for component in disconnected_partition]
                expected_edges = [sorted((edge["source"], edge["target"]))
                    for edge in connected_frame["graphs"]["relation"]["edges"]
                    if not any({edge["source"], edge["target"]} <= component for component in components)]
                boundary = row["boundary_cooperation_changes"]
                self.assertCountEqual([[edge["change"]["source"], edge["change"]["target"]] for edge in boundary],
                    expected_edges)
                for edge in boundary:
                    case = relationship_cases[edge["case_hash"]]
                    self.assertEqual((case["tick"], case["anchor"], case["index"], case["observation"]),
                        (tick, row["anchor"], edge["transition_index"], edge["change"]))
            fragmentation = _cooperation_fragmentation_followups(branch_frames, connectivity_transitions)
            self.assertEqual([row["split_tick"] for row in fragmentation],
                [row["tick"] for row in connectivity_transitions if not row["connected"]])
            for episode in fragmentation:
                start = episode["split_tick"]
                steps = episode["steps"]
                reconnect_tick = next((f["tick"] for f in branch_frames
                    if f["tick"] > start and len(f["phenomena"]["state"]["components"]) == 1), None)
                final_tick = end["tick"] if reconnect_tick is None else reconnect_tick
                self.assertEqual(episode["reconnection"], None if reconnect_tick is None else
                    {"tick": reconnect_tick, "anchor": by_tick[reconnect_tick]["journal_hash"]})
                self.assertEqual([(row["tick"], row["anchor"]) for row in steps],
                    [(tick, by_tick[tick]["journal_hash"]) for tick in range(start - 1, final_tick + 1)])
                self.assertEqual(steps[1]["cooperation_edges"], [])
                for step in steps:
                    frame = by_tick[step["tick"]]
                    acts = {act["speech_act_record_id"]: act for act in frame["speech_acts"]}
                    for act in step["delivered_speech_acts"]:
                        self.assertEqual(act, {k: acts[act["speech_act_record_id"]][k] for k in act})
            autonomous_observed_cases[artifact["run_id"]]=selected
            autonomous_branches.append({"run_id":artifact["run_id"],"seed":seed,
                "journal_hash":artifact["journal"].content_hash,"steps":rows,
                "baseline_pair_cases":baseline_pair_cases,"post_dissolution_formation_cases":regrouping_cases,
                "multi_affiliation_study":multi_affiliation_study,
                "cooperation_restructuring":cooperation_restructuring,
                "cooperation_network_trajectory":network_trajectory,
                "whole_population_cooperation_transitions":connectivity_transitions,
                "cooperation_fragmentation_followups":fragmentation,
                "information_network_trajectory":information_network_trajectory,
                "longitudinal_social_order":longitudinal_order,
                "post_dissolution_norm_trajectories":post_dissolution_norms})
        cross_seed_outcomes = _cross_seed_social_outcomes(autonomous_branches)
        self.assertEqual([row["seed"] for row in cross_seed_outcomes], list(autonomous_seeds))
        self.assertEqual([row["final_anchor"] for row in cross_seed_outcomes],
            [artifact["journal"].content_hash for artifact in autonomous_artifacts])
        autonomous_study={"actual_model_inference":False,"source_journal_hash":autonomous_source_hash,
            "source_prefix_hash":autonomous_frames[54]["journal_hash"],"case_hash":autonomous_case["case_hash"],
            "comparison_hash":autonomous_comparison["comparison_hash"],"fixed_external_ceilings":ceilings,
            "rounds":autonomous_rounds,"scheduled_interventions":False,
            "policy":"Local state-reactive choices, trust-sensitive cooperation, optional receipt-based relay and constitutional proposal",
            "branches":autonomous_branches,"cross_seed_outcomes":cross_seed_outcomes}
        print("AGENT_WORKSPACE_AUTONOMOUS_STUDY_JSON="+json.dumps(autonomous_study,sort_keys=True),flush=True)
        cases=[case,membership_case,negotiation_case,reconstruction_case,transfer_case,authorization_case,feedback_case,revision_case,diffusion_case,autonomous_case]
        summary={"decision_source":ReactiveProvider.identity,"actual_model_inference":False,
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"],
            "catalog_hash":catalog["catalog_hash"],"ticks":[f["tick"] for f in published],
            "cooperation_edges":[len(f["graphs"]["relation"]["edges"]) for f in published],
            "trust_edges":[len(f["graphs"]["trust"]["edges"]) for f in published],
            "formed_organizations":[sum(g["status"]=="formed" for g in f["collectives"]) for f in published],
            "norm_proposals":[sum(m["act"] in llm.society.NORM_PROPOSAL_ACTS for m in f["speech_acts"]) for f in published],
            "phenomena_by_kind":{kind:sum(c["kind"]==kind for c in catalog["candidates"])
                for kind in sorted({c["kind"] for c in catalog["candidates"]})}}
        print("AGENT_OPEN_WORKSPACE_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"open-workspace"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("phenomena.json",catalog),("cases.json",cases),
                    ("fixture-private-evidence.json",evidence),("consent-study.json",study),
                    ("consent-comparison.json",comparison)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(render_society_html(report),encoding="utf-8")
            (root/"consent-comparison.html").write_text(render_society_html(comparison),encoding="utf-8")
            manifest=[]
            for artifact in artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"consent-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":6,"scenarios":manifest},
                sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"consent-case.json").write_text(json.dumps(case,sort_keys=True,
                ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            for name,value in (("membership-case.json",membership_case),("membership-study.json",membership_study),
                    ("membership-comparison.json",membership_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"membership-comparison.html").write_text(render_society_html(membership_comparison),encoding="utf-8")
            manifest=[]
            for artifact in membership_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"membership-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":5,"scenarios":manifest},
                sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            for name,value in (("negotiation-case.json",negotiation_case),("negotiation-study.json",negotiation_study),
                    ("negotiation-comparison.json",negotiation_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"negotiation-comparison.html").write_text(render_society_html(negotiation_comparison),encoding="utf-8")
            manifest=[]
            for artifact in negotiation_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"negotiation-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":7,"scenarios":manifest},
                sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


            for name,value in (("reconstruction-case.json",reconstruction_case),
                    ("reconstruction-study.json",reconstruction_study),
                    ("reconstruction-comparison.json",reconstruction_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"reconstruction-comparison.html").write_text(
                render_society_html(reconstruction_comparison),encoding="utf-8")
            manifest=[]
            for artifact in reconstruction_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"reconstruction-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":reconstruction_rounds,
                "scenarios":manifest},sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


            for name,value in (("norm-transfer-case.json",transfer_case),
                    ("norm-transfer-study.json",transfer_study),
                    ("norm-transfer-comparison.json",transfer_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"norm-transfer-comparison.html").write_text(
                render_society_html(transfer_comparison),encoding="utf-8")
            manifest=[]
            for artifact in transfer_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"norm-transfer-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":transfer_rounds,
                "scenarios":manifest},sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


            for name,value in (("norm-authorization-case.json",authorization_case),
                    ("norm-authorization-study.json",authorization_study),
                    ("norm-authorization-comparison.json",authorization_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"norm-authorization-comparison.html").write_text(
                render_society_html(authorization_comparison),encoding="utf-8")
            manifest=[]
            for artifact in authorization_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"norm-authorization-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":authorization_rounds,
                "scenarios":manifest},sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


            for name,value in (("charter-feedback-case.json",feedback_case),
                    ("charter-feedback-study.json",feedback_study),
                    ("charter-feedback-comparison.json",feedback_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"charter-feedback-comparison.html").write_text(
                render_society_html(feedback_comparison),encoding="utf-8")
            manifest=[]
            for artifact in feedback_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"charter-feedback-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":feedback_rounds,
                "scenarios":manifest},sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


            for name,value in (("conduct-revision-case.json",revision_case),
                    ("conduct-revision-study.json",revision_study),
                    ("conduct-revision-comparison.json",revision_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"conduct-revision-comparison.html").write_text(
                render_society_html(revision_comparison),encoding="utf-8")
            manifest=[]
            for artifact in revision_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"conduct-revision-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":revision_rounds,
                "scenarios":manifest},sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


            for name,value in (("post-dissolution-norm-case.json",diffusion_case),
                    ("post-dissolution-norm-study.json",diffusion_study),
                    ("post-dissolution-norm-comparison.json",diffusion_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"post-dissolution-norm-comparison.html").write_text(
                render_society_html(diffusion_comparison),encoding="utf-8")
            manifest=[]
            for artifact in diffusion_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"post-dissolution-norm-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":diffusion_rounds,
                "scenarios":manifest},sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


            for name,value in (("autonomous-case.json",autonomous_case),
                    ("autonomous-study.json",autonomous_study),
                    ("autonomous-comparison.json",autonomous_comparison)):
                (root/name).write_text(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"autonomous-comparison.html").write_text(
                render_society_html(autonomous_comparison),encoding="utf-8")
            (root/"autonomous-observed-cases.json").write_text(json.dumps(autonomous_observed_cases,
                sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            manifest=[]
            for artifact in autonomous_artifacts:
                name=artifact["run_id"]+".json"
                (root/name).write_text(json.dumps(artifact["journal"].to_dict(),sort_keys=True,
                    ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
                manifest.append({"run_id":artifact["run_id"],"description":artifact["description"],
                    "journal":name,"lineage":artifact["lineage"]})
            (root/"autonomous-manifest.json").write_text(json.dumps({
                "schema":"sociolab.society-scenario-manifest.v1","rounds":autonomous_rounds,
                "scenarios":manifest},sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")


    def test_shared_prefix_divergence_preserves_branch_local_identities(self):
        from sociolab import agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        actors="ABCD"
        norm="Share tools."
        journal=society.initialize_society("fictional-divergence-parent",
            {a:{"behavior":0,"goal":"choose freely"} for a in actors},received_at=RECEIPT)
        bodies={}
        def institution(dataset,tick,context):
            return {"activity_type":"workshop","invited":list(actors),"capacity":4,
                "resource_budget":4,"resource_per_attendee":1}
        def policy(view,branch=None):
            a,tick=view["actor"],view["tick"]
            groups=view["collectives"]
            result={"activity":view["opportunities"][0]["activity"],"behavior":view["behavior"],
                "goal":view["goal"],"collaborate_with":[],"withdraw_from":[],"messages":[],
                "trust_updates":{},"collective_proposal":None,"collective_responses":{},
                "collective_motion":None,"collective_votes":{}}
            def received(sender,act):
                return next(m["speech_act_record_id"] for m in view["messages"]
                    if m["target"]==a and m["sender"]==sender and m["act"]==act)
            def say(target,act,text,ref=None):
                result["messages"].append({"target":target,"act":act,"text":text,"language":"en",
                    "topic":"tools","reference_record_id":ref})
            if a in "AB":
                result["collaborate_with"]=["A" if a=="B" else "B"]
            if tick==1 and a=="A":
                say("B","norm_proposal",norm)
                result["collective_proposal"]={"name":"studio","charter":"Work together","invitees":["B"]}
            if tick==2 and a=="B":
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
                say("C","forward",norm,received("A","norm_proposal"))
            if tick==3 and a=="C":
                result["behavior"]=1
                ref=received("B","forward")
                say("B","endorse" if branch!="separate" else "disagree","My position.",ref)
                if branch is not None:
                    say("D","norm_alternative","Separate tools." if branch=="separate" else "Share by request.",ref)
                    result["collective_proposal"]={"name":"local workshop","charter":branch,"invitees":["D"]}
            if branch is not None and a in "CD":
                result["collaborate_with"]=["D" if a=="C" else "C"]
            if branch=="separate" and a=="A" and tick==3:
                result["withdraw_from"]=["B"]
                result["collaborate_with"]=[]
                result["collective_responses"]={groups[0]["proposal_record_id"]:"withdraw"}
            if branch is not None and a in "AB" and tick>=3:
                result["collaborate_with"]=[]
            if branch is not None and a=="D" and tick==4:
                result["collective_responses"]={groups[0]["proposal_record_id"]:"accept"}
            return result
        for tick in range(1,4):
            journal,_,bodies=society.advance_society(journal,{"workshop":institution},
                {a:policy for a in actors},bodies=bodies,received_at=LATER)
        report=SocietyObserver().refresh(journal)
        frames=report["frames"]
        case=experiments.select_phenomenon(journal,tick=3,kind="behavior_changes",index=0,
            anchor=frames[3]["journal_hash"])
        original=frames[2]["collectives"][0]["proposal_record_id"]
        root=frames[1]["speech_acts"][0]["speech_act_record_id"]
        def spec(name):
            return {"run_id":name,"description":name,"social_policies":{"workshop":institution},
                "organization_policy":None,"personal_policies":{a:(lambda view:policy(view,name)) for a in actors}}
        artifacts,comparison=experiments.run_phenomenon_scenarios(journal,case,bodies=bodies,
            scenarios=[spec("together"),spec("separate")],rounds=2,received_at=LATER)
        divergence=comparison["divergence"]
        self.assertEqual(divergence["shared_prefix"]["organizations"],[original])
        self.assertEqual(divergence["shared_prefix"]["norms"],[root])
        self.assertFalse(any(divergence["aligned"][0]["pairs"][0]["differences"].values()))
        step=divergence["aligned"][1]
        diff=step["pairs"][0]["differences"]
        self.assertEqual([(r["record_id"],r["left"]["status"],r["right"]["status"])
            for r in diff["organizations"]],[(original,"formed","dissolved")])
        self.assertEqual(diff["norm_positions"],[{"record_id":root,"actor":"C",
            "left":"endorse","right":"disagree"}])
        self.assertEqual(diff["relationships"],[{"layer":"cooperation","source":"A","target":"B",
            "left":1,"right":None}])
        local=step["branch_local_observations"]
        self.assertEqual([r["run_id"] for r in local],["together","separate"])
        self.assertEqual(local[0]["organizations"],local[1]["organizations"])
        self.assertEqual(local[0]["norms"],local[1]["norms"])
        self.assertEqual(len(local[0]["organizations"]),1)
        self.assertEqual(len(local[0]["norms"]),1)
        self.assertNotEqual(local[0]["anchor"],local[1]["anchor"])
        self.assertEqual([r["status"] for b in divergence["aligned"][2]["branch_local_observations"]
            for r in b["organizations"]],["formed","formed"])
        self.assertNotEqual(comparison["scenarios"][0]["frames"][1]["collectives"][-1]["charter"],
            comparison["scenarios"][1]["frames"][1]["collectives"][-1]["charter"])
        saved=[{k:a[k] for k in ("run_id","description","journal","lineage")} for a in artifacts]
        self.assertEqual(experiments.compare_phenomenon_scenarios(journal,case,scenarios=saved,rounds=2),comparison)


    def test_environment_contraction_and_independent_structure_reorganization(self):
        from sociolab import agent_society as society,agent_experiments as experiments
        from sociolab.agent_observer import SocietyObserver
        from sociolab.agent_observer_html import render_society_html

        people="ABCD"
        journal=society.initialize_society("fictional-contraction-structure",
            {a:{"behavior":0,"goal":"choose collaborators"} for a in people},received_at=RECEIPT)
        journals=[journal]
        bodies={}
        observer=SocietyObserver()
        observer.refresh(journal)
        targets={1:{("A","B"),("C","D")},2:{("A","B")},
            3:{("A","C"),("B","D")},4:{("A","B"),("A","C"),("B","D")},
            6:{("A","B")}}
        for tick in range(1,7):
            if tick==5:
                journal,_,bodies=society.advance_population(journal,arrivals={},departures=["D"],
                    bodies=bodies,received_at=LATER)
            else:
                active=list(people if tick<5 else "ABC")
                capacity=2 if tick in (2,6) else 4
                def institution(dataset,tick,context):
                    return {"activity_type":"workshop","invited":active,"capacity":capacity,
                        "resource_budget":capacity,"resource_per_attendee":1}
                def policy(view):
                    actor=view["actor"]
                    desired={b for edge in targets[tick] if actor in edge for b in edge if b!=actor}
                    result={"activity":view["opportunities"][0]["activity"],"behavior":view["behavior"],
                        "goal":view["goal"],"collaborate_with":sorted(desired),
                        "withdraw_from":sorted(set(view["neighbors"])-desired),"messages":[],"trust_updates":{},
                        "collective_proposal":None,"collective_responses":{},
                        "collective_motion":None,"collective_votes":{}}
                    if tick==1 and actor=="A":
                        result["collective_proposal"]={"name":"studio","charter":"Voluntary work","invitees":["B"]}
                    if tick==2 and actor=="B":
                        result["collective_responses"]={view["collectives"][0]["proposal_record_id"]:"accept"}
                    if tick==6 and actor=="A":
                        result["collective_responses"]={view["collectives"][0]["proposal_record_id"]:"withdraw"}
                    return result
                journal,_,bodies=society.advance_society(journal,{"workshop":institution},
                    {a:policy for a in active},bodies=bodies,received_at=LATER,
                    institution_limits={"workshop":{"resource_limit":capacity,"capacity_limit":capacity}})
            journals.append(journal)
            report=observer.refresh(journal)
        frames=report["frames"]
        selector={"tick":6,"kind":"environment_sequence","index":0,
            "anchor":frames[6]["journal_hash"],"start_tick":0}
        case=experiments.select_phenomenon(journal,**selector)
        first,second=case["observation"]["constraint_episodes"]
        self.assertEqual((first["baseline"]["tick"],first["contraction"]["tick"],
            first["first_limits_restoration"]["tick"]),(1,2,3))
        self.assertEqual(first["reduced_fields"],["resource_limit","capacity_limit"])
        self.assertEqual(first["cohort"],list(people))
        steps={s["tick"]:s for s in first["steps"]}
        def pairs(rows):
            return [(r["source"],r["target"]) for r in rows if r["layer"]=="cooperation"]
        self.assertEqual(pairs(steps[2]["present_baseline_ties"]),[("A","B")])
        self.assertEqual(pairs(steps[2]["missing_baseline_ties"]),[("C","D")])
        self.assertEqual(steps[2]["new_formed_organizations"][0]["members"],["A","B"])
        self.assertEqual(steps[3]["limits_status"],"at_or_above_baseline")
        self.assertEqual(pairs(steps[3]["present_baseline_ties"]),[])
        self.assertEqual(pairs(steps[3]["new_ties"]),[("A","C"),("B","D")])
        self.assertEqual(pairs(steps[4]["returned_baseline_ties"]),[("A","B")])
        self.assertEqual(pairs(steps[4]["missing_baseline_ties"]),[("C","D")])
        self.assertEqual(steps[5]["limits_status"],"not_observed")
        self.assertEqual(steps[5]["absent_baseline_actors"],["D"])
        self.assertEqual(pairs(steps[5]["unobservable_baseline_ties"]),[("C","D")])
        self.assertEqual(steps[5]["relationship_change_indices"],[])
        self.assertEqual(second["baseline"]["tick"],4)
        self.assertEqual(second["contraction"]["tick"],6)
        self.assertIsNone(second["first_limits_restoration"])
        last,=second["steps"]
        self.assertEqual(last["absent_baseline_actors"],["D"])
        self.assertEqual(last["baseline_organizations"][0]["status"],"dissolved")
        self.assertEqual(pairs(last["missing_baseline_ties"]),[("A","C")])
        self.assertEqual(pairs(last["unobservable_baseline_ties"]),[("B","D")])
        self.assertEqual(SocietyObserver().refresh(journal),report)
        prefix={**selector,"tick":4,"anchor":frames[4]["journal_hash"]}
        self.assertEqual(experiments.select_phenomenon(journal,**prefix),
            experiments.select_phenomenon(journals[4],**prefix))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,case,
            run_id="fictional-contraction-fork",bodies=bodies)
        self.assertEqual(fork.records,journals[0].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        self.assertIn("Constraint episode / fixed-cohort ties",render_society_html(report))


    def test_adaptive_environment_feedback_and_observed_phenomenon_catalog(self):
        from sociolab import agent_llm as llm, agent_observer as observation, agent_experiments as experiments
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash
        from sociolab.cli import main
        from contextlib import redirect_stdout
        from io import StringIO
        actors=("A","B","C")
        observer=observation.SocietyObserver()
        frames=[]
        journals=[]

        class ScriptedProvider:
            # Decisions depend on observed state, not a table of future
            # actions or target trajectories. This is not model inference.
            identity={"scope":"REACTIVE_DETERMINISTIC_FIXTURE_NOT_MODEL_INFERENCE"}
            def __init__(self,failure=None):
                self.failure=failure

            def decide(self,role,subject,tick,context,schema):
                if role=="environment":
                    self.assert_public(context)
                    prior=context["prior_environment"]
                    occupied=any(a["attendee_count"]>0 for a in context["prior_external_activities"])
                    capacity=0 if occupied else (2 if context["formed_organizations"] else 3)
                    value={"public_context":"Shared room closed for maintenance" if occupied else "Shared room available",
                        "institution_limits":{"workshop":{"resource_limit":capacity,"capacity_limit":capacity}}}
                    if self.failure=="environment" and prior is not None:
                        value["institution_limits"]["workshop"]["resource_limit"]=4
                elif role=="social":
                    cap=context["capacity_limit"]
                    budget=context["resource_limit"]
                    opportunity=None if cap==0 else {"activity_type":"shared learning",
                        "invitation":{"first":"A","additional":{"B":True,"C":True}},
                        "capacity":cap,"resource_budget":budget,"resource_per_attendee":1}
                    if self.failure=="institution" and cap==0:
                        opportunity={"activity_type":"unauthorized offer",
                            "invitation":{"first":"A","additional":{"B":True,"C":False}},
                            "capacity":1,"resource_budget":1,"resource_per_attendee":1}
                    value={"opportunity":opportunity}
                elif role=="personal":
                    view=context["perception"]
                    a=view["actor"]
                    groups=view["collectives"]
                    opportunities=view["opportunities"]
                    willing=a in ("A","B") and bool(opportunities)
                    proposal=None
                    if a=="A" and willing and not groups:
                        proposal={"name":"studio","charter":"Voluntary learning","invitees":["B"]}
                    responses={g["proposal_record_id"]:"accept" for g in groups
                        if a=="B" and "accept" in g["allowed_responses"]}
                    value={"activity":opportunities[0]["activity"] if willing else None,
                        "behavior":2 if responses else view["behavior"],"goal":view["goal"],
                        "collaborate_with":[("B" if a=="A" else "A")] if willing else [],
                        "withdraw_from":[],"messages":[],"trust_updates":{"A":2} if responses else {},
                        "collective_proposal":proposal,"collective_responses":responses,
                        "collective_motion":None,"collective_votes":{}}
                    # The group independently chooses to fund a shared
                    # activity after it has formed and the room closes.
                    if a=="A" and not opportunities and groups and groups[0]["can_propose_motion"] and groups[0]["status"]=="formed":
                        value["collective_motion"]={"proposal_record_id":groups[0]["proposal_record_id"],
                            "kind":"activity","terms":{"activity_type":"member-funded work","capacity":2,
                                "resource_budget":2,"resource_per_attendee":1}}
                    for group in groups:
                        for key in group["allowed_motion_votes"]:
                            value["collective_votes"][key]={"approve":True,"resource_units":1}
                elif role=="organization":
                    value={"recommendation":None,"delegated_activity":None,"delegated_negotiation":None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

            @staticmethod
            def assert_public(view):
                if {"personal_agents","persona","member_goals","messages","future_agenda"}&set(view):
                    raise AssertionError("environment saw private or future agent inputs")

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"population":{"mode":"scheduled","schedule":{}},"run_id":"reactive-environment-discovery","rounds":6,
            "organization_advisor":True,"memory_ticks":2,
            "environment":{"mode":"adaptive","charter":"Open shared space when prior attendance permits"},
            "personal_agents":{a:{"behavior":0,"goal":"choose voluntarily","persona":"fictional participant"}
                for a in actors},"social_agents":{"workshop":{"charter":"offer voluntary learning",
                    "resource_limit":3,"capacity_limit":3}}}

        def publish(journal,private):
            journals.append(journal)
            frames.append(observer.refresh(journal)["frames"][-1])

        journal,private=llm.run_local_society(config,ScriptedProvider(),received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(frames),7)
        self.assertIsNone(frames[0]["environment"])
        self.assertEqual([f["environment"]["institution_limits"]["workshop"]["capacity_limit"]
            for f in frames[1:]],[3,0,2,0,2,0])
        self.assertEqual([sum(len(a["attended"]) for a in f["institutional"]) for f in frames],[0,2,0,2,0,2,2])
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],[0,1,1,1,1,1,1])
        self.assertEqual([sum(g["status"]=="formed" for g in f["collectives"]) for f in frames],[0,0,1,1,1,1,1])
        self.assertEqual([next(p["behavior"] for p in f["personal"] if p["actor"]=="B")
            for f in frames],[0,0,2,2,2,2,2])
        self.assertEqual([sum(g["treasury"]["balance"] for g in f["collectives"]) for f in frames],[0,0,0,0,0,2,0])
        self.assertEqual(frames[6]["collectives"][0]["treasury"]["spent"],2)
        self.assertEqual([r["inference_traces"][0]["role"] for r in private["rounds"]],["environment"]*6)
        catalog=experiments.discover_phenomena(journal)
        self.assertEqual(catalog["catalog_hash"],content_hash({k:v for k,v in catalog.items() if k!="catalog_hash"}))
        found=catalog["candidates"]
        self.assertEqual([p["tick"] for p in found if p["kind"]=="environment_changes"],[1,2,3,4,5,6])
        joined=next(p for p in found if p["kind"]=="simultaneous_membership_behavior_changes")
        self.assertEqual(joined["tick"],2)
        self.assertEqual(joined["observation"]["actor"],"B")
        # B's voluntary consent, behavior change and directed trust
        # declaration meet at the actual organization formation tick.
        coupled=next(p for p in found if p["kind"]=="actor_coevolution"
            and p["tick"]==2 and p["observation"]["actor"]=="B")
        change=coupled["observation"]
        self.assertEqual(change["dimensions"],["behavior","relationships","organization"])
        self.assertEqual(change["cooperation_degree"],{"before":1,"after":1})
        self.assertEqual([(r["layer"],r["source"],r["target"],r["before"],r["after"])
            for r in change["relationship_changes"]],[("trust","B","A",None,2)])
        self.assertEqual(change["membership_changes"],[{"person":"B",
            "organization":frames[2]["collectives"][0]["proposal_record_id"],"change":"joined"}])
        self.assertEqual(change["personal_changes"]["behavior"]["after"],2)
        case3=experiments.select_phenomenon(journal,**{k:coupled[k] for k in ("tick","kind","index","anchor")})
        self.assertEqual(case3["after"],frames[2])
        self.assertEqual(case3["before"],frames[1])
        self.assertFalse(case3["causal_effect_identified"])
        interval=experiments.select_phenomenon(journal,tick=4,kind="actor_sequence",
            index=1,anchor=frames[4]["journal_hash"],start_tick=0)
        self.assertEqual(interval["observation"]["dimensions"],["behavior","relationships","organization"])
        self.assertEqual([s["tick"] for s in interval["observation"]["steps"]],[1,2])
        self.assertEqual(interval["intermediate_frames"],frames[1:4])
        self.assertEqual(interval["after"],frames[4])
        self.assertFalse(interval["future_frames_included"])
        self.assertEqual(frames[3]["phenomena"]["transitions"]["actor_evolution"],[])
        formation=next(p for p in found if p["kind"]=="organization_changes"
            and p["observation"]["kind"]=="organization_status" and p["observation"]["after"]=="formed")
        selector={k:formation[k] for k in ("tick","kind","index","anchor")}
        case=experiments.select_phenomenon(journal,**selector)
        self.assertEqual(case["observation"],formation["observation"])
        self.assertEqual(case["before"],frames[1])
        self.assertEqual(case["after"],frames[2])
        self.assertFalse(case["causal_effect_identified"])
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        html=render_society_html(report)
        self.assertIn("environment-limits",html)
        self.assertIn("simultaneous_membership_behavior_changes",html)
        self.assertIn("actor_coevolution",html)
        self.assertIn("Coupled evolution:",html)
        self.assertIn("--kind environment_sequence",html)
        selector={"tick":6,"kind":"environment_sequence","index":0,"anchor":frames[6]["journal_hash"],"start_tick":0}
        environment_case=experiments.select_phenomenon(journal,**selector)
        trace=environment_case["observation"]
        self.assertEqual(trace["organizer"],"workshop")
        steps=trace["steps"]
        self.assertEqual(len(steps),7)
        self.assertIsNone(steps[0]["condition"])
        self.assertIsNone(steps[1]["condition"]["limits_changed"])
        self.assertEqual(steps[1]["historical_invitees"],["A","B","C"])
        self.assertEqual([e["payload"]["actor"] for e in steps[1]["participation_events"]
            if e["payload"]["status"]=="attended"],["A","B"])
        self.assertEqual(len(steps[1]["realized_cooperation_events"]),2)
        self.assertEqual(steps[2]["condition"]["observation"]["limits"],{"resource_limit":0,"capacity_limit":0})
        self.assertTrue(steps[2]["condition"]["limits_changed"])
        self.assertEqual(steps[2]["decision"]["action"],"decline")
        self.assertIsNone(steps[2]["offer"])
        self.assertEqual(steps[2]["cooperation_components"],[["A","B"],["C"]])
        self.assertEqual(steps[2]["organizations"][0]["status"],"formed")
        self.assertEqual(steps[6]["decision"]["action"],"decline")
        self.assertIsNone(steps[6]["offer"])
        episode,=trace["constraint_episodes"]
        self.assertEqual(episode["baseline"]["tick"],1)
        self.assertEqual(episode["contraction"]["tick"],2)
        self.assertIsNone(episode["first_limits_restoration"])
        self.assertEqual(episode["cohort"],["A","B","C"])
        self.assertEqual([s["tick"] for s in episode["steps"]],[2,3,4,5,6])
        self.assertTrue(all(s["limits_status"]=="below_baseline" for s in episode["steps"]))
        self.assertTrue(all(s["present_baseline_ties"]==[
            {"layer":"cooperation","source":"A","target":"B","strength":1,"baseline_strength":1}]
            for s in episode["steps"]))
        self.assertTrue(all(not s["missing_baseline_ties"] for s in episode["steps"]))
        activity,=steps[6]["other_opportunities"]
        self.assertEqual(activity["activity_type"],"member-funded work")
        self.assertEqual(activity["attended"],["A","B"])
        self.assertEqual(activity["resource_used"],2)
        refs=steps[6]["transition_indices"]["organization_activity_feedback"]
        self.assertEqual([frames[6]["phenomena"]["transitions"]["organization_activity_feedback"][i]["execution"]["activity"]
            for i in refs],[activity["activity"]])
        earlier={**selector,"tick":4,"anchor":frames[4]["journal_hash"]}
        self.assertEqual(experiments.select_phenomenon(journal,**earlier),
            experiments.select_phenomenon(journals[4],**earlier))
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,environment_case,
            run_id="fictional-environment-interval-fork",bodies=private["bodies"])
        self.assertEqual(fork.records,journals[0].records)
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        from sociolab import agent_society as society
        boundary,_,_=society.advance_population(journal,arrivals={},departures=["C"],
            bodies=private["bodies"],received_at=LATER)
        boundary_case=experiments.select_phenomenon(boundary,**{**selector,"tick":7,"anchor":boundary.content_hash})
        last=boundary_case["observation"]["steps"][-1]
        self.assertIsNone(last["condition"])
        self.assertIsNone(last["decision"])
        self.assertIsNone(last["offer"])
        self.assertEqual(last["population_departures"],["C"])
        with self.assertRaisesRegex(ValueError,"observed external institution"):
            experiments.select_phenomenon(journal,**{**selector,"index":99})
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"society.json"
            source.write_text(json.dumps(journal.to_dict()),encoding="utf-8")
            output=StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["society","discover",str(source)]),0)
            self.assertEqual(json.loads(output.getvalue()),catalog)
        # Invalid environment decisions or external offers must not publish
        # any part of a failed round. No silent replacement policy.
        for fault,pattern in (("environment","exceeded configured institution ceilings"),
                ("institution","exceeded declared institutional limits")):
            published=[]
            with self.assertRaisesRegex(ValueError,pattern):
                llm.run_local_society(config,ScriptedProvider(fault),received_at=LATER,
                    publish=lambda j,p:published.append((j.content_hash,p["tick"])))
            self.assertEqual(published,[(frames[0]["journal_hash"],0),(frames[1]["journal_hash"],1)])
        forged=journal.to_dict()
        condition=next(r for r in forged["records"] if r["kind"]=="society.environment.observed")
        condition["payload"]["institution_limits"]["workshop"]["capacity_limit"]=1
        with self.assertRaisesRegex(ValueError,"exceeded committed environmental limits"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(forged))
        print("AGENT_ADAPTIVE_ENVIRONMENT_JSON="+json.dumps({"actual_model_inference":False,
            "capacities":[f["environment"]["institution_limits"]["workshop"]["capacity_limit"] for f in frames[1:]],
            "catalog_count":len(found),"case_hash":case["case_hash"],
            "journal_hash":journal.content_hash,"report_hash":report["report_hash"]},sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"adaptive-environment"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("society.json",journal.to_dict()),("observation.json",report),
                    ("phenomena.json",catalog),("phenomenon.json",case),("fixture-private-evidence.json",private)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_open_membership_admission_recruitment_and_authority_invalidation(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm
        from sociolab import agent_experiments as experiments
        from sociolab.agent_observer_html import render_society_html
        actors=tuple("ABCDEFG")
        journal=society.initialize_society("fictional-open-membership",
            {a:{"behavior":0,"goal":"choose voluntary membership"} for a in actors},received_at=RECEIPT)
        observer=observation.SocietyObserver()
        frames=[observer.refresh(journal)["frames"][-1]]
        audits=[]
        bodies={}

        def institution(dataset,tick,context):
            return {"activity_type":"founding discussion","invited":list(actors),
                "capacity":7,"resource_budget":7,"resource_per_attendee":1}

        def organization(view):
            allowed=view["delegation"]
            action=None
            if view["name"]=="studio" and view["tick"]==10:
                self.assertIsNotNone(allowed)
                self.assertEqual(allowed["members"],["A","B"])
                action={"mandate_record_id":allowed["mandate_record_id"],
                    "opportunity":{"activity_type":"workshop","invited":["A","B"],
                        "capacity":2,"resource_budget":2,"resource_per_attendee":1}}
            if view["name"]=="studio" and view["tick"]>=12:
                self.assertIsNone(allowed)
            return {"recommendation":None,"delegated_activity":action,"delegated_negotiation":None}

        def policy(view):
            actor,tick=view["actor"],view["tick"]
            own={g["name"]:g for g in view["collectives"]}
            outside={g["name"]:g for g in view["membership_options"]}
            opportunities=view["opportunities"]
            result={"activity":opportunities[0]["activity"] if tick==1 or
                    (tick==10 and actor in "AB") else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            def respond(group,action):
                self.assertIn(action,group["allowed_responses"])
                result["collective_responses"][group["proposal_record_id"]]=action
            def motion(group,kind,terms):
                result["collective_motion"]={"proposal_record_id":group["proposal_record_id"],
                    "kind":kind,"terms":terms}
                self.assertIn(kind,json.dumps(llm._personal_schema(view)))
            def application(group,candidate):
                return next(r["record_id"] for r in group["admission_options"]["applications"]
                    if r["candidate"]==candidate)

            if tick==1 and actor=="A":
                result["trust_updates"]={"C":3}
            if tick==1 and actor in "AD":
                result["collective_proposal"]={"name":"studio" if actor=="A" else "library",
                    "charter":"Voluntary learning","invitees":["B" if actor=="A" else "E"]}
            if tick==2 and actor in "BE":
                respond(own["studio" if actor=="B" else "library"],"accept")
            if (actor,tick) in (("C",3),("F",3),("F",7)):
                group=outside["studio" if actor=="C" else "library"]
                self.assertIsNone(group["own_request"])
                respond(group,"apply")
            if (actor,tick)==("F",9):
                respond(outside["library"],"cancel_application")
            if (actor,tick)==("G",5):
                respond(outside["library"],"reject_invitation")
            if (actor,tick) in (("C",12),("F",15),("C",17)):
                group=outside["studio" if tick==17 else "library"]
                self.assertEqual(group["own_request"]["kind"],"invitation")
                respond(group,"accept_invitation")
                if actor=="C":
                    result["behavior"]=2 if tick==12 else 3
            if (actor,tick) in (("C",13),("D",15),("C",21),("C",22)):
                respond(own["studio" if tick in (13,22) else "library"],"withdraw")
            if actor=="A":
                if tick==3:
                    motion(own["studio"],"activity",{"activity_type":"funding","capacity":2,
                        "resource_budget":0,"resource_per_attendee":1})
                elif tick==6:
                    motion(own["studio"],"strategy",{"goal":"learn","strategy":"workshops",
                        "rationale":"member choice","prior_strategy_record_id":None,"advice_record_id":None})
                elif tick==8:
                    group=own["studio"]
                    motion(group,"mandate_grant",{"strategy_record_id":group["delegation_options"]["grant_strategy_record_id"],
                        "activity_type":"workshop","max_capacity":2,"max_activity_budget":2,"total_budget":4,
                        "max_actions":4,"duration_ticks":10})
                elif tick==10:
                    group=own["studio"]
                    motion(group,"membership_admit",{"application_record_id":application(group,"C")})
                elif tick in (13,15):
                    motion(own["studio"],"membership_invite",{"candidate":"F" if tick==13 else "C"})
                elif tick==17:
                    motion(own["studio"],"activity",{"activity_type":"stale electorate","capacity":2,
                        "resource_budget":0,"resource_per_attendee":1})
            if actor=="D":
                group=own.get("library")
                if tick in (3,10,13):
                    motion(group,"membership_invite",{"candidate":{3:"G",10:"C",13:"F"}[tick]})
                elif tick in (5,8):
                    motion(group,"membership_reject" if tick==5 else "membership_admit",
                        {"application_record_id":application(group,"F")})
            if (actor,tick)==("C",18):
                self.assertEqual(own["studio"]["members"],["A","B","C"])
                motion(own["studio"],"activity",{"activity_type":"new member motion","capacity":3,
                    "resource_budget":0,"resource_per_attendee":1})
            ballots={4:("AB","DE"),6:("DE",),7:("AB",),9:("AB","DE"),11:("AB","DE"),
                14:("CDE",),16:("AB",),19:("ABC",)}
            for voters in ballots.get(tick,()):
                if actor not in voters:
                    continue
                group=own["studio" if voters.startswith("AB") else "library"]
                ids=group["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                result["collective_votes"][ids[0]]={"approve":True,
                    "resource_units":3 if tick==4 and actor in "AB" else 0}
            if actor=="C" and tick==12:
                self.assertEqual(own["studio"]["members"],["A","B","C"])
                self.assertNotIn("library",own)
            if actor=="C" and tick==13:
                self.assertEqual(set(own),{"studio","library"})
            return result

        policies={a:policy for a in actors}
        for tick in range(1,23):
            journal,audit,bodies=society.advance_society(journal,
                {"discussion":institution} if tick==1 else {},policies,bodies=bodies,
                received_at=LATER,organization_policy=organization)
            report=observer.refresh(journal)
            frames.append(report["frames"][-1])
            audits.append(audit)
            if tick==10:
                studio=next(g for g in frames[-1]["collectives"] if g["name"]=="studio")
                key=studio["motions"][-1]["motion_record_id"]
                def premature(view):
                    result=policy(view)
                    result["collective_votes"]={key:{"approve":True,"resource_units":0}}
                    return result
                before=journal.content_hash
                with self.assertRaisesRegex(ValueError,"collective vote is not eligible"):
                    society.advance_society(journal,{}, {**policies,"C":premature},bodies=bodies,
                        received_at=LATER,organization_policy=organization)
                self.assertEqual(journal.content_hash,before)

        def group(tick,name):
            return next(g for g in frames[tick]["collectives"] if g["name"]==name)
        def requests(tick,name,candidate):
            return [r for r in group(tick,name)["admission_requests"] if r["candidate"]==candidate]
        self.assertEqual(group(3,"studio")["members"],["A","B"])
        self.assertEqual(requests(3,"studio","C")[0]["status"],"pending")
        self.assertEqual(requests(5,"library","G")[0]["status"],"rejected")
        self.assertEqual(requests(6,"library","F")[0]["status"],"rejected")
        self.assertEqual([r["status"] for r in requests(9,"library","F")],["rejected","withdrawn"])
        self.assertEqual(group(9,"library")["motions"][-1]["status"],"cancelled_request")
        self.assertEqual(group(10,"studio")["treasury"]["balance"],4)
        self.assertEqual(group(11,"studio")["members"],["A","B","C"])
        self.assertEqual(requests(11,"studio","C")[0]["status"],"admitted")
        mandate=next(m for m in group(11,"studio")["motions"] if m["kind"]=="mandate_grant")
        self.assertEqual(mandate["status"],"cancelled_authority")
        self.assertEqual(mandate["spent_units"],2)
        self.assertEqual(group(12,"library")["members"],["C","D","E"])
        self.assertEqual(group(13,"studio")["members"],["A","B"])
        self.assertEqual(group(13,"studio")["motions"][-1]["status"],"cancelled_membership")
        self.assertEqual(group(13,"library")["members"],["C","D","E"])
        self.assertEqual(group(15,"library")["members"],["C","E"])
        self.assertEqual(requests(15,"library","F")[-1]["status"],"cancelled_authority")
        self.assertEqual(group(17,"studio")["members"],["A","B","C"])
        self.assertEqual([r["status"] for r in requests(17,"studio","C")],["admitted","admitted"])
        self.assertEqual(group(17,"studio")["motions"][-1]["status"],"cancelled_membership")
        self.assertEqual(group(19,"studio")["motions"][-1]["electorate"],["A","B","C"])
        self.assertEqual(group(19,"studio")["motions"][-1]["proposer"],"C")
        self.assertEqual(group(20,"studio")["motions"][-1]["status"],"executed")
        self.assertEqual(group(21,"library")["status"],"dissolved")
        self.assertEqual(group(21,"studio")["members"],["A","B","C"])
        self.assertEqual(group(22,"studio")["members"],["A","B"])
        self.assertEqual(group(22,"studio")["treasury"]["balance"],4)
        pair_ids=sorted(group(12,name)["proposal_record_id"] for name in ("studio","library"))
        def pair_at(tick):
            return next(p for p in frames[tick]["phenomena"]["transitions"]["organization_pair_changes"]
                if p["organizations"]==pair_ids)
        joined=pair_at(12)
        self.assertEqual(joined["before"]["personal_connections"],[])
        self.assertEqual(joined["after"]["shared_members"],["C"])
        trust=joined["after"]["personal_connections"][0]
        self.assertEqual((trust["layer"],trust["source"],trust["target"],trust["strength"]),
            ("trust","A","C",3))
        self.assertEqual(trust["target_organizations"],pair_ids)
        self.assertEqual(joined["relationship_changes"],[])
        structures=frames[12]["phenomena"]["state"]["organization_structure"]
        self.assertEqual(structures["shared_membership"]["components"][0]["members"],pair_ids)
        self.assertEqual(structures["member_cooperation"]["components"],[])
        self.assertEqual(structures["formal_cooperation"]["components"],[])
        self.assertEqual([(c["layer"],c["kind"]) for c in
            frames[12]["phenomena"]["transitions"]["organization_structure_changes"]],
            [("shared_membership","formed")])
        self.assertEqual(joined["membership_changes"],[{"person":"C",
            "organization":group(12,"library")["proposal_record_id"],"change":"joined"}])
        left=pair_at(13)
        self.assertEqual(left["after"]["shared_members"],[])
        self.assertEqual(left["after"]["personal_connections"][0]["target_organizations"],
            [group(13,"library")["proposal_record_id"]])
        self.assertEqual(left["relationship_changes"],[])
        dissolved=pair_at(21)
        self.assertEqual(dissolved["after"]["personal_connections"],[])
        self.assertEqual(dissolved["relationship_changes"],[])
        self.assertTrue(any(e["source"]=="A" and e["target"]=="C" and e["strength"]==3
            for e in frames[21]["graphs"]["trust"]["edges"]))
        self.assertTrue(all(not f["graphs"]["relation"]["edges"] for f in frames))
        self.assertTrue(all(not f["organization_network"]["edges"] for f in frames))
        catalog=experiments.discover_phenomena(journal)
        # Two independent admissions change in this round: Studio approves
        # C's application, while Library publishes an invitation to C.
        # Select the exact observed request, not the first sorted transition.
        request=requests(11,"studio","C")[0]
        changes=[p for p in catalog["candidates"] if p["kind"]=="organization_changes"
            and p["tick"]==11 and p["observation"]["kind"]=="membership_request"]
        self.assertEqual(len(changes),2)
        admitted=next(p for p in changes if p["observation"]["identity"]==request["record_id"])
        self.assertEqual(admitted["observation"]["before"]["status"],"pending")
        self.assertEqual(admitted["observation"]["after"]["status"],"admitted")
        self.assertEqual(admitted["observation"]["after"]["candidate"],"C")
        self.assertEqual(admitted["observation"]["after"]["organization"],group(11,"studio")["proposal_record_id"])
        self.assertEqual(admitted["observation"]["after"]["decision_record_id"],request["decision_record_id"])
        invitation=next(p for p in changes if p["observation"]["identity"]==requests(11,"library","C")[0]["record_id"])
        self.assertIsNone(invitation["observation"]["before"])
        self.assertEqual(invitation["observation"]["after"]["status"],"pending")
        case=experiments.select_phenomenon(journal,**{k:admitted[k] for k in ("tick","kind","index","anchor")})
        self.assertEqual(case["after"],frames[11])
        candidate=next(p for p in catalog["candidates"] if p["kind"]=="organization_pair_changes"
            and p["tick"]==12 and p["observation"]["organizations"]==pair_ids)
        case=experiments.select_phenomenon(journal,**{k:candidate[k] for k in ("tick","kind","index","anchor")})
        self.assertEqual(case["observation"],joined)
        self.assertEqual(case["before"],frames[11])
        self.assertEqual(case["after"],frames[12])
        selector={"tick":21,"kind":"organization_sequence","index":0,
            "anchor":frames[21]["journal_hash"],"start_tick":10}
        interval=experiments.select_phenomenon(journal,**selector)
        self.assertEqual(interval["observation"]["organizations"],pair_ids)
        self.assertEqual(experiments._case({"dataset_id":journal.dataset_id,"frames":frames[10:22]},
            **selector),interval)
        with self.assertRaisesRegex(ValueError,"earlier baseline"):
            experiments._case({"dataset_id":journal.dataset_id,"frames":frames[11:22]},**selector)
        steps={s["tick"]:s for s in interval["observation"]["steps"]}
        self.assertEqual(list(steps),list(range(10,22)))
        self.assertIsNone(steps[10]["pair_context"])
        self.assertEqual(steps[10]["member_evolution"],[])
        self.assertEqual(steps[12]["pair_context"],joined["after"])
        self.assertEqual(steps[12]["pair_change"],joined)
        self.assertEqual(steps[10]["pair_connection_changes"],[])
        self.assertEqual(steps[14]["pair_connection_changes"],[])
        def actual_trust(tick):
            return next(e for e in frames[tick]["graphs"]["trust"]["edges"]
                if (e["source"],e["target"])==("A","C"))
        for tick in (12,13,21):
            row,=steps[tick]["pair_connection_changes"]
            self.assertEqual((row["layer"],row["source"],row["target"]),("trust","A","C"))
            self.assertEqual(row["before_edge"],actual_trust(tick-1))
            self.assertEqual(row["after_edge"],actual_trust(tick))
            self.assertEqual(row["before_edge"]["strength"],row["after_edge"]["strength"])
            self.assertIsNone(row["relationship_change"])
            self.assertTrue(row["membership_changes"])
        self.assertIsNone(steps[12]["pair_connection_changes"][0]["before_context"])
        self.assertEqual(steps[12]["pair_connection_changes"][0]["after_context"],trust)
        self.assertEqual(steps[13]["pair_connection_changes"][0]["before_context"],trust)
        self.assertIsNone(steps[21]["pair_connection_changes"][0]["after_context"])
        self.assertTrue(any(s["actor"]=="C" and s["personal_changes"]["behavior"]["after"]==2
            for s in steps[12]["member_evolution"]))
        self.assertIsNone(steps[14]["pair_change"])
        self.assertEqual(steps[14]["pair_context"],steps[13]["pair_context"])
        self.assertIsNone(steps[21]["pair_context"])
        self.assertEqual(steps[21]["pair_change"],dissolved)
        self.assertEqual(steps[12]["organization_network_context"]["shared_membership"]["connectivity"],"direct")
        self.assertEqual(steps[13]["organization_network_context"]["shared_membership"]["connectivity"],"disconnected")
        # C rejoins Studio at T17 while remaining a Library member.
        # Dissolution ends the shared-membership edge, not an already
        # disconnected pair. Other layers never acquired a direct tie.
        shared="shared_membership"
        self.assertEqual(steps[17]["organization_network_context"][shared]["connectivity_change"],
            {"before":"disconnected","after":"direct"})
        self.assertEqual(steps[20]["pair_context"]["shared_members"],["C"])
        for layer,before in (("shared_membership","direct"),("formal_cooperation","disconnected"),
                ("member_cooperation","disconnected")):
            self.assertEqual(steps[20]["organization_network_context"][layer]["connectivity"],before)
            row=steps[21]["organization_network_context"][layer]
            self.assertEqual(row["connectivity"],"inactive")
            self.assertEqual(row["connectivity_change"],{"before":before,"after":"inactive"})
        self.assertEqual(next(g for g in steps[21]["organizations"] if g["name"]=="library")["status"],"dissolved")
        self.assertEqual(interval["before"],frames[10])
        self.assertEqual(interval["after"],frames[21])
        self.assertEqual(interval["intermediate_frames"],frames[11:21])
        fork,inherited,lineage=experiments.fork_phenomenon_experiment(journal,interval,
            run_id="fictional-organization-sequence-fork",bodies=bodies)
        self.assertEqual(fork.records,journal.records[:frames[10]["receipt_cutoff"]])
        self.assertEqual(inherited,{})
        self.assertFalse(lineage["future_source_records_inherited"])
        with self.assertRaisesRegex(ValueError,"formed baseline pair"):
            experiments.select_phenomenon(journal,**{**selector,"index":1})
        with self.assertRaisesRegex(ValueError,"formed baseline pair"):
            experiments.select_phenomenon(journal,**{**selector,"start_tick":0})
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        forged=journal.to_dict()
        withdrawal=next(r for r in forged["records"] if r["kind"]=="collective.response.observed"
            and r["occurred_at"]==13 and r["payload"]["actor"]=="C")
        withdrawal["payload"]["reference_record_id"]=None
        with self.assertRaisesRegex(ValueError,"named participant"):
            EventDataset.from_mapping(forged)
        html=render_society_html(report)
        self.assertIn("Open membership admissions",html)
        self.assertIn("Organization pair evolution",html)
        self.assertIn("Organization pair evolution sequence",html)
        self.assertIn("Former members of this organization",html)
        self.assertIn("Personal ties and changing organization context",html)
        self.assertIn("--kind organization_sequence",html)
        summary={"actual_model_inference":False,"ticks":[f["tick"] for f in frames],
            "studio_members":[group(t,"studio")["members"] for t in range(1,23)],
            "library_members":[group(t,"library")["members"] for t in range(1,23)],
            "admissions":[{"name":n,"requests":group(22,n)["admission_requests"]} for n in ("studio","library")],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_OPEN_MEMBERSHIP_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"open-membership"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("phenomena.json",catalog),
                    ("fixture-private-evidence.json",{"audits":audits,"bodies":bodies})):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_dynamic_population_boundaries_preserve_history_and_invalidate_authority(self):
        from sociolab import agent_society as society, agent_observer as observation, agent_llm as llm
        from sociolab import agent_experiments as experiments
        from sociolab.agent_observer_html import render_society_html
        from sociolab.snapshots import content_hash
        actors=tuple("ABCD")
        observer=observation.SocietyObserver()
        frames=[]

        class ScriptedProvider:
            identity={"scope":"DETERMINISTIC_FIXTURE_NOT_MODEL_INFERENCE"}

            def decide(self,role,subject,tick,context,schema):
                if tick in (10,17):
                    raise AssertionError("population boundary invoked an agent policy")
                if role=="social":
                    roster=context["actors"]
                    expected=list("ABCD" if tick<10 else "ACE" if tick<17 else "AC")
                    if roster!=expected or context["capacity_limit"]!=len(expected):
                        raise AssertionError("social policy observed a stale population")
                    offer=None
                    if tick in (1,11):
                        offer={"activity_type":"shared learning",
                            "invitation":{"first":roster[0],"additional":{a:True for a in roster[1:]}},
                            "capacity":len(roster),"resource_budget":len(roster),"resource_per_attendee":1}
                    value={"opportunity":offer}
                elif role=="personal":
                    value=personal(context["perception"])
                elif role=="organization":
                    if tick>10 and "B" in context["members"]:
                        raise AssertionError("departed person retained organization authority")
                    if tick>10 and context["delegation"] is not None:
                        raise AssertionError("stale mandate survived population exit")
                    value={"recommendation":None,"delegated_activity":None,"delegated_negotiation":None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            own={g["name"]:g for g in view["collectives"]}
            outside={g["name"]:g for g in view["membership_options"]}
            opportunities=view["opportunities"]
            attend=tick==1 or tick==5 and actor in "AC" or tick==11 and actor in "CE"
            value={"activity":opportunities[0]["activity"] if attend else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},"collective_proposal":None,
                "collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick>10:
                self.assertNotIn(actor,"BD")
                self.assertFalse({"B","D"}&set(view["contacts"]))
                self.assertFalse({"B","D"}&set(view["neighbors"]))
            if tick==1:
                if actor in "AD":
                    value["collective_proposal"]={"name":"studio" if actor=="A" else "library",
                        "charter":"Voluntary learning","invitees":["B","C"] if actor=="A" else ["B"]}
                if actor in "AB":
                    value["collaborate_with"]=["B" if actor=="A" else "A"]
                if actor=="B":
                    value["messages"]=[{"target":"A","text":"I can help with learning.","language":"en",
                        "topic":"learning","act":"statement","reference_record_id":None}]
                    value["trust_updates"]={"A":2}
            if tick==2 and actor in "BC":
                value["collective_responses"]={g["proposal_record_id"]:"accept" for g in own.values()}
            if tick==3 and actor=="D":
                value["collective_responses"]={outside["studio"]["proposal_record_id"]:"apply"}
            if tick==11 and actor=="E":
                self.assertEqual(view["behavior"],3)
                self.assertEqual(view["goal"],"new participant")
                self.assertEqual(view["contacts"],[])
                self.assertEqual(view["messages"],[])
                self.assertEqual(view["history"],[])
                value["collective_responses"]={outside["studio"]["proposal_record_id"]:"apply"}
            if tick==11 and actor=="A":
                self.assertEqual([m["sender"] for m in view["messages"]],["B"])
                self.assertEqual(view["neighbors"],[])
            if tick==11 and actor in "CE":
                value["collaborate_with"]=["E" if actor=="C" else "C"]
            if tick==12 and actor=="C":
                self.assertIn("E",view["neighbors"])
                value["behavior"]=2
            kind=None
            terms=None
            if actor=="A":
                if tick==3:
                    kind="activity"
                    terms={"activity_type":"funding workshop","capacity":3,"resource_budget":2,
                        "resource_per_attendee":1}
                elif tick==6:
                    kind="strategy"
                    terms={"goal":"learn together","strategy":"workshops","rationale":"member choice",
                        "prior_strategy_record_id":None,"advice_record_id":None}
                elif tick==8:
                    kind="mandate_grant"
                    terms={"strategy_record_id":own["studio"]["delegation_options"]["grant_strategy_record_id"],
                        "activity_type":"workshop","max_capacity":2,"max_activity_budget":2,
                        "total_budget":2,"max_actions":3,"duration_ticks":12}
                elif tick==12:
                    kind="membership_admit"
                    options=own["studio"]["admission_options"]
                    self.assertNotIn("B",options["invitees"])
                    self.assertNotIn("D",options["invitees"])
                    self.assertEqual([a["candidate"] for a in options["applications"]],["E"])
                    terms={"application_record_id":options["applications"][0]["record_id"]}
            if tick==14 and actor=="E":
                self.assertEqual(own["studio"]["members"],["A","C","E"])
                kind="activity"
                terms={"activity_type":"new member workshop","capacity":3,"resource_budget":0,
                    "resource_per_attendee":1}
            if kind is not None:
                value["collective_motion"]={"proposal_record_id":own["studio"]["proposal_record_id"],
                    "kind":kind,"terms":terms}
                self.assertIn(kind,json.dumps(llm._personal_schema(view)))
            ballots={4:"ABC",7:"ABC",9:"ABC",13:"AC",15:"ACE"}
            if actor in ballots.get(tick,""):
                ids=own["studio"]["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                value["collective_votes"]={ids[0]:{"approve":True,"resource_units":2 if tick==4 else 0}}
            return value

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"run_id":"fictional-dynamic-population","rounds":18,
            "organization_advisor":True,"memory_ticks":16,
            "environment":{"mode":"scheduled","agenda":[None]*18},
            "population":{"mode":"scheduled","schedule":{"10":{"arrivals":{"E":{"behavior":3,"goal":"new participant",
                "persona":"new fictional participant"}},"departures":["B","D"]},
                "17":{"arrivals":{},"departures":["E"]}}},
            "personal_agents":{a:{"behavior":0,"goal":"choose voluntarily","persona":"fictional participant"}
                for a in actors},"social_agents":{"workshop":{"charter":"shared learning",
                    "resource_limit":4,"capacity_limit":4}}}

        published_bodies={}
        def publish(journal,private):
            published_bodies.update(private["bodies"])
            frame=observer.refresh(journal)["frames"][-1]
            frames.append(frame)
            tick=frame["tick"]
            if tick==4:
                with self.assertRaisesRegex(ValueError,"settlement of previously approved activities"):
                    society.advance_population(journal,arrivals={"F":{"behavior":0,"goal":"new arrival"}},
                        departures=[],bodies=published_bodies,received_at=LATER)
            if tick==10:
                with self.assertRaisesRegex(ValueError,"fresh identities"):
                    society.advance_population(journal,arrivals={"B":{"behavior":0,"goal":"recycled"}},
                        departures=[],bodies=published_bodies,received_at=LATER)
                with self.assertRaisesRegex(ValueError,"minimum active population"):
                    society.advance_population(journal,arrivals={},departures=["A","C"],
                        bodies=published_bodies,received_at=LATER)
                with self.assertRaisesRegex(ValueError,"one explicit personal policy per active"):
                    society.advance_society(journal,{}, {a:personal for a in actors},
                        bodies=published_bodies,received_at=LATER)

        journal,private=llm.run_local_society(config,ScriptedProvider(),received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(frames),19)
        self.assertEqual(private["configuration"],config)
        self.assertEqual([len(f["personal"]) for f in frames],[4]*10+[3]*7+[2]*2)
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],
            [0]+[1]*9+[0]+[1]*6+[0]*2)
        self.assertEqual([f["graphs"]["trust"]["persons"] for f in frames[10:17]],[["A","C","E"]]*7)
        self.assertEqual(frames[10]["population_transition"]["arrivals"],["E"])
        self.assertEqual(frames[10]["population_transition"]["departures"],["B","D"])
        self.assertEqual(frames[17]["population_transition"]["departures"],["E"])
        self.assertEqual([len(private["rounds"][i-1]["inference_traces"]) for i in (10,17)],[0,0])
        self.assertEqual([r["tick"] for r in private["rounds"] if r["decision_audit"]["kind"]=="population_transition"],[10,17])
        def group(tick,name):
            return next(g for g in frames[tick]["collectives"] if g["name"]==name)
        self.assertEqual(group(5,"studio")["treasury"]["balance"],4)
        self.assertEqual(group(9,"studio")["members"],["A","B","C"])
        self.assertEqual(group(10,"studio")["members"],["A","C"])
        self.assertEqual(group(10,"library")["status"],"dissolved")
        self.assertEqual(group(10,"studio")["consents"]["B"],"departed")
        self.assertEqual(group(10,"studio")["admission_requests"][0]["status"],"cancelled_population")
        self.assertEqual(next(m for m in group(10,"studio")["motions"] if m["kind"]=="mandate_grant")["status"],"cancelled_authority")
        self.assertEqual(group(13,"studio")["members"],["A","C","E"])
        self.assertEqual(group(15,"studio")["motions"][-1]["electorate"],["A","C","E"])
        self.assertEqual(group(16,"studio")["motions"][-1]["status"],"executed")
        self.assertEqual(group(17,"studio")["members"],["A","C"])
        self.assertEqual(group(18,"studio")["treasury"]["balance"],4)
        self.assertEqual(set(private["bodies"].values()),{"I can help with learning."})
        self.assertEqual(society.observe_society(journal,9)["relation"].persons,tuple("ABCD"))
        self.assertEqual(society.observe_society(journal,9)["relation"].content_hash,
            frames[9]["graphs"]["relation"]["snapshot_hash"])
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        catalog=experiments.discover_phenomena(journal)
        cases=[c for c in catalog["candidates"] if c["kind"]=="population_changes"]
        self.assertEqual([c["tick"] for c in cases],[10,17])
        case=experiments.select_phenomenon(journal,**{k:cases[0][k] for k in ("tick","kind","index","anchor")})
        self.assertEqual(case["before"],frames[9])
        self.assertEqual(case["after"],frames[10])
        self.assertFalse(any(p["actor"]=="E" for p in frames[10]["phenomena"]["transitions"]["behavior_changes"]))
        with self.assertRaisesRegex(ValueError,"continuously observed actor"):
            experiments.select_phenomenon(journal,tick=11,kind="actor_sequence",
                index=1,anchor=frames[11]["journal_hash"],start_tick=9)
        for tick in (10,17):
            change=frames[tick]["phenomena"]["transitions"]
            self.assertEqual(change["relationship_changes"],[])
            self.assertEqual([p for p in change["actor_evolution"] if len(p["dimensions"])>=2],[])
            self.assertEqual(change["goal_changes"],[])
        forged=journal.to_dict()
        coverage=next(r for r in forged["records"] if r["kind"]=="coverage.observed" and r["occurred_at"]==10)
        coverage["payload"]["actors"]=["A"]
        with self.assertRaisesRegex(ValueError,"exact complete coverage"):
            observation.SocietyObserver().refresh(EventDataset.from_mapping(forged))
        html=render_society_html(report)
        self.assertIn("Population boundary:",html)
        self.assertIn("not present at this tick",html)
        summary={"actual_model_inference":False,"population":[len(f["personal"]) for f in frames],
            "transitions":[c["observation"] for c in cases],"final_active":frames[-1]["graphs"]["relation"]["persons"],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_DYNAMIC_POPULATION_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"dynamic-population"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("phenomena.json",catalog),("fixture-private-evidence.json",private)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_autonomous_population_feedback_and_independent_departure(self):
        from sociolab import agent_llm as llm, agent_observer as observation, agent_experiments as experiments
        from sociolab.snapshots import content_hash
        from sociolab.agent_observer_html import render_society_html
        entrant="@entrant:3:1"
        actors=("A","B","C")
        observer=observation.SocietyObserver()
        frames=[]

        class ReactiveProvider:
            identity={"scope":"REACTIVE_DETERMINISTIC_POPULATION_FIXTURE_NOT_MODEL_INFERENCE"}

            def __init__(self,fault=None):
                self.fault=fault

            def decide(self,role,subject,tick,context,schema):
                if role=="population":
                    # Admission is triggered by the realized formation of
                    # an organization, not a scheduled entry tick.
                    if {"persona","goal","messages","personal_departure_decisions"}&set(context):
                        raise AssertionError("population role saw private or concurrent decisions")
                    arrivals=[]
                    if context["formed_organizations"] and context["lifetime_identity_count"]==3:
                        arrivals=[{"behavior":3,"goal":"join a learning group",
                            "persona":"PRIVATE_ENTRANT_PROFILE"}]
                    if self.fault=="arrival_limit":
                        arrivals=[{"behavior":0,"goal":"join","persona":"fictional newcomer"}]*2
                    self_assert=schema["properties"]["arrivals"]["maxItems"]
                    if self_assert!=context["max_arrivals"]:
                        raise AssertionError("arrival schema differs from authority")
                    value={"arrivals":arrivals,"rationale":"observed learning opportunity"}
                elif role=="departure":
                    if context["actor"]!=subject or "arrival_decision" in context:
                        raise AssertionError("departure role saw another person's concurrent decision")
                    if subject==entrant and tick==5:
                        if context["persona"]!="PRIVATE_ENTRANT_PROFILE":
                            raise AssertionError("new profile was not retained")
                    depart=context["goal"] in {"seek elsewhere","completed commitment"}
                    if self.fault=="minimum":
                        depart=True
                    value={"depart":depart,"reason":"PRIVATE_DEPARTURE_REASON" if depart else "continue participating"}
                    if self.fault=="departure_type":
                        value["depart"]="yes"
                elif role=="social":
                    roster=context["actors"]
                    offer=None
                    if tick in (1,4):
                        offer={"activity_type":"shared learning","invitation":{"first":roster[0],
                            "additional":{a:True for a in roster[1:]}},
                            "capacity":len(roster),"resource_budget":len(roster),"resource_per_attendee":1}
                    value={"opportunity":offer}
                elif role=="personal":
                    value=personal(context["perception"])
                elif role=="organization":
                    value={"recommendation":None,"delegated_activity":None,"delegated_negotiation":None}
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        def personal(view):
            actor,tick=view["actor"],view["tick"]
            own={g["name"]:g for g in view["collectives"]}
            outside={g["name"]:g for g in view["membership_options"]}
            opportunities=view["opportunities"]
            attend=tick==1 or tick==4 and actor in ("A",entrant) or tick==9 and actor=="B"
            value={"activity":opportunities[0]["activity"] if attend else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1:
                if actor=="A":
                    value["collective_proposal"]={"name":"studio","charter":"voluntary learning","invitees":["B"]}
                if actor in "AB":
                    value["collaborate_with"]=["B" if actor=="A" else "A"]
            if tick==2 and actor=="B":
                value["collective_responses"]={own["studio"]["proposal_record_id"]:"accept"}
            if tick==2 and actor=="C":
                # Change the agent's own goal after its observed isolated
                # attendance; the later departure policy sees that goal.
                self.assertEqual(view["neighbors"],[])
                self.assertTrue(any(r["kind"]=="participation.observed" for r in view["history"]))
                value["goal"]="seek elsewhere"
                value["behavior"]=1
            if tick==4 and actor==entrant:
                self.assertEqual(view["behavior"],3)
                self.assertEqual(view["goal"],"join a learning group")
                self.assertEqual(view["history"],[])
                self.assertEqual(view["messages"],[])
                self.assertEqual(view["contacts"],[])
                value["collective_responses"]={outside["studio"]["proposal_record_id"]:"apply"}
            if tick==4 and actor in ("A",entrant):
                value["collaborate_with"]=[entrant if actor=="A" else "A"]
            if tick==5 and actor=="A":
                g=own["studio"]
                application=next(a for a in g["admission_options"]["applications"] if a["candidate"]==entrant)
                value["collective_motion"]={"proposal_record_id":g["proposal_record_id"],
                    "kind":"membership_admit","terms":{"application_record_id":application["record_id"]}}
            if tick==7 and actor==entrant:
                g=own["studio"]
                self.assertIn(entrant,g["members"])
                value["collective_motion"]={"proposal_record_id":g["proposal_record_id"],"kind":"activity",
                    "terms":{"activity_type":"committed workshop","capacity":3,"resource_budget":1,
                        "resource_per_attendee":1}}
            if tick==6 and actor in "AB" or tick==8:
                ids=own["studio"]["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                value["collective_votes"]={ids[0]:{"approve":True,"resource_units":1 if tick==8 else 0}}
            if tick==9 and actor=="B":
                self.assertTrue(opportunities[0]["organizer"].startswith("@collective:"))
                value["goal"]="completed commitment"
            if tick>3:
                self.assertNotEqual(actor,"C")
                self.assertNotIn("C",view["contacts"])
            if tick>10:
                self.assertNotEqual(actor,"B")
                self.assertNotIn("B",view["contacts"])
            return value

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"run_id":"reactive-autonomous-population","rounds":12,
            "organization_advisor":True,"memory_ticks":12,
            "environment":{"mode":"scheduled","agenda":[None]*12},
            "population":{"mode":"adaptive","charter":"Consider entry after observed organization formation",
                "max_arrivals":1},
            "personal_agents":{a:{"behavior":0,"goal":"learn","persona":"fictional participant"} for a in actors},
            "social_agents":{"workshop":{"charter":"offer voluntary learning","resource_limit":3,"capacity_limit":3}}}

        def publish(journal,private):
            frames.append(observer.refresh(journal)["frames"][-1])

        journal,private=llm.run_local_society(config,ReactiveProvider(),received_at=LATER,publish=publish)
        report=observer.refresh(journal)
        self.assertEqual(len(frames),13)
        rounds={r["tick"]:r for r in private["rounds"]}
        self.assertEqual([r["tick"] for r in private["rounds"]
            if r["decision_audit"]["kind"]=="population_transition"],[3,10])
        self.assertEqual([len(f["personal"]) for f in frames],[3]*10+[2]*3)
        self.assertEqual(frames[3]["population_transition"]["arrivals"],[entrant])
        self.assertEqual(frames[3]["population_transition"]["departures"],["C"])
        self.assertEqual(frames[10]["population_transition"]["departures"],["B"])
        self.assertEqual(rounds[3]["population_decision"]["change"]["departures"],["C"])
        self.assertEqual(rounds[3]["population_decision"]["personal_departure_decisions"]["C"]["depart"],True)
        self.assertEqual(rounds[10]["population_decision"]["change"]["departures"],["B"])
        for tick,reason in ((1,"initial_state"),(4,"previous_boundary"),
                (9,"approved_activity_due"),(11,"previous_boundary")):
            self.assertEqual(rounds[tick]["population_decision"]["reason"],reason)
            self.assertFalse(any(t["role"] in ("population","departure")
                for t in rounds[tick]["inference_traces"]))
        for tick in (3,10):
            self.assertEqual([t["role"] for t in rounds[tick]["inference_traces"]],
                ["population","departure","departure","departure"])
        self.assertEqual(rounds[12]["population_decision"]["change"],{"arrivals":{},"departures":[]})
        self.assertTrue(any(t["role"]=="personal" for t in rounds[12]["inference_traces"]))
        self.assertEqual([len(f["graphs"]["relation"]["edges"]) for f in frames],
            [0,1,1,1]+[2]*6+[1]*3)
        def studio(tick):
            return next(g for g in frames[tick]["collectives"] if g["name"]=="studio")
        self.assertEqual(studio(6)["members"],sorted([entrant,"A","B"]))
        self.assertEqual(studio(8)["treasury"]["reserved"],1)
        self.assertEqual(studio(9)["motions"][-1]["status"],"executed")
        self.assertEqual(studio(9)["treasury"]["balance"],2)
        self.assertEqual(studio(10)["members"],sorted([entrant,"A"]))
        self.assertEqual(studio(12)["treasury"]["balance"],2)
        self.assertEqual(observation.SocietyObserver().refresh(journal),report)
        catalog=experiments.discover_phenomena(journal)
        self.assertEqual([c["tick"] for c in catalog["candidates"] if c["kind"]=="population_changes"],[3,10])
        public=json.dumps({"journal":journal.to_dict(),"observation":report},ensure_ascii=False)
        self.assertNotIn("PRIVATE_ENTRANT_PROFILE",public)
        self.assertNotIn("PRIVATE_DEPARTURE_REASON",public)
        self.assertIn("PRIVATE_ENTRANT_PROFILE",json.dumps(private))
        self.assertIn("PRIVATE_DEPARTURE_REASON",json.dumps(private))
        for fault,pattern in (("arrival_limit","exceeds configured arrival scope"),
                ("departure_type","independent boolean decision"),
                ("minimum","minimum active population")):
            published=[]
            with self.assertRaisesRegex(ValueError,pattern):
                llm.run_local_society(config,ReactiveProvider(fault),received_at=LATER,
                    publish=lambda j,p:published.append((j.content_hash,p["tick"])))
            self.assertEqual(published,[(frames[0]["journal_hash"],0),(frames[1]["journal_hash"],1)])
        html=render_society_html(report)
        self.assertIn("Population boundary:",html)
        summary={"actual_model_inference":False,"population":[len(f["personal"]) for f in frames],
            "boundaries":[f["population_transition"] for f in frames if f["population_transition"] is not None],
            "population_decision_statuses":[{"tick":t,"status":r["population_decision"]["status"],
                "reason":r["population_decision"].get("reason")} for t,r in rounds.items()],
            "journal_hash":journal.content_hash,"observer_report_hash":report["report_hash"]}
        print("AGENT_AUTONOMOUS_POPULATION_JSON="+json.dumps(summary,sort_keys=True),flush=True)
        output_dir=os.environ.get("SOCIOLAB_TEST_ARTIFACT_DIR")
        if output_dir:
            root=Path(output_dir)/"autonomous-population"
            root.mkdir(parents=True,exist_ok=True)
            for name,value in (("summary.json",summary),("society.json",journal.to_dict()),
                    ("observation.json",report),("phenomena.json",catalog),("fixture-private-evidence.json",private)):
                (root/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,
                    indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (root/"observer.html").write_text(html,encoding="utf-8")


    def test_resumable_society_preserves_exact_committed_state_beyond_32_rounds(self):
        from sociolab import agent_llm as llm, agent_society as society
        from sociolab.agent_observer import SocietyObserver
        from sociolab.snapshots import content_hash,materialize_snapshot
        from sociolab import agent_state
        from copy import deepcopy

        class Provider:
            identity={"scope":"DETERMINISTIC_RESUME_FIXTURE_NOT_MODEL_INFERENCE"}

            def __init__(self):
                self.calls=[]

            def decide(self,role,subject,tick,context,schema):
                if tick==35:
                    raise AssertionError("population boundary ran a policy")
                self.calls.append((role,subject,tick))
                if role=="social":
                    actors=context["actors"]
                    offer=None
                    if tick in (1,4,8,12,16,20,24,28,31,36):
                        offer={"activity_type":"voluntary workshop",
                            "invitation":{"first":actors[0],"additional":{a:True for a in actors[1:]}},
                            "capacity":3,"resource_budget":3,"resource_per_attendee":1}
                    value={"opportunity":offer}
                elif role=="organization":
                    value={"recommendation":None,"delegated_activity":None,"delegated_negotiation":None}
                elif role=="personal":
                    value=personal(context)
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        def personal(context):
            view=context["perception"]
            actor,tick=view["actor"],view["tick"]
            own={g["name"]:g for g in view["collectives"]}
            options=view["opportunities"]
            partner=None
            attend=False
            if options:
                if tick==1:
                    attend=True
                    if actor in "AB":
                        partner="B" if actor=="A" else "A"
                elif tick==34:
                    attend=actor in "AC"
                    if attend:
                        partner="C" if actor=="A" else "A"
                elif tick==36:
                    attend=actor in "AE"
                    if attend:
                        partner="E" if actor=="A" else "A"
                else:
                    attend=actor in "AB"
                    if attend:
                        partner="B" if actor=="A" else "A"
            value={"activity":options[0]["activity"] if attend else None,
                "behavior":min(4,view["behavior"]+1) if view["neighbors"] else view["behavior"],
                "goal":view["goal"],"collaborate_with":[partner] if partner else [],
                "withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1 and actor in "AB":
                value["trust_updates"]={"B":3} if actor=="A" else {"A":1}
            if tick==1 and actor=="A":
                value["collective_proposal"]={"name":"studio","charter":"voluntary learning","invitees":["B","C"]}
            if tick==2 and actor in "BC":
                value["collective_responses"]={own["studio"]["proposal_record_id"]:"accept"}
            if tick==32 and actor=="A":
                value["trust_updates"]={"B":0}
                value["collective_motion"]={"proposal_record_id":own["studio"]["proposal_record_id"],
                    "kind":"activity","terms":{"activity_type":"committed workshop",
                        "capacity":3,"resource_budget":2,"resource_per_attendee":1}}
            if tick==33:
                ids=own["studio"]["allowed_motion_votes"]
                self.assertEqual(len(ids),1)
                value["collective_votes"]={ids[0]:{"approve":True,"resource_units":1}}
                if actor=="B":
                    value["messages"]=[{"target":"A","text":"I will remember the workshop.",
                        "language":"en","topic":"learning","act":"statement","reference_record_id":None}]
            if tick==34 and actor=="A":
                value["trust_updates"]={"C":2}
                self.assertTrue(options[0]["organizer"].startswith("@collective:"))
                self.assertEqual([m["text"] for m in view["messages"]],["I will remember the workshop."])
            if tick==36 and actor=="A":
                self.assertNotIn("B",view["contacts"])
                self.assertEqual([m["text"] for m in view["messages"]],["I will remember the workshop."])
                self.assertEqual(own["studio"]["members"],["A","C"])
            if tick==36 and actor=="E":
                self.assertEqual(context["persona"],"PRIVATE_RESTORED_ENTRANT")
                self.assertEqual(view["behavior"],3)
                self.assertEqual(view["goal"],"new participant")
                self.assertEqual(view["contacts"],[])
                self.assertEqual(view["messages"],[])
            return value

        config={"schema":llm.CONFIG,"memory_recall":{"max_items":0,"max_bytes":0},"run_id":"fictional-resumable-society","rounds":36,
            "organization_advisor":True,"memory_ticks":8,
            "environment":{"mode":"scheduled","agenda":[None]*36},
            "population":{"mode":"scheduled","schedule":{"35":{
                "arrivals":{"E":{"behavior":3,"goal":"new participant","persona":"PRIVATE_RESTORED_ENTRANT"}},
                "departures":["B"]}}},
            "personal_agents":{a:{"behavior":0,"goal":"learn","persona":"fictional participant"}
                for a in "ABC"},
            "social_agents":{"workshop":{"charter":"voluntary learning","resource_limit":3,"capacity_limit":3}}}
        from unittest.mock import patch
        uninterrupted=Provider()
        with (patch.object(society.collectives,"_apply_round",wraps=society.collectives._apply_round) as runner_round,
                patch.object(agent_state.SocietyState,"_apply",autospec=True,
                    side_effect=agent_state.SocietyState._apply) as state_round,
                patch.object(agent_state,"_snapshot_prefix",wraps=agent_state._snapshot_prefix) as prefix_build,
                patch.object(events,"_accept_receipt",wraps=events._accept_receipt) as receipt_admission,
                patch.object(events,"_validate_dataset",wraps=events._validate_dataset) as full_admission):
            expected,expected_evidence=llm.run_local_society(config,uninterrupted,received_at=LATER)
            self.assertEqual(receipt_admission.call_count,len(expected.records))
            self.assertEqual(full_admission.call_count,1)
            self.assertEqual(full_admission.call_args.args[0]["records"],[])
            # All decisions share one prior observation; each closed prior
            # organizational round is applied once, even with multiple roles.
            self.assertEqual([call.args[1] for call in runner_round.call_args_list],list(range(36)))
            self.assertEqual([call.args[1] for call in state_round.call_args_list],list(range(36)))
            self.assertEqual(prefix_build.call_count,36)
        runner_resolutions=runner_round.call_count
        state_resolutions=state_round.call_count
        receiver=_ExternalRun()
        first=Provider()
        with patch.object(llm,"content_hash",wraps=llm.content_hash) as run_hashes:
            head33,evidence33=llm.run_local_society(config,first,steps=33,
                received_at=LATER,publish=receiver.publish)
            full_run_hashes=[call for call in run_hashes.call_args_list
                if isinstance(call.args[0],dict) and call.args[0].get("schema")==llm.RUN]
            self.assertEqual(len(full_run_hashes),1)
        self.assertEqual([delta["tick"] for delta in receiver.commits],list(range(34)))
        self.assertEqual(receiver.checkpoint(),(head33,evidence33))
        source=SocietyObserver()
        with patch.object(society.collectives,"_apply_round",wraps=society.collectives._apply_round) as initial_round:
            observed33=source.refresh(head33)
            self.assertEqual([call.args[1] for call in initial_round.call_args_list],list(range(34)))
            self.assertEqual(source.refresh(head33),observed33)
            self.assertEqual(initial_round.call_count,34)
        group=society.observe_society(head33,33)["collectives"][0]
        self.assertEqual(group["motions"][-1]["status"],"approved")
        self.assertEqual(group["treasury"]["reserved"],2)
        wrong=Provider()
        wrong.identity={"scope":"different provider"}
        with self.assertRaisesRegex(ValueError,"provider identity mismatch"):
            llm.run_local_society(config,wrong,checkpoint=receiver.checkpoint(),
                received_at=LATER,publish=receiver.publish)
        self.assertEqual(wrong.calls,[])
        second=Provider()
        checkpoint=receiver.checkpoint()
        with patch.object(society.collectives,"_apply_round",wraps=society.collectives._apply_round) as restored_round:
            head35,evidence35=llm.run_local_society(config,second,checkpoint=checkpoint,
                steps=2,received_at=LATER,publish=receiver.publish)
            self.assertEqual([call.args[1] for call in restored_round.call_args_list],list(range(36)))
        self.assertEqual(len(evidence35["rounds"]),35)
        self.assertEqual({tick for _,_,tick in second.calls},{34})
        self.assertEqual(receiver.checkpoint(),(head35,evidence35))
        group=society.observe_society(head35,35)["collectives"][0]
        self.assertEqual(group["motions"][-1]["status"],"executed")
        self.assertEqual(group["treasury"]["reserved"],0)
        self.assertEqual(group["treasury"]["balance"],1)
        self.assertEqual(group["members"],["A","C"])
        self.assertEqual(evidence35["rounds"][:33],evidence33["rounds"])
        self.assertEqual(head35.records[:len(head33.records)],head33.records)
        with patch.object(society.collectives,"_apply_round",wraps=society.collectives._apply_round) as catchup:
            observed35=source.refresh(head35)
            self.assertEqual([call.args[1] for call in catchup.call_args_list],[34,35])
        self.assertEqual(observed35["frames"][:34],observed33["frames"])
        self.assertEqual(len(observed35["frames"]),36)
        # A failed external commit must stop the runner. The caller's
        # prior retained checkpoint is the only recoverable run state.
        rejected=[]
        def reject(journal,delta):
            rejected.append(delta["tick"])
            raise OSError("external commit rejected")
        failed=Provider()
        with self.assertRaisesRegex(OSError,"external commit rejected"):
            llm.run_local_society(config,failed,checkpoint=receiver.checkpoint(),
                received_at=LATER,publish=reject)
        self.assertEqual(rejected,[36])
        self.assertEqual(receiver.checkpoint(),(head35,evidence35))
        # Reject corrupt external evidence, even if the aggregate hash
        # was recomputed. No old round is inferred again.
        corrupt=deepcopy(evidence35)
        corrupt["rounds"][11]["inference_traces"].append({"altered":True})
        corrupt["evidence_hash"]=content_hash({k:v for k,v in corrupt.items() if k!="evidence_hash"})
        invalid=Provider()
        with self.assertRaisesRegex(ValueError,"checkpoint round evidence"):
            llm.run_local_society(config,invalid,checkpoint=(head35,corrupt),
                received_at=LATER,publish=receiver.publish)
        self.assertEqual(invalid.calls,[])
        third=Provider()
        actual,evidence=llm.run_local_society(config,third,checkpoint=receiver.checkpoint(),
            received_at=LATER,publish=receiver.publish)
        self.assertEqual(len(evidence["rounds"]),36)
        self.assertEqual({tick for _,_,tick in third.calls},{36})
        self.assertEqual(actual.to_dict(),expected.to_dict())
        self.assertEqual(evidence,expected_evidence)
        self.assertEqual(receiver.checkpoint(),(actual,evidence))
        self.assertEqual([delta["tick"] for delta in receiver.commits],list(range(37)))
        self.assertEqual(first.calls+second.calls+third.calls,uninterrupted.calls)
        self.assertNotIn("PRIVATE_RESTORED_ENTRANT",json.dumps(actual.to_dict()))
        self.assertEqual(source.refresh(actual),SocietyObserver().refresh(actual))
        completed=Provider()
        self.assertEqual(llm.run_local_society(config,completed,checkpoint=receiver.checkpoint(),
            received_at=LATER,publish=receiver.publish),(actual,evidence))
        self.assertEqual(completed.calls,[])
        self.assertEqual(len(receiver.commits),37)
        with (patch.object(society.collectives,"_apply_round",wraps=society.collectives._apply_round) as rebuild,
                patch.object(events,"_accept_receipt",wraps=events._accept_receipt) as replay_receipts,
                patch.object(events,"_validate_dataset",wraps=events._validate_dataset) as replay_full):
            report=SocietyObserver().refresh(expected)
            self.assertEqual([call.args[1] for call in rebuild.call_args_list],list(range(37)))
            self.assertEqual(replay_full.call_count,1)
            self.assertEqual(replay_receipts.call_count,report["frames"][35]["receipt_cutoff"])
        from hashlib import sha256
        envelope=expected.to_dict()
        for frame in report["frames"]:
            canonical=json.dumps({**envelope,"records":envelope["records"][:frame["receipt_cutoff"]]},
                sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
            self.assertEqual(frame["journal_hash"],"sha256:"+sha256(canonical.encode("utf-8")).hexdigest())
        self.assertEqual(len(report["frames"]),37)
        for frame in report["frames"]:
            state=society.collectives.collective_state(expected.as_known(frame["receipt_cutoff"]),frame["tick"])
            self.assertEqual(state,frame["collectives"])
            self.assertEqual(society.collectives.organization_network(state),frame["organization_network"])
        # Compare all six exact snapshot hashes at the decisive lifecycle,
        # trust removal and settlement boundaries against the unrestricted
        # temporal materializer, including complete selected provenance.
        for tick in (0,1,32,34,35,36):
            frame=report["frames"][tick]
            observed=society.observe_society(expected,tick)
            for layer in ("relation","trust","communication","conflict","interactions","participation"):
                indexed=observed[layer]
                if indexed is None:
                    self.assertIsNone(frame["graphs"][layer]["snapshot_hash"])
                    continue
                full=materialize_snapshot(expected,indexed.view,frame["receipt_cutoff"])
                self.assertEqual(indexed.to_dict(),full.to_dict())
                self.assertEqual(frame["graphs"][layer]["snapshot_hash"],full.content_hash)
        removed_trust=next(r for r in expected.records if r["kind"]=="relation.changed"
            and r["occurred_at"]==32 and r["payload"]["layer"]=="trust" and r["payload"]["strength"]==0)
        trust32=society.observe_society(expected,32)["trust"].to_dict()
        self.assertIn(removed_trust["record_id"],trust32["provenance"]["selected_records"])
        self.assertFalse(any(e["source"]=="A" and e["target"]=="B" for e in trust32["edges"]))
        trust35=society.observe_society(expected,35)["trust"].to_dict()
        self.assertNotIn("B",trust35["persons"])
        self.assertEqual([(e["source"],e["target"],e["strength"]) for e in trust35["edges"]],[("A","C",2)])
        # Staged replay must neither expose mutable state nor advance after
        # an invalid suffix. Use the original admitted journal plus a forged
        # partial T36 that still passes event admission but lacks personal state.
        replay=SocietyObserver()
        earlier=replay.refresh(head35)
        partial=expected.to_dict()
        partial["records"].pop()
        with self.assertRaisesRegex(ValueError,"complete committed personal state"):
            replay.refresh(EventDataset.from_mapping(partial))
        conflicting=expected.to_dict()
        row=deepcopy(removed_trust)
        row.update(record_id="agent:36:conflict",fact_id="agent:36:conflict",occurred_at=36,
            ingest_seq=len(conflicting["records"])+1,recorded_at=conflicting["records"][-1]["recorded_at"])
        row["source"]["record_id"]=row["record_id"]
        # Two different strengths at one instant must not become last-write-wins.
        row["payload"].update(source="A",target="C",strength=3)
        conflicting["records"].append(row)
        other=deepcopy(row)
        other.update(record_id="agent:36:conflict-2",fact_id="agent:36:conflict-2",ingest_seq=row["ingest_seq"]+1)
        other["source"]["record_id"]=other["record_id"]
        other["payload"]["strength"]=1
        conflicting["records"].append(other)
        with self.assertRaisesRegex(ValueError,"conflicting simultaneous or overlapping relation assertions"):
            replay.refresh(EventDataset.from_mapping(conflicting))
        with patch.object(society.collectives,"_apply_round",wraps=society.collectives._apply_round) as recovered:
            self.assertEqual(replay.refresh(head35),earlier)
            self.assertEqual(replay.refresh(expected),report)
            self.assertEqual([call.args[1] for call in recovered.call_args_list],[36])
        owner=society.SocietyReplay()
        view=owner.observe(head35,35)
        pristine=deepcopy(view["collectives"])
        view["collectives"][0]["treasury"]["balance"]=-100
        self.assertEqual(owner.observe(head35,35)["collectives"],pristine)
        self.assertEqual(owner.roster(),({"A","B","C","E"},{"A","C","E"}))
        own_history,own_attributes=owner.actor_history("A")
        self.assertEqual(own_history,[r for r in head35.records if
            (r["kind"]=="participation.observed" and r["payload"]["actor"]=="A") or
            (r["kind"]=="interaction.observed" and "A" in (r["payload"]["actor"],r["payload"]["target"]))])
        self.assertEqual(own_attributes,[r for r in head35.records if r["kind"]=="actor.attribute.observed"
            and r["payload"]["actor"]=="A"])
        original=owner.message_memory(evidence35["bodies"],["A","C","E"])
        self.assertEqual(len(original["A"]),1)
        bad=dict(evidence35["bodies"])
        bad[next(iter(bad))]="altered body"
        with self.assertRaisesRegex(ValueError,"exact content binding"):
            owner.message_memory(bad,["A","C","E"])
        self.assertEqual(owner.message_memory(evidence35["bodies"],["A","C","E"]),original)
        with self.assertRaisesRegex(ValueError,"exact append-only journal prefix"):
            owner.observe(head33,33)
        self.assertEqual([p["actor"] for p in report["frames"][-1]["personal"]],["A","C","E"])
        self.assertEqual(report["frames"][35]["population_transition"]["departures"],["B"])
        print("AGENT_RESUMABLE_SOCIETY_JSON="+json.dumps({"actual_model_inference":False,
            "committed_rounds":36,"pause_ticks":[33,35],"final_active":["A","C","E"],
            "exact_uninterrupted_journal":True,"exact_uninterrupted_evidence":True,
            "external_delta_reconstruction":True,"external_commit_failure_stops_execution":True,
            "runner_organization_round_resolutions":runner_resolutions,
            "runner_personal_state_round_resolutions":state_resolutions,
            "runner_receipt_admissions":receipt_admission.call_count,
            "corrupt_external_checkpoint_rejected":True,
            "one_full_evidence_hash_per_invocation":True,
            "runner_full_journal_admissions":full_admission.call_count,
            "observer_prefix_receipt_admissions":replay_receipts.call_count,
            "canonical_sha256_all_frames_match":True,
            "indexed_snapshot_provenance_matches_generic_materializer":True,
            "observer_organization_round_resolutions":rebuild.call_count,
            "incremental_organization_state_matches_full_replay":True,
            "journal_hash":expected.content_hash,"observer_report_hash":report["report_hash"]},
            sort_keys=True),flush=True)


    def test_scoped_long_term_recall_preserves_exact_experience_on_resume(self):
        from sociolab import agent_llm as llm, agent_memory as memory
        from sociolab.agent_observer import SocietyObserver
        from sociolab.snapshots import content_hash
        from copy import deepcopy

        entrant="@entrant:6:1"
        archives={}
        proposal_ids=[]
        budget={"max_items":12,"max_bytes":8192}

        class Provider:
            identity={"scope":"DETERMINISTIC_RECALL_FIXTURE_NOT_MODEL_INFERENCE"}

            def __init__(self):
                self.calls=[]
                self.archives={}

            def decide(self,role,subject,tick,context,schema):
                self.calls.append((role,subject,tick))
                if role in ("personal","departure","social","organization"):
                    view=context["perception"] if role=="personal" else context
                    archive=view["long_term_memory"]
                    self.archives[(role,subject,tick)]=deepcopy(archive)
                    if archive["older_than_tick"]!=max(0,tick-1):
                        raise AssertionError("archive overlaps recent memory")
                    if archive["selected_count"]!=len(archive["items"]) or archive["item_bytes"]>budget["max_bytes"]:
                        raise AssertionError("archive exceeded explicit retrieval budget")
                    if any(i["tick"]>=archive["older_than_tick"] for i in archive["items"]):
                        raise AssertionError("uncommitted or recent event in recall")
                    encoded=json.dumps(archive,ensure_ascii=False)
                    if role in ("social","organization") or subject not in ("A","B"):
                        if "AB_PRIVATE_PROPOSAL" in encoded:
                            raise AssertionError("unrelated message in recall")
                    if role in ("social","organization") or subject not in ("C","D"):
                        if "CD_PRIVATE_MESSAGE" in encoded:
                            raise AssertionError("unrelated message in recall")
                    if subject==entrant and any(i["tick"]<6 for i in archive["items"]):
                        raise AssertionError("new agent inherited other people's experiences")
                else:
                    if "long_term_memory" in context:
                        raise AssertionError("population role received private memory")
                if role=="population":
                    value={"arrivals":[{"behavior":0,"goal":"共享学习","persona":"new participant"}]
                        if tick==6 and context["formed_organizations"]==1 and
                        context["lifetime_identity_count"]==4 else [],"rationale":"observed society"}
                elif role=="departure":
                    value={"depart":False,"reason":"continue participating"}
                    if tick==6 and subject=="B":
                        if not any(i["kind"]=="message" and "AB_PRIVATE_PROPOSAL" in i["data"]["text"]
                                for i in archive["items"]):
                            raise AssertionError("departure policy lost older relevant experience")
                elif role=="social":
                    if tick==1:
                        invited=("A","B") if subject=="workshop" else ("C","D")
                        value={"opportunity":{"activity_type":"共享学习" if subject=="workshop" else "private seminar",
                            "invitation":{"first":invited[0],"additional":{
                                a:a in invited for a in context["actors"] if a!=invited[0]}},
                            "capacity":2,"resource_budget":2,"resource_per_attendee":1}}
                    else:
                        value={"opportunity":None}
                    if tick==7:
                        offered=[i for i in archive["items"] if i["kind"]=="institution.decision.observed"
                            and i["data"]["action"]=="offer"]
                        if len(offered)!=1 or offered[0]["data"]["organizer"]!=subject:
                            raise AssertionError("institution recall must retain only its own actual offer")
                        if offered[0]["data"]["attendee_count"]!=2:
                            raise AssertionError("institution recall lost realized attendance")
                elif role=="organization":
                    value={"recommendation":None,"delegated_activity":None,"delegated_negotiation":None}
                    if tick==7:
                        executions=[i for i in archive["items"] if i["kind"]=="collective.motion.executed"]
                        if len(executions)!=1 or executions[0]["data"]["attendee_count"]!=2:
                            raise AssertionError("organization recall lost realized activity")
                elif role=="personal":
                    value=personal(subject,tick,context["perception"],schema)
                else:
                    raise AssertionError(role)
                return value,{"role":role,"subject":subject,"tick":tick,"decision_hash":content_hash(value)}

        def personal(actor,tick,view,schema):
            own={g["name"]:g for g in view["collectives"]}
            opportunities=view["opportunities"]
            value={"activity":opportunities[0]["activity"] if opportunities else None,
                "behavior":view["behavior"],"goal":view["goal"],"collaborate_with":[],
                "withdraw_from":[],"messages":[],"trust_updates":{},
                "collective_proposal":None,"collective_responses":{},"collective_motion":None,"collective_votes":{}}
            if tick==1:
                if actor in ("A","B"):
                    value["collaborate_with"]=["B" if actor=="A" else "A"]
                if actor=="A":
                    value["collective_proposal"]={"name":"studio","charter":"共享学习","invitees":["B"]}
                    value["messages"]=[{"target":"B","text":"AB_PRIVATE_PROPOSAL 共享学习","language":"zh",
                        "topic":"共享学习","act":"proposal","reference_record_id":None}]
                elif actor=="C":
                    value["messages"]=[{"target":"D","text":"CD_PRIVATE_MESSAGE private seminar","language":"en",
                        "topic":"private seminar","act":"statement","reference_record_id":None}]
            if tick==2 and actor=="B":
                value["collective_responses"]={own["studio"]["proposal_record_id"]:"accept"}
            if tick==3 and actor=="A":
                value["collective_motion"]={"proposal_record_id":own["studio"]["proposal_record_id"],
                    "kind":"activity","terms":{"activity_type":"共享学习","capacity":2,
                        "resource_budget":2,"resource_per_attendee":1}}
            if tick==4 and actor in ("A","B"):
                value["collective_votes"]={own["studio"]["allowed_motion_votes"][0]:{
                    "approve":True,"resource_units":1}}
            if tick==5 and actor=="B":
                self.assertEqual(view["messages"],[])
                found=[i for i in view["long_term_memory"]["items"] if i["kind"]=="message"
                    and "AB_PRIVATE_PROPOSAL" in i["data"]["text"]]
                self.assertEqual(len(found),1)
                message=found[0]["data"]
                self.assertEqual(message["tick"],1)
                self.assertIn(message["speech_act_record_id"],json.dumps(schema))
                proposal_ids.append(message["speech_act_record_id"])
                value["messages"]=[{"target":"A","text":"I accept the earlier proposal.",
                    "language":"en","topic":message["topic"],"act":"accept",
                    "reference_record_id":message["speech_act_record_id"]}]
            if tick==7 and actor==entrant:
                self.assertEqual(view["long_term_memory"]["items"],[])
                self.assertEqual(view["messages"],[])
                self.assertEqual(view["contacts"],[])
            return value

        config={"schema":llm.CONFIG,"memory_recall":budget,"run_id":"fictional-long-term-recall",
            "rounds":8,"memory_ticks":1,"organization_advisor":True,
            "environment":{"mode":"scheduled","agenda":[None]*8},
            "population":{"mode":"adaptive","charter":"observe membership opportunities","max_arrivals":1},
            "personal_agents":{a:{"behavior":0,"goal":"共享学习" if a in ("A","B") else "private seminar",
                "persona":"fictional participant"} for a in "ABCD"},
            "social_agents":{"workshop":{"charter":"共享学习 workshop","resource_limit":2,"capacity_limit":2},
                "seminar":{"charter":"private seminar","resource_limit":2,"capacity_limit":2}}}

        first=Provider()
        expected,evidence=llm.run_local_society(config,first,received_at=LATER)
        before=Provider()
        prefix,partial=llm.run_local_society(config,before,received_at=LATER,steps=4)
        after=Provider()
        actual,retained=llm.run_local_society(config,after,received_at=LATER,checkpoint=(prefix,partial))
        self.assertEqual(actual.to_dict(),expected.to_dict())
        self.assertEqual(retained,evidence)
        self.assertEqual(before.calls+after.calls,first.calls)
        self.assertEqual({**before.archives,**after.archives},first.archives)
        self.assertEqual(len(set(proposal_ids)),1)
        report=SocietyObserver().refresh(actual)
        replies=[m for m in report["frames"][5]["speech_acts"] if m["act"]=="accept"]
        self.assertEqual(len(replies),1)
        self.assertEqual(replies[0]["reference_record_id"],proposal_ids[0])
        records={r["record_id"]:r for r in actual.records}
        for row in retained["rounds"]:
            for trace in row["inference_traces"]:
                key=(trace["role"],trace["subject"],trace["tick"])
                if key not in first.archives:
                    self.assertNotIn("memory_recall",trace)
                    continue
                archive=first.archives[key]
                selection=trace["memory_recall"]
                self.assertEqual(selection["archive_hash"],content_hash(archive))
                self.assertEqual(selection["record_ids"],[r for i in archive["items"] for r in i["record_ids"]])
                self.assertTrue(all(records[r]["occurred_at"]<selection["older_than_tick"]
                    for r in selection["record_ids"]))
        incremental=memory.RecallIndex()
        incremental.refresh(prefix,partial["bodies"])
        incremental.refresh(actual,retained["bodies"])
        rebuilt=memory.RecallIndex()
        rebuilt.refresh(actual,retained["bodies"])
        query={"texts":["共享学习"],"related":["A"]}
        self.assertEqual(incremental.select("personal","B",6,budget,**query),
            rebuilt.select("personal","B",6,budget,**query))
        tiny,_=rebuilt.select("personal","B",6,{"max_items":1,"max_bytes":1},**query)
        self.assertGreater(tiny["candidate_count"],0)
        self.assertEqual(tiny["items"],[])
        outsider,_=rebuilt.select("personal","D",6,budget,**query)
        self.assertFalse(any("AB_PRIVATE_PROPOSAL" in json.dumps(i) for i in outsider["items"]))
        self.assertNotIn("AB_PRIVATE_PROPOSAL",json.dumps(report,ensure_ascii=False))
        print("AGENT_LONG_TERM_RECALL_JSON="+json.dumps({"actual_model_inference":False,
            "committed_rounds":8,"memory_window_ticks":1,
            "recalled_proposal_tick":1,"realized_reply_tick":5,"exact_resumed_evidence":True,
            "journal_hash":actual.content_hash,"observer_report_hash":report["report_hash"]},sort_keys=True),flush=True)


if __name__ == "__main__":
    unittest.main()
