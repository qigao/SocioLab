"""Bounded local CEDAR release inventory; no semantic labels or participant exports.

The release is retrieved separately from its pinned upstream commit. This
stage intentionally inventories formats before choosing a corpus decoder.
"""
from collections import Counter
from hashlib import sha1, sha256
from pathlib import Path, PurePosixPath
import json
import stat
from zipfile import ZipFile, BadZipFile

from ._json import unique_object
from .semantic_llm import _digest

UPSTREAM = "VelikayaScarlet/CEDAR"
REVISION = "cb46d01672c9f1fd203eca6ee57bca4f4bc9fbb7"
ARCHIVE_NAME = "CEDAR.zip"
MAX_ARCHIVE_BYTES = 104_857_600
MAX_EXPANDED_BYTES = 536_870_912
MAX_MEMBER_BYTES = 134_217_728
MAX_MEMBERS = 10000
CHUNK = 1_048_576
FORMATS = {".json": "json", ".jsonl": "jsonl", ".txt": "text", ".csv": "csv",
    ".tsv": "tsv", ".xlsx": "xlsx", ".xls": "xls", ".xml": "xml",
    ".wav": "audio", ".mp3": "audio", ".flac": "audio", ".m4a": "audio",
    ".mp4": "video", ".zip": "nested_archive", ".gz": "nested_archive",
    ".pdf": "pdf", ".md": "markdown", ".docx": "docx"}
# Only known structural categories are exported, never arbitrary field names
# or values from actual participant records.
FIELDS = ("topic", "stance", "claim", "evidence", "role", "speaker", "text",
    "utterance", "timestamp", "start", "end", "result", "winner", "dialogue",
    "debate", "segments", "label", "labels", "content")


def _metadata(meta):
    """Validate GitHub contents metadata for the exact declared release file."""
    if (type(meta) is not dict or meta.get("name") != ARCHIVE_NAME or
            meta.get("path") != ARCHIVE_NAME or meta.get("type") != "file" or
            type(meta.get("size")) is not int or not 0 < meta["size"] <= MAX_ARCHIVE_BYTES):
        raise ValueError("invalid bounded upstream archive metadata")
    digest = meta.get("sha")
    if (type(digest) is not str or len(digest) != 40 or
            any(c not in "0123456789abcdef" for c in digest)):
        raise ValueError("invalid Git blob fingerprint")
    url = ("https://raw.githubusercontent.com/" + UPSTREAM + "/" + REVISION + "/" + ARCHIVE_NAME)
    # GitHub may spell the pinned raw endpoint with a redirect; use only
    # the independently declared raw URL, not a metadata-provided location.
    return {"blob_sha1": digest, "byte_count": meta["size"], "pinned_url": url}


def _fingerprint(path, binding):
    if path.stat().st_size != binding["byte_count"]:
        raise ValueError("archive byte count differs from upstream metadata")
    git = sha1(b"blob " + str(binding["byte_count"]).encode("ascii") + b"\0",
        usedforsecurity=False)
    strong = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            git.update(chunk)
            strong.update(chunk)
    if git.hexdigest() != binding["blob_sha1"]:
        raise ValueError("download does not match declared Git blob")
    return "sha256:" + strong.hexdigest()


def _member_path(info):
    name = info.filename
    path = PurePosixPath(name)
    # Inspect only regular ZIP entries; no extraction, links or path traversal.
    if (not name or "\\" in name or "\0" in info.orig_filename or name.startswith("/") or
            any(p in ("", ".", "..") or ":" in p for p in name.rstrip("/").split("/"))):
        raise ValueError("unsafe archive member path")
    kind = stat.S_IFMT(info.external_attr >> 16)
    if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError("unsupported archive member type")
    if info.flag_bits & 1:
        raise ValueError("encrypted archive members unsupported")
    if info.file_size < 0 or info.file_size > MAX_MEMBER_BYTES:
        raise ValueError("archive member exceeds byte budget")
    return path


def _read_member(archive, info, retain):
    size = 0
    data = bytearray() if retain else None
    with archive.open(info, "r") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            size += len(chunk)
            if size > info.file_size or size > MAX_MEMBER_BYTES:
                raise ValueError("archive member exceeds declared size")
            if data is not None:
                data.extend(chunk)
    if size != info.file_size:
        raise ValueError("archive member size mismatch")
    return data


def _json_shape(value, stats):
    """Aggregate only root shape and presence of a small fixed field vocabulary."""
    if type(value) is list:
        stats["array_roots"] += 1
        rows = value
    elif type(value) is dict:
        stats["object_roots"] += 1
        rows = [value]
    else:
        stats["scalar_roots"] += 1
        return
    stats["root_rows"] += len(rows)
    for row in rows:
        if type(row) is dict:
            stats["object_rows"] += 1
            for field in FIELDS:
                if field in row:
                    stats["known_field_presence"][field] += 1
        else:
            stats["nonobject_rows"] += 1


def inspect_cedar_release(archive_path, contents_metadata):
    """Verify the exact downloaded blob and report privacy-minimized inventory."""
    binding = _metadata(contents_metadata)
    path = Path(archive_path)
    digest = _fingerprint(path, binding)
    formats, compressed, expanded = Counter(), Counter(), Counter()
    stats = {"array_roots": 0, "object_roots": 0, "scalar_roots": 0,
        "root_rows": 0, "object_rows": 0, "nonobject_rows": 0,
        "known_field_presence": Counter(), "unparsed_json_members": 0}
    seen = set()
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if not 0 < len(entries) <= MAX_MEMBERS:
            raise ValueError("archive entry count outside declared budget")
        if sum(e.file_size for e in entries) > MAX_EXPANDED_BYTES:
            raise ValueError("archive expanded bytes exceed budget")
        for info in entries:
            member = _member_path(info)
            key = str(member)
            if key in seen:
                raise ValueError("duplicate normalized archive member")
            seen.add(key)
            if info.is_dir():
                if info.file_size:
                    raise ValueError("directory member has content")
                continue
            category = FORMATS.get(member.suffix.lower(), "other")
            formats[category] += 1
            compressed[category] += info.compress_size
            expanded[category] += info.file_size
            data = _read_member(archive, info, category in ("json", "jsonl"))
            if data is None:
                continue
            # The inventory precedes format qualification. Record malformed
            # JSON/JSONL as unparsed, never print exceptions containing data.
            try:
                decoded = data.decode("utf-8-sig", errors="strict")
                if category == "json":
                    values = [json.loads(decoded, object_pairs_hook=unique_object)]
                else:
                    values = [json.loads(line, object_pairs_hook=unique_object)
                        for line in decoded.splitlines() if line.strip()]
            except (ValueError, UnicodeError, RecursionError):
                stats["unparsed_json_members"] += 1
                continue
            for value in values:
                _json_shape(value, stats)
    stats["known_field_presence"] = {f: stats["known_field_presence"][f] for f in FIELDS}
    result = {"schema": "sociolab.cedar-release-inventory.v1",
        "source": {"repository": UPSTREAM, "revision": REVISION, "archive": ARCHIVE_NAME,
            **binding, "archive_sha256": digest},
        "member_count": sum(formats.values()),
        "formats": [{"category": key, "files": formats[key], "compressed_bytes": compressed[key],
            "expanded_bytes": expanded[key]} for key in sorted(formats)],
        "json_structure": stats,
        "archive_integrity": "DECLARED_GIT_BLOB_AND_MEMBER_CRC_VERIFIED",
        "license_status": "UPSTREAM_REPOSITORY_APACHE_2_0_DECLARATION",
        "scope": "STRUCTURAL_INVENTORY_NOT_CORPUS_DECODER",
        "raw_records_exported": False, "semantic_reference_qualified": False,
        "longitudinal_outcomes_qualified": False, "graph_mutated": False}
    result["result_hash"] = _digest(result)
    return result


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("metadata")
    args = parser.parse_args()
    try:
        with Path(args.metadata).open("r", encoding="utf-8") as stream:
            metadata = json.load(stream, object_pairs_hook=unique_object)
        result = inspect_cedar_release(args.archive, metadata)
    except (ValueError, OSError, BadZipFile, RuntimeError, NotImplementedError) as error:
        # Do not surface source text, member paths or parser exception details.
        parser.exit(2, "CEDAR inventory rejected: " + type(error).__name__ + "\n")
    print("CEDAR_RELEASE_INVENTORY_JSON=" + json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
