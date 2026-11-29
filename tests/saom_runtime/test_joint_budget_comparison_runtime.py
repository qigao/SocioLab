"""Actual original full-budget fits and independently resimulated moment residuals."""
from copy import deepcopy
import json
import unittest

from sociolab import joint_budget_comparison as bc
from sociolab import joint_trajectory_recovery as tr
from sociolab import joint_identification as ji
from sociolab.semantic_llm import _digest
from test_joint_budget_comparison import archived


class JointBudgetComparisonRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid,archive=archived()
        cls.previous=archive["report"]
        cls.plan=bc.freeze_joint_budget_comparison(cls.grid,cls.previous)

    def test_exact_matched_high_information_design_and_independent_streams(self):
        plan=self.plan
        self.assertEqual(plan["actor_count"],80)
        self.assertEqual(plan["wave_count"],4)
        self.assertEqual(plan["baseline_replicates_per_panel"],9216)
        self.assertEqual(plan["full_replicates_per_panel"],65320)
        self.assertEqual(plan["total_period_path_budget"],882156)
        self.assertEqual(len(plan["selected"]),4)
        self.assertEqual({bc._run_key(x["run"]) for x in plan["selected"]},
            {bc._run_key(r) for r in self.previous["rows"] if r["actor_count"]==80})
        used={s for run in self.previous["plan"]["runs"] for s in
            run["period_seeds"]+list(run["fit_seeds"].values())}
        seeds={row["independent_validation_seed"] for row in plan["selected"]}
        self.assertEqual(len(seeds),4)
        self.assertFalse(used&seeds)
        self.assertEqual(bc.freeze_joint_budget_comparison(self.grid,self.previous),plan)
        forged=deepcopy(plan)
        forged["selected"][0]["independent_validation_seed"]+=1
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            bc.run_joint_budget_comparison(self.grid,self.previous,forged)

    def test_actual_full_budget_fits_and_independent_fixed_estimate_checks(self):
        report=bc.run_joint_budget_comparison(self.grid,self.previous,self.plan)
        print("JOINT_BUDGET_COMPARISON_PLAN_JSON="+json.dumps(report["plan"],sort_keys=True,allow_nan=False),flush=True)
        for row in report["rows"]:
            print("JOINT_BUDGET_COMPARISON_ROW_JSON="+json.dumps(row,sort_keys=True,allow_nan=False),flush=True)
        print("JOINT_BUDGET_COMPARISON_NATIVE_JSON="+json.dumps(
            {k:v for k,v in report.items() if k not in ("plan","rows")},
            sort_keys=True,allow_nan=False),flush=True)
        self.assertEqual(len(report["rows"]),4)
        self.assertEqual(report["new_period_paths_planned"],882156)
        self.assertLessEqual(report["new_period_paths_checked"],882156)
        checked=0
        for row in report["rows"]:
            ji._check_digest(row,"row_hash")
            old,new=row["baseline"],row["full"]
            self.assertEqual(bc._fit_binding(old),bc._fit_binding(new))
            self.assertEqual(old["fit"]["convergence_status"],"NOT_CONVERGED")
            self.assertEqual(new["planned_period_paths"],3*65320)
            self.assertFalse(new["path_audit"]["truncated_paths_detected"])
            self.assertEqual(row["generation_path_audit"]["period_paths_checked"],3)
            checked+=3+new["path_audit"]["period_paths_checked"]
            if new["status"]=="VALID_FIT":
                self.assertEqual(new["path_audit"]["period_paths_checked"],3*65320)
                self.assertEqual(new["fit"]["diagnostics"]["targets"],old["targets"])
                self.assertEqual(new["fit"]["theta_trace"][0],old["initial"])
            else:
                self.assertEqual(new["status"],"NUMERICAL_FAILURE")
                self.assertTrue(new["reason"])
            a,b=(row["independent_validation"][name] for name in ("baseline","full"))
            self.assertEqual(a["seed"],b["seed"])
            for item in (a,b):
                self.assertIn(item["status"],("OK","NOT_ESTIMABLE","NOT_RUN"))
                if item["path_audit"] is None:
                    self.assertEqual(item["status"],"NOT_RUN")
                    self.assertTrue(item["reason"])
                    continue
                self.assertEqual(item["path_audit"]["period_paths_checked"],3*4096)
                self.assertFalse(item["path_audit"]["truncated_paths_detected"])
                checked+=item["path_audit"]["period_paths_checked"]
                self.assertEqual(item["diagnostics"]["targets"],old["targets"])
                if item["status"]=="OK":
                    self.assertEqual(item["diagnostics"]["covariance_rank"],15)
                    self.assertEqual(item["diagnostics"]["moment_screen_passed"],
                        item["diagnostics"]["max_abs_tconv"]<.1 and item["diagnostics"]["tconv_max"]<.25)
        self.assertEqual(report["new_period_paths_checked"],checked)
        self.assertEqual(report["summary"],bc._summary(report["rows"],self.plan["selected"]))
        for flag in ("historical_baseline_fit_paths_rerun","independent_estimator_validated",
                     "empirical_model_qualified","forecast_validated","causal_effect_identified",
                     "sample_size_recommendation_established","network_mutated"):
            self.assertFalse(report[flag])
        ji._check_digest(report,"result_hash")
