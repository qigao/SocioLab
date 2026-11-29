"""Actual two-seed factorial joint-effect experiment on the frozen recovery design."""
from copy import deepcopy
import json
import unittest

import numpy as np
from cusna.saom.data import synthetic_panel

from sociolab import joint_identification as ji
from sociolab.semantic_llm import _digest
from test_journal_coevolution_runtime import build
from test_joint_identification import ARCHIVE, EXPECTED_HASH

SEEDS=[20261130,20261201]
REPLICATES=8192


class JointIdentificationRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ARCHIVE.open(encoding="utf-8") as stream:
            cls.recovery=json.load(stream)["report"]
        if cls.recovery["result_hash"]!=EXPECTED_HASH:
            raise ValueError("actual archived recovery report required")
        original=synthetic_panel(20,mean_degree=4,change_frac=0.25,seed=17)
        i=np.arange(20)
        initial=1+i%5
        behavior=np.column_stack((initial,np.clip(initial+i%3-1,1,5)))
        cls.network,cls.outcomes,cls.bundle=build(original.waves,behavior,"fixed-design-recovery-20")
        cls.plan=ji.freeze_joint_identification(cls.network,cls.outcomes,cls.bundle,cls.recovery,
            seeds=SEEDS,replicates=REPLICATES)

    def test_frozen_design_and_distinct_seed_constraints(self):
        args=(self.network,self.outcomes,self.bundle,self.recovery)
        self.assertEqual(self.plan["effect_indices"],[7,10])
        self.assertEqual(self.plan["design"],self.recovery["plan"]["design"])
        self.assertEqual(self.plan["condition_vectors"]["both"],self.recovery["plan"]["config"]["truth"])
        self.assertEqual(self.plan["total_period_path_budget"],65536)
        self.assertEqual(ji.freeze_joint_identification(*args,seeds=SEEDS,replicates=REPLICATES),self.plan)
        for seeds in ([SEEDS[0],SEEDS[0]],[1234,SEEDS[1]]):
            with self.subTest(seeds=seeds),self.assertRaisesRegex(ValueError,"seeds must differ"):
                ji.freeze_joint_identification(*args,seeds=seeds,replicates=REPLICATES)
        forged=deepcopy(self.plan)
        forged["condition_vectors"]["both"][7]=0.9
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            ji.run_joint_identification(*args,forged)

    def test_actual_factorial_and_local_moment_geometry(self):
        args=(self.network,self.outcomes,self.bundle,self.recovery)
        before=(self.network.content_hash,self.outcomes.content_hash,deepcopy(self.bundle))
        report=ji.run_joint_identification(*args,self.plan)
        print("JOINT_IDENTIFICATION_NATIVE_JSON="+json.dumps(report,sort_keys=True,allow_nan=False),flush=True)
        self.assertEqual(report["total_period_paths_checked"],65536)
        self.assertEqual([r["seed"] for r in report["seed_results"]],SEEDS)
        for row in report["seed_results"]:
            means={k:np.asarray(v["mean"]) for k,v in row["conditions"].items()}
            for name,weights in ji.CONTRASTS.items():
                np.testing.assert_allclose(row["contrasts"][name]["mean"],
                    sum(w*means[k] for k,w in weights.items()),atol=1e-10,rtol=0)
                self.assertEqual(row["contrasts"][name]["replicates"],8192)
            for condition in row["conditions"].values():
                self.assertEqual(condition["seed"],row["seed"])
                self.assertEqual(condition["replicates"],8192)
                self.assertEqual(condition["path_audit"]["period_paths_checked"],8192)
                self.assertFalse(condition["path_audit"]["truncated_paths_detected"])
                self.assertEqual(np.asarray(condition["derivative"]).shape,(11,11))
            g=row["local_geometry"]
            self.assertIn(g["status"],("OK","NOT_ESTIMABLE"))
            if g["status"]=="OK":
                self.assertEqual(g["whitened_rank"],11)
                self.assertEqual(g["nuisance_rank"],9)
                self.assertEqual(g["profiled_focal_rank"],2)
                single=np.asarray(g["linearized_focal_sd_by_mean_sample_size"]["1"])
                np.testing.assert_allclose(g["linearized_focal_sd_by_mean_sample_size"]["8192"],
                    single/np.sqrt(8192))
                self.assertEqual(len(g["known_effect_to_linearized_sd_single_path"]),2)
            else:
                self.assertIsNone(g["linearized_focal_covariance_single_path"])
        for name,row in report["independent_seed_contrast_comparison"].items():
            a,b=(r["contrasts"][name] for r in report["seed_results"])
            np.testing.assert_allclose(row["second_minus_first_mean"],np.asarray(b["mean"])-a["mean"])
        self.assertEqual(before,(self.network.content_hash,self.outcomes.content_hash,self.bundle))
        for flag in ("selection_behavior_effects_empirically_distinguished","parameter_recovery_qualified",
                     "forecast_validated","empirical_model_qualified","causal_effect_identified",
                     "statistical_equivalence_claimed","individual_paths_exported","network_mutated"):
            self.assertFalse(report[flag])
        ji._check_digest(report,"result_hash")
