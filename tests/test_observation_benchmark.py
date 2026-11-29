"""Native benchmark contracts: deterministic inputs, real engines, no timing SLA."""
import json
from pathlib import Path
import unittest

from sociolab import observation_benchmark as bench
from sociolab import observation_journal_bridge as bridge
from sociolab.semantic_llm import _digest


class ObservationBenchmarkTests(unittest.TestCase):
    def test_workloads_are_deterministic_and_bounded(self):
        for case,(n,waves,density,revisions,advances) in bench.CASES.items():
            with self.subTest(case=case):
                frozen,requests,tail=bench._workload(case)
                self.assertEqual((frozen,requests,tail),bench._workload(case))
                self.assertEqual(len(requests),3*waves+revisions+advances)
                self.assertEqual(len(requests)+len(tail)+1<=bridge.MAX_CHECKPOINTS,True)
                self.assertEqual(len(frozen["protocol"]["actors"]),n)
                # The native benchmark exercises the full parser, writer,
                # replay and subscriber. Only check deterministic generation
                # and declared workload bounds here, not a second replay.
                self.assertLessEqual(n,bridge.MAX_ACTORS)
                self.assertLessEqual(waves,bridge.MAX_WAVES)
                self.assertLessEqual(n*(2*waves+3)+2*waves+2,bridge.MAX_DERIVED_RECORDS)
                known=3*n if density=="sparse-partial" else n*(n-1)
                for req in requests:
                    packet=req["packet"]
                    if packet is not None and packet["stream"]=="relation":
                        self.assertEqual(sum(end-start for row in packet["measurements"]
                            for start,end in row["known"]),known)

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
                self.assertEqual([r["case"] for r in report["rows"]],
                    ["baseline","actor-12","actor-20","dense-12","wave-8","receipt-history"])
                medians=[call["median_ns"] for row in report["rows"]
                    for phase in row["timing"].values() for call in phase["calls"].values()]
                self.assertTrue(any(type(v) is float and v.is_integer() for v in medians))

    def test_nearest_rank_summary_and_invalid_selection(self):
        summary=bench._summarize(list(range(1,101)))
        self.assertEqual(summary,{"calls":100,"total_ns":5050,"median_ns":50.5,"p95_ns":95,"max_ns":100})
        self.assertIsNone(bench._summarize([])["p95_ns"])
        for cases,repeats in (([],1),(["invalid"],1),(["baseline","baseline"],1),(["baseline"],0),(["baseline"],4)):
            with self.subTest(cases=cases,repeats=repeats):
                with self.assertRaises(ValueError):
                    bench.benchmark(cases,repeats)
