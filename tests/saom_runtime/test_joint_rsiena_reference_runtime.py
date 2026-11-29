"""Actual independent R/C++ RSiena reference against original cusna CPU."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from sociolab import joint_rsiena_reference as rr
from sociolab import joint_identification as ji
from sociolab.semantic_llm import _digest
from test_joint_rsiena_reference import archived

SCRIPT=Path(__file__).with_name("rsiena_fixed_moments.R")


class JointRSienaReferenceRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid,cls.trajectory,budget=archived()
        cls.budget=budget["report"]
        cls.plan=rr.freeze_joint_reference(cls.grid,cls.trajectory,cls.budget)

    def test_exact_fixed_design_and_reference_layout(self):
        p=self.plan
        self.assertEqual([(c["actor_count"],c["wave_count"]) for c in p["cells"]],[(20,2),(40,4)])
        self.assertEqual([c["parameter_count"] for c in p["cells"]],[11,15])
        self.assertEqual(p["planned_full_panel_replicates_per_engine"],16384)
        self.assertEqual(p["planned_period_paths_per_engine"],32768)
        self.assertEqual(p["reference_source"]["revision"],rr.RSIENA_REVISION)
        self.assertEqual(p,rr.freeze_joint_reference(self.grid,self.trajectory,self.budget))
        forged=deepcopy(p)
        forged["cells"][0]["truth"][0]+=1
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            rr.run_joint_reference(self.grid,self.trajectory,self.budget,forged,SCRIPT)

    def test_actual_independent_simulators_fixed_parameter_moments(self):
        report=rr.run_joint_reference(self.grid,self.trajectory,self.budget,self.plan,SCRIPT)
        print("JOINT_RSIENA_REFERENCE_PLAN_JSON="+json.dumps(report["plan"],sort_keys=True,allow_nan=False),flush=True)
        for row in report["rows"]:
            print("JOINT_RSIENA_REFERENCE_ROW_JSON="+json.dumps(row,sort_keys=True,allow_nan=False),flush=True)
        print("JOINT_RSIENA_REFERENCE_NATIVE_JSON="+json.dumps(
            {k:v for k,v in report.items() if k not in ("plan","rows")},
            sort_keys=True,allow_nan=False),flush=True)
        self.assertEqual(len(report["rows"]),4)
        self.assertEqual(report["cusna_period_paths_checked"],32768)
        self.assertEqual(report["rsiena_full_panel_replicates_completed"],16384)
        self.assertEqual(report["rsiena_nominal_period_paths"],32768)
        self.assertFalse(report["rsiena_period_path_audit_available"])
        for row in report["rows"]:
            ji._check_digest(row,"row_hash")
            cell=next(c for c in self.plan["cells"] if c["cell_hash"]==row["cell_hash"])
            self.assertEqual(row["rsiena"]["parameter_names"],cell["design"]["parameter_names"])
            self.assertEqual(row["rsiena"]["engine_version"],"1.5.0")
            self.assertEqual(row["rsiena"]["source_revision"],rr.RSIENA_REVISION)
            self.assertEqual(row["rsiena"]["replicates"],4096)
            self.assertEqual(row["cusna"]["replicates"],4096)
            self.assertNotEqual(row["cusna"]["seed"],row["rsiena"]["seed"])
            self.assertEqual(row["cusna"]["path_audit"]["period_paths_checked"],4096*cell["period_count"])
            self.assertFalse(row["cusna"]["path_audit"]["truncated_paths_detected"])
            self.assertEqual(row["comparison"],rr._compare(cell,row["cusna"],row["rsiena"]))
        self.assertEqual(report["summary"],rr._summary(report["rows"],self.plan))
        self.assertTrue(report["independent_simulator_comparison_executed"])
        for flag in ("independent_estimator_validated","statistical_equivalence_claimed",
                     "empirical_model_qualified","forecast_validated","causal_effect_identified",
                     "individual_simulated_paths_exported","network_mutated"):
            self.assertFalse(report[flag])
        ji._check_digest(report,"result_hash")
