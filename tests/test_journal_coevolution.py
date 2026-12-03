"""Exact two-journal joint-panel bridge contracts; no optional estimator required."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from sociolab import journal_coevolution as jc
from sociolab.coevolution_input import CoevolutionSpec
from sociolab.events import EventDataset, ingest_records
from sociolab.semantic_llm import _digest
from test_journal_forecast import (fixture as original_fixture, raw, observation,
    ACTORS, ALIAS, RECEIPT, LATER, source_time)

FINAL="2026-01-01T00:00:03Z"
SPEC=CoevolutionSpec(behavior_variable="ordinal_level",minimum=1,maximum=5,
    measurement_reference="synthetic:separate-ordinal-observer",
    research_question="Exercise the joint input bridge on invented observations.")
ARCHIVE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-review-forecast-sensitivity.json"


def as_raw(record):
    return {k:deepcopy(v) for k,v in record.items() if k not in ("recorded_at","ingest_seq")}


def empty_like(dataset,dataset_id):
    return EventDataset.from_mapping({**dataset.to_dict(),"dataset_id":dataset_id,"records":[]})


def fixture(*,utc=False):
    original,_=original_fixture(utc=utc)
    network=empty_like(original,"joint-network")
    outcomes=empty_like(original,"joint-outcomes")
    records=original.records
    at=lambda t:source_time(t,utc)
    schedule=[]
    for i,receipt in enumerate((RECEIPT,LATER)):
        when=at(10*i)
        batch=[as_raw(r) for r in records if r["occurred_at"]==when]
        network=ingest_records(network,[r for r in batch if r["kind"]!="actor.attribute.observed"],
            received_at=receipt)
        outcomes=ingest_records(outcomes,[r for r in batch
            if r["kind"] in ("entity.observed","identity.mapped","actor.attribute.observed")],
            received_at=receipt)
        schedule.append({"time_index":i,"at":when,"as_of":receipt,
            "network_cutoff":len(network.records),"outcome_cutoff":len(outcomes.records)})
    return network,outcomes,schedule


def build(network,outcomes,schedule,**changes):
    return jc.freeze_joint_journal_panel(network,outcomes,**{
        **{"actors":ACTORS,"population":"cohort","layer":"friendship",
           "behavior_source":{"system":"survey","attribute":"reported_level"},
           "specification":SPEC,"schedule":schedule},**changes})


def alter(dataset,record_id,transform):
    value=dataset.to_dict()
    transform(next(r for r in value["records"] if r["record_id"]==record_id))
    return EventDataset.from_mapping(value)


class JournalCoevolutionTests(unittest.TestCase):
    def setUp(self):
        self.network,self.outcomes,self.schedule=fixture()

    def freeze(self,**changes):
        return build(self.network,self.outcomes,self.schedule,**changes)

    def test_archive_of_actual_forecast_sensitivity(self):
        with ARCHIVE.open(encoding="utf-8") as stream:
            archive=json.load(stream)
        self.assertEqual(archive["head_sha"],"84cfb3ea21a66dd5f63a205591d7142ef176b8bf")
        self.assertEqual(archive["run_id"],46206928224)
        self.assertEqual(archive["native_tests"],208)
        r=archive["report"]
        self.assertEqual(r["result_hash"],"sha256:a949f53ecf1cd393ce54ca59193e9a2dfd573dd44d5c9554951145a34781a8ae")
        self.assertEqual(r["result_hash"],_digest({k:v for k,v in r.items() if k!="result_hash"}))
        p=r["paired"]["language_expression_network_ols"]
        self.assertFalse(p["relative_to_own"]["same_direction"])
        self.assertEqual(p["clipped_prediction_difference"]["changed_actor_forecast_count"],8)

    def test_real_state_snapshots_and_separate_point_measurements(self):
        bundle=self.freeze()
        panel,spec=jc.replay_joint_journal_panel(self.network,self.outcomes,bundle)
        self.assertEqual(spec,SPEC)
        a,b,c,d=ACTORS
        self.assertEqual(panel.waves[0].edges,((a,b),(b,a),(c,d)))
        self.assertEqual(panel.waves[1].edges,((a,c),(b,a),(d,b)))
        self.assertEqual(dict(panel.waves[0].behavior),dict(zip(ACTORS,(1,2,3,4))))
        self.assertEqual(dict(panel.waves[1].behavior),dict(zip(ACTORS,(3,2,5,5))))
        self.assertEqual(panel.content_hash,bundle["panel_hash"])
        self.assertEqual(bundle["specification_hash"],SPEC.content_hash)
        for wave,manifest in zip(panel.waves,bundle["wave_manifests"]):
            self.assertEqual(wave.source_revision,manifest["manifest_hash"])
            self.assertEqual(manifest["manifest_hash"],
                _digest({k:v for k,v in manifest.items() if k!="manifest_hash"}))
            self.assertEqual(manifest["snapshot"]["view"]["mode"],"state")
            self.assertEqual(manifest["snapshot"]["dataset"]["content_hash"],manifest["network_prefix_hash"])
            self.assertEqual(manifest["behavior_evidence"][0]["record"]["payload"]["actor"],ALIAS)
            self.assertEqual(manifest["behavior_evidence"][0]["resolved_actor"],a)
        self.assertFalse(bundle["semantic_events_used_as_ties"])
        self.assertFalse(bundle["historical_availability_attested"])

    def test_original_receipt_versions_replay_after_later_correction(self):
        original=self.freeze()
        old=next(r for r in self.outcomes.records if r["record_id"]=="behavior-10-"+ACTORS[0])
        revised=as_raw(old)
        revised.update(record_id="corrected",supersedes=old["record_id"],
            payload={**old["payload"],"value":4},
            source={**old["source"],"record_id":"corrected","revision":"2"})
        outcomes=ingest_records(self.outcomes,[revised],received_at=FINAL)
        network=ingest_records(self.network,[raw("new-state","relation.changed",
            {"layer":"friendship","source":ACTORS[0],"target":ACTORS[3],
             "directed":True,"strength":1},at=10)],received_at=FINAL)
        self.assertEqual(original,build(network,outcomes,self.schedule))
        jc.replay_joint_journal_panel(network,outcomes,original)
        schedule=deepcopy(self.schedule)
        schedule[1].update(as_of=FINAL,network_cutoff=len(network.records),outcome_cutoff=len(outcomes.records))
        revised=build(network,outcomes,schedule)
        self.assertEqual(revised["panel"]["waves"][0],original["panel"]["waves"][0])
        self.assertNotEqual(revised["panel"]["waves"][1],original["panel"]["waves"][1])
        self.assertEqual(revised["panel"]["waves"][1]["behavior"][ACTORS[0]],4)

    def test_declared_prefixes_and_source_deadlines(self):
        for field,value in (("network_cutoff",len(self.network.records)),
                            ("outcome_cutoff",len(self.outcomes.records)-1)):
            schedule=deepcopy(self.schedule)
            schedule[0][field]=value
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,"unavailable"):
                build(self.network,self.outcomes,schedule)
        schedule=deepcopy(self.schedule)
        schedule[1]["outcome_cutoff"]=schedule[0]["outcome_cutoff"]
        with self.assertRaisesRegex(ValueError,"strictly increasing outcome"):
            build(self.network,self.outcomes,schedule)
        schedule=deepcopy(self.schedule)
        schedule[1]["at"]=0
        with self.assertRaisesRegex(ValueError,"increasing source"):
            build(self.network,self.outcomes,schedule)

    def test_utc_source_measurement_and_deadline_order(self):
        network,outcomes,schedule=fixture(utc=True)
        panel=build(network,outcomes,schedule)
        self.assertEqual(panel["panel"]["waves"][0]["behavior"][ACTORS[0]],1)
        schedule[0]["as_of"]="2025-12-31T23:59:59Z"
        with self.assertRaisesRegex(ValueError,"occur by"):
            build(network,outcomes,schedule)

    def test_missing_coverage_weighted_and_wrong_population_rejected(self):
        partial=alter(self.network,"coverage",lambda r:r["payload"].update(status="partial"))
        with self.assertRaises(ValueError):
            build(partial,self.outcomes,self.schedule)
        weighted=alter(self.network,"tie-AB",lambda r:r["payload"].update(strength=2))
        with self.assertRaisesRegex(ValueError,"exactly one"):
            build(weighted,self.outcomes,self.schedule)
        with self.assertRaises(ValueError):
            self.freeze(actors=ACTORS[:3])
        with self.assertRaises(ValueError):
            self.freeze(population="unobserved")

    def test_nonbinary_or_ambiguous_behavior_and_missing_scale_endpoints(self):
        bad=alter(self.outcomes,"behavior-0-"+ACTORS[0],lambda r:r["payload"].update(value=1.5))
        with self.assertRaisesRegex(ValueError,"integer level"):
            build(self.network,bad,self.schedule)
        missing=alter(self.outcomes,"behavior-10-"+ACTORS[0],
            lambda r:r["payload"].update(name="different"))
        with self.assertRaisesRegex(ValueError,"exactly one active"):
            build(self.network,missing,self.schedule)
        duplicate=ingest_records(self.outcomes,[observation("extra",ACTORS[0],3,10)],received_at=LATER)
        schedule=deepcopy(self.schedule)
        schedule[1]["outcome_cutoff"]=len(duplicate.records)
        with self.assertRaisesRegex(ValueError,"exactly one active"):
            build(self.network,duplicate,schedule)
        spec=CoevolutionSpec("ordinal_level",0,5,"synthetic:scale","No unobserved endpoints.")
        with self.assertRaisesRegex(ValueError,"extrema"):
            self.freeze(specification=spec)

    def test_separate_journal_source_and_clock_required(self):
        with self.assertRaisesRegex(ValueError,"separate synthetic"):
            build(self.network,self.network,self.schedule)
        with self.assertRaisesRegex(ValueError,"separate from"):
            self.freeze(behavior_source={"system":"study","attribute":"reported_level"})
        wrong_clock=EventDataset.from_mapping({**self.outcomes.to_dict(),
            "clock":{"kind":"ticks","run_id":"other"}})
        with self.assertRaisesRegex(ValueError,"matching source clock"):
            build(self.network,wrong_clock,self.schedule)

    def test_identity_mapping_drift_is_not_network_evolution(self):
        old=next(r for r in self.outcomes.records if r["record_id"]=="identity-A")
        row=as_raw(old)
        row.update(record_id="identity-A-new",supersedes=old["record_id"],
            payload={"alias":ALIAS,"canonical":ACTORS[1]},
            source={**old["source"],"record_id":"identity-A-new","revision":"2"})
        changed=ingest_records(self.outcomes,[row],received_at=FINAL)
        schedule=deepcopy(self.schedule)
        schedule[1].update(as_of=FINAL,outcome_cutoff=len(changed.records))
        with self.assertRaisesRegex(ValueError,"identity resolution changed"):
            build(self.network,changed,schedule)

    def test_tampered_panel_or_measurement_source_cannot_replay(self):
        bundle=self.freeze()
        bundle["panel"]["waves"][0]["behavior"][ACTORS[0]]=5
        bundle["bundle_hash"]=_digest({k:v for k,v in bundle.items() if k!="bundle_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            jc.replay_joint_journal_panel(self.network,self.outcomes,bundle)

    def test_input_bridge_does_not_fit_or_mutate(self):
        before=(self.network.content_hash,self.outcomes.content_hash)
        with patch("sociolab.coevolution.fit_coevolution_saom",
                   side_effect=AssertionError("bridge must not fit")) as fit:
            bundle=self.freeze()
            jc.replay_joint_journal_panel(self.network,self.outcomes,bundle)
        fit.assert_not_called()
        self.assertEqual(before,(self.network.content_hash,self.outcomes.content_hash))
        self.assertFalse(bundle["network_mutated"])
        self.assertFalse(bundle["causal_effect_identified"])
        self.assertFalse(bundle["empirical_model_qualified"])

    def test_observed_state_does_not_convert_utterances_to_relations(self):
        network=ingest_records(self.network,[raw("new-utterance","interaction.observed",
            {"actor":ACTORS[0],"target":ACTORS[3],"action":"utterance","topic":"alpha"},at=10)],
            received_at=FINAL)
        schedule=deepcopy(self.schedule)
        schedule[1].update(as_of=FINAL,network_cutoff=len(network.records))
        before=self.freeze()
        after=build(network,self.outcomes,schedule)
        self.assertEqual(after["panel"]["waves"][1]["edges"],before["panel"]["waves"][1]["edges"])
        self.assertFalse(after["semantic_events_used_as_ties"])
