# R5m — Sparse relation block storage

## Baseline and scope

R5l PR #79 at a6daab75b0cb74b56dc32da1e17a0cb2d53a75bf passed native CI #11 (run 46234870246): 480 tests and all six measured workloads. See [retained native measurements](experiments/2026-11-28-llm/native-run-11-observation-shared-prefix-metrics.json).

The 20-actor case still held 1,624 live network records and a 1,844,301-byte final recovery checkpoint after R5l. Most network records were explicit negative dyads. Dropping negative dyads would silently convert observed absence into unknown, so the representation—not the observation semantics—must change.

## Canonical block

The observation bridge now derives one relation.block.observed assertion per usable closed wave containing known dyads. The actor order is explicit, sorted and unique. Each row stores canonical half-open known-target runs and sorted unique positive target indices inside those runs.

- Known and positive: observed present.
- Known and not positive: explicitly observed absent.
- Outside known runs: unknown.
- Diagonal dyads are never observed.
- A block is directed, binary, instantaneous and versioned as one atomic source fact.

No per-dyad derived relation records, duplicate dense derived journal, alternate block encoder, or compatibility reader is retained. The general event journal's existing individual relation observations and persistent relation changes remain supported because they are different source facts, including weighted and interval-based observations. They use the same graph materializer and conflict resolution as the block.

Input validation checks exact types, actor budget, canonical nonoverlapping and nonadjacent runs, bounds, self dyads, positive subset and reference integrity. Identity resolution may not collapse two declared block actors to one person. Revision and retraction retain the normal journal predecessor and receipt-time semantics.

## Materialization

The common state materializer creates edge candidates only for explicit single-dyad facts or sparse positive block entries. Known runs become compact integer masks for membership and overlap checks. A zero-only block remains selected evidence even without edges. Known zero and positive conflicts, explicit unobserved coverage contradictions, point expiry, unknown observations, and evidence revisions retain their established semantics. No zero-edge expansion is needed for graph materialization.

The source packet remains the authoritative existing dense measurement instrument. The bridge checks block masks and positive indices against the source packet; the independent original packet timeline still supplies observed-dyad and adjacent endpoint counts. Thus source admission and timeline processing still have dense-input costs. This stage does not claim sparse source ingestion or unbounded actor scale.

## Expected reduction

For a complete n-person wave, the previous relation projection appended n(n-1) dyad facts; the new projection appends one block plus the existing n membership and one coverage facts. A four-wave live case therefore expects n+4(n+2) network records, including initial entity declarations. At n=20, the target is 108 rather than the measured 1,624. This is a structural count, not a measured runtime or disk-size result.

The private authenticated recovery schema is replaced by cache v3; v2 is rejected explicitly. Stop the owner and deliberately discard/rebuild only the derived cache from authoritative receipts when upgrading. No implicit conversion or fallback. Authoritative raw receipt bytes and source checkpoint hashes remain unchanged. Derived network hashes necessarily change because fact identities and provenance granularity changed. The current full replay, live, and authenticated restart must agree exactly within the new representation.

## Acceptance

Migrate existing bridge, stream, checkpoint, and benchmark assertions to block granularity. Add two meaningful regression tests: malformed block admission/identity resolution and graph materialization with known-zero conflicts, unknowns, zero-only evidence, point expiry and historical retraction. Retain original public event and snapshot behavior.

The existing native workflow runs six actual workloads against the measured R5l baseline. Require unchanged configurations, authoritative receipt bytes/hash, behavior journal hash, observed counts and graph semantics; exact new live/replay/restart parity; unchanged unrelated work counters; exact expected network-record and selected-point counts; strictly smaller authenticated checkpoints; and the existing admission, construction and recovery work gates. Replace redundant historical benchmark comparisons with this single active baseline. No timing SLA is imposed.

The current bridge bounds remain 20 actors, eight waves, 65 checkpoints and 12,000 derived records. Larger profile admission, sparse source packets and avoiding repeated dense packet processing require separate measured validation. CI for R5m is pending.
