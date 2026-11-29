"""Actual local review-package scalar audits; all supplied rows are fictional."""
from contextlib import redirect_stdout
from hashlib import sha256
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sociolab import adaptive_task_source as source
from sociolab.cli import main
from sociolab.semantic_llm import _digest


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
            "file_id":"12345","files":{},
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
        for name,raw in (("metadata.json",b'{"fixture":"invented metadata, not Dataverse"}'),
                ("codebook.xml",b'<fixture>invented scalar definitions</fixture>'),
                ("authorization.txt",b'Fictional test only; no human participant data.')):
            (self.root/name).write_bytes(raw)
        self.write_package()

    def write_review(self):
        (self.root/"review.json").write_text(json.dumps(self.review),encoding="utf-8")

    def write_package(self):
        (self.root/"entry_roster.json").write_text(json.dumps(self.groups),encoding="utf-8")
        with (self.root/source.ROUND_FILE).open("w",encoding="utf-8",newline="") as stream:
            writer=csv.writer(stream,delimiter="\t",lineterminator="\n")
            writer.writerow(self.header)
            writer.writerows(self.rows)
        self.review["files"]={}
        for name in source.FILES:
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
        self.assertFalse(complete["empirical_admitted"])
        self.assertFalse(complete["source_identity_independently_verified"])
        self.assertFalse(complete["authorization_verified"])
        self.assertIsNone(complete["peer_exposure_coverage"])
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
