"""Replay retained real CEDAR audit evidence, not a fresh dataset acquisition."""
import json
from pathlib import Path
import unittest

from sociolab import cedar_inventory as ci
from sociolab import cedar_schema as cs
from sociolab.semantic_llm import _digest
from sociolab._json import unique_object

ROOT = Path(__file__).resolve().parents[1] / "docs/experiments/2026-11-28-llm"


class CedarArchivedEvidenceTests(unittest.TestCase):
    def load(self, name, schema, head, run, job, artifact, expected_hash):
        with (ROOT / name).open(encoding="utf-8") as stream:
            evidence = json.load(stream, object_pairs_hook=unique_object)
        self.assertEqual(evidence["schema"], schema)
        self.assertEqual(evidence["head_sha"], head)
        self.assertEqual(evidence["run_id"], run)
        self.assertEqual(evidence["job_id"], job)
        self.assertEqual(evidence["artifact_id"], artifact)
        result = evidence["report"]
        self.assertEqual(result["result_hash"], expected_hash)
        self.assertEqual(_digest({k:v for k,v in result.items() if k!="result_hash"}), expected_hash)
        self.assertFalse(result["raw_records_exported"])
        self.assertFalse(result["semantic_reference_qualified"])
        self.assertFalse(result["longitudinal_outcomes_qualified"])
        self.assertFalse(result["graph_mutated"])
        return result

    def test_exact_source_inventory_evidence_replays(self):
        report = self.load("native-run-1-cedar-inventory.json",
            "sociolab.cedar-inventory-native-run.v1",
            "912feb52d8926aea52e29bb5e80dea5db4397daa",46163199814,141034892427,15270830198,
            "sha256:b27343b7f1f0210e8cd2779a5d5b9719ba03eeaa0fa4645e103ea0671ac49b0f")
        source = report["source"]
        self.assertEqual(source["repository"], ci.UPSTREAM)
        self.assertEqual(source["revision"], ci.REVISION)
        self.assertEqual(source["archive_sha256"], cs.LOCKED_SHA256)
        self.assertEqual(source["byte_count"], cs.LOCKED_BYTES)
        self.assertEqual(source["blob_sha1"], cs.LOCKED_BLOB)
        self.assertEqual(report["member_count"],1)
        self.assertEqual(report["json_structure"]["root_rows"],600)

    def test_exact_nested_schema_evidence_and_missing_label_blocker_replay(self):
        report = self.load("native-run-1-cedar-nested-schema.json",
            "sociolab.cedar-nested-schema-native-run.v1",
            "2138cee788395fc2a7b5fe1634a5c2151aba8e2e",46164872242,141040057658,15271690863,
            "sha256:8aab4cdb3abecfc4df62b67e399c130931d780c97c46e1f95092a54a435a0a6c")
        source=report["source"]
        self.assertEqual(source["repository"],ci.UPSTREAM)
        self.assertEqual(source["revision"],ci.REVISION)
        self.assertEqual(source["archive_sha256"],cs.LOCKED_SHA256)
        self.assertEqual(source["archive_byte_count"],cs.LOCKED_BYTES)
        self.assertEqual(source["blob_sha1"],cs.LOCKED_BLOB)
        self.assertEqual(source["json_member_sha256"],
            "sha256:594809cf4dd1b82c44115b594f7068b8cd71ea434b64169df37d9078dabb87e7")
        self.assertEqual(report["match_count"],600)
        self.assertEqual(report["nested_structure"]["stance_field_representation_counts"],
            {"other:string":13777})
        paths={tuple(row["path"]):row["counts"] for row in report["nested_structure"]["paths"]}
        self.assertEqual(paths[("$match","claims","[]","stance")]["blank_strings"],13777)
        self.assertEqual(report["topic_partition"]["exact_decoded_debate_cross_partition_duplicate_count"],5)
