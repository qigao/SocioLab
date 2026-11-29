# R5e — Bounded incremental observation state and streaming receipts

Refs #23, [R5d bridge](observation-journal-bridge.md), [PR #71](https://github.com/qigao/SocioLab/pull/71) and its successful [native validation #1](https://github.com/qigao/SocioLab/actions/runs/46225571305) at a39e35515203365958a1b33e3449181870b503f6.

## Contract

```sh
PYTHONPATH=src python -m sociolab observation stream private-store < requests.jsonl > private-stream-receipts.jsonl
```

Use the existing initialized synthetic receipt store, the existing strict JSONL request schema and POSIX single-writer lock. Replay the durable history once on process start and retain an owned in-memory projection. For each new request derive and check the candidate projection before the original atomic publication, then flush one aggregate response after commit. EOF stops normally. An invalid request or projection error stops without committing that request. A publication or output failure terminates the session; restart from the authoritative files and retry the exact request ID. A duplicate reports the original derived checkpoint with the current head sequence, without new graph work. The old store-run, bridge and historical inspection APIs stay intact. There is no separate cache file, daemon, transport, auto wall clock or externally supplied trusted cache.

## Incremental work and exactness

- Cache only the latest closed-wave structural analysis and adjacent endpoint comparison by exact input signatures (including packet revision/coverage, actor-status disagreement, partition, and ordinal values). Retain at most one entry per wave and adjacent pair for this stream; clear on sticky withdrawal. Preflight and aggregate receipt hashes remain canonical.
- Reuse the original bridge fact derivation and event importer. The fixed roster is immutable after initialization; all allowed network fact changes have exact point scope. Dirty source instants include both sides of a supersession. On new network records materialize only affected registered point views with the original materializer. For other views reuse selected graph, population, coverage and evidence but rebind the full journal provenance, cutoff and hashes. No records means the fixed tracking state stays byte-identical.
- Reuse the original fixed tracker transition and completeness gates. Compare private materialized relation and ordinal values to the original packet contents as before. No unknown is turned into a zero, no observation persists between waves, and no new model/inference/causal semantics are introduced.
- Each response includes the original aggregate store receipt, the exact corresponding bridge checkpoint, and session-cumulative counts of fixed-view materializations, provenance rebindings and timeline cache hits/misses. Count initialization and restart replay as work. These are operation counts, not a throughput or latency claim.

The full uncached store replay and bridge remain independent regression oracles. They continue to run original temporal source-time probes and adjacent complete comparisons. Tests require complete derived checkpoint equality including journal, snapshot and receipt hashes for all emitted rows; independent actual structure and comparison call counts check that cache hits avoid graph work. Failure, late revision, retraction, withdrawal, restart and output-loss retries are explicitly covered.

## Deliberate limitations

Retain R5d bounds (20 actors, eight waves, 65 checkpoints, 12,000 derived records) and synthetic-only scope. The original event importer, fact-head diff, preflight, verification and serialized provenance still scan or hash retained records/points. The implementation avoids repeating expensive graph materialization and closed-wave structural/adjacent analysis, but is not O(1) history-independent processing, unlimited retention, an incremental global centrality algorithm, a remote subscription server, or a persistent cache. Restart still replays the full authoritative prefix. Existing point-snapshot compatibility metadata describes the canonical original tracker profile. The existing CLI bridge remains the explicit full temporal-report command; stream acknowledgements do not recompute its final source-time traversals per receipt.

The next gate is native exact-head CI, actual workload profiling and indexed effective-fact heads; only then consider compact persistent checkpoints, bounded tail replay, backpressure and remote transport. Keep empirical observation authorization, retention/deletion governance and model validation separate. No public release authorization or real participant data admitted.
