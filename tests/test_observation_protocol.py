"""Synthetic-only protocol controls and retained independent reference evidence."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sociolab import observation_protocol as op
from sociolab import relation_blocks as blocks
from sociolab import joint_rsiena_estimator as er
from sociolab.cli import main
from sociolab.panels import LongitudinalPanel
from sociolab.semantic_llm import _digest
from test_joint_rsiena_estimator import archived

ACTORS=[f"p-{i:016x}" for i in range(1,5)]
BASE=datetime(2027,1,1,tzinfo=timezone.utc)


def at(days=0,hours=0):
    return (BASE+timedelta(days=days,hours=hours)).isoformat().replace("+00:00","Z")


def protocol():
    return {"schema":op.PROTOCOL,"study_id":"voluntary-task-fixture","origin":"synthetic",
        "source_reference":None,"registered_at":at(),"actors":ACTORS[:],
        "population_definition":"Four invented volunteers in a closed task cohort.",
        "purpose":"Test longitudinal collection readiness for a fictional shared task.",
        "authorization":{"status":"SYNTHETIC_ONLY","decision_ref":"synthetic:fixture",
            "decision_at":at(),"scope":"VOLUNTARY_ADULT_NON_SENSITIVE_TASK_RESEARCH"},
        "retention_until":at(60),
        "relation":{"source_system":"relation-form","instrument_revision":"relation-v1",
            "definition":"A reports direct task collaboration with B at the scheduled checkpoint."},
        "behavior":{"source_system":"task-observer","instrument_revision":"rubric-v1",
            "definition":"Separate observer records the invented task-completion level.",
            "specification":{"schema":"sociolab.coevolution.v1",
                "profile":"directed-selection-similarity-v1",
                "behavior":{"variable":"task_level","minimum":1,"maximum":5,
                    "measurement_reference":"synthetic:rubric-v1"},
                "research_question":"Can the separate observations form a complete longitudinal panel?"}},
        "waves":[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(4)]}


def relation_rows(edges,n=4,unknown=()):
    known=[((1<<n)-1) ^ (1<<i) for i in range(n)]
    positive=[set() for _ in range(n)]
    for i,j in edges:
        positive[i].add(j)
    for i,j in unknown:
        known[i]&=~(1<<j)
        positive[i].discard(j)
    return [{"known":blocks.known_runs(mask),"positive":sorted(targets)}
        for mask,targets in zip(known,positive)]


def set_relation(packet,i,j,value):
    """Edit a synthetic test observation in the sole source representation."""
    row=packet["measurements"][i]
    mask=blocks.known_mask(row)
    positive=set(row["positive"])
    if value is None:
        mask&=~(1<<j)
    else:
        mask|=1<<j
    positive.discard(j)
    if value==1:
        positive.add(j)
    row.update(known=blocks.known_runs(mask),positive=sorted(positive))


def fixture(p=None):
    p=protocol() if p is None else p
    frozen=op.freeze_observation_protocol(p)
    packets=[]
    for i,w in enumerate(p["waves"]):
        for stream in op.STREAMS:
            rows=relation_rows({(a,(a+1+i%2)%4) for a in range(4)})
            values=[[1,2,4,5],[2,3,5,4],[3,2,4,1],[4,5,2,1]][i]
            packets.append({"schema":op.PACKET,"protocol_hash":frozen["protocol_hash"],
                "stream":stream,"wave_id":w["wave_id"],"source_system":p[stream]["source_system"],
                "instrument_revision":p[stream]["instrument_revision"],
                "observed_at":w["observed_at"],"received_at":at(7*(i+1),1),
                "source_revision":f"source-{stream}-{i}","actor_order":p["actors"][:],"actor_status":["PRESENT"]*4,
                "measurements":rows if stream=="relation" else values})
    return frozen,packets


class ObservationProtocolTests(unittest.TestCase):
    def test_actual_prior_independent_estimator_evidence(self):
        grid,trajectory,budget,reference=archived()
        root=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"
        with (root/"native-run-1-joint-rsiena-estimator.json").open(encoding="utf-8") as f:
            a=json.load(f)
        self.assertEqual(a["head_sha"],"192207065efe41a3b7118ee7a36cea07fcb45087")
        self.assertEqual(a["run_id"],46218964357)
        self.assertEqual((a["core_tests"],a["runtime_tests"]),(304,13))
        r=a["report"]
        er._previous(grid,trajectory,budget,reference["report"])
        self.assertEqual(r["result_hash"],
            "sha256:4001009b8f50cc5f1ee8b1478e06349678d1ca7eed2671a77cc6cf9dcaca28a0")
        self.assertEqual(r["result_hash"],_digest({k:v for k,v in r.items() if k!="result_hash"}))
        for row in r["rows"]:
            self.assertEqual(row["row_hash"],_digest({k:v for k,v in row.items() if k!="row_hash"}))
        self.assertEqual(r["summary"]["both_converged_panels"],2)
        self.assertEqual(r["summary"]["crosscheck_outside_mean_screen_count"],0)
        self.assertEqual(r["summary"]["crosscheck_moment_screen_passed_by_engine"],{"cusna":4,"rsiena":3})
        self.assertFalse(r["independent_estimator_equivalence_established"])

    def test_complete_private_candidate_matches_original_panel_contract(self):
        f,packets=fixture()
        original=deepcopy((f,packets))
        with patch("sociolab.coevolution.fit_coevolution_saom",side_effect=AssertionError("no fitting")) as fit:
            report=op.preflight_observations(f,packets,as_of=at(29))
        fit.assert_not_called()
        self.assertEqual((f,packets),original)
        self.assertEqual(report["structural_status"],"READY_FOR_SEPARATE_REVIEW")
        self.assertEqual(report["complete_wave_count"],4)
        self.assertEqual(report["blockers"],[])
        waves=[]
        for i in range(4):
            r,b=packets[2*i:2*i+2]
            waves.append({"time_index":i,"source_revision":_digest([_digest(r),_digest(b)]),
                "network_complete":True,"edges":[[a,ACTORS[k]] for j,a in enumerate(ACTORS)
                    for k in r["measurements"][j]["positive"]],
                "behavior":dict(zip(ACTORS,b["measurements"]))})
        expected=LongitudinalPanel.from_mapping({"schema":"sociolab.longitudinal.v1",
            "dataset_id":f["protocol"]["study_id"],"origin":"synthetic","source_reference":None,
            "actors":ACTORS,"relation":"directed_observed_social_tie",
            "behavior_variable":"task_level","waves":waves})
        self.assertEqual(report["candidate_panel_hash"],expected.content_hash)
        self.assertEqual(report,op.preflight_observations(f,list(reversed(packets)),as_of=at(29)))
        for wave in report["waves"]:
            rel=wave["stream_coverage"]["relation"]
            self.assertEqual((rel["known"],rel["unknown"],rel["observed_positive"],rel["observed_zero"]),(12,0,4,8))
        for flag in ("authorization_verified","participant_consent_verified","source_independence_verified",
            "timestamps_authenticated","observations_admitted","empirical_model_qualified","model_fitted",
            "causal_effect_identified","forecast_validated","graph_mutated","raw_measurements_exported",
            "actor_tokens_exported","public_release_safe"):
            self.assertFalse(report[flag])
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps(report))

    def test_unknown_explicit_zero_and_missing_late_packet_are_distinct(self):
        f,packets=fixture()
        set_relation(packets[0],0,1,None)
        packets[3]["received_at"]=at(14,3)
        packets.pop(4)
        report=op.preflight_observations(f,packets,as_of=at(29))
        w0,w1,w2,w3=report["waves"]
        self.assertEqual(w0["stream_coverage"]["relation"]["known"],11)
        self.assertEqual(w0["stream_coverage"]["relation"]["observed_zero"],8)
        self.assertEqual(w0["stream_coverage"]["relation"]["unknown"],1)
        self.assertEqual(w1["stream_coverage"]["behavior"]["status"],"LATE")
        self.assertEqual(w1["stream_coverage"]["behavior"]["known"],0)
        self.assertEqual(w2["stream_coverage"]["relation"]["status"],"MISSING")
        self.assertIsNone(w2["stream_coverage"]["relation"]["observed_zero"])
        self.assertEqual(w3["status"],"COMPLETE")
        self.assertEqual(report["complete_wave_count"],1)
        self.assertIsNone(report["candidate_panel_hash"])

    def test_pending_waves_and_future_receipts(self):
        f,packets=fixture()
        report=op.preflight_observations(f,packets[:2],as_of=at(7,1))
        self.assertEqual([w["status"] for w in report["waves"]],["PENDING"]*4)
        self.assertIn("PLANNED_WAVE_NOT_CLOSED",report["blockers"])
        report=op.preflight_observations(f,packets[:2],as_of=at(8))
        self.assertEqual(report["complete_wave_count"],1)
        with self.assertRaisesRegex(ValueError,"outside available"):
            op.preflight_observations(f,packets,as_of=at(8))
        for instant in (at(-1),at(60)):
            with self.assertRaisesRegex(ValueError,"retention window"):
                op.preflight_observations(f,[],as_of=instant)

    def test_nonpresent_and_withdrawal_are_not_absent_edges(self):
        f,packets=fixture()
        packets[0]["actor_status"][0]="ABSENT"
        for i in range(4):
            set_relation(packets[0],0,i,None)
            set_relation(packets[0],i,0,None)
        packets[-1]["actor_status"][0]="WITHDRAWN"
        packets[-1]["measurements"][0]=None
        report=op.preflight_observations(f,packets,as_of=at(29))
        self.assertIn("ACTOR_STATUS_DISAGREEMENT",report["blockers"])
        self.assertIn("WITHDRAWAL_REQUIRES_RESEARCH_GOVERNANCE_REVIEW",report["blockers"])
        self.assertEqual(report["waves"][0]["stream_coverage"]["relation"]["unknown"],6)
        self.assertIsNone(report["candidate_panel_hash"])
        set_relation(packets[0],0,1,0)
        with self.assertRaisesRegex(ValueError,"nonpresent-actor"):
            op.preflight_observations(f,packets,as_of=at(29))

    def test_strict_measurement_and_roster_shape(self):
        for row,message in (
            ({"known":[[0,1]],"positive":[]},"exclude self"),
            ({"known":[[1,4]],"positive":[True]},"positive targets"),
            ({"known":[[1,2]],"positive":[2]},"positive targets"),
            ({"known":[[1,2],[2,4]],"positive":[]},"nonadjacent"),
            ([None,1,0,0],"known runs")):
            f,packets=fixture()
            packets[0]["measurements"][0]=row
            with self.subTest(row=row),self.assertRaisesRegex(ValueError,message):
                op.preflight_observations(f,packets,as_of=at(29))
        for bad in (1.0,0,False):
            f,packets=fixture()
            packets[1]["measurements"][0]=bad
            with self.subTest(bad=bad),self.assertRaisesRegex(ValueError,"exact declared ordinal"):
                op.preflight_observations(f,packets,as_of=at(29))
        f,packets=fixture()
        packets[0]["measurements"].pop()
        with self.assertRaisesRegex(ValueError,"frozen actor order"):
            op.preflight_observations(f,packets,as_of=at(29))
        f,packets=fixture()
        packets[0]["schema"]="sociolab.observation-wave-packet.v1"
        with self.assertRaisesRegex(ValueError,"packet protocol binding mismatch"):
            op.preflight_observations(f,packets,as_of=at(29))

    def test_packet_identity_and_duplicate_revisions(self):
        for key,bad in (("protocol_hash","forged"),("source_system","other"),
                        ("instrument_revision","v2"),("wave_id","unknown"),("observed_at",at(8)),
                        ("actor_order",list(reversed(ACTORS)))):
            f,packets=fixture()
            packets[0][key]=bad
            with self.subTest(key=key),self.assertRaises(ValueError):
                op.preflight_observations(f,packets,as_of=at(29))
        f,packets=fixture()
        packets[2]["source_revision"]=packets[0]["source_revision"]
        with self.assertRaisesRegex(ValueError,"duplicate"):
            op.preflight_observations(f,packets,as_of=at(29))
        f,packets=fixture()
        packets[2]=deepcopy(packets[0])
        with self.assertRaisesRegex(ValueError,"duplicate"):
            op.preflight_observations(f,packets,as_of=at(29))

    def test_protocol_declaration_and_fixed_schedule_guards(self):
        oversized=protocol()
        oversized["actors"]=[f"p-{i:016x}" for i in range(1,blocks.MAX_ACTORS+2)]
        with self.assertRaisesRegex(ValueError,"fixed cohort requires"):
            op.freeze_observation_protocol(oversized)
        p=protocol()
        p["actors"][0]="real-name"
        with self.assertRaisesRegex(ValueError,"opaque"):
            op.freeze_observation_protocol(p)
        p=protocol()
        p["behavior"]["source_system"]=p["relation"]["source_system"]
        with self.assertRaisesRegex(ValueError,"distinct"):
            op.freeze_observation_protocol(p)
        p=protocol()
        p["waves"][2]["observed_at"]=at(20)
        with self.assertRaisesRegex(ValueError,"equal source-time"):
            op.freeze_observation_protocol(p)
        p=protocol()
        p["authorization"]["decision_at"]=at(1)
        with self.assertRaisesRegex(ValueError,"precede"):
            op.freeze_observation_protocol(p)
        f,packets=fixture()
        f["protocol"]["purpose"]="Changed after freeze."
        with self.assertRaisesRegex(ValueError,"does not replay"):
            op.preflight_observations(f,packets,as_of=at(29))

    def test_external_declaration_never_becomes_verified_authority(self):
        p=protocol()
        p["origin"]="external_observation"
        p["source_reference"]="https://example.invalid/study"
        with self.assertRaisesRegex(ValueError,"research-use declaration"):
            op.freeze_observation_protocol(p)
        # Fictional external declaration exercises the boundary; not real data.
        p["authorization"]["status"]="RESEARCH_USE_DECLARED"
        f,packets=fixture(p)
        r=op.preflight_observations(f,packets,as_of=at(29))
        self.assertEqual(r["origin"],"external_observation")
        self.assertEqual(r["structural_status"],"READY_FOR_SEPARATE_REVIEW")
        self.assertFalse(r["authorization_verified"])
        self.assertFalse(r["observations_admitted"])
        self.assertFalse(r["participant_consent_verified"])

    def test_complete_but_unsupported_model_input_keeps_blockers(self):
        f,packets=fixture()
        for p in packets:
            if p["stream"]=="behavior":
                p["measurements"]=[2,3,2,3]
            else:
                p["measurements"]=relation_rows(set())
        report=op.preflight_observations(f,packets,as_of=at(29))
        self.assertEqual(report["complete_wave_count"],4)
        self.assertIn("DECLARED_ORDINAL_ENDPOINTS_NOT_OBSERVED",report["blockers"])
        self.assertIn("SYMMETRIC_WAVES_UNSUPPORTED_BY_DIRECTED_PROFILE",report["blockers"])
        self.assertIsNone(report["candidate_panel_hash"])

    def test_actual_cli_freeze_preflight_and_strict_json(self):
        f,packets=fixture()
        with TemporaryDirectory() as temp:
            root=Path(temp)
            p,b,q=(root/x for x in ("protocol.json","frozen.json","packets.json"))
            p.write_text(json.dumps(f["protocol"]),encoding="utf-8")
            q.write_text(json.dumps(packets),encoding="utf-8")
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["observation","freeze",str(p)]),0)
            self.assertEqual(json.loads(out.getvalue()),f)
            b.write_text(out.getvalue(),encoding="utf-8")
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["observation","preflight",str(b),str(q),"--as-of",at(29)]),0)
            self.assertEqual(json.loads(out.getvalue()),op.preflight_observations(f,packets,as_of=at(29)))
            p.write_text('{"a":1,"a":2}',encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"duplicate JSON"):
                op.read_study_json(p)
            p.write_text('{"a":NaN}',encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"nonfinite"):
                op.read_study_json(p)

    def test_blank_private_template_and_actual_cli_template(self):
        f,packets=fixture()
        blank=op.observation_packet_template(f,stream="relation",wave_id="w0")
        self.assertEqual(blank["actor_order"],ACTORS)
        self.assertEqual(blank["actor_status"],["UNKNOWN"]*4)
        self.assertEqual(blank["measurements"],[{"known":[],"positive":[]} for _ in range(4)])
        self.assertIsNone(blank["received_at"])
        self.assertIsNone(blank["source_revision"])
        with self.assertRaises(ValueError):
            op.preflight_observations(f,[blank],as_of=at(8))
        with TemporaryDirectory() as temp:
            path=Path(temp)/"frozen.json"
            path.write_text(json.dumps(f),encoding="utf-8")
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["observation","template",str(path),"--stream","behavior","--wave-id","w0"]),0)
            self.assertEqual(json.loads(out.getvalue()),op.observation_packet_template(f,stream="behavior",wave_id="w0"))
