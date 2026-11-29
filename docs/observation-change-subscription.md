# R5h — Committed observation change subscriptions and cursor catch-up

Refs #23 and [R5g persistent checkpoint](observation-persistent-checkpoint.md). Exact-head [native validation #4](https://github.com/qigao/SocioLab/actions/runs/46228009993) for [PR #74](https://github.com/qigao/SocioLab/pull/74) passed 462 methods. The [retained actual recovery receipt](experiments/2026-11-28-llm/native-run-4-observation-checkpoint.json) reports authenticated checkpoint 4, five covered files verified, five receipt checkpoints replayed, three snapshot materializations and nine provenance rebindings. It is not a throughput benchmark.

## Event contract

Emit one immutable aggregate change event per newly committed receipt sequence, including no-op advances. Historical sequence zero is an initialization baseline, not an observed social event. Cursor binds protocol hash, sequence and exact authoritative receipt checkpoint hash. Each event binds its previous cursor, operation, receipt time, aggregate journal/state fingerprints, changed wave summaries, changed adjacent endpoint comparisons and canonical event hash. An exact request retry never creates or broadcasts another event. Consumers persist their cursor only after applying the event; retry/catch-up is at-least-once from the consumer perspective, not exactly-once external processing.

Event and page v2 contain endpoint-only changes. Wave flags distinguish graph projection, population eligibility, projection coverage, receipt coverage, receipt window closure, evidence and behavior distribution changes. Same-point comparison preserves the original completeness gate and withheld status. Adjacent reports reuse the original complete/partial endpoint analysis including known overlap, coverage gained/lost, observed relation additions/removals, ordinal behavior directions. Structural analysis results are separately bound to the same committed cursor by the [analysis worker](observation-analysis-scheduler.md). A changed graph when evidence is withdrawn or becomes late does not mean a real relationship ended. A distribution change is not a per-person behavior transition. No actor identifiers or raw measurement rows are exported. Withdrawal withholds current analysis; removal of an adjacent report is not a relationship deletion. Historical reports remain private.

## Local live delivery

```python
from sociolab.observation_changes import ObservationChangeFeed, SubscriptionOverrun
from sociolab.observation_stream import consume_observation_tracking_stream

feed = ObservationChangeFeed()
# Run the existing single writer in its owner-managed thread.
# consume_observation_tracking_stream(path, source, output, change_feed=feed)
# In a consumer thread:
if feed.wait_ready(timeout=5):
    with feed.subscribe(capacity=8) as subscription:
        baseline = subscription.last_delivered_cursor
        try:
            while (event := subscription.get(timeout=10)) is not None:
                # Apply idempotently, then persist event["cursor"].
                pass
        except SubscriptionOverrun:
            # Reconnect with the consumer's last durably applied cursor.
            pass
```

The writer owns the feed. Initialize its bounded retained event sequence from verified receipt files and already replayed/authenticated projection rows, then publish only after the original authoritative receipt commit. No subscriber callback, queue write or external I/O occurs on the writer. Subscribers share the bounded event history and wait independently. A slow subscriber whose unread backlog exceeds its chosen capacity is explicitly disconnected with an overrun error; no silent skipping or writer backpressure from subscriber queues. Reconnect with an exact prior cursor and sufficient capacity; default subscribe starts at the current head. Bound subscriber count to 16 and capacity/history to 65 checkpoints. EOF or failure closes the feed and wakes consumers. This does not remove the existing synchronous writer acknowledgement output's own I/O backpressure.

The live CLI can also emit a change event in every newly applied stream acknowledgement (duplicate acknowledgements carry null):

```sh
python -m sociolab observation stream private-store --emit-changes < requests.jsonl
python -m sociolab observation changes private-store --limit 16
python -m sociolab observation changes private-store --after cursor.json --limit 16
```

The paged command is a read-only offline catch-up API under the original single-writer lock; it does not run concurrently with an active writer. Its cursor JSON is the exact previous event cursor object. It currently rebuilds the bounded verified event history once per call; live feed catch-up uses its already retained events, including when initialized with authenticated recovery. No second authoritative log or persistent subscriber cursor is introduced. Stream receipt v2 uses the endpoint-only timeline. The separate explicit analysis API returns structural results.

## Validation and boundaries

Eight new tests cover actual concurrent writer/consumer delivery, duplicate suppression, bounded overrun/reconnect while fast consumer continues, separate coverage/graph/behavior/adjacent flags, exact cursor pagination and no-op events, withdrawal, authenticated restart, failed output and projection, and tampered history. Extend the same workflow to compare real streamed CLI events byte-for-byte as JSON with two separately read catch-up pages. 470 planned tests; exact-head CI pending.

The feed is process-local (threaded), not a remote socket/WebSocket server or a cross-process concurrent file reader. Existing POSIX lock, synthetic-only 20-actor/eight-wave/65-checkpoint bounds, full canonical validation and recovery trust boundaries remain. No real participant admission, encrypted transport, empirical inference or deployment claim. Next: measure scaling by separating journal validation, source-time graph work, checkpoint serialization and event delivery costs; then design a separately qualified larger workload and transport profile.
