"""Actual pinned cusna model construction and CPU fit from aligned journals."""
import json
import unittest

import numpy as np
from cusna.saom.data import SaomData, synthetic_panel
from cusna.saom.mom import MomEstimator
from cusna.saom.stats import BehEffectSpec, EffectSpec

from sociolab import journal_coevolution as jc
from sociolab.coevolution_input import CoevolutionSpec
from sociolab.events import EventDataset, ingest_records
from sociolab.saom import saom_wave_matrices
from test_journal_forecast import raw, RECEIPT, LATER


def build(waves, behavior, dataset_id):
    actors=[f"actor-{i:03d}" for i in range(len(waves[0]))]
    def journal(name):
        return EventDataset.from_mapping({"schema":"sociolab.events.v1",
            "dataset_id":dataset_id+"-"+name,"origin":"synthetic","source_revision":"1",
            "clock":{"kind":"ticks","run_id":dataset_id},"records":[]})
    network,outcomes=journal("relations"),journal("behavior")
    entities=[raw("person-"+a,"entity.observed",{"entity_id":a,"entity_type":"person"}) for a in actors]
    base=entities+[raw("member-"+a,"membership.observed",
        {"actor":a,"population":"cohort","status":"present"},interval=[0,None]) for a in actors]
    base.append(raw("coverage","coverage.observed",
        {"population":"cohort","layer":"friendship","actors":actors,"status":"complete"},interval=[0,None]))
    network=ingest_records(network,base,received_at=RECEIPT)
    outcomes=ingest_records(outcomes,entities,received_at=RECEIPT)
    previous=np.zeros_like(waves[0])
    schedule=[]
    for i,(matrix,receipt) in enumerate(zip(waves,(RECEIPT,LATER))):
        at=10*i
        changed=[]
        for left,right in np.argwhere(matrix!=previous):
            changed.append(raw(f"tie-{i}-{left}-{right}","relation.changed",
                {"layer":"friendship","source":actors[left],"target":actors[right],
                 "directed":True,"strength":int(matrix[left,right])},at=at))
        network=ingest_records(network,changed,received_at=receipt)
        points=[raw(f"measurement-{i}-{a}","actor.attribute.observed",
            {"actor":a,"name":"ordinal","value":int(behavior[j,i])},at=at,system="separate-survey")
            for j,a in enumerate(actors)]
        outcomes=ingest_records(outcomes,points,received_at=receipt)
        schedule.append({"time_index":i,"at":at,"as_of":receipt,
            "network_cutoff":len(network.records),"outcome_cutoff":len(outcomes.records)})
        previous=matrix
    spec=CoevolutionSpec("ordinal",1,5,"synthetic:ordinal-1-5",
        "Check exact journal-to-upstream joint model construction.")
    bundle=jc.freeze_joint_journal_panel(network,outcomes,actors=actors,population="cohort",
        layer="friendship",behavior_source={"system":"separate-survey","attribute":"ordinal"},
        specification=spec,schedule=schedule)
    return network,outcomes,bundle


class JournalCoevolutionRuntimeTests(unittest.TestCase):
    def test_actual_joint_model_and_cpu_fit_from_original_synthetic_matrices(self):
        original=synthetic_panel(20,mean_degree=4,change_frac=0.25,seed=17)
        indices=np.arange(20)
        initial=1+indices%5
        behavior=np.column_stack((initial,np.clip(initial+indices%3-1,1,5)))
        network,outcomes,bundle=build(original.waves,behavior,"upstream-joint-20")
        panel,spec=jc.replay_joint_journal_panel(network,outcomes,bundle)
        for actual,expected in zip(saom_wave_matrices(panel),original.waves):
            np.testing.assert_array_equal(actual,expected)
        np.testing.assert_array_equal(
            [[dict(w.behavior)[a] for w in panel.waves] for a in panel.actors],behavior)
        model=jc.inspect_joint_journal_model(network,outcomes,bundle)
        data=SaomData(original.waves,behavior=behavior)
        direct=MomEstimator(data,
            effects=[EffectSpec(name,dyn=name in ("altX","egoX","simX"))
                for name in ("density","recip","transTrip","altX","egoX","simX")],
            beh_effects=[BehEffectSpec(name) for name in ("linear","quad","avSim")],
            conditional=False,backend="cpu")
        self.assertEqual(model["model"]["parameter_names"],list(direct.param_names))
        self.assertEqual(model["model"]["model_descriptor"]["parameter_count"],11)
        np.testing.assert_allclose(model["model"]["targets"],direct.targets,rtol=0,atol=0)
        np.testing.assert_allclose(model["model"]["initial_theta"],direct.default_theta0(),rtol=0,atol=0)
        self.assertEqual(model["panel_hash"],bundle["panel_hash"])
        self.assertFalse(model["model"]["behavior_coevolution_fitted"])

        # Original validated CPU smoke-fit budgets; preserve a valid
        # nonconverged report rather than redefining the convergence gate.
        fit=jc.fit_joint_journal_model(network,outcomes,bundle,seed=1234,
            n1=64,nD=64,n3=128,batch2=16,n2=(2,2,2,2))
        report=fit["model"]
        self.assertEqual(report["engine_version"],"0.1.0")
        self.assertEqual(report["backend"],"cpu")
        self.assertEqual(report["kind"],"COEVOLUTION_MODEL_RESULT")
        self.assertTrue(report["behavior_coevolution_fitted"])
        self.assertEqual(report["parameter_names"],model["model"]["parameter_names"])
        self.assertEqual(report["targets"],model["model"]["targets"])
        self.assertEqual(report["n_simulations"],576)
        self.assertEqual(report["simulation_diagnostics"]["period_paths_checked"],576)
        self.assertFalse(report["simulation_diagnostics"]["truncated_paths_detected"])
        self.assertIn(report["convergence_status"],("CONVERGED","NOT_CONVERGED"))
        self.assertEqual(report["convergence_is_validated"],report["convergence_status"]=="CONVERGED")
        self.assertFalse(fit["empirical_model_qualified"])
        self.assertFalse(fit["forecast_validated"])
        self.assertFalse(fit["causal_effect_identified"])
        print("JOURNAL_COEVOLUTION_NATIVE_JSON="+json.dumps(fit,sort_keys=True,allow_nan=False),flush=True)

    def test_symmetric_observed_relation_is_not_relabelled_directed_upstream(self):
        waves=[np.array([[0,1,0],[1,0,0],[0,0,0]],dtype=np.uint8),
            np.array([[0,1,1],[1,0,0],[1,0,0]],dtype=np.uint8)]
        behavior=np.array([[1,2],[3,4],[5,5]])
        network,outcomes,bundle=build(waves,behavior,"symmetric-joint")
        with self.assertRaisesRegex(ValueError,"cusna infers an undirected model"):
            jc.inspect_joint_journal_model(network,outcomes,bundle)
