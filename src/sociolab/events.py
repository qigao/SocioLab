"""Versioned external observations and their as-known revision history.

This module validates and selects analytical inputs. It does not own a
social world, infer relationships, or order simultaneous actions causally.
"""

from __future__ import annotations

from collections import ChainMap
from collections.abc import Mapping
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from weakref import finalize
import json
import math
import re
import sqlite3

from ._json import unique_object
from . import relation_blocks as blocks
from . import agent_organization_relations as organization_relations
from . import agent_joint_activities as joint_activities
from . import agent_organization_strategy as organization_strategy
from . import agent_organization_delegation as organization_delegation
from . import agent_organization_negotiation as organization_negotiation
from . import agent_environment as environment
from . import agent_collective_membership as collective_membership
from .annotation_schema import (
    ANNOTATION_FIELDS, CONTENT_FIELDS,
    validate_annotation_payload, validate_content_payload,
)

_SCHEMA = "sociolab.events.v1"
_FIELDS = frozenset({
    "schema", "dataset_id", "origin", "source_revision", "clock", "records",
})
_RECEIPT_FIELDS = frozenset({"ingest_seq", "recorded_at"})
_RECORD_FIELDS = frozenset({
    "record_id", "fact_id", "operation", "supersedes", "kind", "occurred_at",
    "valid_interval", "source", "payload", "ingest_seq", "recorded_at",
})
_SOURCE_FIELDS = frozenset({"system", "record_id", "revision", "evidence_ref"})
_ORIGINS = frozenset({"synthetic", "external_observation", "simulation_export"})
SPEECH_ACTS = frozenset({"statement", "proposal", "accept", "reject", "counterproposal", "conflict"})
RESPONSE_ACTS = frozenset({"accept", "reject", "counterproposal"})
_PAYLOAD_FIELDS = {
    "entity.observed": {"entity_id", "entity_type"},
    "identity.mapped": {"alias", "canonical"},
    "membership.observed": {"actor", "population", "status"},
    "membership.changed": {"actor", "population", "status"},
    "actor.attribute.observed": {"actor", "name", "value"},
    "activity.observed": {"activity", "status", "activity_type"},
    "institution.decision.observed": {"organizer", "action", "activity"},
    "society.context.observed": {"description"},
    environment.KIND: environment.FIELDS,
    "activity.opportunity.observed": {"activity", "organizer", "invited", "capacity",
        "resource_budget", "resource_per_attendee"},
    "participation.observed": {"actor", "activity", "role", "status"},
    "interaction.observed": {"actor", "target", "action", "topic"},
    "relation.observed": {"layer", "source", "target", "directed", "strength"},
    "relation.changed": {"layer", "source", "target", "directed", "strength"},
    blocks.KIND: {"layer", "actors", "rows"},
    "coverage.observed": {"population", "layer", "actors", "status"},
    "content.observed": CONTENT_FIELDS,
    "speech_act.observed": {"content_record_id", "act", "reply_to"},
    "collective.proposal.observed": {"proposer", "name", "charter", "invitees"},
    "collective.response.observed": {"proposal_record_id", "actor", "response", "reference_record_id"},
    "collective.motion.observed": {"proposal_record_id", "proposer", "electorate",
        "kind", "terms", "constitution_record_id", "approval_rule", "authority"},
    "collective.vote.observed": {"motion_record_id", "actor", "approve", "resource_units"},
    "collective.motion.executed": {"motion_record_id", "activity"},
    organization_strategy.ADVICE: organization_strategy.ADVICE_FIELDS,
    "annotation.recorded": ANNOTATION_FIELDS,
}
_UTC_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)"
)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _fields(value: object, expected: set[str] | frozenset[str], label: str) -> None:
    if type(value) is not dict or set(value) != expected:
        raise ValueError(f"{label} requires exactly its declared fields")


def _text(value: object, label: str) -> str:
    if type(value) is not str or not value or value.strip() != value:
        raise ValueError(f"{label} must be nonempty, trimmed text")
    return value


def _choice(value: object, choices: set[str] | frozenset[str], label: str) -> None:
    if type(value) is not str or value not in choices:
        raise ValueError(f"unsupported {label}")


def _canonical_json(value: object) -> str:
    try:
        result = json.dumps(value, sort_keys=True, ensure_ascii=False,
                            separators=(",", ":"), allow_nan=False)
        result.encode("utf-8")
    except (TypeError, ValueError, RecursionError, UnicodeError) as error:
        raise ValueError("event data must contain finite UTF-8 JSON values") from error
    return result


def _utc_time(value: object) -> int:
    if type(value) is not str or _UTC_PATTERN.fullmatch(value) is None:
        raise ValueError("UTC time requires an explicit Z/+00:00 timestamp with microsecond precision or less")
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("invalid UTC timestamp") from error
    delta = instant - _EPOCH
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def _validate_clock(clock: object) -> None:
    if type(clock) is not dict:
        raise ValueError("clock must be a declared UTC or ticks object")
    kind = clock.get("kind")
    if kind == "ticks":
        _fields(clock, {"kind", "run_id"}, "ticks clock")
        _text(clock["run_id"], "clock run_id")
    elif kind == "utc":
        _fields(clock, {"kind"}, "UTC clock")
    else:
        raise ValueError("unsupported event clock")


def parse_time(value: object, clock: dict[str, object]) -> int:
    """Return exact ticks or UTC microseconds; never round a source timestamp."""
    _validate_clock(clock)
    if clock["kind"] == "utc":
        return _utc_time(value)
    if type(value) is not int or value < 0:
        raise ValueError("tick time must be a nonnegative integer")
    return value


def _nonnegative_number(value: object, label: str) -> None:
    if type(value) not in (int, float):
        raise ValueError(f"{label} must be a finite nonnegative number")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite or value < 0:
        raise ValueError(f"{label} must be a finite nonnegative number")


def _validate_payload(kind: str, payload: object) -> None:
    _fields(payload, _PAYLOAD_FIELDS[kind], f"{kind} payload")
    match kind:
        case "entity.observed":
            _text(payload["entity_id"], "entity ID")
            _choice(payload["entity_type"], {"person", "activity"}, "entity type")
        case "identity.mapped":
            _text(payload["alias"], "alias ID")
            _text(payload["canonical"], "canonical ID")
        case "membership.observed" | "membership.changed":
            _text(payload["actor"], "membership actor")
            _text(payload["population"], "population")
            _choice(payload["status"], {"present", "absent"}, "membership status")
        case "actor.attribute.observed":
            _text(payload["actor"], "attribute actor")
            _text(payload["name"], "attribute name")
            value = payload["value"]
            if value is not None and type(value) not in (str, int, float, bool):
                raise ValueError("attribute value must be a primitive JSON value")
            if type(value) is float and not math.isfinite(value):
                raise ValueError("attribute value must be finite")
        case "activity.observed":
            _text(payload["activity"], "activity ID")
            _text(payload["activity_type"], "activity type")
            _choice(payload["status"], {"scheduled", "held", "cancelled"}, "activity status")
        case "society.context.observed":
            _text(payload["description"], "public society context")
        case "society.environment.observed":
            environment.validate_limits(payload["institution_limits"])
        case "institution.decision.observed":
            _text(payload["organizer"], "organizer ID")
            _choice(payload["action"], {"offer", "decline"}, "institutional action")
            if payload["action"] == "offer":
                _text(payload["activity"], "activity ID")
            elif payload["activity"] is not None:
                raise ValueError("declined institutional decision must not reference an activity")
        case "activity.opportunity.observed":
            _text(payload["activity"], "activity ID")
            _text(payload["organizer"], "organizer ID")
            invited=payload["invited"]
            if type(invited) is not list or not invited:
                raise ValueError("opportunity requires an ordered invitation list")
            for actor in invited:
                _text(actor,"invited actor")
            if len(set(invited))!=len(invited):
                raise ValueError("opportunity invitations must be distinct")
            capacity,budget,cost=(payload[k] for k in ("capacity","resource_budget","resource_per_attendee"))
            if (type(capacity) is not int or capacity<1 or
                    type(budget) is not int or budget<0 or type(cost) is not int or cost<1):
                raise ValueError("opportunity capacity and resource constraints must be explicit integers")
        case "participation.observed":
            _text(payload["actor"], "participation actor")
            _text(payload["activity"], "participation activity")
            _text(payload["role"], "participation role")
            _choice(payload["status"], {"attended", "absent"}, "attendance status")
        case "interaction.observed":
            _text(payload["actor"], "interaction actor")
            _text(payload["target"], "interaction target")
            _choice(payload["action"], {"utterance", "reply", "delivery", "cooperation", "conflict"}, "interaction action")
            if payload["topic"] is not None:
                _text(payload["topic"], "interaction topic")
        case "relation.observed" | "relation.changed":
            for field in ("layer", "source", "target"):
                _text(payload[field], f"relation {field}")
            if type(payload["directed"]) is not bool:
                raise ValueError("relation directed must be boolean")
            _nonnegative_number(payload["strength"], "relation strength")
        case "relation.block.observed":
            _text(payload["layer"], "relation block layer")
            actors = payload["actors"]
            if type(actors) is not list or not 2 <= len(actors) <= blocks.MAX_ACTORS:
                raise ValueError("relation block actor budget exceeded")
            for actor in actors:
                _text(actor, "relation block actor")
            if actors != sorted(set(actors)):
                raise ValueError("relation block actors must be sorted and unique")
            blocks.validate_rows(payload["rows"], len(actors))
        case "coverage.observed":
            _text(payload["population"], "coverage population")
            _text(payload["layer"], "coverage layer")
            _choice(payload["status"], {"complete", "partial", "unobserved"}, "coverage status")
            if type(payload["actors"]) is not list:
                raise ValueError("coverage actors must be a JSON array")
            for actor in payload["actors"]:
                _text(actor, "coverage actor")
            if len(set(payload["actors"])) != len(payload["actors"]):
                raise ValueError("coverage actor IDs must be unique")
        case "content.observed":
            validate_content_payload(payload)
        case "collective.proposal.observed":
            _text(payload["proposer"], "collective proposer")
            _text(payload["name"], "collective name")
            _text(payload["charter"], "collective charter")
            invited=payload["invitees"]
            if type(invited) is not list or not 1<=len(invited)<=7:
                raise ValueError("collective proposal requires one to seven invitees")
            for actor in invited:
                _text(actor, "collective invitee")
            if len(set(invited))!=len(invited) or payload["proposer"] in invited:
                raise ValueError("collective invitees must be distinct from the proposer")
        case "collective.motion.observed":
            for key in ("proposal_record_id","constitution_record_id"):
                _text(payload[key], "collective motion "+key)
            authority=payload["authority"]
            if authority is None:
                _text(payload["proposer"],"collective motion proposer")
            else:
                _fields(authority,{"mandate_record_id","decision_record_id"},"delegated negotiation authority")
                for key in authority:
                    _text(authority[key],"delegated negotiation "+key)
                if payload["proposer"] is not None or payload["kind"] not in organization_negotiation.ACTIONS:
                    raise ValueError("only typed negotiation actions can use delegated authority")
            _choice(payload["kind"],{"activity","constitution","agreement_offer","agreement_accept","agreement_end",*organization_relations.KINDS,*joint_activities.KINDS,organization_strategy.KIND,*organization_delegation.KINDS,*organization_negotiation.KINDS,*collective_membership.KINDS},"collective motion kind")
            _choice(payload["approval_rule"],{"unanimous","majority"},"collective approval rule")
            electorate=payload["electorate"]
            if type(electorate) is not list or not 2<=len(electorate)<=8:
                raise ValueError("collective motion requires a bounded electorate")
            for actor in electorate:
                _text(actor,"collective voter")
            if electorate!=sorted(set(electorate)) or (authority is None and payload["proposer"] not in electorate):
                raise ValueError("collective motion electorate must be distinct and include proposer")
            terms=payload["terms"]
            if payload["kind"]=="constitution":
                _fields(terms,{"charter","activity_rule"},"constitution terms")
                _text(terms["charter"],"collective charter")
                _choice(terms["activity_rule"],{"unanimous","majority"},"collective activity rule")
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("constitution amendment requires unanimous approval")
            elif payload["kind"] in collective_membership.KINDS:
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("membership motion requires unanimous authorization")
                collective_membership.validate_terms(payload["kind"],terms)
            elif payload["kind"] in organization_negotiation.KINDS:
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("negotiation mandate requires unanimous authorization")
                organization_negotiation.validate_terms(payload["kind"],terms)
            elif payload["kind"] in organization_delegation.KINDS:
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("organizational mandate requires unanimous authorization")
                organization_delegation.validate_terms(payload["kind"],terms)
            elif payload["kind"]==organization_strategy.KIND:
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("organization strategy requires unanimous authorization")
                organization_strategy.validate_terms(terms)
            elif payload["kind"] in joint_activities.KINDS:
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("joint activities require unanimous authorization")
                joint_activities.validate_terms(payload["kind"],terms)
            elif payload["kind"] in organization_relations.KINDS:
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("organization relations require unanimous authorization")
                organization_relations.validate_terms(payload["kind"],terms)
            elif payload["kind"] in {"agreement_offer","agreement_accept","agreement_end"}:
                if payload["approval_rule"]!="unanimous":
                    raise ValueError("organizational agreements require unanimous authorization")
                if payload["kind"]=="agreement_offer":
                    _fields(terms,{"counterparty","purpose","resource_units"},"agreement offer terms")
                    _text(terms["counterparty"],"agreement counterparty")
                    _text(terms["purpose"],"agreement purpose")
                    if type(terms["resource_units"]) is not int or not 0<=terms["resource_units"]<=1000000:
                        raise ValueError("invalid agreement resource units")
                else:
                    _fields(terms,{"offer_record_id"},"agreement authorization terms")
                    _text(terms["offer_record_id"],"agreement offer")
            else:
                _fields(terms,{"activity_type","capacity","resource_per_attendee","resource_budget"},"activity terms")
                _text(terms["activity_type"],"collective activity type")
                if (type(terms["capacity"]) is not int or not 1<=terms["capacity"]<=len(electorate)
                        or type(terms["resource_per_attendee"]) is not int or terms["resource_per_attendee"]<1
                        or type(terms["resource_budget"]) is not int or terms["resource_budget"]<0):
                    raise ValueError("invalid collective activity terms")
        case "collective.vote.observed":
            _text(payload["motion_record_id"],"collective motion")
            _text(payload["actor"],"collective voter")
            if (type(payload["approve"]) is not bool or type(payload["resource_units"]) is not int
                    or payload["resource_units"]<0 or (not payload["approve"] and payload["resource_units"]!=0)):
                raise ValueError("invalid collective approval or resource pledge")
        case "collective.strategy.advised":
            organization_strategy.validate_advice(payload)
        case "collective.motion.executed":
            _text(payload["motion_record_id"],"collective motion")
            _text(payload["activity"],"executed collective activity")
        case "collective.response.observed":
            _text(payload["proposal_record_id"], "collective proposal record")
            _text(payload["actor"], "collective responding actor")
            _choice(payload["response"], set(collective_membership.RESPONSE_ACTIONS), "collective response")
            if payload["reference_record_id"] is not None:
                _text(payload["reference_record_id"],"membership evidence reference")
            if (payload["response"] in {"accept","reject","apply"} and payload["reference_record_id"] is not None or
                    payload["response"] in {"cancel_application","accept_invitation","reject_invitation"} and payload["reference_record_id"] is None):
                raise ValueError("invalid collective response evidence reference")
        case "speech_act.observed":
            _text(payload["content_record_id"], "speech act content record")
            _choice(payload["act"], SPEECH_ACTS, "speech act")
            if payload["act"] in RESPONSE_ACTS:
                _text(payload["reply_to"], "prior proposal speech act")
            elif payload["reply_to"] is not None:
                raise ValueError("nonresponse speech act cannot reference a prior proposal")
        case "annotation.recorded":
            validate_annotation_payload(payload)


def _validate_record(record: object, clock: dict[str, object], *, raw: bool = False) -> None:
    expected = _RECORD_FIELDS - _RECEIPT_FIELDS if raw else _RECORD_FIELDS
    _fields(record, expected, "event record")
    for field in ("record_id", "fact_id"):
        _text(record[field], field)
    _choice(record["operation"], {"assert", "retract"}, "record operation")
    _choice(record["kind"], set(_PAYLOAD_FIELDS), "record kind")
    if record["supersedes"] is not None:
        _text(record["supersedes"], "supersedes")
    parse_time(record["occurred_at"], clock)
    interval = record["valid_interval"]
    if interval is not None:
        if type(interval) is not list or len(interval) != 2:
            raise ValueError("valid_interval must be null or [start,end]")
        start = parse_time(interval[0], clock)
        if interval[1] is not None and parse_time(interval[1], clock) <= start:
            raise ValueError("valid_interval end must be strictly after its start")
        if record["kind"] in {"content.observed", "annotation.recorded", "activity.opportunity.observed",
                "institution.decision.observed", "society.context.observed", environment.KIND, "speech_act.observed", "collective.proposal.observed",
                "collective.response.observed", "collective.motion.observed", "collective.vote.observed",
                "collective.motion.executed", organization_strategy.ADVICE, blocks.KIND}:
            raise ValueError(f"{record['kind']} requires an instantaneous record")
    _fields(record["source"], _SOURCE_FIELDS, "record source")
    for field in _SOURCE_FIELDS:
        _text(record["source"][field], f"source {field}")
    if not raw:
        if type(record["ingest_seq"]) is not int or record["ingest_seq"] < 1:
            raise ValueError("ingest_seq must be a positive integer")
        _utc_time(record["recorded_at"])
    if record["operation"] == "retract":
        if record["payload"] is not None or record["supersedes"] is None:
            raise ValueError("retraction requires a predecessor and null payload")
    else:
        _validate_payload(record["kind"], record["payload"])
        if record["kind"] in {"membership.observed", "coverage.observed"} and interval is None:
            raise ValueError(f"{record['kind']} requires a valid interval")
        if record["kind"] in {
            "entity.observed", "identity.mapped", "membership.changed",
            "relation.changed", "interaction.observed",
        } and interval is not None:
            raise ValueError(f"{record['kind']} requires an instantaneous record")
    _canonical_json(record)


def _fact_key(record: dict[str, object]) -> tuple[str, str]:
    return record["source"]["system"], record["fact_id"]


def _declare_entity(entities: dict[str, str], payload: dict) -> None:
    entity_id = payload["entity_id"]
    if entity_id in entities:
        raise ValueError("an entity ID requires one active declaration")
    entities[entity_id] = payload["entity_type"]


def _entity_state(active: tuple[dict[str, object], ...]) -> tuple[dict[str, str], dict[str, str]]:
    entities: dict[str, str] = {}
    direct: dict[str, str] = {}
    for record in active:
        payload = record["payload"]
        if record["kind"] == "entity.observed":
            _declare_entity(entities, payload)
        elif record["kind"] == "identity.mapped":
            alias = payload["alias"]
            if alias in direct:
                raise ValueError("an alias requires one active identity mapping")
            direct[alias] = payload["canonical"]
    for alias, canonical in direct.items():
        if alias not in entities or canonical not in entities:
            raise ValueError("identity mappings must reference known entities")
        if entities[alias] != entities[canonical]:
            raise ValueError("identity mappings must preserve entity type")
    resolved: dict[str, str] = {}
    for alias in direct:
        current = alias
        seen: set[str] = set()
        while current in direct:
            if current in seen:
                raise ValueError("identity mapping cycle")
            seen.add(current)
            current = direct[current]
        resolved[alias] = current
    return dict(sorted(entities.items())), dict(sorted(resolved.items()))


def _validate_historical_links(record: dict[str, object], records_by_id: dict[str, dict[str, object]], clock) -> None:
    """Bind to exact earlier assertions, including now-stale historical parents."""
    def target(record_id: str, kind: str) -> dict[str, object]:
        if record_id not in records_by_id:
            raise ValueError("annotation/content target must exist at an earlier receipt")
        parent = records_by_id[record_id]
        if parent["kind"] != kind or parent["operation"] != "assert":
            raise ValueError(f"annotation/content target must be an asserted {kind} record")
        return parent["payload"]

    payload = record["payload"]
    if record["kind"] == "content.observed":
        interaction = target(payload["interaction_record_id"], "interaction.observed")
        if interaction["action"] not in {"utterance", "reply"}:
            raise ValueError("content must target an utterance or reply interaction")
    elif record["kind"] in {"collective.motion.observed",organization_strategy.ADVICE}:
        prior_id=payload["proposal_record_id"]
        prior=target(prior_id,"collective.proposal.observed")
        if parse_time(records_by_id[prior_id]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock):
            raise ValueError("collective motion requires an earlier group proposal")
        # The current electorate is no longer restricted to the founding
        # roster. Known-person checks and collective replay enforce admission.
        constitution_id=payload["constitution_record_id"]
        if constitution_id!=prior_id:
            amendment=target(constitution_id,"collective.motion.observed")
            if (amendment["kind"]!="constitution" or amendment["proposal_record_id"]!=prior_id or
                    parse_time(records_by_id[constitution_id]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock)):
                raise ValueError("collective motion must reference a prior constitution of the same group")
        if record["kind"]=="collective.motion.observed" and payload["authority"] is not None:
            authority=payload["authority"]
            decision=target(authority["decision_record_id"],organization_strategy.ADVICE)
            grant=target(authority["mandate_record_id"],"collective.motion.observed")
            if (grant["kind"]!="negotiation_grant" or grant["proposal_record_id"]!=prior_id or
                    decision["proposal_record_id"]!=prior_id or decision["electorate"]!=payload["electorate"] or
                    decision["constitution_record_id"]!=constitution_id or decision["delegated_negotiation"]!={
                        "mandate_record_id":authority["mandate_record_id"],"kind":payload["kind"],"terms":payload["terms"]} or
                    records_by_id[authority["decision_record_id"]]["occurred_at"]!=record["occurred_at"] or
                    parse_time(records_by_id[authority["mandate_record_id"]]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock)):
                raise ValueError("delegated negotiation must bind exact same-tick decision and prior grant")
        if record["kind"]==organization_strategy.ADVICE or payload["kind"]==organization_strategy.KIND:
            advice_event=record["kind"]==organization_strategy.ADVICE
            terms=payload if advice_event else payload["terms"]
            at=parse_time(record["occurred_at"],clock)
            previous=terms["prior_strategy_record_id"]
            if previous is not None:
                previous_motion=target(previous,"collective.motion.observed")
                if (previous_motion["kind"]!=organization_strategy.KIND or
                        previous_motion["proposal_record_id"]!=prior_id or
                        parse_time(records_by_id[previous]["occurred_at"],clock)>=at):
                    raise ValueError("strategy reference requires an exact earlier motion of the same group")
            if advice_event and payload["delegated_activity"] is not None:
                key=payload["delegated_activity"]["mandate_record_id"]
                mandate=target(key,"collective.motion.observed")
                if (mandate["kind"]!="mandate_grant" or mandate["proposal_record_id"]!=prior_id or
                        parse_time(records_by_id[key]["occurred_at"],clock)>=at):
                    raise ValueError("delegated activity requires an exact earlier mandate of the same organization")
            if advice_event and payload["delegated_negotiation"] is not None:
                key=payload["delegated_negotiation"]["mandate_record_id"]
                mandate=target(key,"collective.motion.observed")
                if (mandate["kind"]!="negotiation_grant" or mandate["proposal_record_id"]!=prior_id or
                        parse_time(records_by_id[key]["occurred_at"],clock)>=at):
                    raise ValueError("delegated negotiation requires exact earlier grant of the same organization")
            if not advice_event and terms["advice_record_id"] is not None:
                key=terms["advice_record_id"]
                advice=target(key,organization_strategy.ADVICE)
                if (advice["proposal_record_id"]!=prior_id or
                        advice["constitution_record_id"]!=constitution_id or
                        advice["electorate"]!=payload["electorate"] or
                        advice["prior_strategy_record_id"]!=previous or
                        advice["recommendation"]!={k:terms[k] for k in organization_strategy.CONTENT_FIELDS} or
                        parse_time(records_by_id[key]["occurred_at"],clock)>=at):
                    raise ValueError("strategy motion must adopt exact earlier advice of the same group")
        elif payload["kind"] in collective_membership.KINDS:
            if payload["kind"]!="membership_invite":
                key=payload["terms"]["application_record_id"]
                application=target(key,"collective.response.observed")
                if (application["response"]!="apply" or application["proposal_record_id"]!=prior_id or
                        parse_time(records_by_id[key]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock)):
                    raise ValueError("membership motion requires an exact earlier application of the same group")
        elif payload["kind"] in organization_negotiation.KINDS:
            terms=payload["terms"]
            granting=payload["kind"]=="negotiation_grant"
            key=terms["strategy_record_id"] if granting else terms["mandate_record_id"]
            earlier=target(key,"collective.motion.observed")
            if (earlier["kind"]!=(organization_strategy.KIND if granting else "negotiation_grant") or
                    earlier["proposal_record_id"]!=prior_id or
                    parse_time(records_by_id[key]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock)):
                raise ValueError("negotiation mandate requires exact earlier strategy or grant")
            if granting:
                for peer in terms["counterparties"]:
                    target(peer,"collective.proposal.observed")
                    if peer==prior_id or parse_time(records_by_id[peer]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock):
                        raise ValueError("negotiation grant requires distinct earlier counterparties")
        elif payload["kind"] in organization_delegation.KINDS:
            terms=payload["terms"]
            granting=payload["kind"]=="mandate_grant"
            key=terms["strategy_record_id"] if granting else terms["mandate_record_id"]
            prior_motion=target(key,"collective.motion.observed")
            if (prior_motion["kind"]!=(organization_strategy.KIND if granting else "mandate_grant") or
                    prior_motion["proposal_record_id"]!=prior_id or
                    parse_time(records_by_id[key]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock)):
                raise ValueError("mandate requires an exact earlier strategy or mandate of the same organization")
        elif payload["kind"] in joint_activities.KINDS:
            kind=payload["kind"]
            terms=payload["terms"]
            at=parse_time(record["occurred_at"],clock)
            if kind=="joint_activity_offer":
                key=terms["relation_record_id"]
                relation=target(key,"collective.motion.observed")
                if relation["kind"] not in {"agreement_offer","alliance_offer"} or parse_time(records_by_id[key]["occurred_at"],clock)>=at:
                    raise ValueError("joint activity requires an exact earlier relation")
                parties={relation["proposal_record_id"],*([relation["terms"]["counterparty"]]
                    if relation["kind"]=="agreement_offer" else relation["terms"]["counterparties"])}
                if prior_id not in terms["allocations"] or not set(terms["allocations"])<=parties:
                    raise ValueError("joint activity allocation requires named relation parties")
                for party in terms["allocations"]:
                    target(party,"collective.proposal.observed")
            else:
                key=terms["offer_record_id"]
                offer=target(key,"collective.motion.observed")
                if (offer["kind"]!="joint_activity_offer" or parse_time(records_by_id[key]["occurred_at"],clock)>=at or
                        prior_id not in offer["terms"]["allocations"] or
                        kind!="joint_activity_withdraw" and prior_id==offer["proposal_record_id"]):
                    raise ValueError("joint activity authorization requires an exact earlier offer and named party")
        elif payload["kind"] in organization_relations.KINDS:
            kind=payload["kind"]
            terms=payload["terms"]
            at=parse_time(record["occurred_at"],clock)
            if kind in {"stance_declare","alliance_offer"}:
                peers=[terms["counterparty"]] if kind=="stance_declare" else terms["counterparties"]
                for other in peers:
                    target(other,"collective.proposal.observed")
                    if other==prior_id or parse_time(records_by_id[other]["occurred_at"],clock)>=at:
                        raise ValueError("organization relation requires distinct earlier counterparties")
            else:
                key=terms["declaration_record_id"] if kind=="stance_end" else terms["offer_record_id"]
                other=target(key,"collective.motion.observed")
                expected="stance_declare" if kind=="stance_end" else "alliance_offer"
                if other["kind"]!=expected or parse_time(records_by_id[key]["occurred_at"],clock)>=at:
                    raise ValueError("organization relation requires an exact earlier motion")
                if kind=="stance_end":
                    eligible={other["proposal_record_id"]}
                else:
                    eligible=set(other["terms"]["counterparties"])
                    if kind=="alliance_exit":
                        eligible.add(other["proposal_record_id"])
                if prior_id not in eligible:
                    raise ValueError("organization relation motion is not authorized for this organization")
        elif payload["kind"]=="agreement_offer":
            other=payload["terms"]["counterparty"]
            target(other,"collective.proposal.observed")
            if other==prior_id or parse_time(records_by_id[other]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock):
                raise ValueError("agreement requires a distinct earlier counterparty")
        elif payload["kind"] in {"agreement_accept","agreement_end"}:
            offer_id=payload["terms"]["offer_record_id"]
            offer=target(offer_id,"collective.motion.observed")
            if (offer["kind"]!="agreement_offer" or
                    parse_time(records_by_id[offer_id]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock)):
                raise ValueError("agreement authorization requires an earlier offer")
            if (payload["kind"]=="agreement_accept" and prior_id!=offer["terms"]["counterparty"] or
                    payload["kind"]=="agreement_end" and prior_id not in
                    (offer["proposal_record_id"],offer["terms"]["counterparty"])):
                raise ValueError("agreement motion is not authorized for the prior offer")
    elif record["kind"] in {"collective.vote.observed","collective.motion.executed"}:
        prior_id=payload["motion_record_id"]
        prior=target(prior_id,"collective.motion.observed")
        if parse_time(records_by_id[prior_id]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock):
            raise ValueError("collective vote or execution requires an earlier motion")
        if record["kind"]=="collective.vote.observed":
            if prior["authority"] is not None or payload["actor"] not in prior["electorate"]:
                raise ValueError("collective vote requires an eligible named member")
            if prior["kind"]!="activity" and payload["resource_units"]!=0:
                raise ValueError("constitution votes cannot pledge resources" if prior["kind"]=="constitution"
                    else "membership votes cannot pledge resources" if prior["kind"] in collective_membership.KINDS
                    else "negotiation mandate votes cannot pledge resources" if prior["kind"] in organization_negotiation.KINDS
                    else "mandate votes cannot pledge resources" if prior["kind"] in organization_delegation.KINDS
                    else "strategy votes cannot pledge resources" if prior["kind"]==organization_strategy.KIND
                    else "organization relation votes cannot pledge resources" if prior["kind"] in organization_relations.KINDS
                    else "joint activity votes cannot pledge resources" if prior["kind"] in joint_activities.KINDS
                    else "agreement votes cannot pledge resources")
        elif prior["kind"] not in {"activity","joint_activity_offer","mandate_grant"}:
            raise ValueError("only an activity motion can execute an institutional offer")
    elif record["kind"] == "collective.response.observed":
        prior_id=payload["proposal_record_id"]
        prior=target(prior_id,"collective.proposal.observed")
        if parse_time(records_by_id[prior_id]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock):
            raise ValueError("collective response requires a prior committed proposal")
        action=payload["response"]
        actor=payload["actor"]
        key=payload["reference_record_id"]
        if action in ("accept","reject") or action=="withdraw" and key is None:
            if actor not in {prior["proposer"],*prior["invitees"]}:
                raise ValueError("collective response requires a named participant")
        elif action!="apply":
            if key not in records_by_id or parse_time(records_by_id[key]["occurred_at"],clock)>=parse_time(record["occurred_at"],clock):
                raise ValueError("membership response requires exact earlier evidence")
            if action=="cancel_application":
                earlier=target(key,"collective.response.observed")
                valid=(earlier["proposal_record_id"]==prior_id and earlier["actor"]==actor and earlier["response"]=="apply")
            elif action in ("accept_invitation","reject_invitation"):
                earlier=target(key,"collective.motion.observed")
                valid=(earlier["proposal_record_id"]==prior_id and earlier["kind"]=="membership_invite"
                    and earlier["terms"]["candidate"]==actor)
            elif records_by_id[key]["kind"]=="collective.motion.observed":
                earlier=target(key,"collective.motion.observed")
                valid=(earlier["proposal_record_id"]==prior_id and earlier["kind"]=="membership_admit")
                if valid:
                    application=target(earlier["terms"]["application_record_id"],"collective.response.observed")
                    valid=application["actor"]==actor
            else:
                earlier=target(key,"collective.response.observed")
                valid=(earlier["proposal_record_id"]==prior_id and earlier["actor"]==actor
                    and earlier["response"]=="accept_invitation")
            if not valid:
                raise ValueError("membership response evidence does not authorize this person and organization")
    elif record["kind"] == "speech_act.observed":
        content_id = payload["content_record_id"]
        content = target(content_id, "content.observed")
        interaction_id = content["interaction_record_id"]
        interaction = target(interaction_id, "interaction.observed")
        at = parse_time(record["occurred_at"], clock)
        if any(parse_time(records_by_id[key]["occurred_at"], clock) != at
               for key in (content_id, interaction_id)):
            raise ValueError("speech act must bind content and interaction from its own occurrence")
        response = payload["act"] in RESPONSE_ACTS
        if interaction["action"] != ("reply" if response else "utterance"):
            raise ValueError("speech act must match its explicit utterance or reply action")
        if response:
            prior_id = payload["reply_to"]
            prior = target(prior_id, "speech_act.observed")
            if prior["act"] not in {"proposal", "counterproposal"} or parse_time(
                    records_by_id[prior_id]["occurred_at"], clock) >= at:
                raise ValueError("response must reference an earlier proposal or counterproposal")
            prior_content = target(prior["content_record_id"], "content.observed")
            prior_interaction = target(prior_content["interaction_record_id"], "interaction.observed")
            if (interaction["actor"] != prior_interaction["target"] or
                    interaction["target"] != prior_interaction["actor"] or
                    interaction["topic"] != prior_interaction["topic"]):
                raise ValueError("response must reverse the proposal endpoints and preserve its topic")
    elif record["kind"] == "annotation.recorded":
        content = target(payload["target_record_id"], "content.observed")
        if (payload["target_content_revision"] != content["content_revision"]
                or payload["target_content_hash"] != content["content_hash"]):
            raise ValueError("annotation must match the exact target content revision and hash")
        for span in payload["evidence"]:
            if span["end"] > content["length"][span["unit"]]:
                raise ValueError("evidence span exceeds the declared target content length")


def _validate_references(record: dict[str, object], entities: dict[str, str], identities: dict[str, str],
                         records_by_id: dict[str, dict[str, object]]) -> None:
    def entity(value: str, required: str) -> str:
        if value not in entities or entities[value] != required:
            raise ValueError(f"{record['kind']} requires a known {required}: {value}")
        return identities.get(value, value)

    kind, payload = record["kind"], record["payload"]
    if kind in {"membership.observed", "membership.changed", "actor.attribute.observed"}:
        entity(payload["actor"], "person")
    elif kind == "activity.observed":
        entity(payload["activity"], "activity")
    elif kind == "institution.decision.observed" and payload["action"] == "offer":
        entity(payload["activity"], "activity")
    elif kind == "collective.proposal.observed":
        proposer=entity(payload["proposer"],"person")
        invitees=[entity(a,"person") for a in payload["invitees"]]
        if proposer in invitees or len(set(invitees))!=len(invitees):
            raise ValueError("collective proposal duplicates an identity after resolution")
    elif kind in {"collective.motion.observed",organization_strategy.ADVICE}:
        resolved=[entity(a,"person") for a in payload["electorate"]]
        if len(set(resolved))!=len(resolved):
            raise ValueError("collective motion duplicates an identity after resolution")
        if kind=="collective.motion.observed" and payload["authority"] is None:
            entity(payload["proposer"],"person")
            if payload["kind"]=="membership_invite":
                entity(payload["terms"]["candidate"],"person")
    elif kind in {"collective.response.observed","collective.vote.observed"}:
        entity(payload["actor"],"person")
    elif kind == "collective.motion.executed":
        entity(payload["activity"],"activity")
    elif kind == "activity.opportunity.observed":
        entity(payload["activity"], "activity")
        invited=[entity(actor,"person") for actor in payload["invited"]]
        if len(set(invited))!=len(invited):
            raise ValueError("opportunity invitations duplicate an identity after resolution")
    elif kind == "participation.observed":
        entity(payload["actor"], "person")
        entity(payload["activity"], "activity")
    elif kind == "interaction.observed":
        if entity(payload["actor"], "person") == entity(payload["target"], "person"):
            raise ValueError("interaction becomes a self-tie after identity resolution")
    elif kind in {"relation.observed", "relation.changed"}:
        if entity(payload["source"], "person") == entity(payload["target"], "person"):
            raise ValueError("relation becomes a self-tie after identity resolution")
    elif kind == blocks.KIND:
        actors = [entity(actor, "person") for actor in payload["actors"]]
        if len(set(actors)) != len(actors):
            raise ValueError("relation block actors duplicate an identity after resolution")
    elif kind == "coverage.observed":
        actors = [entity(actor, "person") for actor in payload["actors"]]
        if len(set(actors)) != len(actors):
            raise ValueError("coverage actors duplicate an identity after resolution")
    elif kind == "annotation.recorded" and payload["subject"]["kind"] == "person":
        subject = entity(payload["subject"]["id"], "person")
        content = records_by_id[payload["target_record_id"]]["payload"]
        interaction = records_by_id[content["interaction_record_id"]]["payload"]
        # The historical speaker need not remain an active entity after their
        # interaction was withdrawn. Only the annotation's person subject is
        # an active entity reference; historical parent records are immutable.
        speaker = identities.get(interaction["actor"], interaction["actor"])
        if subject == speaker:
            raise ValueError("annotation person subject becomes a self-target after identity resolution")


def _accept_receipt(record, clock, expected_seq, previous_receipt, records_by_id,
                    latest, entities, identities):
    """Common admission rules for one accepted receipt, using its prior prefix."""
    _validate_record(record, clock)
    if record["ingest_seq"] != expected_seq:
        raise ValueError("receipt sequences must be contiguous and ordered from 1")
    receipt = _utc_time(record["recorded_at"])
    if previous_receipt is not None and receipt < previous_receipt:
        raise ValueError("receipt timestamps must be nondecreasing")
    previous_receipt = receipt
    record_id = record["record_id"]
    if record_id in records_by_id:
        raise ValueError("record IDs must be unique in the accepted journal")
    key = _fact_key(record)
    predecessor_id = record["supersedes"]
    if predecessor_id is None:
        if key in latest:
            raise ValueError("each source fact must have one revision root")
    else:
        if predecessor_id not in records_by_id:
            raise ValueError("revision predecessor must exist at an earlier receipt")
        predecessor = records_by_id[predecessor_id]
        if _fact_key(predecessor) != key or predecessor["kind"] != record["kind"]:
            raise ValueError("revision must preserve source system, fact and kind")
        if latest[key]["record_id"] != predecessor_id:
            raise ValueError("revision branch: supersedes must reference the current head")
    if record["operation"] == "assert":
        _validate_historical_links(record, records_by_id, clock)
    records_by_id[record_id] = record
    latest[key] = record
    if record["kind"] == "entity.observed" and predecessor_id is None:
        # Adding a previously undeclared entity cannot invalidate any admitted
        # reference or resolve an existing identity differently. Revisions and
        # identity changes still recheck all affected active references.
        _declare_entity(entities, record["payload"])
    elif record["kind"] in {"entity.observed", "identity.mapped"}:
        active = tuple(item for item in latest.values() if item["operation"] == "assert")
        entities, identities = _entity_state(active)
        for item in active:
            _validate_references(item, entities, identities, records_by_id)
    elif record["operation"] == "assert":
        _validate_references(record, entities, identities, records_by_id)
    return previous_receipt, entities, identities


def _validate_dataset(value: object):
    _fields(value, _FIELDS, "event dataset")
    if value["schema"] != _SCHEMA:
        raise ValueError("unsupported event dataset schema")
    _text(value["dataset_id"], "dataset_id")
    _text(value["source_revision"], "source_revision")
    _choice(value["origin"], _ORIGINS, "source origin")
    _validate_clock(value["clock"])
    if type(value["records"]) is not list:
        raise ValueError("records must be a JSON array")
    records_by_id: dict[str, dict[str, object]] = {}
    latest: dict[tuple[str, str], dict[str, object]] = {}
    entities: dict[str, str] = {}
    identities: dict[str, str] = {}
    previous_receipt: int | None = None
    for expected_seq, record in enumerate(value["records"], 1):
        previous_receipt, entities, identities = _accept_receipt(
            record, value["clock"], expected_seq, previous_receipt,
            records_by_id, latest, entities, identities)
    return previous_receipt, records_by_id, latest, entities, identities


def _close_receipt_file(db, directory):
    try:
        db.close()
    finally:
        directory.cleanup()


def _provenance_record(record):
    return {"record_id":record["record_id"],"fact_id":record["fact_id"],
        "source_system":record["source"]["system"],"operation":record["operation"],
        "supersedes":record["supersedes"],"kind":record["kind"],"ingest_seq":record["ingest_seq"]}


class _DiskReceiptFile:
    """Private derived append-only receipt storage, shared by immutable prefixes.

    The durable society store remains the authority. Historical snapshots
    restrict all reads to their admitted cutoff. Appending to an older
    snapshot copies only that exact prefix into a separate private file.
    """

    PAGE_SIZE = 64

    def __init__(self):
        directory = TemporaryDirectory(prefix="sociolab-journal-")
        self.path = Path(directory.name) / "receipts.sqlite3"
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._cleanup = finalize(self, _close_receipt_file, self._db, directory)
        self._lock = RLock()
        self._count = 0
        self._db.execute("PRAGMA cache_size=-2048")
        self._db.execute("PRAGMA temp_store=FILE")
        self._db.executescript("""
            CREATE TABLE receipts (
                seq INTEGER PRIMARY KEY,
                record_id TEXT NOT NULL UNIQUE,
                source_system TEXT NOT NULL,
                fact_id TEXT NOT NULL,
                tick INTEGER NOT NULL,
                kind TEXT NOT NULL,
                actor TEXT,
                target TEXT,
                link TEXT,
                digest TEXT,
                provenance TEXT NOT NULL,
                canonical TEXT NOT NULL
            );
            CREATE INDEX receipt_fact ON receipts(source_system,fact_id,seq);
            CREATE INDEX receipt_tick ON receipts(tick,seq);
            CREATE INDEX receipt_actor ON receipts(actor,tick,seq);
            CREATE INDEX receipt_target ON receipts(target,tick,seq);
            CREATE INDEX receipt_kind_tick ON receipts(kind,tick,seq);
            CREATE INDEX receipt_link ON receipts(link,kind,seq);
            CREATE INDEX receipt_digest ON receipts(kind,digest,seq);
        """)

    @staticmethod
    def encode(record):
        kind = record["kind"]
        payload = record["payload"]
        actor = payload.get("actor") if record["operation"] == "assert" and kind in (
            "actor.attribute.observed", "participation.observed", "interaction.observed") else None
        target = payload.get("target") if actor is not None and kind == "interaction.observed" else None
        link = digest = None
        if record["operation"] == "assert":
            if kind == "content.observed":
                link, digest = payload["interaction_record_id"], payload["content_hash"]
            elif kind == "speech_act.observed":
                link = payload["content_record_id"]
        return (record["ingest_seq"], record["record_id"], *_fact_key(record),
                record["occurred_at"], kind, actor, target, link, digest,
                _canonical_json(_provenance_record(record)), _canonical_json(record))

    def rows(self, after, cutoff):
        while after < cutoff:
            with self._lock:
                page = self._db.execute(
                    "SELECT seq,record_id,source_system,fact_id,tick,kind,actor,target,link,digest,provenance,canonical FROM receipts "
                    "WHERE seq>? AND seq<=? ORDER BY seq LIMIT ?",
                    (after, cutoff, self.PAGE_SIZE)).fetchall()
            if not page:
                raise ValueError("admitted receipt file is missing its committed prefix")
            yield from page
            after = page[-1][0]

    def one(self, sql, parameters):
        with self._lock:
            return self._db.execute(sql, parameters).fetchone()

    def query(self, sql, parameters):
        with self._lock:
            cursor = self._db.execute(sql, parameters)
        try:
            while True:
                with self._lock:
                    page = cursor.fetchmany(self.PAGE_SIZE)
                if not page:
                    break
                yield from page
        finally:
            with self._lock:
                cursor.close()

    def append(self, cutoff, rows, count):
        with self._lock:
            target = self
            if cutoff != self._count:
                target = _DiskReceiptFile()
                with target._db:
                    target._db.executemany("INSERT INTO receipts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                           self.rows(0, cutoff))
                target._count = cutoff
            with target._db:
                target._db.executemany("INSERT INTO receipts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            target._count = cutoff + count
            return target


class _ReceiptIndex(Mapping):
    """Read-only receipt-ID or latest-fact lookup at an immutable cutoff."""

    def __init__(self, backing, cutoff, *, facts=False):
        self._backing = backing
        self._cutoff = cutoff
        self._facts = facts

    def __getitem__(self, key):
        if self._facts:
            row = self._backing.one(
                "SELECT canonical FROM receipts WHERE source_system=? AND fact_id=? "
                "AND seq<=? ORDER BY seq DESC LIMIT 1", (*key, self._cutoff))
        else:
            row = self._backing.one(
                "SELECT canonical FROM receipts WHERE record_id=? AND seq<=?",
                (key, self._cutoff))
        if row is None:
            raise KeyError(key)
        return json.loads(row[0])

    def __iter__(self):
        if self._facts:
            yield from self._backing.query(
                "SELECT source_system,fact_id FROM receipts WHERE seq<=? "
                "GROUP BY source_system,fact_id ORDER BY MIN(seq)", (self._cutoff,))
        else:
            for key, in self._backing.query(
                    "SELECT record_id FROM receipts WHERE seq<=? ORDER BY seq", (self._cutoff,)):
                yield key

    def __len__(self):
        if not self._facts:
            return self._cutoff
        return self._backing.one(
            "SELECT COUNT(*) FROM (SELECT 1 FROM receipts WHERE seq<=? "
            "GROUP BY source_system,fact_id)", (self._cutoff,))[0]


@dataclass(frozen=True, init=False, eq=False)
class EventDataset:
    """Immutable journal with fresh public dictionaries on every read."""

    _canonical: str | None
    _dataset_id: str
    _origin: str
    _source_revision: str
    _clock_json: str

    def __init__(self, value: dict[str, object]):
        # Independently validate imported input. The tick-simulation path
        # retains disk rows, not caller-owned dictionaries or a full string.
        simulation = type(value) is dict and value.get("origin") == "simulation_export"
        admission = _validate_dataset(value)
        self._initialize_admitted(value, admission if simulation and
                                  value["clock"]["kind"] == "ticks" else None)

    def _initialize_admitted(self, value, admission=None):
        object.__setattr__(self, "_dataset_id", value["dataset_id"])
        object.__setattr__(self, "_origin", value["origin"])
        object.__setattr__(self, "_source_revision", value["source_revision"])
        object.__setattr__(self, "_clock_json", _canonical_json(value["clock"]))
        suffix = '],"schema":' + _canonical_json(value["schema"]) + \
            ',"source_revision":' + _canonical_json(value["source_revision"]) + '}'
        if admission is None:
            object.__setattr__(self, "_disk", None)
            self._set_canonical(_canonical_json(value), suffix, len(value["records"]), None, None)
            return
        # The sorted v1 canonical envelope and SHA-256 remain identical,
        # but neither the full string nor historical ID/fact maps are retained.
        header = {key: value[key] for key in ("clock", "dataset_id", "origin")}
        prefix_hash = sha256((_canonical_json(header)[:-1] + ',"records":[').encode("utf-8"))
        records_hash = sha256(b"[")
        backing = _DiskReceiptFile()
        def encoded_rows():
            for i, record in enumerate(value["records"]):
                row = backing.encode(record)
                encoded = (("," if i else "") + row[-1]).encode("utf-8")
                prefix_hash.update(encoded)
                records_hash.update(encoded)
                yield row
        backing.append(0, encoded_rows(), len(value["records"]))
        object.__setattr__(self, "_disk", backing)
        previous, _, _, entities, identities = admission
        self._set_canonical(None, suffix, len(value["records"]),
                            (previous, entities, identities), prefix_hash, records_hash)

    def _set_canonical(self, canonical, suffix, count, admission, prefix_hash, records_hash=None):
        if prefix_hash is None:
            digest = sha256(canonical.encode("utf-8"))
        else:
            digest = prefix_hash.copy()
            digest.update(suffix.encode("utf-8"))
        object.__setattr__(self, "_canonical", canonical)
        object.__setattr__(self, "_hash_suffix", suffix)
        object.__setattr__(self, "_receipt_count", count)
        object.__setattr__(self, "_admission", admission)
        object.__setattr__(self, "_prefix_hash", prefix_hash)
        object.__setattr__(self, "_records_hash_prefix", records_hash)
        object.__setattr__(self, "_content_hash", "sha256:" + digest.hexdigest())

    def __deepcopy__(self, memo):
        # Public reads are fresh dictionaries; the admitted state is never
        # mutated, including the retained SHA-256 context.
        return self

    def _header(self):
        return {"schema": _SCHEMA, "dataset_id": self.dataset_id,
                "origin": self.origin, "source_revision": self.source_revision,
                "clock": self.clock}

    def __eq__(self, other):
        if not isinstance(other, EventDataset):
            return NotImplemented
        return (self._receipt_count == other._receipt_count and
                self.content_hash == other.content_hash and self._extends(other))

    def __hash__(self):
        return hash(self.content_hash)

    def _extends(self, previous):
        """Compare exact canonical receipts, with a shared immutable-file fast path."""
        if self._receipt_count < previous._receipt_count or self._header() != previous._header():
            return False
        if self._disk is not None:
            if self._disk is previous._disk:
                return True
            if previous._disk is None:
                return False
            cutoff = previous._receipt_count
            return all(left[-1] == right[-1] for left, right in zip(
                self._disk.rows(0, cutoff), previous._disk.rows(0, cutoff), strict=True))
        if previous._disk is not None:
            return False
        prefix = previous._canonical[:-len(previous._hash_suffix)]
        return self._canonical.startswith(prefix) and (
            not previous._receipt_count or self._canonical[len(prefix)] in ",]")

    def _iter_receipt_range(self, after, cutoff):
        """Internal bounded receipt range on the admitted tick-simulation file."""
        if not 0 <= after <= cutoff <= self._receipt_count:
            raise ValueError("receipt range must identify an admitted prefix")
        for row in self._disk.rows(after, cutoff):
            yield json.loads(row[-1])

    def _receipt_prefix_hashes(self, cutoff):
        """Exact envelope and record-array hashes at an admitted disk cutoff."""
        if type(cutoff) is not int or not 0 <= cutoff <= self._receipt_count:
            raise ValueError("receipt cutoff must identify an admitted prefix")
        if cutoff == self._receipt_count:
            records_hash = self._records_hash_prefix.copy()
            records_hash.update(b"]")
            return self.content_hash, "sha256:" + records_hash.hexdigest()
        header = self._header()
        del header["schema"], header["source_revision"]
        envelope = sha256((_canonical_json(header)[:-1] + ',"records":[').encode("utf-8"))
        records_hash = sha256(b"[")
        for i, (raw,) in enumerate(self._disk.query(
                "SELECT canonical FROM receipts WHERE seq<=? ORDER BY seq",(cutoff,))):
            encoded = (("," if i else "") + raw).encode("utf-8")
            envelope.update(encoded)
            records_hash.update(encoded)
        envelope.update(self._hash_suffix.encode("utf-8"))
        records_hash.update(b"]")
        return "sha256:" + envelope.hexdigest(), "sha256:" + records_hash.hexdigest()

    def _iter_provenance(self, after, cutoff):
        """Page canonical receipt metadata without reading event payloads."""
        if not 0 <= after <= cutoff <= self._receipt_count:
            raise ValueError("provenance range must identify an admitted prefix")
        for raw, in self._disk.query(
                "SELECT provenance FROM receipts WHERE seq>? AND seq<=? ORDER BY seq",
                (after,cutoff)):
            yield raw

    def _effective_provenance(self, record_id, cutoff):
        row = self._disk.one("""
            SELECT r.provenance FROM receipts r WHERE r.record_id=? AND r.seq<=?
            AND NOT EXISTS (
                SELECT 1 FROM receipts later
                WHERE later.source_system=r.source_system AND later.fact_id=r.fact_id
                AND later.seq>r.seq AND later.seq<=?
            )""",(record_id,cutoff,cutoff))
        if row is None:
            return None
        record = json.loads(row[0])
        return record if record["operation"] == "assert" else None

    def _cutoff_at_tick(self, tick):
        return self._disk.one("SELECT COALESCE(MAX(seq),0) FROM receipts WHERE tick<=? AND seq<=?",
                              (tick, self._receipt_count))[0]

    def _iter_tick_receipts(self, start, end, cutoff):
        for raw, in self._disk.query(
                "SELECT canonical FROM receipts WHERE tick>=? AND tick<=? AND seq<=? ORDER BY seq",
                (start, end, cutoff)):
            yield json.loads(raw)

    def _iter_actor_receipts(self, actor, start, cutoff):
        for raw, in self._disk.query(
                "SELECT canonical FROM receipts WHERE (actor=? OR target=?) AND tick>=? "
                "AND seq<=? ORDER BY seq", (actor, actor, start, cutoff)):
            yield json.loads(raw)

    def _iter_message_contents(self,after,cutoff):
        for raw, in self._disk.query(
                "SELECT canonical FROM receipts WHERE kind='content.observed' "
                "AND digest IS NOT NULL AND seq>? AND seq<=? ORDER BY seq",(after,cutoff)):
            yield json.loads(raw)["payload"]

    def _message_body_count(self,cutoff):
        return self._disk.one("SELECT COUNT(DISTINCT digest) FROM receipts "
            "WHERE kind='content.observed' AND seq<=?",(cutoff,))[0]

    def _iter_speech_receipts(self,actor,start,cutoff,record_id=None):
        sql="""SELECT i.canonical,c.canonical,s.canonical FROM receipts s
            JOIN receipts c ON c.record_id=s.link AND c.kind='content.observed'
            JOIN receipts i ON i.record_id=c.link AND i.kind='interaction.observed'
            WHERE s.kind='speech_act.observed' AND s.seq<=? AND c.seq<=? AND i.seq<=?
            AND s.tick>=? AND (i.actor=? OR i.target=?)"""
        args=(cutoff,cutoff,cutoff,start,actor,actor)
        if record_id is not None:
            sql+=" AND s.record_id=?"
            args+= (record_id,)
        for row in self._disk.query(sql+" ORDER BY s.seq",args):
            yield [json.loads(raw) for raw in row]

    def _message_contacts(self,actor,cutoff):
        return {peer for peer, in self._disk.query("""
            SELECT DISTINCT CASE WHEN i.actor=? THEN i.target ELSE i.actor END
            FROM receipts s
            JOIN receipts c ON c.record_id=s.link AND c.kind='content.observed'
            JOIN receipts i ON i.record_id=c.link AND i.kind='interaction.observed'
            WHERE s.kind='speech_act.observed' AND s.seq<=? AND c.seq<=? AND i.seq<=?
            AND (i.actor=? OR i.target=?)""",(actor,cutoff,cutoff,cutoff,actor,actor))}

    def _iter_receipts_after(self, previous=None):
        """Decode an admitted prefix or suffix one canonical record at a time."""
        if self._disk is not None:
            if previous is not None and not self._extends(previous):
                raise ValueError("journal does not extend the exact committed prefix")
            cutoff = 0 if previous is None else previous._receipt_count
            yield from self._iter_receipt_range(cutoff, self._receipt_count)
            return
        if previous is None:
            # Canonical sorted v1 envelope: clock, dataset_id, origin,
            # records, schema, source_revision.
            header = self._header()
            del header["schema"], header["source_revision"]
            start = len(_canonical_json(header)) - 1 + len(',"records":[')
            count = 0
        else:
            if not self._extends(previous):
                raise ValueError("journal does not extend the exact committed prefix")
            count = previous._receipt_count
            start = len(previous._canonical) - len(previous._hash_suffix) + bool(count)
        decoder = json.JSONDecoder()
        for seq in range(count, self._receipt_count):
            if seq != count:
                start += 1
            row, start = decoder.raw_decode(self._canonical, start)
            yield row

    def _receipts_after(self, previous):
        """Decode only the exact appended canonical receipt suffix."""
        return list(self._iter_receipts_after(previous))

    def _extend_receipts(self, receipts):
        """Admit an already receipt-numbered simulation suffix atomically.

        The sole acceptance function also handles historical references,
        revisions and entity/identity changes. No trusted state is accepted
        from callers. Old journal objects remain independent of new branches.
        """
        if self._admission is None:
            raise ValueError("incremental receipt admission requires an admitted tick simulation journal")
        if not receipts:
            return self
        previous, old_entities, old_identities = self._admission
        by_id = ChainMap({}, _ReceiptIndex(self._disk, self._receipt_count))
        latest = ChainMap({}, _ReceiptIndex(self._disk, self._receipt_count, facts=True))
        entities, identities = dict(old_entities), dict(old_identities)
        clock = self.clock
        encoded = []
        for seq, supplied in enumerate(receipts, self._receipt_count + 1):
            record = deepcopy(supplied)
            previous, entities, identities = _accept_receipt(
                record, clock, seq, previous, by_id, latest, entities, identities)
            encoded.append(self._disk.encode(record))
        prefix_hash = self._prefix_hash.copy()
        records_hash = self._records_hash_prefix.copy()
        for i, row in enumerate(encoded):
            raw = (("," if self._receipt_count or i else "") + row[-1]).encode("utf-8")
            prefix_hash.update(raw)
            records_hash.update(raw)
        # Validate and hash the entire new batch before changing the backing
        # file. Existing snapshots have immutable receipt cutoffs.
        backing = self._disk.append(self._receipt_count, encoded, len(encoded))
        updated = object.__new__(EventDataset)
        for name in ("_dataset_id", "_origin", "_source_revision", "_clock_json"):
            object.__setattr__(updated, name, getattr(self, name))
        object.__setattr__(updated, "_disk", backing)
        updated._set_canonical(None, self._hash_suffix, self._receipt_count + len(encoded),
                               (previous, entities, identities), prefix_hash, records_hash)
        return updated

    @classmethod
    def from_mapping(cls, value: dict[str, object]) -> EventDataset:
        return cls(value)

    @property
    def dataset_id(self) -> str:
        return self._dataset_id

    @property
    def origin(self) -> str:
        return self._origin

    @property
    def source_revision(self) -> str:
        return self._source_revision

    @property
    def clock(self) -> dict[str, object]:
        return json.loads(self._clock_json)

    def _receipt_at(self, seq):
        if not 1 <= seq <= self._receipt_count:
            raise ValueError("receipt position must identify an admitted record")
        if self._disk is not None:
            row = self._disk.one("SELECT canonical FROM receipts WHERE seq=?", (seq,))
            return json.loads(row[0])
        return self.records[seq - 1]

    @property
    def records(self) -> tuple[dict[str, object], ...]:
        if self._disk is not None:
            return tuple(self._iter_receipts_after())
        return tuple(self.to_dict()["records"])

    def to_dict(self) -> dict[str, object]:
        if self._disk is not None:
            return {**self._header(), "records": list(self._iter_receipts_after())}
        return json.loads(self._canonical)

    @property
    def content_hash(self) -> str:
        return self._content_hash

    def as_known(self, knowledge_cutoff: int | None = None) -> tuple[dict[str, object], ...]:
        """Select effective assertions in an exact receipt prefix, not event time."""
        records = self.records
        cutoff = len(records) if knowledge_cutoff is None else knowledge_cutoff
        if type(cutoff) is not int or not 0 <= cutoff <= len(records):
            raise ValueError("knowledge cutoff must identify an existing receipt prefix")
        latest: dict[tuple[str, str], dict[str, object]] = {}
        for record in records[:cutoff]:
            latest[_fact_key(record)] = record
        return tuple(sorted(
            (record for record in latest.values() if record["operation"] == "assert"),
            key=lambda record: record["ingest_seq"],
        ))

    def entities_at(self, knowledge_cutoff: int | None = None) -> dict[str, str]:
        return _entity_state(self.as_known(knowledge_cutoff))[0]

    def identity_map_at(self, knowledge_cutoff: int | None = None) -> dict[str, str]:
        return _entity_state(self.as_known(knowledge_cutoff))[1]


def load_event_dataset(path: str | Path) -> EventDataset:
    with Path(path).open("r", encoding="utf-8") as handle:
        return EventDataset.from_mapping(json.load(handle, object_pairs_hook=unique_object))


def _source_content(record: dict[str, object]) -> str:
    return _canonical_json({key: value for key, value in record.items() if key not in _RECEIPT_FIELDS})


def ingest_records(dataset: EventDataset, raw_records: list[dict[str, object]], *,
                   received_at: str | None = None) -> EventDataset:
    """Append valid observations with importer receipts; identical IDs are idempotent."""
    if not isinstance(dataset, EventDataset):
        raise ValueError("ingestion requires an EventDataset")
    if type(raw_records) is not list:
        raise ValueError("raw records must be a JSON array")
    if received_at is None:
        received_at = datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    _utc_time(received_at)
    incremental = dataset._admission is not None
    if incremental:
        known = ChainMap({}, _ReceiptIndex(dataset._disk, dataset._receipt_count))
    else:
        value = dataset.to_dict()
        known = {record["record_id"]: record for record in value["records"]}
    clock = dataset.clock
    tail = []
    for raw in raw_records:
        _validate_record(raw, clock, raw=True)
        content = _source_content(raw)
        record_id = raw["record_id"]
        if record_id in known:
            if _source_content(known[record_id]) != content:
                raise ValueError("record ID reused with different source content")
            continue
        record = json.loads(content)
        record["ingest_seq"] = dataset._receipt_count + len(tail) + 1
        record["recorded_at"] = received_at
        tail.append(record)
        known[record_id] = record
    if not tail:
        return dataset
    if incremental:
        return dataset._extend_receipts(tail)
    value["records"].extend(tail)
    return EventDataset.from_mapping(value)


class _FixedRosterJournal:
    """Private append admission for an already validated synthetic journal.

    The existing observation owner retains this object; it is never restored
    directly from caller-supplied indexes. The public importer and complete
    journal validator remain the independent general-purpose path.
    """

    def __init__(self, dataset: EventDataset, kinds):
        if not isinstance(dataset, EventDataset) or dataset.origin != "synthetic":
            raise ValueError("incremental admission requires an admitted synthetic journal")
        self.dataset = dataset
        self._value = dataset.to_dict()
        self._kinds = frozenset(kinds)
        if not self._kinds <= {"membership.observed", "coverage.observed",
                               blocks.KIND, "relation.observed", "actor.attribute.observed"}:
            raise ValueError("incremental admission requires a fixed-roster observation profile")
        self._by_id = {}
        self._latest = {}
        self._entities = {}
        self._previous = None
        sealed = False
        for record in self._value["records"]:
            kind = record["kind"]
            if kind == "entity.observed":
                if sealed or record["operation"] != "assert" or record["supersedes"] is not None or (
                        record["payload"]["entity_type"] != "person"):
                    raise ValueError("incremental admission requires immutable initial person declarations")
                actor = record["payload"]["entity_id"]
                if actor in self._entities:
                    raise ValueError("duplicate initial person declaration")
                self._entities[actor] = "person"
            else:
                sealed = True
                if kind not in self._kinds:
                    raise ValueError("unsupported record kind for incremental admission")
            self._by_id[record["record_id"]] = record
            self._latest[_fact_key(record)] = record
            self._previous = _utc_time(record["recorded_at"])
        if not self._entities:
            raise ValueError("incremental admission requires an initial person roster")

    def append(self, raw_records, *, received_at):
        """Admit only the new tail; stage all changes until the entire batch passes."""
        if type(raw_records) is not list:
            raise ValueError("raw records must be a JSON array")
        _utc_time(received_at)
        # ChainMap stages only new IDs and changed fact heads, not copies of
        # the historical dictionaries. The sealed roster cannot change.
        by_id = ChainMap({}, self._by_id)
        latest = ChainMap({}, self._latest)
        previous = self._previous
        tail = []
        clock = self._value["clock"]
        count = len(self._value["records"])
        for raw in raw_records:
            _validate_record(raw, clock, raw=True)
            content = _source_content(raw)
            prior = by_id.get(raw["record_id"])
            if prior is not None:
                if _source_content(prior) != content:
                    raise ValueError("record ID reused with different source content")
                continue
            if raw["kind"] not in self._kinds:
                raise ValueError("incremental admission requires an immutable roster and supported observation kind")
            record = json.loads(content)
            record["ingest_seq"] = count + len(tail) + 1
            record["recorded_at"] = received_at
            previous, _, _ = _accept_receipt(record, clock, record["ingest_seq"], previous,
                by_id, latest, self._entities, {})
            tail.append(record)
        if not tail:
            return self.dataset
        # The complete prefix is already validated and immutable. New
        # records just passed the same acceptance rules. Serialize the same
        # canonical envelope without repeating its historical validation.
        value = {**self._value, "records": self._value["records"] + tail}
        updated = object.__new__(EventDataset)
        updated._initialize_admitted(value)
        self._by_id.update(by_id.maps[0])
        self._latest.update(latest.maps[0])
        self._previous = previous
        self._value = value
        self.dataset = updated
        return updated
