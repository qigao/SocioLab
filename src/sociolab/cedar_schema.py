"""Inspect the locked CEDAR JSON release and freeze a topic-grouped source split.

All actual schema discoveries are aggregate and allowlisted. No speaker names,
utterance text, topic text, match paths or arbitrary keys are exported.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import unicodedata
from zipfile import ZipFile, BadZipFile

from ._json import unique_object
from .cedar_inventory import (_metadata, _fingerprint, _member_path, _read_member,
    UPSTREAM, REVISION, MAX_MEMBERS, MAX_EXPANDED_BYTES)
from .semantic_llm import _digest

LOCKED_SHA256 = "sha256:c7f903292feec69b1aba98ae96843881708c94700f6d36b039ff685dd2a3abdd"
LOCKED_BLOB = "711ca03fcbb6dfab20806b9eb4c643603f0ecd25"
LOCKED_BYTES = 21326349
LOCKED_MATCH_COUNT = 600
MAX_DEPTH = 24
MAX_NODES = 12_000_000
MAX_PATHS = 4096
SPLIT_SEED = "cedar-topic-group-v1:20261128"

# Fixed vocabulary only: includes documented paper concepts and explicitly
# anticipated structural spellings. The native counts, not this list, say
# which fields actually exist in the release.
KEYS = frozenset("""
topic debate result claim claims stance stances evidence evidences
rhetoric rhetorics rhetorical rhetorical_figures rhetoric_type figure figures
modal modals modal_word modal_words modality
role roles speaker speakers speaker_id debater debaters debater_role
text content sentence sentences statement statements utterance utterances speech speeches
dialogue turn turns segment segments
time times timestamp timestamps start end start_time end_time duration
label labels annotation annotations type category
id index order side pro con proposition opposition positive negative neutral
winner score scores winning_side name title video url audio
正方 反方 主持人 论点 立场 论据 证据 语句 发言 文本 内容 时间 开始 结束
""".split())
ROLE_KEYS = frozenset(["A"+str(i) for i in range(1,5)] +
    ["B"+str(i) for i in range(1,5)] + ["Host", "host", "Moderator", "moderator"])
STANCE_KEYS = frozenset(("stance","stances","立场"))
TEXT_KEYS = frozenset(("text","content","sentence","statement","utterance","speech","语句","发言","文本","内容"))


def _reject_constant(_):
    raise ValueError("nonfinite JSON constant")


def load_locked_cedar(archive_path, metadata):
    """Read the exact previously verified JSON release, never extract it."""
    binding = _metadata(metadata)
    if binding["blob_sha1"] != LOCKED_BLOB or binding["byte_count"] != LOCKED_BYTES:
        raise ValueError("CEDAR metadata differs from locked native release")
    path = Path(archive_path)
    digest = _fingerprint(path,binding)
    if digest != LOCKED_SHA256:
        raise ValueError("CEDAR SHA-256 differs from locked native release")
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if not 0 < len(entries) <= MAX_MEMBERS or sum(e.file_size for e in entries) > MAX_EXPANDED_BYTES:
            raise ValueError("CEDAR archive exceeds declared budget")
        seen, members = set(), []
        for info in entries:
            member = _member_path(info)
            name = str(member)
            if name in seen:
                raise ValueError("duplicate normalized archive member")
            seen.add(name)
            if info.is_dir():
                if info.file_size:
                    raise ValueError("directory member has content")
            else:
                if member.suffix.lower() != ".json":
                    raise ValueError("locked CEDAR release must contain one JSON member")
                members.append(info)
        if len(members) != 1:
            raise ValueError("locked CEDAR release must contain one JSON member")
        data = _read_member(archive,members[0],True)
    member_hash = "sha256:"+sha256(data).hexdigest()
    records = json.loads(data.decode("utf-8-sig",errors="strict"),
        object_pairs_hook=unique_object,parse_constant=_reject_constant)
    if type(records) is not list or len(records) != LOCKED_MATCH_COUNT:
        raise ValueError("locked CEDAR match count mismatch")
    return records, {"repository":UPSTREAM,"revision":REVISION,"archive_sha256":digest,
        "blob_sha1":LOCKED_BLOB,"archive_byte_count":LOCKED_BYTES,"json_member_sha256":member_hash,
        "json_member_byte_count":len(data)}


def _kind(value):
    return {dict:"object",list:"array",str:"string",int:"integer",float:"number",
        bool:"boolean",type(None):"null"}[type(value)]


def _category(key):
    if key in ROLE_KEYS:
        return key
    normalized = key.lower()
    return normalized if normalized in KEYS else "<other-key>"


def _stance_representation(value):
    if type(value) is int and value in (-1,0,1):
        return "integer:"+str(value)
    if type(value) is str and value in ("-1","0","1"):
        return "string:"+value
    if type(value) is str and value in ("pro","con","neutral","Pro","Con","Neutral","正方","反方","无明确立场","中立"):
        # These are representation counts, not an approved mapping.
        return "named:"+value
    return "other:"+_kind(value)


def _shape(records):
    counts = defaultdict(Counter)
    role_keys, role_values, stances, candidates = Counter(),Counter(),Counter(),Counter()
    stance_paths, candidate_paths = defaultdict(Counter),Counter()
    nodes = 0
    for match in records:
        if type(match) is not dict or not {"topic","debate","result"} <= match.keys():
            raise ValueError("match lacks required top-level source fields")
        stack = [(("$match",),match)]
        while stack:
            path,value = stack.pop()
            nodes += 1
            if nodes > MAX_NODES or len(path) > MAX_DEPTH:
                raise ValueError("nested schema exceeds traversal budget")
            stats = counts[path]
            stats[_kind(value)] += 1
            if len(counts) > MAX_PATHS:
                raise ValueError("nested schema exceeds path budget")
            if type(value) is dict:
                text_fields,stance_fields = [],[]
                for key,child in value.items():
                    category = _category(key)
                    if key in ROLE_KEYS:
                        role_keys[key] += 1
                    if category in ("role","speaker","speaker_id","debater","debater_role"):
                        if type(child) is str and child in ROLE_KEYS:
                            role_values[child] += 1
                        else:
                            role_values["other:"+_kind(child)] += 1
                    if category in STANCE_KEYS:
                        representation = _stance_representation(child)
                        stances[representation] += 1
                        stance_paths[path+(category,)][representation] += 1
                        stance_fields.append(child)
                    if category in TEXT_KEYS and type(child) is str and child.strip():
                        text_fields.append(child)
                    stack.append((path+(category,),child))
                if stance_fields:
                    candidates["objects_with_stance_field"] += 1
                    if len(stance_fields)==1 and len(text_fields)==1:
                        candidates["objects_with_one_stance_and_one_nonblank_text"] += 1
                        if _stance_representation(stance_fields[0]).startswith(("integer:","string:")):
                            candidates["objects_with_numeric_stance_and_one_nonblank_text"] += 1
                            candidate_paths[path] += 1
            elif type(value) is list:
                stats["array_items"] += len(value)
                if not value:
                    stats["empty_arrays"] += 1
                stack.extend((path+("[]",),child) for child in value)
            elif type(value) is str:
                stats["codepoints"] += len(value)
                if not value.strip():
                    stats["blank_strings"] += 1
    return {"visited_nodes":nodes,"paths":[{"path":list(path),"counts":dict(sorted(counter.items()))}
        for path,counter in sorted(counts.items())],
        "documented_role_key_counts":dict(sorted(role_keys.items())),
        "role_field_representation_counts":dict(sorted(role_values.items())),
        "stance_field_representation_counts":dict(sorted(stances.items())),
        "potential_stance_object_counts":dict(sorted(candidates.items())),
        "stance_field_paths":[{"path":list(path),"representations":dict(sorted(counter.items()))}
            for path,counter in sorted(stance_paths.items())],
        "numeric_stance_text_candidate_paths":[{"path":list(path),"objects":count}
            for path,count in sorted(candidate_paths.items())],
        "unknown_key_policy":"COLLAPSED_NO_RAW_KEYS",
        "measurement_status":"STRUCTURAL_COUNTS_NOT_ANNOTATION_MAPPING"}


def _topic_key(topic):
    if type(topic) is not str or not topic.strip():
        raise ValueError("topic partition requires nonblank string topics")
    normalized = " ".join(unicodedata.normalize("NFKC",topic).split())
    if not normalized:
        raise ValueError("topic normalization produced blank topic")
    return normalized


def _stance_text_hashes(value):
    """Exact text overlap for potential numeric stance objects only."""
    stack = [value]
    while stack:
        value = stack.pop()
        if type(value) is dict:
            stance = [child for key,child in value.items() if _category(key) in STANCE_KEYS]
            texts = [child for key,child in value.items() if _category(key) in TEXT_KEYS
                and type(child) is str and child.strip()]
            if len(stance)==len(texts)==1 and _stance_representation(stance[0]).startswith(("integer:","string:")):
                yield _digest(texts[0])
            stack.extend(value.values())
        elif type(value) is list:
            stack.extend(value)


def freeze_topic_groups(records):
    """Deterministic holdout by normalized topic, not by individual utterance.

    Return aggregate split evidence only; actual membership can be rebuilt
    from the locked source and the frozen seed. No near-duplicate guarantee.
    """
    groups = defaultdict(list)
    raw_topics = set()
    for index,match in enumerate(records):
        if type(match) is not dict or "topic" not in match:
            raise ValueError("topic partition requires match objects")
        topic = match["topic"]
        normalized = _topic_key(topic)
        raw_topics.add(topic)
        groups[normalized].append(index)
    if len(groups)<2:
        raise ValueError("topic holdout needs at least two groups")
    ordered = sorted(groups,key=lambda topic: (_digest([SPLIT_SEED,topic]),topic))
    n_test = max(1,(len(ordered)+4)//5)
    test = set(ordered[:n_test])
    assignments = [{"match_index":i,"topic_group_hash":_digest(topic),
        "partition":"test" if topic in test else "development"}
        for topic in groups for i in groups[topic]]
    assignments.sort(key=lambda row:row["match_index"])
    # Detect byte-equivalent decoded debate objects across the split. This
    # does not certify near-duplicate transcripts or semantic topic families.
    debate_parts = defaultdict(set)
    text_parts = defaultdict(set)
    for assignment in assignments:
        match = records[assignment["match_index"]]
        if "debate" not in match:
            raise ValueError("missing debate field")
        debate_parts[_digest(match["debate"])].add(assignment["partition"])
        for fingerprint in _stance_text_hashes(match["debate"]):
            text_parts[fingerprint].add(assignment["partition"])
    return {"schema":"sociolab.cedar-topic-partition-audit.v1","seed":SPLIT_SEED,
        "normalization":"NFKC_AND_COLLAPSED_WHITESPACE_EXACT_GROUPS",
        "raw_topic_count":len(raw_topics),"normalized_topic_group_count":len(groups),
        "partition_counts":{"development":{"topic_groups":len(groups)-n_test,
            "matches":sum(len(groups[t]) for t in groups if t not in test)},
            "test":{"topic_groups":n_test,"matches":sum(len(groups[t]) for t in test)}},
        "normalized_topic_overlap_count":0,
        "exact_decoded_debate_cross_partition_duplicate_count":sum(len(parts)>1 for parts in debate_parts.values()),
        "potential_numeric_stance_distinct_text_count":len(text_parts),
        "potential_numeric_stance_exact_text_cross_partition_overlap_count":sum(
            len(parts)>1 for parts in text_parts.values()),
        "assignment_hash":_digest(assignments),
        "split_scope":"TOPIC_GROUP_HOLDOUT_NOT_VERIFIED_SEMANTIC_FAMILIES",
        "pretraining_contamination_excluded":False,
        "raw_assignments_exported":False}


def audit_cedar_schema(archive_path,metadata):
    records,source = load_locked_cedar(archive_path,metadata)
    shape = _shape(records)
    topic_types = Counter(_kind(match["topic"]) for match in records)
    eligible = all(type(match["topic"]) is str and match["topic"].strip() for match in records)
    partition = freeze_topic_groups(records) if eligible else None
    result = {"schema":"sociolab.cedar-nested-schema-audit.v1","source":source,
        "match_count":len(records),"topic_types":dict(sorted(topic_types.items())),
        "nested_structure":shape,"topic_partition":partition,
        "partition_status":"TOPIC_GROUPS_FROZEN" if partition is not None else "TOPIC_SCHEMA_NOT_ELIGIBLE",
        "semantic_reference_qualified":False,"longitudinal_outcomes_qualified":False,
        "raw_records_exported":False,"graph_mutated":False}
    result["result_hash"] = _digest(result)
    return result


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("metadata")
    args = parser.parse_args()
    try:
        with Path(args.metadata).open("r",encoding="utf-8") as stream:
            metadata = json.load(stream,object_pairs_hook=unique_object)
        report = audit_cedar_schema(args.archive,metadata)
    except (ValueError,OSError,BadZipFile,RuntimeError,NotImplementedError,RecursionError) as error:
        parser.exit(2,"CEDAR nested audit rejected: "+type(error).__name__+"\n")
    print("CEDAR_NESTED_SCHEMA_JSON="+json.dumps(report,ensure_ascii=False,sort_keys=True))


if __name__ == "__main__":
    main()
