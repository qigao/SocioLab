"""Real sequential cusna simulation and repeated fitted generated panels."""
from copy import deepcopy
import json
import unittest

import numpy as np
from cusna.saom.stats import behavior_stats, network_stats_ex

from sociolab import joint_trajectory_recovery as tr
from sociolab import joint_design_information as di
from sociolab import joint_identification as ji
from sociolab.coevolution import _prepare_model
from sociolab.saom import saom_wave_matrices
from sociolab.semantic_llm import _digest
from test_joint_trajectory_recovery import archived


class JointTrajectoryRecoveryRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous=archived()["report"]
        cls.plan=tr.freeze_joint_trajectory_recovery(cls.previous)

    def test_frozen_generating_design_and_first_period_upstream_equivalence(self):
        self.assertEqual(len(self.plan["cells"]),4)
        self.assertEqual(len(self.plan["runs"]),8)
        self.assertEqual(self.plan["fit_replicates_per_panel"],9216)
        self.assertEqual(self.plan["total_period_path_budget"],294936)
        self.assertEqual(tr.freeze_joint_trajectory_recovery(self.previous),self.plan)
        cell,run=self.plan["cells"][0],self.plan["runs"][0]
        panel=di._panel(cell["actor_count"],cell["design_seed"],4)
        estimator,_=_prepare_model(panel,di.SPEC,seed=0)
        truth=cell["generation_truth"]
        p,k=estimator.P,estimator.k
        seed=run["period_seeds"][0]
        direct=estimator._run_period(0,truth[0],np.asarray(truth[2*p:2*p+k]),
            1,seed,lamb=truth[p],thb=np.asarray(truth[2*p+k:]),keep_nets=True)
        x=saom_wave_matrices(panel)[0]
        z=np.asarray([v for _,v in panel.waves[0].behavior],dtype=np.int32)
        audit=tr._audit(3)
        end,values,link=tr._generate_period(estimator,truth,0,x,z,seed,audit)
        np.testing.assert_array_equal(end,direct["a_ends"][0])
        np.testing.assert_array_equal(values,direct["z_end"][0])
        self.assertEqual(link["start_state_hash"],tr._state_hash(x,z))
        self.assertEqual(link["end_state_hash"],tr._state_hash(end,values))
        self.assertEqual(link["steps"],int(direct["steps"][0]))
        forged=deepcopy(self.plan)
        forged["cells"][0]["calibration"]["overall_mean"]=2.9
        forged["plan_hash"]=_digest({k:v for k,v in forged.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            tr.run_joint_trajectory_recovery(self.previous,forged)

    def test_chained_endpoint_and_calibration_before_upstream_target_construction(self):
        cell,run=self.plan["cells"][0],self.plan["runs"][0]
        panel,generation=tr._generate(cell,run)
        self.assertEqual(len(panel.waves),4)
        links=generation["period_links"]
        for i in range(2):
            self.assertEqual(links[i]["end_state_hash"],links[i+1]["start_state_hash"])
        states=saom_wave_matrices(panel)
        for i,link in enumerate(links):
            z=np.asarray([v for _,v in panel.waves[i+1].behavior],dtype=np.int32)
            self.assertEqual(link["end_state_hash"],tr._state_hash(states[i+1],z))
        for waves in (2,4):
            prefix=tr._prefix(panel,waves)
            before=prefix.content_hash
            ordinary,ordinary_report=_prepare_model(prefix,di.SPEC,seed=0)
            calibration=cell["calibration"]
            estimator,report,natural=tr._prepare_calibrated(prefix,calibration,seed=0)
            self.assertEqual(natural,tr._calibration(ordinary_report["behavior_preprocessing"]))
            self.assertEqual(tr._calibration(report["behavior_preprocessing"]),calibration)
            self.assertEqual(report["behavior_preprocessing"]["scope"],"fixed synthetic generating template")
            self.assertIsNot(estimator.data.beh,ordinary.data.beh)
            self.assertEqual(prefix.content_hash,before)
            p=waves-1
            network_moments,behavior_moments=[],[]
            net_distance,beh_distance=[],[]
            for m in range(p):
                data=estimator.data
                beh=data.beh
                start=beh.values_less_missing_starts(m)
                network_moments.append(network_stats_ex(data.target_network(m),
                    estimator.effects,a_start=data.imputed[m],beh=beh,z_start=start,
                    period=m,symmetric=False))
                behavior_moments.append(behavior_stats(beh.imputed[:,m+1],
                    estimator.beh_effects,beh,m,data.network_less_missing_start(m))[0])
                net_distance.append(links[m]["network_hamming"])
                beh_distance.append(links[m]["behavior_absolute_change"])
            expected=np.concatenate([net_distance,beh_distance,
                np.sum(network_moments,axis=0),np.sum(behavior_moments,axis=0)])
            np.testing.assert_allclose(estimator.targets,expected,rtol=0,atol=1e-10)
            self.assertEqual(report["targets"],estimator.targets.tolist())
            np.testing.assert_allclose(report["initial_theta"],estimator.default_theta0(),rtol=0,atol=0)
            self.assertEqual(tr._calibration(ordinary_report["behavior_preprocessing"]),natural)
            self.assertEqual(_prepare_model(prefix,di.SPEC,seed=0)[1],ordinary_report)

    def test_actual_repeated_generated_trajectory_estimation(self):
        report=tr.run_joint_trajectory_recovery(self.previous,self.plan)
        print("JOINT_TRAJECTORY_RECOVERY_PLAN_JSON="+json.dumps(report["plan"],sort_keys=True,allow_nan=False),flush=True)
        for row in report["rows"]:
            print("JOINT_TRAJECTORY_RECOVERY_ROW_JSON="+json.dumps(row,sort_keys=True,allow_nan=False),flush=True)
        print("JOINT_TRAJECTORY_RECOVERY_NATIVE_JSON="+json.dumps(
            {k:v for k,v in report.items() if k not in ("plan","rows")},
            sort_keys=True,allow_nan=False),flush=True)
        self.assertEqual(len(report["rows"]),8)
        self.assertEqual(report["total_period_paths_planned"],294936)
        self.assertLessEqual(report["total_period_paths_checked"],294936)
        self.assertEqual(len(report["summary"]["groups"]),4)
        checked=0
        for row in report["rows"]:
            ji._check_digest(row,"row_hash")
            self.assertEqual(row["generation_path_audit"]["period_paths_checked"],3)
            checked+=3
            self.assertEqual(len(row["period_links"]),3)
            for a,b in zip(row["period_links"],row["period_links"][1:]):
                self.assertEqual(a["end_state_hash"],b["start_state_hash"])
            first,second=(row["fits"][str(w)] for w in (2,4))
            self.assertEqual(first["wave_hashes"],second["wave_hashes"][:2])
            self.assertEqual(first["used_calibration"],second["used_calibration"])
            for fit in (first,second):
                paths=fit["path_audit"]["period_paths_checked"]
                checked+=paths
                self.assertFalse(fit["path_audit"]["truncated_paths_detected"])
                self.assertIn(fit["status"],("VALID_FIT","NUMERICAL_FAILURE"))
                if fit["status"]=="VALID_FIT":
                    self.assertEqual(paths,fit["planned_period_paths"])
                    self.assertEqual(fit["fit"]["diagnostics"]["targets"],fit["targets"])
                    self.assertEqual(fit["fit"]["theta_trace"][0],fit["initial"])
                    self.assertIn(fit["fit"]["convergence_status"],("CONVERGED","NOT_CONVERGED"))
                    errors=np.asarray(fit["fit"]["estimates"])-np.asarray(fit["truth"])
                    np.testing.assert_allclose(fit["focal_errors"],errors[fit["effect_indices"]],rtol=0,atol=0)
                else:
                    self.assertTrue(fit["reason"])
                    self.assertIsNone(fit["fit"])
                    self.assertIsNone(fit["focal_errors"])
        self.assertEqual(checked,report["total_period_paths_checked"])
        self.assertEqual(sum(g["planned_fits"] for g in report["summary"]["groups"]),16)
        self.assertEqual(report["summary"],tr._summary(report["rows"],self.plan))
        for flag in ("independent_estimator_validated","sample_size_recommendation_established",
                     "empirical_model_qualified","forecast_validated","causal_effect_identified",
                     "individual_generated_states_exported","network_mutated"):
            self.assertFalse(report[flag])
        ji._check_digest(report,"result_hash")
