"""Bounded matched budget and independent moment validation contracts."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from sociolab import joint_budget_comparison as bc
from sociolab import joint_identification as ji
from sociolab.semantic_llm import _digest

ROOT=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"


def archived():
    with (ROOT/"native-run-1-joint-design-information.json").open(encoding="utf-8") as stream:
        grid=json.load(stream)["report"]
    with (ROOT/"native-run-1-joint-trajectory-recovery.json").open(encoding="utf-8") as stream:
        prior=json.load(stream)
    return grid,prior


def fixture():
    selected,rows=[],[]
    for s in (1,2):
        run={"actor_count":80,"design_seed":17,"trajectory_seed":s}
        selected.append({"run":run})
        rows.append({**run,"baseline":{"status":"VALID_FIT","focal_errors":[1.,-2.],
            "fit":{"convergence_is_validated":False,"tconv_max":.8}},
            "full":{"status":"VALID_FIT","focal_errors":[.5,-3.],
                "fit":{"convergence_is_validated":True,"tconv_max":.1}},
            "independent_validation":{"baseline":{"status":"OK",
                "diagnostics":{"tconv_max":.9,"moment_screen_passed":False}},
                "full":{"status":"OK","diagnostics":{"tconv_max":.2,"moment_screen_passed":True}}}})
    return selected,rows


class JointBudgetComparisonTests(unittest.TestCase):
    def test_exact_archived_actual_nonconvergence_evidence(self):
        grid,a=archived()
        self.assertEqual(a["head_sha"],"754171b4fbf6fb93bd6fcbbf81fb0785beb9ef8f")
        self.assertEqual(a["run_id"],46211234079)
        self.assertEqual((a["core_tests"],a["runtime_tests"]),(283,11))
        r=a["report"]
        p=bc._previous(r)
        self.assertEqual(p["previous_result_hash"],grid["result_hash"])
        self.assertEqual(r["total_period_paths_checked"],294936)
        self.assertEqual(sum(g["valid_fits"] for g in r["summary"]["groups"]),16)
        self.assertEqual(sum(g["converged_fits"] for g in r["summary"]["groups"]),0)
        forged=deepcopy(r)
        forged["summary"]["groups"][0]["converged_fits"]=1
        forged["result_hash"]=_digest({k:v for k,v in forged.items() if k!="result_hash"})
        with self.assertRaisesRegex(ValueError,"exact archived"):
            bc._previous(forged)

    def test_budget_accounting_preserves_original_defaults(self):
        self.assertEqual(bc._replicates(bc.FULL_BUDGET),65320)
        self.assertEqual(4*3*(1+bc._replicates(bc.FULL_BUDGET)+2*bc.VALIDATION_REPLICATES),882156)

    def test_independent_moment_check_matches_direct_covariance_solve(self):
        x=np.array([[0.,0.],[1.,2.],[3.,1.],[4.,5.],[2.,7.]])
        target=np.array([1.,3.])
        r=bc._residual_diagnostics(x,target)
        mean=x.mean(axis=0)
        cov=np.cov(x.T,ddof=1)
        d=mean-target
        self.assertEqual(r["status"],"OK")
        np.testing.assert_allclose(r["tconv"],d/np.sqrt(np.diag(cov)))
        self.assertAlmostEqual(r["tconv_max"],np.sqrt(d@np.linalg.solve(cov,d)))
        np.testing.assert_allclose(r["mean_standard_error"],np.sqrt(np.diag(cov)/len(x)))
        self.assertFalse(r["moment_screen_passed"])
        r=bc._residual_diagnostics(x,mean)
        self.assertTrue(r["moment_screen_passed"])
        self.assertEqual(r["tconv_max"],0.)
        self.assertEqual(r["screen_meaning"],"INDEPENDENT_FIXED_ESTIMATE_MOMENT_CHECK_NOT_NEW_FIT_CONVERGENCE")

    def test_rank_deficient_validation_is_unavailable_not_zero(self):
        x=np.array([[0.,0.],[1.,2.],[2.,4.],[3.,6.]])
        r=bc._residual_diagnostics(x,x.mean(axis=0))
        self.assertEqual(r["status"],"NOT_ESTIMABLE")
        self.assertIsNone(r["tconv_max"])
        self.assertIsNone(r["moment_screen_passed"])
        with self.assertRaisesRegex(ValueError,"more replicate"):
            bc._residual_diagnostics(np.eye(2),[0.,0.])
        x[0,0]=np.nan
        with self.assertRaisesRegex(ValueError,"nonfinite"):
            bc._residual_diagnostics(x,[0.,0.])

    def test_matched_budget_summary_separates_error_from_convergence(self):
        selected,rows=fixture()
        r=bc._summary(rows,selected)
        self.assertEqual(r["groups"]["baseline"]["converged_fits"],0)
        self.assertEqual(r["groups"]["full"]["converged_fits"],2)
        self.assertEqual(r["groups"]["full"]["independent_moment_screen_passed_count"],2)
        self.assertEqual(r["focal_error_delta_summary"]["simX"]["full_coverage"]["lower_count"],2)
        self.assertEqual(r["focal_error_delta_summary"]["beh avSim"]["full_coverage"]["higher_count"],2)
        self.assertEqual(r["independent_moment_delta_summary"]["full_coverage"]["lower_count"],2)

    def test_unavailable_full_fit_and_validation_retain_planned_denominator(self):
        selected,rows=fixture()
        rows[0]["full"]={"status":"NUMERICAL_FAILURE","fit":None,"focal_errors":None}
        rows[0]["independent_validation"]["full"]={"status":"NOT_RUN","diagnostics":None}
        r=bc._summary(rows,selected)
        g=r["groups"]["full"]
        self.assertEqual(g["planned_fits"],2)
        self.assertEqual(g["valid_fits"],1)
        self.assertEqual(g["numerical_failures"],1)
        self.assertIsNone(g["full_valid_fit_error_metrics"])
        self.assertEqual(g["independent_validation_available"],1)
        self.assertIsNone(g["full_coverage_mean_validation_tconv_max"])
        self.assertIsNone(r["focal_error_delta_summary"]["simX"]["full_coverage"])
        self.assertEqual(r["independent_moment_delta_summary"]["available_pairs"],1)
        self.assertIsNone(r["independent_moment_delta_summary"]["full_coverage"])
        for bad in (rows[:-1],rows+[rows[0]],rows[:-1]+[rows[0]]):
            with self.assertRaisesRegex(ValueError,"complete matched"):
                bc._summary(bad,selected)

    def test_no_invalid_estimate_replacement_for_validation(self):
        failed=bc._validate_estimate(None,None,{"status":"NUMERICAL_FAILURE"},123,4096)
        self.assertEqual(failed["status"],"NOT_RUN")
        self.assertEqual(failed["reason"],"no_diagnostically_valid_fit")
        self.assertIsNone(failed["path_audit"])
        class Panel:
            waves=[0,1]
        invalid={"status":"VALID_FIT","fit":{"estimates":[21.,1.,0.]},
            "truth":[2.5,1.5,0.]}
        r=bc._validate_estimate(Panel(),None,invalid,123,4096)
        self.assertEqual(r["reason"],"estimate_outside_declared_simulation_envelope")
        self.assertIsNone(r["diagnostics"])
