"""Nested CEDAR audit, exact source lock and deterministic topic grouping."""
from copy import deepcopy
from hashlib import sha1, sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from sociolab import cedar_schema as cs


def fixture():
    return [
        {"topic":"甲  方案","debate":[{"A1":[{"sentence":"PRIVATE UTTERANCE","stance":1,
            "speaker":"A1","PRIVATE-NAME":"PRIVATE VALUE"}]}],"result":"PRIVATE RESULT"},
        {"topic":"甲 方案","debate":[{"B2":[{"text":"PRIVATE SECOND","stance":"-1"}]}],"result":"x"},
        {"topic":"乙方案","debate":[{"Host":[{"text":"PRIVATE THIRD","stance":0}]}],"result":"y"},
        {"topic":"丙方案","debate":[{"speaker":"PRIVATE PERSON","stance":"PRIVATE LABEL",
            "content":"PRIVATE CONTENT"}],"result":"z"},
        {"topic":"丁方案","debate":[],"result":None},
        {"topic":"戊方案","debate":[],"result":None},
    ]


class CedarNestedSchemaTests(unittest.TestCase):
    def test_shape_and_role_label_representations(self):
        report=cs._shape(fixture())
        self.assertEqual(report["documented_role_key_counts"],{"A1":1,"B2":1,"Host":1})
        self.assertEqual(report["role_field_representation_counts"],{"A1":1,"other:string":1})
        self.assertEqual(report["stance_field_representation_counts"],
            {"integer:0":1,"integer:1":1,"other:string":1,"string:-1":1})
        self.assertEqual(report["potential_stance_object_counts"],{
            "objects_with_stance_field":4,
            "objects_with_one_stance_and_one_nonblank_text":4,
            "objects_with_numeric_stance_and_one_nonblank_text":3})
        self.assertNotIn("PRIVATE",json.dumps(report))
        self.assertTrue(any("<other-key>" in p["path"] for p in report["paths"]))

    def test_topic_groups_keep_normalized_duplicates_together(self):
        records=fixture()
        split=cs.freeze_topic_groups(records)
        self.assertEqual(split["raw_topic_count"],6)
        self.assertEqual(split["normalized_topic_group_count"],5)
        self.assertEqual(split["partition_counts"]["test"]["topic_groups"],1)
        self.assertEqual(sum(x["matches"] for x in split["partition_counts"].values()),6)
        self.assertEqual(split["normalized_topic_overlap_count"],0)
        self.assertEqual(split,cs.freeze_topic_groups(deepcopy(records)))
        self.assertNotIn("甲",json.dumps(split,ensure_ascii=False))
        self.assertFalse(split["pretraining_contamination_excluded"])

    def test_exact_duplicate_debates_across_groups_are_visible(self):
        rows=fixture()
        for row in rows:
            row["debate"]=[{"A1":"same"}]
        split=cs.freeze_topic_groups(rows)
        self.assertEqual(split["exact_decoded_debate_cross_partition_duplicate_count"],1)

    def test_potential_stance_text_overlap_detected_without_raw_text(self):
        rows=fixture()
        for index,row in enumerate(rows):
            row["debate"]=[{"text":"PRIVATE-SHARED-TEXT","stance":index%3-1,
                "other":"unique-"+str(index)}]
        split=cs.freeze_topic_groups(rows)
        self.assertEqual(split["exact_decoded_debate_cross_partition_duplicate_count"],0)
        self.assertEqual(split["potential_numeric_stance_distinct_text_count"],1)
        self.assertEqual(split["potential_numeric_stance_exact_text_cross_partition_overlap_count"],1)
        self.assertNotIn("PRIVATE",json.dumps(split))

    def test_invalid_topics_and_root_fields_fail(self):
        for topic in (None,{},42,"   "):
            rows=fixture()
            rows[0]["topic"]=topic
            with self.subTest(topic=topic),self.assertRaises(ValueError):
                cs.freeze_topic_groups(rows)
        with self.assertRaises(ValueError):
            cs._shape([{"topic":"x","debate":[]}])
        with self.assertRaises(ValueError):
            cs.freeze_topic_groups([{"topic":"x","debate":[]}])

    def test_bounded_shape_traversal(self):
        for field,value in (("MAX_NODES",1),("MAX_DEPTH",1),("MAX_PATHS",1)):
            with self.subTest(field=field),patch.object(cs,field,value),self.assertRaises(ValueError):
                cs._shape(fixture())

    def test_locked_archive_replay_and_bad_digest(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"CEDAR.zip"
            raw=json.dumps(fixture(),ensure_ascii=False).encode("utf-8")
            with ZipFile(path,"w") as z:
                z.writestr("PRIVATE-PATH.json",raw)
            data=path.read_bytes()
            blob=sha1(b"blob "+str(len(data)).encode("ascii")+b"\0"+data,usedforsecurity=False).hexdigest()
            meta={"name":"CEDAR.zip","path":"CEDAR.zip","type":"file","size":len(data),"sha":blob}
            with self.assertRaisesRegex(ValueError,"locked native release"):
                cs.load_locked_cedar(path,meta)
            with patch.multiple(cs,LOCKED_BLOB=blob,LOCKED_BYTES=len(data),
                LOCKED_SHA256="sha256:"+sha256(data).hexdigest(),LOCKED_MATCH_COUNT=len(fixture())):
                report=cs.audit_cedar_schema(path,meta)
                self.assertEqual(report["match_count"],6)
                self.assertEqual(report["source"]["json_member_sha256"],"sha256:"+sha256(raw).hexdigest())
                self.assertEqual(report["partition_status"],"TOPIC_GROUPS_FROZEN")
                self.assertFalse(report["semantic_reference_qualified"])
                self.assertNotIn("PRIVATE",json.dumps(report))
                self.assertEqual(report,cs.audit_cedar_schema(path,meta))
                with patch.object(cs,"LOCKED_SHA256","sha256:"+"0"*64),self.assertRaisesRegex(ValueError,"SHA-256"):
                    cs.load_locked_cedar(path,meta)

    def test_stance_boolean_is_not_integer_and_unapproved_values_hidden(self):
        rows=[{"topic":"t","result":None,"debate":[{"stance":True,"text":"x"},
            {"stance":9,"text":"y"},{"stance":"private-label","text":"z"}]}]
        stats=cs._shape(rows)
        self.assertEqual(stats["stance_field_representation_counts"],
            {"other:boolean":1,"other:integer":1,"other:string":1})
        self.assertNotIn("private-label",json.dumps(stats))
        self.assertNotIn("objects_with_numeric_stance_and_one_nonblank_text",stats["potential_stance_object_counts"])
