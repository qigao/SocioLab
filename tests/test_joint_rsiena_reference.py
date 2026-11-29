"""Contracts for independent reference imports, effect alignment and diagnostics."""
from copy import deepcopy
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from sociolab import joint_rsiena_reference as rr
from sociolab.semantic_llm import _digest

ROOT=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"


def archived():
    with (ROOT/"native-run-1-joint-design-information.json").open(encoding="utf-8") as f:
        grid=json.load(f)["report"]
    with (ROOT/"native-run-1-joint-trajectory-recovery.json").open(encoding="utf-8") as f:
        trajectory=json.load(f)["report"]
    with (ROOT/"native-run-1-joint-budget-comparison.json").open(encoding="utf-8") as f:
        budget=json.load(f)
    return grid,trajectory,budget


def cell():
    return {"cell_hash":"synthetic-fixture","actor_count":20,"wave_count":2,
        "truth":[2.5,.4,.75],"design":{"parameter_names":["rate net (p1)","simX","beh avSim"],
            "targets":[10.,2.,1.],"behavior_preprocessing":{"range":4.,"similarity_mean":.6}}}


def reference():
    return {"parameter_names":cell()["design"]["parameter_names"],"replicates":100,
        "targets":[10.,2.,1.],"mean":[11.,2.1,1.2],"standard_deviation":[2.,1.,.5],
        "behavior_range":4.,"similarity_mean":.6,"seed":2}


def cusna():
    return {"replicates":100,"mean":[11.,2.,1.],"standard_deviation":[2.,1.,.5],"seed":1}


def write_fixture(folder):
    # Deliberately permute reference columns. Covariance follows that order.
    (folder/"metadata.tsv").write_text(
        "key\tvalue\nRSiena\t1.5.0\nR\t4.3.3\nreplicates\t100\nseed\t2\n"
        "behavior_range\t4\nsimilarity_mean\t0.6\n",encoding="utf-8")
    (folder/"reference.tsv").write_text("key\ttheta\ttarget\tmean\tsd\n"
        "beh avSim\t0.75\t1\t1.2\t0.5\nrate net (p1)\t2.5\t10\t11\t2\nsimX\t0.4\t2\t2.1\t1\n",
        encoding="utf-8")
    np.savetxt(folder/"covariance.tsv",np.array([[.25,.1,.05],[.1,4.,.3],[.05,.3,1.]]),
        delimiter="\t")


class JointRSienaReferenceTests(unittest.TestCase):
    def test_exact_actual_budget_and_design_evidence(self):
        grid,trajectory,a=archived()
        self.assertEqual(a["head_sha"],"bc73d159e699dc8ec5a54fcb59aad9290abb6be8")
        self.assertEqual(a["run_id"],46212944065)
        self.assertEqual((a["core_tests"],a["runtime_tests"]),(290,11))
        report=a["report"]
        self.assertEqual(rr._previous(grid,trajectory,report)["total_period_path_budget"],196608)
        self.assertEqual(report["new_period_paths_checked"],882156)
        self.assertEqual(report["summary"]["groups"]["full"]["converged_fits"],4)
        self.assertEqual(report["summary"]["groups"]["full"]["independent_moment_screen_passed_count"],4)
        self.assertEqual(report["summary"]["focal_error_delta_summary"]["beh avSim"]["full_coverage"]["higher_count"],4)
        forged=deepcopy(report)
        forged["summary"]["groups"]["full"]["converged_fits"]=3
        forged["result_hash"]=_digest({k:v for k,v in forged.items() if k!="result_hash"})
        with self.assertRaisesRegex(ValueError,"exact archived"):
            rr._previous(grid,trajectory,forged)

    def test_reference_table_maps_by_effect_identity_and_reorders_covariance(self):
        with TemporaryDirectory() as t:
            folder=Path(t)
            write_fixture(folder)
            r=rr._read_reference(folder,cell(),2,100)
        self.assertEqual(r["theta"],cell()["truth"])
        self.assertEqual(r["targets"],[10.,2.,1.])
        self.assertEqual(r["mean"],[11.,2.1,1.2])
        self.assertEqual(r["standard_deviation"],[2.,1.,.5])
        np.testing.assert_allclose(r["covariance"],[[4.,.3,.1],[.3,1.,.05],[.1,.05,.25]])
        self.assertFalse(r["reference_path_audit_available"])

    def test_reject_unmatched_effect_keys_parameters_and_runtime(self):
        with TemporaryDirectory() as t:
            folder=Path(t)
            path=folder/"reference.tsv"
            for old,new,reason in (("simX\t0.4","beh avSim\t0.4","effect identities"),
                                   ("simX\t0.4","simX\t0.5","frozen parameter"),
                                   ("1.2\t0.5","nan\t0.5","nonfinite")):
                write_fixture(folder)
                path.write_text(path.read_text().replace(old,new))
                with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                    rr._read_reference(folder,cell(),2,100)
            write_fixture(folder)
            with self.assertRaisesRegex(ValueError,"seed or replicate"):
                rr._read_reference(folder,cell(),3,100)
            meta=folder/"metadata.tsv"
            meta.write_text(meta.read_text().replace("1.5.0","1.6.4"))
            with self.assertRaisesRegex(ValueError,"runtime seed"):
                rr._read_reference(folder,cell(),2,100)

    def test_reference_covariance_must_match_sd(self):
        with TemporaryDirectory() as t:
            folder=Path(t)
            write_fixture(folder)
            np.savetxt(folder/"covariance.tsv",np.eye(3),delimiter="\t")
            with self.assertRaisesRegex(ValueError,"covariance differs"):
                rr._read_reference(folder,cell(),2,100)

    def test_independent_monte_carlo_comparison_is_not_paired_or_equivalence(self):
        r=rr._compare(cell(),cusna(),reference())
        self.assertTrue(r["targets_all_match"])
        self.assertEqual(r["target_match_count"],3)
        self.assertEqual(r["outside_mean_screen_count"],0)
        m=r["moments"][2]
        self.assertAlmostEqual(m["combined_mean_standard_error"],np.sqrt(.25/100+.25/100))
        self.assertAlmostEqual(m["difference_in_combined_mc_se_units"],.2/np.sqrt(.005))
        self.assertFalse(r["statistical_equivalence_claimed"])
        a=reference()
        a["targets"][1]+=1
        a["mean"][2]+=1
        a["similarity_mean"]+=.01
        r=rr._compare(cell(),cusna(),a)
        self.assertFalse(r["targets_all_match"])
        self.assertEqual(r["target_match_count"],2)
        self.assertEqual(r["outside_mean_screen_count"],1)
        self.assertAlmostEqual(r["similarity_mean_difference"],.01)

    def test_zero_variance_undefined_standardized_difference_is_retained(self):
        a,b=cusna(),reference()
        a["standard_deviation"]=[0.,0.,.5]
        b["standard_deviation"]=[0.,0.,.5]
        r=rr._compare(cell(),a,b)
        self.assertEqual(r["undefined_standardized_count"],2)
        self.assertEqual(r["moments"][0]["mean_screen_status"],"ZERO_VARIANCE_EQUAL")
        self.assertEqual(r["moments"][1]["mean_screen_status"],"ZERO_VARIANCE_DIFFERENT")
        self.assertIsNone(r["moments"][1]["difference_in_combined_mc_se_units"])
        self.assertIsNone(r["moments"][1]["rsiena_over_cusna_sd"])
        self.assertEqual(r["outside_mean_screen_count"],1)

    def test_complete_grid_and_adverse_results_are_retained(self):
        c=cell()
        p={"cells":[c],"seed_pairs":[{"cusna":1,"rsiena":2},{"cusna":3,"rsiena":4}]}
        a,b=cusna(),reference()
        first={"cell_hash":c["cell_hash"],"cusna":a,"rsiena":b,"comparison":rr._compare(c,a,b)}
        a,b={**a,"seed":3},{**b,"seed":4,"targets":[9.,2.,1.],"mean":[99.,2.1,1.2]}
        second={"cell_hash":c["cell_hash"],"cusna":a,"rsiena":b,"comparison":rr._compare(c,a,b)}
        r=rr._summary([first,second],p)
        self.assertFalse(r["all_target_vectors_match"])
        self.assertEqual(r["groups"][0]["moment_comparisons"],6)
        self.assertEqual(r["groups"][0]["target_matches"],5)
        self.assertEqual(r["outside_mean_screen_count"],1)
        for rows in ([first],[first,first],[first,second,second]):
            with self.assertRaisesRegex(ValueError,"complete independent"):
                rr._summary(rows,p)
