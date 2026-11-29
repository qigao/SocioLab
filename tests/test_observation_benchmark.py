"""Native benchmark contracts: deterministic inputs, real engines, no timing SLA."""
import json
from pathlib import Path
import unittest

from sociolab import observation_benchmark as bench
from sociolab import observation_protocol as op
from sociolab import observation_store as store
from sociolab import observation_journal_bridge as bridge
from sociolab.semantic_llm import _digest


class ObservationBenchmarkTests(unittest.TestCase):
    def test_workloads_are_deterministic_bounded_and_validated(self):
        for case,(n,waves,density,revisions,advances) in bench.CASES.items():
            with self.subTest(case=case):
                frozen,requests,tail=bench._workload(case)
                self.assertEqual((frozen,requests,tail),bench._workload(case))
                self.assertEqual(len(requests),3*waves+revisions+advances)
                self.assertEqual(len(requests)+len(tail)+1<=bridge.MAX_CHECKPOINTS,True)
                self.assertEqual(len(frozen["protocol"]["actors"]),n)
                state=store._initial(frozen)
                # Only the original receipt parser/transition admits the
                # deterministic workload. This is not a second graph oracle.
                from sociolab.observation_timeline import _TimelineCache
                cache=_TimelineCache()
                for req in requests+tail:
                    state=store._next(state,req,cache=cache)
                self.assertEqual(state["head"]["sequence"],len(requests)+len(tail))
                self.assertEqual(state["head"]["timeline"]["preflight"]["complete_wave_count"],waves-1)

    def test_archived_native_benchmark_preserves_exact_numeric_types_and_digest(self):
        root=Path(__file__).resolve().parents[1]/"docs/experiments/2026-11-28-llm"
        archives=[
            ("native-run-6-observation-benchmark.json","533593e674203d283c0e2b8953bd42d504e6ee07",
             46230039435,473,"sha256:34a684b2add2c84d9a903d145b8584d3a5c17b997f4bc6904d9cc9f4f4313ab4"),
            ("native-run-9-observation-owned-reuse.json","06034510d79bbc0b8c0bf3bbd47b77d066ac9033",
             46231265734,478,"sha256:5922e93740f25b73dc0513d473b19a36cfa2ae32a5f7589ad1929569bbc1cc1f"),
        ]
        for filename,head,run,count,digest in archives:
            with self.subTest(filename=filename):
                saved=json.loads((root/filename).read_text(encoding="utf-8"))
                report=saved["report"]
                self.assertEqual(saved["head_sha"],head)
                self.assertEqual(saved["run_id"],run)
                self.assertEqual(saved["core_tests"],count)
                self.assertEqual(report["result_hash"],digest)
                self.assertEqual(_digest({k:v for k,v in report.items() if k!="result_hash"}),digest)
                self.assertEqual([r["case"] for r in report["rows"]],list(bench.CASES))
                medians=[call["median_ns"] for row in report["rows"]
                    for phase in row["timing"].values() for call in phase["calls"].values()]
                self.assertTrue(any(type(v) is float and v.is_integer() for v in medians))

    def test_actual_baseline_stream_restart_and_full_replay(self):
        report=bench.benchmark(["baseline"])
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        row=report["rows"][0]
        self.assertEqual(row["correctness"]["event_count"],16)
        self.assertEqual(row["correctness"]["consumer_events"],12)
        self.assertEqual(row["correctness"]["live_known_dyad_counts"],[12]*4)
        self.assertEqual(row["correctness"]["final_known_dyad_counts"],[12,12,12,0])
        self.assertEqual(row["correctness"]["final_known_behavior_counts"],[4,4,4,0])
        self.assertTrue(row["correctness"]["all_live_and_retry_bridge_rows_match_full_replay"])
        self.assertTrue(row["correctness"]["all_live_events_match_offline_events"])
        self.assertEqual(row["work"]["recovery"]["receipt_checkpoints_replayed"],3)
        self.assertEqual(row["timing"]["live"]["calls"]["change_publish"]["calls"],12)
        self.assertEqual(row["timing"]["authenticated_tail_restart"]["calls"]["receipt_transition"]["calls"],3)
        self.assertEqual(row["timing"]["clean_restart"]["calls"]["receipt_transition"]["calls"],0)
        self.assertEqual(row["storage"]["receipt_files"],16)
        self.assertGreater(row["storage"]["checkpoint_bytes"],0)
        self.assertEqual(row["timing"]["live"]["calls"]["journal_validation"]["calls"],4)
        self.assertEqual(row["timing"]["live"]["calls"]["incremental_journal_admission"]["calls"],8)
        self.assertEqual(row["timing"]["live"]["calls"]["journal_receipt_acceptance"]["calls"],48)
        self.assertEqual(row["timing"]["authenticated_tail_restart"]["calls"]["journal_validation"]["calls"],2)
        for phase in row["timing"].values():
            self.assertGreater(phase["wall_ns"],0)
            for metric in phase["calls"].values():
                self.assertGreaterEqual(metric["calls"],0)
                self.assertGreaterEqual(metric["total_ns"],0)
        self.assertNotIn("p-0000000000000001",json.dumps(report))

    def test_nearest_rank_summary_and_invalid_selection(self):
        summary=bench._summarize(list(range(1,101)))
        self.assertEqual(summary,{"calls":100,"total_ns":5050,"median_ns":50.5,"p95_ns":95,"max_ns":100})
        self.assertIsNone(bench._summarize([])["p95_ns"])
        for cases,repeats in (([],1),(["invalid"],1),(["baseline","baseline"],1),(["baseline"],0),(["baseline"],4)):
            with self.subTest(cases=cases,repeats=repeats):
                with self.assertRaises(ValueError):
                    bench.benchmark(cases,repeats)
