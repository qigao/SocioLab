"""Bounded archive inventory contract; actual upstream download is a separate CI step."""
from hashlib import sha1, sha256
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from sociolab import cedar_inventory as ci


class CedarInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "CEDAR.zip"

    def make(self, entries):
        with ZipFile(self.path, "w") as archive:
            for name, content in entries:
                archive.writestr(name, content)
        return self.meta()

    def meta(self):
        data = self.path.read_bytes()
        digest = sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data,
            usedforsecurity=False).hexdigest()
        return {"name":"CEDAR.zip","path":"CEDAR.zip","type":"file","size":len(data),"sha":digest}

    def test_aggregate_only_inventory_and_exact_bytes(self):
        meta = self.make([
            ("PRIVATE-NAME/part.json", json.dumps([{"topic":"PRIVATE-TOPIC","stance":"PRO",
                "speaker":"PRIVATE-PERSON","PRIVATE-KEY":"PRIVATE-TEXT"}, {"claim":"x"}])),
            ("PRIVATE-NAME/lines.jsonl",'{"text":"PRIVATE-TEXT"}\n{"text":"another","role":"A"}\n'),
            ("audio/example.wav", b"synthetic audio placeholder"),
            ("other/data.bin", b"other")])
        report = ci.inspect_cedar_release(self.path,meta)
        self.assertEqual(report["member_count"],4)
        self.assertEqual({r["category"]:r["files"] for r in report["formats"]},
            {"audio":1,"json":1,"jsonl":1,"other":1})
        structure = report["json_structure"]
        self.assertEqual((structure["array_roots"],structure["object_roots"],structure["root_rows"]),(1,2,4))
        self.assertEqual(structure["known_field_presence"]["topic"],1)
        self.assertEqual(structure["known_field_presence"]["text"],2)
        self.assertEqual(structure["known_field_presence"]["stance"],1)
        self.assertNotIn("PRIVATE",json.dumps(report))
        self.assertFalse(report["raw_records_exported"])
        self.assertFalse(report["semantic_reference_qualified"])
        self.assertEqual(report["source"]["archive_sha256"],"sha256:"+sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(report["result_hash"],ci._digest({k:v for k,v in report.items() if k!="result_hash"}))
        self.assertEqual(report,ci.inspect_cedar_release(self.path,meta))

    def test_invalid_metadata_or_blob_rejected(self):
        meta = self.make([("file.txt","data")])
        for change in ({"sha":"f"*40},{"size":meta["size"]+1},{"name":"different.zip"},
                       {"size":True},{"sha":"invalid"}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                ci.inspect_cedar_release(self.path,{**meta,**change})

    def test_path_traversal_and_symlink_rejected(self):
        link = ZipInfo("link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK|0o777)<<16
        for name in ("../data.txt","/absolute","folder/../data.txt","folder\\data.txt",link):
            with self.subTest(name=str(name)),self.assertRaises(ValueError):
                ci.inspect_cedar_release(self.path,self.make([(name,"content")]))

    def test_expansion_and_entry_limits_fail_before_inventory(self):
        meta = self.make([("a.txt","x"*20),("b.txt","y"*20)])
        for name,limit in (("MAX_EXPANDED_BYTES",39),("MAX_MEMBER_BYTES",19),("MAX_MEMBERS",1)):
            with self.subTest(limit=name),patch.object(ci,name,limit),self.assertRaises(ValueError):
                ci.inspect_cedar_release(self.path,meta)

    def test_invalid_json_is_counted_not_printed_or_repaired(self):
        meta = self.make([("a.json",'{"text":"private","text":"duplicate"}'),
            ("b.jsonl",'{"text":"private"}\nnot-json\n'),
            ("c.json","[1,2]")])
        report = ci.inspect_cedar_release(self.path,meta)
        stats = report["json_structure"]
        self.assertEqual(stats["unparsed_json_members"],2)
        self.assertEqual(stats["nonobject_rows"],2)
        self.assertEqual(stats["known_field_presence"]["text"],0)
        self.assertNotIn("private",json.dumps(report))

    def test_corrupt_member_crc_is_not_success(self):
        from zipfile import BadZipFile
        self.make([("a.txt","UNIQUE-BYTES")])
        data = self.path.read_bytes()
        self.assertEqual(data.count(b"UNIQUE-BYTES"),1)
        self.path.write_bytes(data.replace(b"UNIQUE-BYTES",b"ALTERD-BYTES"))
        # Recompute outer blob metadata to exercise the internal CRC gate.
        with self.assertRaises(BadZipFile):
            ci.inspect_cedar_release(self.path,self.meta())
