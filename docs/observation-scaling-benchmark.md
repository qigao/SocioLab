# R5i — Bounded observation network scalability benchmark

Refs #23 and [R5h change subscription](observation-change-subscription.md). Exact-head [native validation #5](https://github.com/qigao/SocioLab/actions/runs/46228820522) for [PR #75](https://github.com/qigao/SocioLab/pull/75) passed **470 methods**. The [retained actual change event report](experiments/2026-11-28-llm/native-run-5-observation-changes.json) confirms ten ordered events and exact live/offline catch-up parity.

## Reproducible workload matrix

| Case | Actors | Waves | Known directed dyads per wave | Positive edges per wave | Live requests |
|---|---:|---:|---:|---:|---:|
| baseline | 4 | 4 | 12 | 4 | 12 |
| actor-12 | 12 | 4 | 132 | 12 | 12 |
| actor-20 | 20 | 4 | 380 | 20 | 12 |
| dense-12 | 12 | 4 | 132 | 72 | 12 |
| wave-8 | 8 | 8 | 56 | 8 | 24 |
| receipt-history | 4 | 4 | 12 | 4 | 60 |

All inputs are deterministic invented observations generated through the original strict protocol. The history case adds 32 valid predeadline revisions and 16 clock-only advances; it does not pretend those are 48 independent social observations. Sparse graphs still explicitly observe every off-diagonal dyad (including zeros), so the density comparison separates positive-edge count from measurement count. The matrix explores the existing profile bounds rather than raising them or assuming production scale.

Each case:
1. Initialize a private receipt store and random owner-only authentication key.
2. Run the real incremental writer, periodic authenticated checkpoints, and one actual in-process subscriber. Compare all delivered events to writer acknowledgements.
3. Measure clean authenticated restart and exact retry (zero historical receipt replays).
4. Append three authoritative receipts without updating the saved cache: late replacement of the final relation packet, behavior retraction, and clock advance. Recover the three-receipt tail, retry all three requests, and verify the affected point becomes unknown/incomplete, not an observed network removal.
5. Run original full bridge replay and independently read the whole bounded change page. Require exact equality of every live/retry bridge checkpoint, all live events and the final authoritative hash, contiguous event ancestry, and explicit coverage counts. No timing threshold can waive these correctness gates.

## Run

```sh
PYTHONPATH=src python -m sociolab.observation_benchmark
PYTHONPATH=src python -m sociolab.observation_benchmark --case actor-20 --case dense-12 --repeat 3
```

The existing native workflow runs three added benchmark contract tests and one repetition of all six cases. It retains a JSON artifact plus per-case log records. Repeat selection accepts one to three repetitions; correctness fingerprints must agree across repetitions. Each repetition uses a fresh temporary private store.

## Measurements and interpretation

Report actual wall-clock nanoseconds for initialization, live processing, clean restart, legacy tail append, authenticated tail recovery, full bridge replay, and offline change-page reconstruction. Instrument actual calls to receipt transitions/commits, packet and journal validation, timeline/structure/community computations, original and indexed journal import, snapshot materialization/prefix serialization, packet cross-check, durable publication, authenticated cache writes/restoration and prefix file hashing, change history/publication, and acknowledgement writes.

For each instrumented function report call count, inclusive total, median, nearest-rank p95 and max. **Inclusive timings overlap**: do not add them or treat their sum as a disjoint wall-clock decomposition. Instrumentation overhead, Python/NetworkX, host scheduling, filesystem/fsync behavior, and in-memory acknowledgement output are part of this experiment. Record runtime versions, machine/platform and logical CPUs, process-wide peak RSS (not case-specific), receipt/cache bytes and exact work counters. No hardware SLA, throughput threshold, asymptotic complexity proof, remote transport or production claim follows from a passing test.

The profile still has 20 actors, eight waves, 65 checkpoints and 12,000 derived records as explicit maxima. It is synthetic, single-writer, POSIX, fixed-cohort, closed-point only. Full-prefix journal validation, canonical serialization and covered-file I/O remain potentially dominant. The first measured results are pending exact-head CI, and no guessed latency/speedup is included here.

Next: archive the actual native measurements, compare controlled cases and phase counts, identify the dominant cost, then implement targeted optimization and a separate larger profile with qualified resource bounds. Do not increase limits without evidence or relax the replay, unknown-coverage or privacy contracts.
