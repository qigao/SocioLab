"""Actual local review-package scalar audits; all supplied rows are fictional."""
from contextlib import redirect_stdout
from hashlib import sha256
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, call
from xml.etree import ElementTree as ET

from sociolab import adaptive_task_source as source
from sociolab import adaptive_task_metadata as metadata
from sociolab.cli import main
from sociolab.semantic_llm import _digest


def metadata_documents(columns,observations):
    # Fictional response in the documented native API/DDI shape. These
    # documents are not fetched from the Harvard Dataverse.
    unf="UNF:6:AAAAAAAAAAAAAAAAAAAAAA=="
    version={"status":"OK","data":{"datasetPersistentId":"doi:"+source.DOI,
        "versionNumber":7,"versionMinorNumber":1,"versionState":"RELEASED",
        "files":[{"label":source.ROUND_FILE,"restricted":False,"dataFile":{
            "id":12345,"filename":source.ROUND_FILE,"tabularData":True,"UNF":unf}}]}}
    root=ET.Element("codeBook")
    file=ET.SubElement(root,"fileDscr",ID="f12345")
    dimensions=ET.SubElement(ET.SubElement(file,"fileTxt"),"dimensns")
    ET.SubElement(dimensions,"caseQnty").text=str(observations)
    ET.SubElement(dimensions,"varQnty").text=str(len(columns))
    ET.SubElement(file,"notes",type="VDC:UNF").text=unf
    data=ET.SubElement(root,"dataDscr")
    for name in columns:
        ET.SubElement(ET.SubElement(data,"var",name=name),"location",fileid="f12345")
    return json.dumps(version).encode("utf-8"),ET.tostring(root,encoding="utf-8")


class AdaptiveTaskSourceTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.header=["experiment","arm_code","game_key","local_actor","task",
            "correct_value","submitted_final"]
        self.groups={"groups":[{"group":"fictional-game-one","actors":["fictional-a","fictional-b"]},
            {"group":"fictional-game-two","actors":["fictional-a","fictional-b"]}]}
        self.review={"schema":source.SCHEMA,"doi":source.DOI,"version":source.VERSION,
            "file_id":"12345","files":{},"peer_review":None,
            "fields":dict(zip(source.ROLES,self.header)),
            "arm":{"study":"fictional-study-one","condition":"fictional-dynamic"},
            "numeric":{role:{"unit":"fictional-correlation","minimum":"-1","maximum":"1","missing_tokens":["","NA"]}
                for role in source.MEASURES}}
        self.rows=[]
        for i in range(1,21):
            for group in self.groups["groups"]:
                for actor in group["actors"]:
                    self.rows.append(["fictional-study-one","fictional-dynamic",
                        group["group"],actor,str(i),"0.5","0.25"])
        (self.root/"authorization.txt").write_bytes(
            b'Fictional test only; no human participant data.')
        self.write_package()

    def write_review(self):
        (self.root/"review.json").write_text(json.dumps(self.review),encoding="utf-8")

    def write_package(self):
        (self.root/"entry_roster.json").write_text(json.dumps(self.groups),encoding="utf-8")
        with (self.root/source.ROUND_FILE).open("w",encoding="utf-8",newline="") as stream:
            writer=csv.writer(stream,delimiter="\t",lineterminator="\n")
            writer.writerow(self.header)
            writer.writerows(self.rows)
        version,ddi=metadata_documents(self.header,len(self.rows))
        (self.root/"metadata.json").write_bytes(version)
        (self.root/"codebook.xml").write_bytes(ddi)
        self.bind_files()

    def bind_files(self):
        self.review["files"]={}
        files=source.FILES if self.review["peer_review"] is None else (*source.FILES,source.PEER_FILE)
        for name in files:
            raw=(self.root/name).read_bytes()
            self.review["files"][name]={"sha256":"sha256:"+sha256(raw).hexdigest(),"bytes":len(raw)}
        self.write_review()

    def audit(self):
        return source.adaptive_task_source_report(self.root)

    def test_complete_and_partial_round_coverage_without_empirical_admission(self):
        complete=self.audit()
        self.assertEqual(complete["status"],"NOT_ADMITTED")
        self.assertEqual(complete["declared_entry_actor_slots"],4)
        self.assertEqual(complete["scalar_complete_groups_all_rounds"],2)
        self.assertEqual(complete["supplied_shape"],{"variables":7,"observations":80})
        self.assertFalse(complete["catalogue_shape_matches"])
        self.assertTrue(complete["source_shape_matches_ddi"])
        self.assertTrue(complete["metadata_correspondence"]["version_and_ddi_correspondence_checked"])
        self.assertFalse(complete["metadata_correspondence"]["source_bytes_unf_verified"])
        self.assertFalse(complete["empirical_admitted"])
        self.assertFalse(complete["source_identity_independently_verified"])
        self.assertFalse(complete["authorization_verified"])
        self.assertIsNone(complete["peer_exposure_coverage"])
        self.assertIsNone(complete["peer_selection_coverage"])
        self.assertEqual(complete["peer_review_status"],"NOT_REVIEWED")
        self.assertEqual([r["complete_scalar_groups"] for r in complete["round_coverage"]],[2]*20)
        # The same local actor keys are legitimately reused within distinct
        # declared groups. They are not inferred to be identical persons.
        for row in self.rows:
            if row[2]=="fictional-game-two":
                if row[4]=="3" and row[3]=="fictional-a":
                    row[6]="NA"
                if row[4]=="4" and row[3]=="fictional-a":
                    row[5]="0.75"
                if row[4]=="5" and row[3]=="fictional-a":
                    row[5]=""
                if row[4]=="6" and row[3]=="fictional-a":
                    row[6]="NaN"
                if row[4]=="7" and row[3]=="fictional-a":
                    row[5]="2"
        self.rows=[row for row in self.rows if row[2:5]!=["fictional-game-two","fictional-a","1"]]
        duplicate=next(row[:] for row in self.rows if row[2:5]==["fictional-game-two","fictional-a","2"])
        self.rows.append(duplicate)
        other=duplicate[:]
        other[1]="fictional-solo"
        self.rows.append(other)
        other=duplicate[:]
        other[2]="fictional-outside-group"
        self.rows.append(other)
        other=duplicate[:]
        other[3]="fictional-outside-actor"
        self.rows.append(other)
        self.write_package()
        report=self.audit()
        self.assertEqual(report["row_counts"],{"total_rows":83,"selected_rows":82,"unselected_rows":1,
            "outside_entry_groups":1,"outside_entry_actors":1})
        self.assertEqual(report["scalar_complete_groups_all_rounds"],1)
        rounds=report["round_coverage"]
        self.assertEqual(rounds[0]["missing_actor_slots"],1)
        self.assertEqual(rounds[0]["paired_scalar_slots"],3)
        self.assertEqual(rounds[1]["duplicate_actor_slots"],1)
        self.assertEqual(rounds[1]["paired_scalar_slots"],3)
        self.assertEqual(rounds[2]["final_estimate_missing_slots"],1)
        self.assertEqual(rounds[3]["conflicting_truth_groups"],1)
        self.assertEqual(rounds[3]["paired_scalar_slots"],2)
        self.assertEqual(rounds[4]["truth_missing_slots"],1)
        self.assertEqual(rounds[5]["final_estimate_invalid_slots"],1)
        self.assertEqual(rounds[6]["truth_invalid_slots"],1)
        self.assertEqual([r["complete_scalar_groups"] for r in rounds],[1]*7+[2]*13)
        self.assertTrue(all(r["planned_actor_slots"]==r["unique_actor_slots"]+
            r["missing_actor_slots"]+r["duplicate_actor_slots"] for r in rounds))
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        self.assertNotEqual(report["review_hash"],complete["review_hash"])
        self.assertEqual(report,self.audit())
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["source","adaptive-task","inspect",str(self.root)]),0)
        self.assertEqual(json.loads(out.getvalue()),report)
        for private in ("fictional-game-one","fictional-a","fictional-outside-actor","submitted_final"):
            self.assertNotIn(private,out.getvalue())

    def test_exact_source_mapping_version_and_roster_binding_fail_fast(self):
        original=(self.root/source.ROUND_FILE).read_bytes()
        (self.root/source.ROUND_FILE).write_bytes(original+b"\n")
        with self.assertRaisesRegex(ValueError,"fingerprint mismatch"):
            self.audit()
        (self.root/source.ROUND_FILE).write_bytes(original)
        self.review["version"]="7.0"
        self.write_review()
        with self.assertRaisesRegex(ValueError,"corrected Dataverse"):
            self.audit()
        self.review["version"]=source.VERSION
        self.review["fields"]["truth"]="unverified-column"
        self.write_review()
        with self.assertRaisesRegex(ValueError,"does not match source header"):
            self.audit()
        self.review["fields"]["truth"]="correct_value"
        self.review["numeric"]["final_estimate"]["unit"]="different-unit"
        self.write_review()
        with self.assertRaisesRegex(ValueError,"same declared unit"):
            self.audit()
        self.review["numeric"]["final_estimate"]["unit"]="fictional-correlation"
        self.groups["groups"][0]["actors"]=["fictional-a","fictional-a"]
        self.write_package()
        with self.assertRaisesRegex(ValueError,"duplicate entry actor key"):
            self.audit()
        self.groups["groups"][0]["actors"]=["fictional-a","fictional-b"]
        self.rows[0][4]="21"
        self.write_package()
        with self.assertRaisesRegex(ValueError,"round must be"):
            self.audit()


    def test_reviewed_peer_stage_coverage_and_row_binding(self):
        # Invented source column; not an inferred Dataverse field. The extract
        # is a separate review artifact bound to the actual data-row ordinals.
        self.header.append("fictional_peer_column")
        for row in self.rows:
            row.append("opaque-fixture-encoding")
        self.review["peer_review"]={"stage":"CURRENT_ROUND_EXPOSURE",
            "source_columns":["fictional_peer_column"],
            "definition_ref":"fictional codebook current exposure"}
        missing=self.rows.pop()
        self.assertEqual(missing[2:5],["fictional-game-two","fictional-b","20"])
        records=[]
        for index,row in enumerate(self.rows,1):
            gid,actor,round_text=row[2:5]
            if gid=="fictional-game-two" and round_text=="2" and actor=="fictional-a":
                records.append({"source_row":index,"status":"UNKNOWN","peers":None})
            elif gid=="fictional-game-two" and round_text=="3" and actor=="fictional-a":
                records.append({"source_row":index,"status":"PARTIAL","peers":["fictional-b"]})
            elif gid=="fictional-game-two" and round_text=="4" and actor=="fictional-a":
                continue
            else:
                records.append({"source_row":index,"status":"COMPLETE",
                    "peers":["fictional-b"] if actor=="fictional-a" else []})
        # A duplicate slot cannot supply observed exposure, even though both
        # source rows have reviewed complete peer lists.
        duplicate=self.rows[16][:]
        self.assertEqual(duplicate[4],"5")
        self.rows.append(duplicate)
        records.append({"source_row":len(self.rows),"status":"COMPLETE","peers":["fictional-b"]})
        # A separate missing extract remains at round 4.
        # An unselected arm record is never a valid extraction target.
        outside=duplicate[:]
        outside[1]="fictional-solo"
        self.rows.append(outside)
        def save_extract(values):
            (self.root/source.PEER_FILE).write_text(json.dumps({"rows":values}),encoding="utf-8")
            self.write_package()
        save_extract(records)
        result=self.audit()
        self.assertEqual(result["peer_review_status"],"DECLARED_EXTRACT_AUDITED")
        self.assertIsNone(result["peer_selection_coverage"])
        self.assertFalse(result["peer_encoding_independently_verified"])
        self.assertFalse(result["empirical_admitted"])
        exposure=result["peer_exposure_coverage"]
        rounds=exposure["rounds"]
        self.assertEqual(rounds[0]["complete_peer_slots"],4)
        self.assertEqual(rounds[0]["known_empty_complete_slots"],2)
        self.assertEqual(rounds[0]["known_positive_peer_choices"],2)
        self.assertEqual(rounds[0]["scalar_and_peer_complete_groups"],2)
        self.assertEqual(rounds[1]["unknown_peer_slots"],1)
        self.assertEqual(rounds[2]["partial_peer_slots"],1)
        self.assertEqual(rounds[2]["known_positive_peer_choices"],2)
        self.assertEqual(rounds[3]["missing_peer_extract_slots"],1)
        self.assertEqual(rounds[4]["duplicate_source_row_slots"],1)
        self.assertEqual(rounds[4]["scalar_and_peer_complete_groups"],1)
        self.assertEqual(exposure["complete_peer_groups_all_target_rounds"],0)
        self.assertEqual(exposure["out_of_schedule_extract_rows"],0)
        self.assertEqual(rounds[19]["missing_source_row_slots"],1)
        self.review["peer_review"]["stage"]="NEXT_ROUND_SELECTION"
        self.review["peer_review"]["definition_ref"]="fictional codebook next selection"
        self.write_review()
        selected=self.audit()
        self.assertIsNone(selected["peer_exposure_coverage"])
        selection=selected["peer_selection_coverage"]
        self.assertEqual(selection["meaning"],"DECLARED_NEXT_ROUND_SELECTION_NOT_REALIZED_EXPOSURE")
        self.assertEqual(selection["rounds"][0]["stage_unavailable_slots"],4)
        self.assertIsNone(selection["rounds"][0]["source_round"])
        self.assertEqual(selection["rounds"][1]["source_round"],1)
        self.assertEqual(selection["rounds"][1]["complete_peer_slots"],4)
        self.assertEqual(selection["rounds"][2]["unknown_peer_slots"],1)
        self.assertEqual(selection["rounds"][5]["duplicate_source_row_slots"],1)
        self.assertEqual(selection["out_of_schedule_extract_rows"],3)
        for report in (exposure,selection):
            for row in report["rounds"]:
                self.assertEqual(row["planned_actor_slots"],sum(row[key] for key in
                    ("stage_unavailable_slots","missing_source_row_slots","duplicate_source_row_slots",
                     "missing_peer_extract_slots","unknown_peer_slots","partial_peer_slots","complete_peer_slots")))
        self.assertEqual(selected,self.audit())
        serialized=json.dumps(selected)
        for private in ("fictional-game-one","fictional-a","fictional-b","fictional_peer_column"):
            self.assertNotIn(private,serialized)
        for bad,message in (
                ({**records[0],"peers":["fictional-a"]},"self or group-external"),
                ({**records[0],"peers":["fictional-outside"]},"self or group-external"),
                ({**records[0],"peers":["fictional-b","fictional-b"]},"duplicate"),
                ({**records[0],"status":"UNKNOWN","peers":[]},"requires null"),
                ({**records[0],"source_row":len(self.rows)},"distinct selected entry"),
                # Repeat an otherwise valid row, isolating the duplicate
                # source ordinal from the separate self-choice rejection.
                (records[1].copy(),"distinct selected entry")):
            with self.subTest(bad=bad):
                save_extract([bad,*records[1:]])
                with self.assertRaisesRegex(ValueError,message):
                    self.audit()
        save_extract(records)
        self.review["peer_review"]["source_columns"]=["invented-unmapped-column"]
        self.write_review()
        with self.assertRaisesRegex(ValueError,"peer source columns do not match"):
            self.audit()
        self.review["peer_review"]["source_columns"]=["fictional_peer_column"]
        self.write_review()
        with (self.root/source.PEER_FILE).open("ab") as stream:
            stream.write(b" ")
        with self.assertRaisesRegex(ValueError,"fingerprint mismatch"):
            self.audit()


    def test_metadata_version_ddi_correspondence_and_metadata_only_acquisition(self):
        version,ddi=metadata_documents(self.header,len(self.rows))
        # Shape mismatch is explicit: these are invented documents and the
        # small fixture must never be treated as the actual candidate bytes.
        report=self.audit()
        self.assertEqual(report["metadata_correspondence"]["file_id"],"12345")
        self.assertFalse(report["metadata_correspondence"]["catalogue_shape_matches"])
        self.assertFalse(report["metadata_correspondence"]["external_authenticity_attested"])
        self.assertFalse(report["metadata_correspondence"]["version_specific_variable_labels_attested"])
        self.assertFalse(report["empirical_admitted"])
        self.review["file_id"]="98765"
        self.write_review()
        with self.assertRaisesRegex(ValueError,"review file ID"):
            self.audit()
        self.review["file_id"]="12345"
        self.write_review()
        wrong=json.loads(version)
        wrong["data"]["versionMinorNumber"]=0
        (self.root/"metadata.json").write_text(json.dumps(wrong),encoding="utf-8")
        self.bind_files()
        with self.assertRaisesRegex(ValueError,"exact released candidate"):
            self.audit()
        (self.root/"metadata.json").write_bytes(version)
        (self.root/"codebook.xml").write_bytes(ddi.replace(b"AAAAAAAAAAAAAAAAAAAAAA",b"BBBBBBBBBBBBBBBBBBBBBB"))
        self.bind_files()
        with self.assertRaisesRegex(ValueError,"UNF does not match"):
            self.audit()
        (self.root/"codebook.xml").write_bytes(ddi.replace(b'submitted_final',b'wrong_variable'))
        self.bind_files()
        with self.assertRaisesRegex(ValueError,"header does not match DDI"):
            self.audit()
        (self.root/"codebook.xml").write_bytes(b'<!DOCTYPE codeBook [<!ENTITY bad "x">]>'+ddi)
        self.bind_files()
        with self.assertRaisesRegex(ValueError,"DTD or entity"):
            self.audit()
        (self.root/"codebook.xml").write_bytes(ddi.replace(b'<caseQnty>80</caseQnty>',b'<caseQnty>81</caseQnty>'))
        self.bind_files()
        report=self.audit()
        self.assertFalse(report["source_shape_matches_ddi"])
        self.assertEqual(report["status"],"NOT_ADMITTED")
        self.assertFalse(report["forecast_run"])
        # Exercise only two documented endpoint requests with invented
        # response bytes. No network or human data in the native fixture.
        full_columns=self.header+[f"fictional-unused-{i}" for i in range(34-len(self.header))]
        version,ddi=metadata_documents(full_columns,28460)
        destination=self.root/"public-metadata"
        with patch.object(metadata,"_fetch",side_effect=[version,ddi]) as fetch:
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["source","adaptive-task","metadata",str(destination)]),0)
            acquired=json.loads(out.getvalue())
            self.assertEqual(fetch.call_args_list,[call(metadata.VERSION_URL,"application/json"),
                call(metadata.BASE+"/api/access/datafile/12345/metadata/ddi","application/xml")])
        self.assertEqual(set(p.name for p in destination.iterdir()),{"metadata.json","codebook.xml"})
        self.assertEqual((destination/"metadata.json").read_bytes(),version)
        self.assertEqual((destination/"codebook.xml").read_bytes(),ddi)
        self.assertEqual(acquired["file_fingerprints"]["metadata.json"]["sha256"],
            "sha256:"+sha256(version).hexdigest())
        self.assertTrue(acquired["metadata"]["catalogue_shape_matches"])
        self.assertFalse(acquired["raw_records_downloaded"])
        self.assertFalse(acquired["empirical_admitted"])
        self.assertEqual(acquired["status"],"NOT_ADMITTED")
        with patch.object(metadata,"_fetch",side_effect=AssertionError("must not overwrite")):
            with self.assertRaisesRegex(ValueError,"fresh directory"):
                metadata.fetch_adaptive_task_metadata(destination)
