"""Independent estimator reference contract checks; no R process in core tests."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from sociolab import joint_rsiena_estimator as er
from sociolab import joint_rsiena_reference as rr
from sociolab.semantic_llm import _digest
from test_joint_rsiena_reference import archived as preceding, cell

ROOT=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"


def archived():
    grid,trajectory,budget=preceding()
    with (ROOT/"native-run-1-joint-rsiena-reference.json").open(encoding="utf-8") as f:
        reference=json.load(f)
    return grid,trajectory,budget["report"],reference


def write_fixture(folder):
    # A permuted effect order including non-diagonal covariance entries.
    (folder/"fit.tsv").write_text("key\tinitial\ttheta\ttarget\tmean\tsd\tse\ttconv\tfixed\tdiver\n"
        "beh avSim\t0.75\t0.5\t1\t1.01\t0.5\t1\t0.02\t0\t0\n"
        "rate net (p1)\t2.5\t2.4\t10\t10.02\t2\t0.5\t0.01\t0\t0\n"
        "simX\t0.4\t0.3\t2\t2.01\t1\t0.2\t0.01\t0\t0\n",encoding="utf-8")
    (folder/"fit-metadata.tsv").write_text("key\tvalue\nRSiena\t1.5.0\nR\t4.3.3\n"
        "replicates\t4000\nseed\t2\nbehavior_range\t4\nsimilarity_mean\t0.6\n"
        "tconv_max\t0.03\niteration_counter\t8123\nrestarted\t0\n",encoding="utf-8")
    np.savetxt(folder/"fit-moment-covariance.tsv",[[.25,.1,.05],[.1,4.,.3],[.05,.3,1.]],
        delimiter="\t")
    np.savetxt(folder/"fit-parameter-covariance.tsv",[[1.,.02,.03],[.02,.25,.01],[.03,.01,.04]],
        delimiter="\t")


class JointRSienaEstimatorTests(unittest.TestCase):
    def test_exact_actual_independent_simulator_reference_gate(self):
        grid,trajectory,budget,a=archived()
        self.assertEqual(a["head_sha"],"0b713ab7cc3843da0a5c2d85a392250d9b91eb9f")
        self.assertEqual(a["run_id"],46217710165)
        self.assertEqual((a["core_tests"],a["runtime_tests"]),(297,11))
        report=a["report"]
        self.assertEqual(er._previous(grid,trajectory,budget,report)["planned_period_paths_per_engine"],32768)
        self.assertTrue(report["summary"]["all_target_vectors_match"])
        self.assertEqual(sum(g["target_matches"] for g in report["summary"]["groups"]),52)
        self.assertEqual(report["summary"]["outside_mean_screen_count"],0)
        forged=deepcopy(report)
        forged["summary"]["outside_mean_screen_count"]=1
        forged["result_hash"]=_digest({k:v for k,v in forged.items() if k!="result_hash"})
        with self.assertRaisesRegex(ValueError,"exact archived"):
            er._previous(grid,trajectory,budget,forged)

    def test_reference_fit_parses_effect_order_and_covariance(self):
        with TemporaryDirectory() as t:
            folder=Path(t)
            write_fixture(folder)
            c=cell()
            report=er._read_fit(folder,c["design"],c["truth"],2)
        self.assertEqual(report["status"],"VALID_FIT")
        self.assertTrue(report["convergence_is_validated"])
        self.assertEqual(report["estimates"],[2.4,.3,.5])
        self.assertEqual(report["standard_errors"],[.5,.2,1.])
        self.assertEqual(report["targets"],c["design"]["targets"])
        np.testing.assert_allclose(report["parameter_covariance"],[[.25,.01,.02],[.01,.04,.03],[.02,.03,1.]])
        np.testing.assert_allclose(report["moment_covariance"],[[4.,.3,.1],[.3,1.,.05],[.1,.05,.25]])
        self.assertTrue(report["phase3_moment_check"]["moment_screen_passed"])
        self.assertFalse(report["path_audit_available"])

    def test_fixed_or_nonfinite_reference_fit_does_not_qualify(self):
        with TemporaryDirectory() as t:
            folder=Path(t)
            c=cell()
            write_fixture(folder)
            path=folder/"fit.tsv"
            path.write_text(path.read_text().replace("1\t0.02\t0\t0","NA\tNA\t1\t1"))
            r=er._read_fit(folder,c["design"],c["truth"],2)
            self.assertEqual(r["status"],"NOT_ESTIMABLE")
            self.assertIn("fixed_or_divergent_parameter",r["reasons"])
            self.assertIsNone(r["standard_errors"][2])
            self.assertIsNone(r["convergence_is_validated"])
            write_fixture(folder)
            path=folder/"fit-metadata.tsv"
            path.write_text(path.read_text().replace("tconv_max\t0.03","tconv_max\t0.6"))
            r=er._read_fit(folder,c["design"],c["truth"],2)
            self.assertEqual(r["status"],"VALID_FIT")
            self.assertFalse(r["convergence_is_validated"])

    def test_bad_parameter_identity_initial_and_seed_rejected(self):
        with TemporaryDirectory() as t:
            folder=Path(t)
            c=cell()
            write_fixture(folder)
            with self.assertRaisesRegex(ValueError,"runtime binding"):
                er._read_fit(folder,c["design"],c["truth"],3)
            path=folder/"fit.tsv"
            path.write_text(path.read_text().replace("simX\t0.4","simX\t0.5"))
            with self.assertRaisesRegex(ValueError,"initial vector"):
                er._read_fit(folder,c["design"],c["truth"],2)
            write_fixture(folder)
            path.write_text(path.read_text().replace("simX\t0.4","beh avSim\t0.4"))
            with self.assertRaisesRegex(ValueError,"effect identities"):
                er._read_fit(folder,c["design"],c["truth"],2)

    def test_whitened_moment_check_and_rank_failure(self):
        cov=np.array([[4.,1.],[1.,2.]])
        d=np.array([.1,-.2])
        r=er._moment_check(d,cov,[0.,0.])
        self.assertAlmostEqual(r["tconv_max"],np.sqrt(d@np.linalg.solve(cov,d)))
        np.testing.assert_allclose(r["tconv"],d/np.sqrt(np.diag(cov)))
        r=er._moment_check([1.,2.],[[1.,2.],[2.,4.]],[0.,0.])
        self.assertEqual(r["status"],"NOT_ESTIMABLE")
        self.assertIsNone(r["moment_screen_passed"])

    def test_matched_parameter_comparison_requires_alignment_and_valid_model(self):
        c=cell()["design"]
        a={"status":"VALID_FIT","estimates":[2.4,.3,.5],"standard_errors":[.5,.2,1.],
            "convergence_is_validated":True}
        b={**a,"estimates":[2.5,.4,.75],"targets":c["targets"],
            "behavior_range":4.,"similarity_mean":.6}
        alignment=er._alignment(c,b)
        self.assertTrue(alignment["targets_all_match"])
        self.assertTrue(alignment["calibration_matches"])
        r=er._parameter_comparison(c["parameter_names"],a,b,alignment)
        self.assertTrue(r["both_fit_converged"])
        self.assertAlmostEqual(r["parameters"][2]["absolute_difference"],.25)
        b["targets"]=[10.,2.,2.]
        self.assertIsNone(er._parameter_comparison(c["parameter_names"],a,b,er._alignment(c,b)))
        self.assertIsNone(er._parameter_comparison(c["parameter_names"],a,
            {**b,"status":"NOT_ESTIMABLE"},alignment))

    def test_all_panel_and_crosscheck_coverage_is_reported(self):
        run={"actor_count":40,"design_seed":17,"trajectory_seed":20261204}
        plan={"selected":[{"run":run}]}
        row={**run,"cusna":{"status":"VALID_FIT","convergence_is_validated":True},
            "rsiena":{"status":"NOT_ESTIMABLE","convergence_is_validated":None},
            "alignment":{"targets_all_match":True,"calibration_matches":True},"parameter_comparison":None,
            "crosschecks":{"cusna":{"status":"OK","comparison":{"outside_mean_screen_count":1},
                "moment_checks":{"cusna":{"moment_screen_passed":True},"rsiena":{"moment_screen_passed":False}}},
                "rsiena":{"status":"NOT_RUN"}}}
        r=er._summary([row],plan)
        self.assertEqual(r["planned_crosschecks"],2)
        self.assertEqual(r["completed_crosschecks"],1)
        self.assertEqual(r["groups"]["rsiena"]["valid_fits"],0)
        self.assertEqual(r["comparable_parameter_vectors"],0)
        self.assertEqual(r["crosscheck_outside_mean_screen_count"],1)
        self.assertEqual(r["crosscheck_moment_screen_passed_by_engine"],{"cusna":1,"rsiena":0})
        for bad in ([],[row,row]):
            with self.assertRaisesRegex(ValueError,"complete independent"):
                er._summary(bad,plan)
