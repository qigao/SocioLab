# R5f — Effective fact heads and indexed exact-point materialization

Refs #23, [R5e incremental stream](observation-incremental-stream.md), [PR #72](https://github.com/qigao/SocioLab/pull/72). Its exact-head [native validation #2](https://github.com/qigao/SocioLab/actions/runs/46226295829) passed **414 tests**. The actual nine-request fictional stream performed 8 snapshot materializations, 12 provenance rebindings, 18 timeline cache hits and 7 misses, with exact replay parity. The [retained native receipt](experiments/2026-11-28-llm/native-run-2-observation-stream.json) comes from job 141232011533.

## Ownership and scope

Retain the same CLI, receipt store, lock, importer, point-only scope, bounded synthetic protocol and failure semantics. On initialization create two private process-owned indexes for relation and behavior journals. After each original importer acceptance append exactly the newly accepted tail to the index. Each source fact key retains its current head, including tombstones, in original root insertion order. Active records are bucketed by declared exact source instant and kind (relation, membership, coverage, or ordinal behavior). Entity declarations constitute the fixed person roster; once initialized no roster or identity mapping changes are accepted in this profile.

Reject out-of-order tails, incorrect predecessors, changed point scope, unsupported intervals or layers, and changes to the immutable roster. The original importer still verifies full record semantics; the index only consumes accepted tails. Withdrawal removes active point facts but retains exact heads and immutable receipt history. No external cache admission, new database, alternate graph engine, or data release.

## Incremental computation

1. Compute the canonical assertion/retraction batch against indexed current fact heads, rather than rebuilding the latest-head dictionary from every historical revision.
2. Determine affected time instants from the accepted tail. For each dirty registered view, select the active point bucket and fixed roster. Invoke the same original snapshot graph construction, coverage, population and selected-evidence logic through its internal point-only entry.
3. Bind exact original full-prefix metadata and provenance (computed once per changed network journal), including for unchanged views. Preserve snapshot and tracking state hashes byte-for-byte against original full materialization. Keep the public general materializer and independent replay path unchanged in meaning.
4. Verify original packet relation and ordinal counts and identity/value content using per-point indexed facts, not a history reconstruction for each wave.

The existing stream receipt gains four aggregate counters: network/behavior accepted records indexed, active records selected for dirty-point materializations, and point verification lookups. No individual records or actor identifiers are emitted. Counts include startup replay; exact retry performs no additional work.

## Acceptance

Three additional stream tests exercise one-bucket materialization, equality to full snapshots, actual indexing work counts, exact fact-head/bucket equality at every checkpoint through late revision/retraction/withdrawal, and rejection of a generally valid source-time-moving revision in this stricter profile. Existing 414 tests remain; run the 17 event and 19 snapshot tests as additional shared-materializer regression, for 453 planned methods. The original workflow also runs the actual nine-request fictional CLI stream, checks all checkpoints against independent replay and expects 67 selected point records and 80 verification lookups. These new results are pending CI, not measured performance.

## Limits and next gate

This removes repeated fact-head reconstruction and full active-journal scans for dirty-point graph selection and packet verification in the stream. It does not yet make processing independent of history length: full importer validation, canonical snapshot history/hash serialization and receipt startup replay remain; desired fact generation and diff still traverse the bounded set of waves/heads. General interval/event/identity views retain original full semantics. No unbounded graph, continuous relationships, remote subscription, or empirical prediction claim.

Next: profile actual scaling with repeated revisions, design incremental validation of the accepted immutable journal and compact recoverable cache checkpoints without weakening canonical hashes or replay.
