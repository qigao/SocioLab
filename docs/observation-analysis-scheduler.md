# R5q.1 — Version-bound structural analysis scheduler

## Verified starting point

[PR #83](https://github.com/qigao/SocioLab/pull/83), head 45777abf5f6827a79d3bbcefc7ea1c5e24c66e12, passed [native CI #17](https://github.com/qigao/SocioLab/actions/runs/46242820768): 505 test methods and twelve actual workloads. See [retained native metrics](experiments/2026-11-28-llm/native-run-17-observation-large-structure-metrics.json). The complete 1,000-actor/1,000-edge case took 9.175 seconds live and 92.499 seconds full replay; four exact betweenness calls consumed 4.873 seconds and four community calls 0.216 seconds. These are runner measurements, not production SLA. The 1,000-actor/2,000-edge case ran community analysis and correctly withheld exact centrality.

## Separate authoritative observation and derived analysis

The sole receipt writer computes an endpoint timeline: coverage, known zero/positive/unknown counts, ordinal distributions, nine-cell endpoint transitions and source fingerprints. It does not call timeline component, Louvain, lineage or betweenness algorithms. The existing original network projection, journal validation, source-time semantics, publication order, idempotency, authenticated checkpoint and exact replay contracts remain. The explicit comprehensive bridge audit still runs its original bounded general tracker comparisons; those are not part of the live submission path. It crosschecks observed relation additions/removals against the authoritative endpoint timeline.

The only structural enrichment implementation is the original timeline analysis applied to an admitted endpoint checkpoint and its immutable source packet set. The standalone source-packet timeline/advance API uses that same implementation. A separately versioned analysis result binds the exact committed cursor (protocol hash, sequence, checkpoint hash) and endpoint report hash. It does not rewrite the authoritative receipt, manufacture an observation, or advance the source clock. Graph/behavior observations and structural interpretations are distinct.

## Owner-local worker

The stream accepts an optional explicit ObservationAnalysisWorker alongside the existing ObservationChangeFeed. The writer starts it from the verified starting receipt, offers each APPLIED commit after publication and before acknowledgement, and never offers a duplicate receipt. The worker has one executing job and at most one pending latest job. New committed versions replace pending work and invalidate the older published result. The worker uses the existing timeline cache for unchanged wave partitions/centrality and unchanged adjacent lineage. In [R5q.3](observation-process-analysis.md), that cache and computation move to one spawned compute process; the parent thread coordinates tasks only. No unbounded analysis queue or second authoritative log.

A result is published only if its cursor still equals the latest offered committed cursor. A consumer requests that exact cursor with wait_for(cursor, timeout). Superseded cursors raise AnalysisSuperseded; forged/future cursors are rejected; a pending computation can time out. Results returned to consumers are copies, not mutable worker state. Withdrawal immediately invalidates the previous current result at the offer boundary and causes the new result to withhold analysis. Superseding a cursor discards obsolete output rather than forcibly interrupting a running graph algorithm. The [R5q.5 supervised runtime](observation-supervised-runtime.md) imposes a separate hard execution deadline and fails the owner if the compute child is terminated.

No computational work or wait for results occurs under the writer lock on the worker path. Normal EOF releases the writer lock, then drains the latest offered job and joins the worker; an ingestion failure cancels pending publication and joins. Worker errors notify waiters, fail the next request boundary (or EOF) and propagate with their cause. If an error races with an already committed request, its receipt remains authoritative; the caller can inspect and retry that request. This is not an exactly-once analysis delivery guarantee. Analysis results are derived and process-local, not persisted; after restart regenerate from the committed source.

```python
from sociolab.observation_analysis import ObservationAnalysisWorker
from sociolab.observation_stream import consume_observation_tracking_stream

worker = ObservationAnalysisWorker()
# In the owner thread: consume_observation_tracking_stream(
#     path, source, output, emit_changes=True, analysis_worker=worker)
# In a consumer thread, after receiving an applied receipt/change event:
# result = worker.wait_for(event["cursor"], timeout=10)
```

The explicit query command captures a fully verified current store snapshot under the existing lock and analyzes outside it:

```sh
python -m sociolab observation analyze private-store
```

The returned cursor identifies the captured commit, not necessarily the latest commit at query completion. The offline command cannot capture a snapshot while the existing long-lived writer holds its exclusive lock. Live consumers use the owner-local worker. The original R5q.1 thread-only compute implementation is replaced by the [R5q.3 spawned process](observation-process-analysis.md). The [private Unix-domain service](observation-local-service.md) uses this same worker. The [mTLS transport](observation-mtls-service.md) and [Linux supervised runtime](observation-supervised-runtime.md) retain this scheduler. No durable analysis result queue is introduced.

## Format and migration

The authoritative endpoint schema is sociolab.observation-endpoint-timeline.v1, marked structural_analysis_included=false. Replace numbered checkpoint v3 with v4, receipt v2 with v3, stream receipt v1 with v2, change event/page v1 with v2, and authenticated cache v5 with v6. Change cursors retain their format and exact checkpoint binding. Source packet/request v2 remain unchanged. The original structural computations remain unchanged. [R6a](observation-joint-endpoint-analysis.md) adds joint degree/behavior summaries; [R6b](observation-relation-turnover.md) extends those summaries with measured partner turnover. [R6c](observation-community-behavior.md) adds joint community and ordinal behavior analysis, reusing the same lineage. The derived timeline/advance is v5 and exact-cursor analysis result is v4; authoritative receipts and caches retain their formats. Old stores and caches fail closed; preserve the old authoritative files as historical evidence and explicitly initialize a separate store if replaying the original valid requests. Do not add converters or silent fallback.

## Acceptance

Migrate the existing receipt/stream/recovery/change regressions. Three new concurrency tests hold an actual analysis job with synchronization barriers and prove that subsequent commits are acknowledged while it is held, superseded pending jobs do not execute, only the newest result is published, duplicate requests do not reschedule, withdrawal withholds current analysis, and a worker exception propagates without rewriting committed receipts. Compare the worker result with the explicit committed-head query and actual CLI. No arbitrary sleep-based throughput assertions.

Run all twelve existing workloads. Measure live commits separately from explicit analysis of the committed head. Require zero actual structural timeline/component/lineage/Louvain/betweenness calls in initialization, receipt processing, clean restart, authoritative tail append, authenticated tail replay and offline event catch-up. The separate analysis operation must execute all admitted graph functions, retain the exact R5p structural summaries, preserve endpoint/coverage/behavior/source-time semantics and exact within-version receipt, replay, recovery and change-event identities. Retain deterministic record work gates; endpoint cache signatures and new schema identities/sizes may differ. Expected 508 test methods and twelve actual workload runs. CI pending; no new performance numbers claimed.

Next R5q.2: formal bounded owner-local request/query/subscription service API and transport, with explicit cursor lifecycle, backpressure and shutdown. Process isolation for compute can be evaluated from measured scheduling costs. No promise of dynamic Brandes or Louvain updates; changed graph analyses continue to use the established exact algorithms and budgets. Synthetic-only, no participant admission, individual ranking, causal or empirical claims.
