"""Trajectory recovery evidence, schedule, state and aggregate boundaries."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from sociolab import joint_trajectory_recovery as tr
from sociolab import joint_identification as ji
from sociolab import joint_design_information as di
from sociolab.semantic_llm import _digest

ARCHIVE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-joint-design-information.json"


def archived():
    with ARCHIVE.open(encoding="utf-8") as stream:
        return json.load(stream)


def fixture():
    runs=[{"actor_count":n,"design_seed":17,"trajectory_seed":s}
        for n in (40,80) for s in (1,2)]
    plan={"actor_counts":[40,80],"wave_counts":[2,4],"runs":runs}
    rows=[]
    for run in runs:
        first=[1.,2.] if run["trajectory_seed"]==1 else [-1.,-2.]
        second=[x/2 for x in first]
        rows.append({**run,"fits":{"2":{"status":"VALID_FIT","focal_errors":first,
            "fit":{"convergence_is_validated":False}},
            "4":{"status":"VALID_FIT","focal_errors":second,
            "fit":{"convergence_is_validated":True}}}})
    return plan,rows


class JointTrajectoryRecoveryTests(unittest.TestCase):
    def test_exact_actual_design_evidence(self):
        a=archived()
        self.assertEqual(a["head_sha"],"667181d82a3d34fea4f0e5142e7eaf963ad246d4")
        self.assertEqual(a["run_id"],46210217529)
        self.assertEqual((a["core_tests"],a["runtime_tests"]),(276,8))
        report=a["report"]
        self.assertEqual(tr._previous(report)["total_period_path_budget"],196608)
        self.assertEqual(len(report["rows"]),24)
        self.assertTrue(all(r["local_geometry"]["status"]=="OK" for r in report["rows"]))
        changed=deepcopy(report)
        changed["summary"]["groups"][0]["status"]="NOT_ESTIMABLE"
        changed["result_hash"]=_digest({k:v for k,v in changed.items() if k!="result_hash"})
        with self.assertRaisesRegex(ValueError,"exact archived"):
            tr._previous(changed)

    def test_distinct_seed_domains_and_frozen_path_budget(self):
        seeds=[]
        for n in tr.ACTOR_COUNTS:
            for d in tr.DESIGN_SEEDS:
                for s in tr.GENERATION_SEEDS:
                    seeds += [tr._seed(s,n,d,m) for m in range(3)]
                    seeds += [tr._seed(tr.FIT_SEED_DOMAIN,s,n,d,w) for w in tr.WAVE_COUNTS]
        self.assertEqual(len(seeds),40)
        self.assertEqual(len(set(seeds)),40)
        self.assertTrue(all(0<=s<2**62 for s in seeds))
        self.assertEqual(tr._fit_replicates(),9216)
        self.assertEqual(8*(3+4*tr._fit_replicates()),294936)

    def test_state_validation_does_not_recode_invalid_endpoints(self):
        x=np.array([[0,1],[0,0]],dtype=np.uint8)
        z=np.array([1,5],dtype=np.int32)
        tr._validate_state(x,z,2)
        for invalid in (np.array([[1,1],[0,0]],dtype=np.uint8),
                        np.array([[0,2],[0,0]],dtype=np.uint8),x.astype(float),x[:1]):
            with self.assertRaisesRegex(ValueError,"binary directed"):
                tr._validate_state(invalid,z,2)
        for invalid in (np.array([0,5]),np.array([1,6]),z.astype(float),z[:1]):
            with self.assertRaisesRegex(ValueError,"bounded ordinal"):
                tr._validate_state(x,invalid,2)
        self.assertNotEqual(tr._state_hash(x,z),tr._state_hash(x,z[::-1]))

    def test_generated_prefix_keeps_exact_wave_identity(self):
        panel=di._panel(40,17,4)
        short=tr._prefix(panel,2)
        self.assertEqual(short.waves,panel.waves[:2])
        self.assertEqual(short.dataset_id,panel.dataset_id)
        self.assertNotEqual(short.content_hash,panel.content_hash)
        self.assertEqual(tr._prefix(panel,4),panel)

    def test_all_valid_and_converged_subsets_are_distinct(self):
        plan,rows=fixture()
        r=tr._summary(rows,plan)
        self.assertEqual(len(r["groups"]),4)
        g=r["groups"][0]
        self.assertEqual(g["valid_fits"],2)
        self.assertEqual(g["converged_fits"],0)
        self.assertEqual(g["nonconverged_valid_fits"],2)
        self.assertIsNone(g["converged_subset_error_metrics"])
        self.assertEqual(g["full_valid_fit_error_metrics"]["simX"]["rmse"],1)
        self.assertAlmostEqual(g["full_valid_fit_error_metrics"]["beh avSim"]["descriptive_error_sd"],2*np.sqrt(2))
        self.assertEqual(r["groups"][1]["converged_fits"],2)
        for c in r["nested_wave_pairs"]:
            self.assertEqual(c["valid_pairs"],2)
            self.assertEqual(c["full_pair_comparison"]["simX"]["lower_error_pairs"],2)
            self.assertEqual(c["full_pair_comparison"]["beh avSim"]["mean_absolute_error_delta"],-1.)

    def test_numerical_failure_never_shrinks_full_denominator(self):
        plan,rows=fixture()
        rows[0]["fits"]["4"]={"status":"NUMERICAL_FAILURE","fit":None,"focal_errors":None}
        r=tr._summary(rows,plan)
        g=r["groups"][1]
        self.assertEqual((g["planned_fits"],g["valid_fits"],g["numerical_failures"]),(2,1,1))
        self.assertIsNone(g["full_valid_fit_error_metrics"])
        self.assertEqual(g["converged_subset_count"],1)
        self.assertIsNone(g["converged_subset_error_metrics"]["simX"]["descriptive_error_sd"])
        self.assertEqual(r["nested_wave_pairs"][0]["valid_pairs"],1)
        self.assertIsNone(r["nested_wave_pairs"][0]["full_pair_comparison"])
        for bad in (rows[:-1],rows+[rows[0]],rows[:-1]+[rows[0]]):
            with self.assertRaisesRegex(ValueError,"complete distinct"):
                tr._summary(bad,plan)

    def test_known_numerical_rejections_are_not_structural_errors(self):
        for msg in tr.NUMERICAL_REJECTIONS|{"upstream SAOM returned nonfinite theta"}:
            self.assertEqual(tr._numerical_reason(ValueError(msg)),msg)
        for msg in ("upstream SAOM returned invalid theta shape or type",
                    "upstream coevolution reached its CPU path step limit",
                    "unrelated programming error"):
            self.assertIsNone(tr._numerical_reason(ValueError(msg)))
