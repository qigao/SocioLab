"""Native independent estimation and cross-engine moment reference."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from sociolab import joint_rsiena_estimator as er
from sociolab import joint_identification as ji
from sociolab.semantic_llm import _digest
from test_joint_rsiena_estimator import archived

FIT=Path(__file__).with_name("rsiena_joint_fit.R")
MOMENT=Path(__file__).with_name("rsiena_fixed_moments.R")


class JointRSienaEstimatorRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid,cls.trajectory,cls.budget,archive=archived()
        cls.reference=archive["report"]
        cls.plan=er.freeze_joint_estimator_reference(cls.grid,cls.trajectory,cls.budget,cls.reference)

    def test_frozen_matched_generated_panel_inputs(self):
        p=self.plan
        self.assertEqual(len(p["selected"]),2)
        self.assertEqual([er.bc._run_key(x["run"]) for x in p["selected"]],list(er.SELECTION))
        self.assertEqual(p["cusna_fit_replicates_per_panel"],65320)
        self.assertEqual(p["planned_cusna_period_paths"],441078)
        self.assertEqual(p["planned_rsiena_fit_phase3_replicates"],8000)
        self.assertEqual(p["planned_rsiena_crosscheck_replicates"],16384)
        self.assertEqual(p,er.freeze_joint_estimator_reference(self.grid,self.trajectory,self.budget,self.reference))
        forged=deepcopy(p)
        forged["selected"][0]["initial"][0]+=1
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            er.run_joint_estimator_reference(self.grid,self.trajectory,self.budget,self.reference,forged,FIT,MOMENT)

    def test_actual_independent_estimation_and_fixed_estimate_crosschecks(self):
        report=er.run_joint_estimator_reference(self.grid,self.trajectory,self.budget,self.reference,self.plan,FIT,MOMENT)
        print("JOINT_RSIENA_ESTIMATOR_PLAN_JSON="+json.dumps(report["plan"],sort_keys=True,allow_nan=False),flush=True)
        for row in report["rows"]:
            print("JOINT_RSIENA_ESTIMATOR_ROW_JSON="+json.dumps(row,sort_keys=True,allow_nan=False),flush=True)
        print("JOINT_RSIENA_ESTIMATOR_NATIVE_JSON="+json.dumps(
            {k:v for k,v in report.items() if k not in ("plan","rows")},
            sort_keys=True,allow_nan=False),flush=True)
        self.assertEqual(len(report["rows"]),2)
        self.assertEqual(report["rsiena_fit_phase3_replicates_completed"],8000)
        self.assertLessEqual(report["cusna_period_paths_checked"],441078)
        self.assertEqual(report["summary"]["planned_crosschecks"],4)
        checked=0
        for row in report["rows"]:
            ji._check_digest(row,"row_hash")
            c,r=row["cusna"],row["rsiena"]
            self.assertEqual(c["fit"]["parameter_names"],r["parameter_names"])
            self.assertEqual(c["fit"]["initial_theta"],row["initial"])
            self.assertEqual(r["requested_initial"],row["initial"])
            self.assertEqual(c["fit"]["behavior_preprocessing"],row["ordinary_design"]["behavior_preprocessing"])
            self.assertEqual(r["source_revision"],er.rr.RSIENA_REVISION)
            self.assertEqual(r["phase3_replicates"],4000)
            self.assertEqual(c["fit"]["n_simulations"],65320)
            self.assertFalse(c["fit"]["simulation_diagnostics"]["truncated_paths_detected"])
            checked+=3+c["fit"]["simulation_diagnostics"]["period_paths_checked"]
            self.assertEqual(row["parameter_comparison"],er._parameter_comparison(
                row["ordinary_design"]["parameter_names"],c,r,row["alignment"]))
            for name,check in row["crosschecks"].items():
                if check["status"]=="NOT_RUN":
                    self.assertTrue(check["reason"])
                    continue
                self.assertEqual(check["status"],"OK")
                self.assertEqual(check["estimates"],row[name]["estimates"])
                self.assertEqual(check["cusna"]["replicates"],4096)
                self.assertEqual(check["rsiena"]["replicates"],4096)
                self.assertEqual(check["cusna"]["path_audit"]["period_paths_checked"],3*4096)
                checked+=3*4096
                self.assertEqual(check["comparison"],er.rr._compare(
                    {"design":row["ordinary_design"],"truth":check["estimates"]},
                    check["cusna"],check["rsiena"]))
        self.assertEqual(report["cusna_period_paths_checked"],checked)
        self.assertEqual(report["summary"],er._summary(report["rows"],self.plan))
        self.assertEqual(report["rsiena_crosscheck_replicates_completed"],
            report["summary"]["completed_crosschecks"]*4096)
        self.assertTrue(report["independent_estimator_comparison_executed"])
        for flag in ("independent_estimator_equivalence_established","generating_parameter_recovery_claimed",
                     "empirical_model_qualified","forecast_validated","causal_effect_identified","network_mutated"):
            self.assertFalse(report[flag])
        ji._check_digest(report,"result_hash")
