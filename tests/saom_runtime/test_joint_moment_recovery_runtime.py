"""Actual fixed-design cusna Monte Carlo truth recovery; never empirical evidence."""
from copy import deepcopy
import json
import unittest

import numpy as np
from cusna.saom.data import synthetic_panel

from sociolab import joint_moment_recovery as mr
from sociolab.journal_coevolution import inspect_joint_journal_model
from sociolab.semantic_llm import _digest
from test_journal_coevolution_runtime import build
from test_joint_moment_recovery import CONFIG


class NativeJointMomentRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original=synthetic_panel(20,mean_degree=4,change_frac=0.25,seed=17)
        i=np.arange(20)
        initial=1+i%5
        behavior=np.column_stack((initial,np.clip(initial+i%3-1,1,5)))
        cls.network,cls.outcomes,cls.bundle=build(original.waves,behavior,"fixed-design-recovery-20")
        cls.plan=mr.freeze_joint_moment_recovery(cls.network,cls.outcomes,cls.bundle,CONFIG)

    def test_plan_replays_design_and_rejects_rehashed_design_changes(self):
        args=(self.network,self.outcomes,self.bundle)
        original=inspect_joint_journal_model(*args)
        self.assertEqual(self.plan["design"]["targets"],original["model"]["targets"])
        self.assertEqual(self.plan["design"]["behavior_preprocessing"],original["model"]["behavior_preprocessing"])
        self.assertEqual(self.plan["design"]["parameter_names"],original["model"]["parameter_names"])
        self.assertEqual(self.plan["total_period_path_budget"],59904)
        self.assertEqual(mr.freeze_joint_moment_recovery(*args,CONFIG),self.plan)
        forged=deepcopy(self.plan)
        forged["design"]["behavior_preprocessing"]["overall_mean"]+=1
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            mr.run_joint_moment_recovery(*args,forged)

    def test_original_estimator_recovers_independent_simulated_moments(self):
        args=(self.network,self.outcomes,self.bundle)
        before=(self.network.content_hash,self.outcomes.content_hash,deepcopy(self.bundle),
            inspect_joint_journal_model(*args))
        r=mr.run_joint_moment_recovery(*args,self.plan)
        print("JOINT_MOMENT_RECOVERY_NATIVE_JSON="+json.dumps(r,sort_keys=True,allow_nan=False),flush=True)
        self.assertEqual(r["total_period_paths_checked"],59904)
        self.assertEqual(r["reference"]["seed"],CONFIG["reference_seed"])
        self.assertEqual(r["fit"]["seed"],CONFIG["fit_seed"])
        self.assertEqual(r["reference"]["replicates"],8192)
        self.assertEqual(r["fit"]["replicates"],35328)
        self.assertEqual(r["fit"]["diagnostics"]["targets"],r["reference"]["mean"])
        self.assertEqual(r["fit"]["initial"],CONFIG["initial"])
        self.assertEqual(len(r["fit"]["estimates"]),11)
        self.assertIn(r["fit"]["convergence_status"],("CONVERGED","NOT_CONVERGED"))
        self.assertEqual(r["fit"]["convergence_is_validated"],r["fit"]["convergence_status"]=="CONVERGED")
        v=r["validation"]
        for sub in (r["reference"],v["truth"],v["estimated"]):
            self.assertEqual(np.asarray(sub["derivative"]).shape,(11,11))
            self.assertEqual(np.asarray(sub["covariance"]).shape,(11,11))
            self.assertEqual(len(sub["standard_deviation"]),11)
            self.assertFalse(sub["path_audit"]["truncated_paths_detected"])
        self.assertEqual(v["truth"]["seed"],CONFIG["validation_seed"])
        self.assertEqual(v["estimated"]["seed"],CONFIG["validation_seed"])
        np.testing.assert_allclose(v["paired_mean_differences"],
            np.asarray(v["estimated"]["mean"])-np.asarray(v["truth"]["mean"]),atol=1e-10,rtol=0)
        np.testing.assert_allclose(r["fit"]["parameter_errors"],
            np.asarray(r["fit"]["estimates"])-np.asarray(CONFIG["truth"]),rtol=0,atol=0)
        for flag in ("parameter_recovery_qualified","empirical_model_qualified","forecast_validated",
                     "causal_effect_identified","network_mutated"):
            self.assertFalse(r[flag])
        self.assertEqual(r["result_hash"],_digest({k:v for k,v in r.items() if k!="result_hash"}))
        self.assertEqual(before,(self.network.content_hash,self.outcomes.content_hash,self.bundle,
            inspect_joint_journal_model(*args)))
