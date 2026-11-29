"""Genuine cusna local geometry across fixed synthetic population/wave designs."""
from copy import deepcopy
import json
import unittest

import numpy as np

from sociolab import joint_design_information as di
from sociolab import joint_identification as ji
from sociolab.semantic_llm import _digest
from test_joint_design_information import archived


class JointDesignInformationRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous=archived()["report"]
        cls.plan=di.freeze_joint_design_information(cls.previous)

    def test_actual_upstream_layout_and_nested_design_bindings(self):
        plan=self.plan
        self.assertEqual(len(plan["cells"]),12)
        self.assertEqual(plan["total_period_path_budget"],196608)
        self.assertEqual(di.freeze_joint_design_information(self.previous),plan)
        for cell in plan["cells"]:
            n,w,p=cell["actor_count"],cell["wave_count"],cell["period_count"]
            self.assertEqual(p,w-1)
            self.assertEqual(cell["parameter_count"],2*p+9)
            self.assertEqual(cell["effect_indices"],[2*p+5,2*p+8])
            self.assertEqual(cell["truth"][:p],[2.5]*p)
            self.assertEqual(cell["truth"][p:2*p],[1.5]*p)
            self.assertEqual(cell["design"]["behavior_preprocessing"]["overall_mean"],3.)
            self.assertTrue(all(row["edge_count"]==4*n for row in cell["wave_summary"]))
            if w==4:
                short=next(c for c in plan["cells"] if c["design_seed"]==cell["design_seed"]
                    and c["actor_count"]==n and c["wave_count"]==2)
                self.assertEqual(short["wave_summary"],cell["wave_summary"][:2])
        forged=deepcopy(plan)
        forged["cells"][0]["truth"][0]=2.7
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            di.run_joint_design_information(self.previous,forged)

    def test_actual_actor_wave_information_grid(self):
        report=di.run_joint_design_information(self.previous,self.plan)
        # Keep separately framed JSON records to avoid an oversized log
        # line; the complete result hash binds plan, rows and summary.
        print("JOINT_DESIGN_INFORMATION_PLAN_JSON="+json.dumps(report["plan"],sort_keys=True,allow_nan=False),flush=True)
        for row in report["rows"]:
            print("JOINT_DESIGN_INFORMATION_ROW_JSON="+json.dumps(row,sort_keys=True,allow_nan=False),flush=True)
        print("JOINT_DESIGN_INFORMATION_NATIVE_JSON="+json.dumps(
            {k:v for k,v in report.items() if k not in ("plan","rows")},
            sort_keys=True,allow_nan=False),flush=True)
        self.assertEqual(report["total_period_paths_checked"],196608)
        self.assertEqual(len(report["rows"]),24)
        self.assertEqual(len(report["summary"]["groups"]),6)
        self.assertEqual(len(report["summary"]["comparisons"]),7)
        for row in report["rows"]:
            ji._check_digest(row,"row_hash")
            p=row["parameter_count"]
            self.assertEqual(np.asarray(row["moment"]["derivative"]).shape,(p,p))
            self.assertEqual(np.asarray(row["moment"]["covariance"]).shape,(p,p))
            self.assertEqual(row["moment"]["replicates"],4096)
            self.assertEqual(row["moment"]["path_audit"]["period_paths_checked"],4096*row["period_count"])
            self.assertFalse(row["moment"]["path_audit"]["truncated_paths_detected"])
            g=row["local_geometry"]
            self.assertIn(g["status"],("OK","NOT_ESTIMABLE"))
            if g["status"]=="OK":
                self.assertEqual(g["whitened_rank"],p)
                self.assertEqual(g["nuisance_rank"],p-2)
                self.assertEqual(g["profiled_focal_rank"],2)
                self.assertEqual(len(g["known_effect_to_linearized_sd_single_path"]),2)
            else:
                self.assertIsNone(g["linearized_focal_covariance_single_path"])
        self.assertEqual(report["row_hashes"],[row["row_hash"] for row in report["rows"]])
        self.assertEqual(report["summary"],di._summarize(report["rows"],self.plan["actor_counts"],
            self.plan["wave_counts"],self.plan["design_seeds"],self.plan["simulation_seeds"]))
        for flag in ("minimum_sample_size_established","parameter_recovery_qualified",
                     "empirical_model_qualified","forecast_validated","causal_effect_identified",
                     "individual_paths_exported","network_mutated"):
            self.assertFalse(report[flag])
        ji._check_digest(report,"result_hash")
