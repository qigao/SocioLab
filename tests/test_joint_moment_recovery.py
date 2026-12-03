"""Pure contract checks for the fixed-design recovery experiment."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from sociolab import joint_moment_recovery as mr
from sociolab.semantic_llm import _digest

ARCHIVE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-journal-coevolution.json"
CONFIG={
    "truth":[2.5,1.5,-1.3,0.25,0.08,0.15,0.10,0.4,0.10,-0.12,0.75],
    "initial":[2.1,1.3,-1.0,0.,0.,0.,0.,0.,0.,0.,0.],
    "reference_replicates":8192,"validation_replicates":8192,
    "reference_seed":20261129,"fit_seed":1234,"validation_seed":4321,
    "fit":{"n1":1024,"nD":1024,"n3":2048,"batch2":256,"n2":[20,20,30,40]},
}


class JointMomentRecoveryTests(unittest.TestCase):
    def test_actual_prior_nonconvergence_evidence_replays(self):
        with ARCHIVE.open(encoding="utf-8") as stream:
            a=json.load(stream)
        self.assertEqual(a["head_sha"],"8cb1a64d00032f8f292f79fe6588a976a4c79935")
        self.assertEqual(a["run_id"],46207882359)
        self.assertEqual((a["core_tests"],a["runtime_tests"]),(256,2))
        r=a["report"]
        self.assertEqual(r["result_hash"],
            "sha256:80904cc1f4607a774953aed1b68eebf18dfd8089a95253ca7f3ef6aceb2e50d4")
        self.assertEqual(r["result_hash"],_digest({k:v for k,v in r.items() if k!="result_hash"}))
        m=r["model"]
        self.assertEqual(m["convergence_status"],"NOT_CONVERGED")
        self.assertFalse(m["convergence_is_validated"])
        self.assertEqual(m["n_simulations"],576)
        self.assertEqual(m["simulation_diagnostics"]["period_paths_checked"],576)
        self.assertEqual(m["diagnostics"]["derivative_rank"],11)
        self.assertEqual(m["diagnostics"]["statistic_covariance_rank"],11)

    def test_fixed_budgets_and_independent_stream_accounting(self):
        before=deepcopy(CONFIG)
        config,fit,paths=mr._config(CONFIG,11,1)
        self.assertEqual(config,CONFIG)
        self.assertEqual(fit,35328)
        self.assertEqual(paths,59904)
        self.assertEqual(CONFIG,before)
        config["truth"][0]=9.0
        self.assertEqual(CONFIG,before)

    def test_invalid_truth_and_initial_parameters(self):
        for field in ("truth","initial"):
            for i,value in ((0,0),(1,-1),(0,11),(2,21),(2,float("nan")),(2,True)):
                config=deepcopy(CONFIG)
                config[field][i]=value
                with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                    mr._config(config,11,1)
            config=deepcopy(CONFIG)
            config[field].pop()
            with self.assertRaisesRegex(ValueError,"parameter vector"):
                mr._config(config,11,1)

    def test_reused_random_streams_rejected(self):
        config=deepcopy(CONFIG)
        config["validation_seed"]=config["reference_seed"]
        with self.assertRaisesRegex(ValueError,"distinct random"):
            mr._config(config,11,1)

    def test_budget_does_not_allow_unbounded_or_insufficient_simulation(self):
        for key,value in (("n3",11),("n2",[1,1,1]),("n1",0),("batch2",32769),
                          ("n2",[128]*4)):
            c=deepcopy(CONFIG)
            c["fit"][key]=value
            if key=="n2" and len(value)==4:
                c["fit"]["batch2"]=32768
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                mr._config(c,11,1)
        c=deepcopy(CONFIG)
        c["reference_replicates"]=11
        with self.assertRaisesRegex(ValueError,"replicate budgets"):
            mr._config(c,11,1)

    def test_validation_pairs_same_replicates_and_preserves_zero_variance(self):
        truth=np.array([[1.,3.],[2.,3.],[3.,3.]])
        estimate=np.array([[2.,3.],[2.,4.],[5.,4.]])
        r=mr._validation({}, {}, truth, estimate)
        np.testing.assert_allclose(r["paired_mean_differences"],[1.,2/3])
        self.assertAlmostEqual(r["differences_in_truth_sd_units"][0],1.)
        self.assertIsNone(r["differences_in_truth_sd_units"][1])
        self.assertTrue(r["common_random_numbers"])
        self.assertFalse(r["statistical_equivalence_claimed"])
        with self.assertRaisesRegex(ValueError,"matched validation"):
            mr._validation({}, {},truth,estimate[:2])
