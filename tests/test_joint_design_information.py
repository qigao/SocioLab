"""Controlled design construction, parameter layout and paired summary tests."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from sociolab import joint_design_information as di
from sociolab import joint_identification as ji
from sociolab.coevolution import _parameter_layout
from sociolab.semantic_llm import _digest

ARCHIVE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm/native-run-1-joint-identification.json"


def archived():
    with ARCHIVE.open(encoding="utf-8") as stream:
        return json.load(stream)


def miniature_grid():
    rows=[]
    for d in (17,29):
        for s in (1,2):
            for n in (20,40):
                for w in (2,4):
                    a,b=10/n,100/n
                    # More actors reduce both local SDs by half; the
                    # second effect worsens with additional waves.
                    factor=2/w
                    rows.append({"design_seed":d,"simulation_seed":s,
                        "actor_count":n,"wave_count":w,
                        "local_geometry":{"status":"OK",
                            "linearized_focal_sd_by_mean_sample_size":{"1":[a*factor,b/factor]}}})
    return rows


class JointDesignInformationTests(unittest.TestCase):
    def test_actual_previous_identification_evidence(self):
        archive=archived()
        self.assertEqual(archive["head_sha"],"969fccfd6ce367ae38e8defd1509b73ecda8a8d0")
        self.assertEqual(archive["run_id"],46209244211)
        self.assertEqual((archive["core_tests"],archive["runtime_tests"]),(269,6))
        report=archive["report"]
        plan=di._previous(report)
        self.assertEqual(plan["effect_indices"],[7,10])
        self.assertEqual(report["total_period_paths_checked"],65536)
        for row in report["seed_results"]:
            g=row["local_geometry"]
            self.assertEqual(g["profiled_focal_rank"],2)
            self.assertGreater(g["linearized_focal_sd_by_mean_sample_size"]["1"][1],4.)
            self.assertFalse(report["selection_behavior_effects_empirically_distinguished"])
        forged=deepcopy(report)
        forged["seed_results"][0]["local_geometry"]["profiled_focal_rank"]=1
        forged["result_hash"]=_digest({k:v for k,v in forged.items() if k!="result_hash"})
        with self.assertRaisesRegex(ValueError,"exact archived"):
            di._previous(forged)

    def test_exact_controlled_degrees_ordinal_histograms_and_hamming_distance(self):
        for n in di.ACTOR_COUNTS:
            for d in di.DESIGN_SEEDS:
                panel=di._panel(n,d,4)
                self.assertEqual(len(panel.actors),n)
                rows=di._design_summary(panel)
                for i,(wave,row) in enumerate(zip(panel.waves,rows)):
                    self.assertTrue(wave.network_complete)
                    self.assertEqual(row["edge_count"],n*4)
                    self.assertEqual(row["mean_out_degree"],4)
                    self.assertEqual(row["behavior_counts"],{str(k):n//5 for k in range(1,6)})
                    self.assertEqual(row["network_hamming_from_previous"],None if i==0 else 2*n)
                    for a in panel.actors:
                        self.assertEqual(sum(u==a for u,v in wave.edges),4)
                    self.assertTrue(all(u!=v for u,v in wave.edges))

    def test_nested_wave_prefix_replay_and_design_seed_difference(self):
        for n in di.ACTOR_COUNTS:
            for d in di.DESIGN_SEEDS:
                short,long=di._panel(n,d,2),di._panel(n,d,4)
                self.assertEqual(short.actors,long.actors)
                self.assertEqual(short.waves,long.waves[:2])
                self.assertEqual(long,di._panel(n,d,4))
                self.assertNotEqual(short.content_hash,long.content_hash)
            self.assertNotEqual(di._panel(n,17,4).content_hash,di._panel(n,29,4).content_hash)
        for n,d,w in ((10,17,2),(20,1,2),(20,17,3),(20,17,True)):
            with self.subTest(n=n,d=d,w=w),self.assertRaises(ValueError):
                di._panel(n,d,w)

    def test_truth_parameter_alignment_keeps_additional_rates_free(self):
        prior=di._previous(archived()["report"])
        for w in di.WAVE_COUNTS:
            panel=di._panel(20,17,w)
            layout=_parameter_layout(panel)
            p=w-1
            truth,indices=di._truth_vector(prior,{"parameter_layout":layout})
            self.assertEqual(len(truth),2*p+9)
            self.assertEqual(truth[:p],[2.5]*p)
            self.assertEqual(truth[p:2*p],[1.5]*p)
            self.assertEqual(truth[2*p:],prior["condition_vectors"]["both"][2:])
            self.assertEqual([layout[i]["name"] for i in indices],list(ji.EFFECTS))
            self.assertEqual([truth[i] for i in indices],[.4,.75])

    def test_matched_summary_directions_and_no_fake_monotonicity(self):
        rows=miniature_grid()
        r=di._summarize(rows,[20,40],[2,4],[17,29],[1,2])
        self.assertEqual(len(r["groups"]),4)
        self.assertEqual(len(r["comparisons"]),4)
        for c in r["comparisons"]:
            self.assertEqual(c["available_pair_count"],4)
            s,b=(c["effect_comparison"][effect] for effect in ji.EFFECTS)
            self.assertEqual(s["lower_sd_pair_count"],4)
            self.assertEqual(s["sd_ratio_range"],{"minimum":.5,"maximum":.5})
            if c["dimension"]=="actors":
                self.assertEqual(b["lower_sd_pair_count"],4)
            else:
                self.assertEqual(b["higher_sd_pair_count"],4)
                self.assertEqual(b["sd_ratio_range"],{"minimum":2.,"maximum":2.})
        self.assertEqual(r,di._summarize(list(reversed(rows)),[20,40],[2,4],[17,29],[1,2]))

    def test_incomplete_local_rank_has_no_full_grid_range(self):
        rows=miniature_grid()
        rows[0]["local_geometry"]={"status":"NOT_ESTIMABLE"}
        r=di._summarize(rows,[20,40],[2,4],[17,29],[1,2])
        group=r["groups"][0]
        self.assertEqual(group["available_design_stream_count"],3)
        self.assertIsNone(group["single_path_sd_ranges"])
        affected=[c for c in r["comparisons"] if c["available_pair_count"]!=4]
        self.assertEqual(len(affected),2)
        for c in affected:
            self.assertEqual(c["available_pair_count"],3)
            self.assertIsNone(c["effect_comparison"])
        for malformed in (rows[:-1],rows+[rows[-1]],rows[:-1]+[rows[0]]):
            with self.assertRaisesRegex(ValueError,"complete distinct"):
                di._summarize(malformed,[20,40],[2,4],[17,29],[1,2])

    def test_invalid_focal_sd_is_not_an_unavailable_or_zero_value(self):
        rows=miniature_grid()
        for bad in (0.,-1.,float("nan"),float("inf"),True):
            rows[0]["local_geometry"]["linearized_focal_sd_by_mean_sample_size"]["1"][0]=bad
            with self.subTest(bad=bad),self.assertRaisesRegex(ValueError,"invalid focal"):
                di._summarize(rows,[20,40],[2,4],[17,29],[1,2])
