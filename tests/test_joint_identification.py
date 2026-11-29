"""Analytic boundaries and retained native evidence for joint identification."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from sociolab import joint_identification as ji
from sociolab.semantic_llm import _digest

ARCHIVE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-joint-moment-recovery.json"
EXPECTED_HASH="sha256:d30aafff4b58a00c73f8ce77e9c68f2ae58f94991f78a4c6e2d868c181a31b90"


class JointIdentificationTests(unittest.TestCase):
    def test_actual_prior_recovery_and_uncertainty_evidence(self):
        with ARCHIVE.open(encoding="utf-8") as stream:
            a=json.load(stream)
        self.assertEqual(a["head_sha"],"6a2bf1d00c346eb9a45ffc73fbcff3b30c570198")
        self.assertEqual(a["run_id"],46208682769)
        self.assertEqual((a["core_tests"],a["runtime_tests"]),(262,4))
        r=a["report"]
        self.assertEqual(r["result_hash"],EXPECTED_HASH)
        ji._check_digest(r,"result_hash")
        ji._check_digest(r["plan"],"plan_hash")
        self.assertEqual(r["fit"]["convergence_status"],"CONVERGED")
        self.assertEqual(r["total_period_paths_checked"],59904)
        self.assertAlmostEqual(r["fit"]["parameter_rmse"],0.005488996472032582)
        self.assertGreater(r["fit"]["standard_errors"][10],4.)
        self.assertFalse(r["parameter_recovery_qualified"])

    def test_factorial_vectors_change_only_the_two_focal_parameters(self):
        names=["rate","simX","nuisance","beh avSim"]
        truth=[2.5,.4,-.2,.75]
        indices,v=ji._condition_vectors(truth,names)
        self.assertEqual(indices,[1,3])
        self.assertEqual(v,{"neither":[2.5,0.,-.2,0.],
            "selection_only":[2.5,.4,-.2,0.],
            "behavior_only":[2.5,0.,-.2,.75],"both":truth})
        self.assertIsNot(v["both"],truth)
        for bad in (["rate","x","nuisance","beh avSim"],
                    ["rate","simX","simX","beh avSim"]):
            with self.assertRaises(ValueError):
                ji._condition_vectors(truth,bad)
        with self.assertRaisesRegex(ValueError,"positive"):
            ji._condition_vectors([2.5,0.,-.2,.75],names)

    def test_orthogonal_local_geometry_and_mean_sample_size_scaling(self):
        d=np.diag([2.,3.,4.,5.])
        c=np.diag([4.,9.,16.,25.])
        r=ji._local_geometry(d,c,[1,3])
        self.assertEqual(r["status"],"OK")
        self.assertEqual(r["whitened_rank"],4)
        self.assertEqual(r["nuisance_rank"],2)
        self.assertEqual(r["profiled_focal_rank"],2)
        self.assertAlmostEqual(r["profiled_column_cosine"],0.)
        self.assertAlmostEqual(r["profiled_focal_condition_number"],1.)
        np.testing.assert_allclose(r["linearized_focal_covariance_single_path"],np.eye(2))
        np.testing.assert_allclose(r["linearized_focal_sd_by_mean_sample_size"]["16"],[.25,.25])
        np.testing.assert_allclose(r["linearized_focal_sd_by_mean_sample_size"]["8192"],
            [1/np.sqrt(8192)]*2)

    def test_whitening_and_nuisance_projection_match_full_inverse_covariance(self):
        d=np.array([[2.,1.,0.,.2],[1.,2.,1.,.3],[0.,1.,3.,1.],[1.,.5,0.,2.]])
        l=np.array([[2.,0.,0.,0.],[.3,1.,0.,0.],[.4,.1,2.,0.],[.2,.1,.2,1.]])
        c=l@l.T
        indices=[1,3]
        r=ji._local_geometry(d,c,indices)
        self.assertEqual(r["status"],"OK")
        inv=np.linalg.solve(d,np.eye(4))
        expected=(inv@c@inv.T)[np.ix_(indices,indices)]
        np.testing.assert_allclose(r["linearized_focal_covariance_single_path"],expected,rtol=1e-12,atol=1e-12)
        w=np.linalg.solve(l,d)
        q,_=np.linalg.qr(w[:,[0,2]],mode="reduced")
        residual=w[:,indices]-q@(q.T@w[:,indices])
        np.testing.assert_allclose(r["profiled_column_norms"],np.linalg.norm(residual,axis=0))
        np.testing.assert_allclose(r["profiled_focal_singular_values"],np.linalg.svd(residual,compute_uv=False))
        np.testing.assert_allclose(np.linalg.inv(residual.T@residual),expected,rtol=1e-12,atol=1e-12)

    def test_rank_failure_preserved_without_repair(self):
        d=np.eye(4)
        r=ji._local_geometry(d,np.diag([1.,1.,1.,0.]),[1,3])
        self.assertEqual(r["reason"],"rank_deficient_moment_covariance")
        self.assertIsNone(r["linearized_focal_covariance_single_path"])
        r=ji._local_geometry(d,np.diag([1.,1.,1.,-1.]),[1,3])
        self.assertEqual(r["reason"],"moment_covariance_not_positive_definite")
        d[:,3]=d[:,1]
        r=ji._local_geometry(d,np.eye(4),[1,3])
        self.assertEqual(r["profiled_focal_rank"],1)
        self.assertEqual(r["reason"],"rank_deficient_profiled_moment_map")
        self.assertIsNone(r["linearized_focal_sd_by_mean_sample_size"])
        d=np.eye(4)
        d[:,2]=d[:,0]
        r=ji._local_geometry(d,np.eye(4),[1,3])
        self.assertEqual(r["reason"],"rank_deficient_nuisance_directions")
        with self.assertRaises(ValueError):
            ji._local_geometry(np.eye(4),np.eye(4),[1,1])

    def test_paired_factorial_contrast_and_interaction(self):
        n=np.array([[1.,4.],[2.,5.],[3.,6.]])
        s=np.array([[2.,4.],[4.,5.],[6.,6.]])
        b=n+np.array([2.,3.])
        j=s+np.array([3.,5.])
        arrays=dict(zip(ji.CONDITIONS,(n,s,b,j)))
        r=ji._contrast(arrays,ji.CONTRASTS["selection_without_behavior"],[2.,0.])
        self.assertEqual(r["replicates"],3)
        np.testing.assert_allclose(r["mean"],[2.,0.])
        np.testing.assert_allclose(r["paired_mean_standard_error"],[1/np.sqrt(3),0.])
        self.assertEqual(r["mean_in_joint_sd_units"],[1.,None])
        r=ji._contrast(arrays,ji.CONTRASTS["interaction"],[1.,2.])
        np.testing.assert_allclose(r["mean"],[1.,2.])
        np.testing.assert_allclose(r["paired_mean_standard_error"],[0.,0.])
        with self.assertRaisesRegex(ValueError,"matched"):
            ji._contrast({**arrays,"both":j[:2]},ji.CONTRASTS["interaction"],[1.,2.])

    def test_independent_stream_comparison_combines_mc_uncertainty(self):
        def result(mean,se):
            return {"contrasts":{k:{"mean":mean,"paired_mean_standard_error":se}
                for k in ji.CONTRASTS}}
        a=result([1.,2.],[3.,0.])
        b=result([6.,3.],[4.,0.])
        r=ji._seed_comparison(a,b)
        for row in r.values():
            self.assertEqual(row["second_minus_first_mean"],[5.,1.])
            self.assertEqual(row["independent_stream_difference_standard_error"],[5.,0.])
            self.assertEqual(row["difference_in_combined_mc_se_units"],[1.,None])
