# R5c: Local immutable observation receipt/version store

Refs #23 and [R5b observation timeline](observation-timeline.md).
[Observation Timeline CI #1](https://github.com/qigao/SocioLab/actions/runs/46221727333) passed all 328 methods at `9b30f365119a7674c2574212b482a0ab4f25ccbc`. Preserve the exact [native fictional timeline](experiments/2026-11-28-llm/native-run-1-observation-timeline.json), result hash `sha256:d130f85015b0f13976b0e60fc20f19fca373e0b468fad8528afcea6b75b5c318`, artifact 15293848955. The second wave was partial, three of four waves complete. The previously unknown dyad regained coverage at the next wave without an observed relation addition. Community comparisons spanning that incomplete wave were withheld.

## Store scope

Add a private, local **synthetic-only** observation receipt store on top of the frozen protocol and existing closed-wave timeline. Reuse the existing POSIX tracking store's single-writer flock, exclusive numbered-file publication, fsync and receipt output machinery. No second database, new dependency, external storage service, background timer or network transport. This is not the existing event journal schema or an admission path for external participants. External protocol declarations are still available for separate preflight; this store rejects them.

The caller supplies an explicit UTC instant on each operation. A submitted packet must have a null receipt field; the store assigns the operation's declared time. The store does not authenticate that timestamp or independently verify an actual observation or review decision. Strictly increasing instants make the local receipt order unambiguous; simultaneous source submissions must be sequenced by the caller under this initial profile. No automatic UTC sampling or late-source event backfill. The declared retention interval limits operation instants, not physical storage retention. Researchers must separately implement actual access, retention, deletion and withdrawal governance before any real data are considered. Keep the directory private; hash-linked reports are not anonymous or approved for public release.

## Request contract

One JSON object per input line, exact fields:

```json
{
  "schema": "sociolab.observation-store-request.v2",
  "request_id": "close-w0",
  "operation": "advance",
  "at": "2027-01-09T00:00:00Z",
  "packet": null,
  "predecessor": null,
  "review_ref": null
}
```

| Operation | Packet | Predecessor | Review reference |
| --- | --- | --- | --- |
| submit | Complete source packet except null received_at | null | null |
| revise | New source revision of the same wave and stream, null received_at | Exact active packet hash | Nonempty synthetic-review: reference |
| retract | null | Exact active packet hash | Nonempty synthetic-review: reference |
| advance | null | null | null |

The source packet must match frozen protocol, roster order, source, instrument, observation time and the [sparse packet v2 schema](observation-sparse-ingress.md). The numbered store checkpoint schema is v4 and receipt schema is v3. They bind the [endpoint-only receipt policy](observation-analysis-scheduler.md), not a completed structural computation. Older stores are explicitly rejected; retain them as historical evidence and use a newly initialized store with valid v2 requests/source packets. Packet and request schemas remain v2. No reader, silent migration, or history rewrite is provided. A source revision cannot be reused anywhere in its source history. Only one initial submission per planned slot. A revision binds the exact currently active predecessor and retains both versions in the receipt files. A retraction invalidates the current packet and creates a retained tombstone; resubmitting or restoring a retracted slot is not supported in this profile. Review references are explicit fictional decisions, not cryptographic authorization.

Before a wave deadline, a valid revision can become the latest on-time observation. After the deadline, a replacement is classified as late: its measurements cannot silently become on-time evidence, and the superseded version is no longer active in the current timeline. Historical issued checkpoints retain the original version and report. Retraction yields missing coverage, never a zero graph. The receipt operation and superseded hash distinguish correction-driven report changes from adjacent-wave observed relationship changes. Any withdrawal marker ever received is sticky and withholds current analysis even after replacing or retracting that packet. This does not physically erase earlier artifacts or assert consent.

## Persistence and replay

`00000000.json` binds the frozen protocol and initial timeline. Each later exclusive numbered file records one complete request, predecessor checkpoint hash, aggregate timeline, version/slot summaries and sticky withdrawal state. Historical raw requests remain in the private store; current active packets are reconstructed rather than copied into every file. No mutable HEAD. The maximum is 1,024 requests and one Mi-character JSONL line per operation. No cleanup of committed history on EOF. Reuse the existing atomic same-directory hard-link publication and directory sync under an exclusive writer lock. Directory must have no group/other permissions. Existing store paths are never overwritten on initialization.

On startup or inspect, replay the complete numbered chain and recompute each report, requiring exact equality with its retained checkpoint and hash. A gap, unexpected entry, wrong digest, changed replay result or malformed request fails. Historical inspection verifies the full chain, not only the selected file. Runtime changes that affect deterministic report results need a reviewed migration, not silent rewriting. This protects consistency against ordinary corruption/accidental edits; it is not a tamper-proof authenticated ledger against a party able to replace the entire directory.

An exact repeated request ID and body returns DUPLICATE and the original committed checkpoint fingerprint/summary with the current head sequence. A reused ID with different content is rejected. A failed request does not commit that request; earlier committed lines remain. Output failure after publication does not roll back the commit. Retrying the exact request is safe; this is request idempotency, not exactly-once delivery. All output receipts contain only private aggregate timelines and version fingerprints, never packet rows or actor tokens. The store files themselves contain the invented packet measurements and must remain private.

## CLI

```bash
export PYTHONPATH=src
python -m sociolab observation freeze examples/observation/fictional.protocol.json > frozen.json
python -m sociolab observation store-init private-store frozen.json
python -m sociolab observation store-run private-store < requests.jsonl > receipts.jsonl
python -m sociolab observation store-inspect private-store
python -m sociolab observation store-inspect private-store --sequence 0
```

Use the existing fictional packet builder to construct demonstration packets. Set each packet's receipt field to null, assign the operation timestamp, and supply a distinct request ID. The input remains open for successive receipts/explicit advances; the process terminates at EOF. The original stateless freeze/template/preflight/timeline/advance interfaces remain unchanged.

## Validation and next gate

Thirteen new methods plus the 328 preceding (341 planned). Test exact prior native timeline archive; actual local commits and prior checkpoint equality; current before-deadline revision, late revision, retraction, sticky withdrawal; exact retry after restart and after output failure; stale/mismatched predecessors, repeated revisions, backdated requests, malformed JSON, sequence gaps, rehashed report tampering, single writer, directory permissions, external rejection, and actual CLI lifecycle. The native workflow also exercises eight invented packet receipts and an advance, restarts, inspects initial/head versions and retries all nine requests, comparing committed fingerprints. Raw private store remains in runner temporary storage; retained example output is invented. No installer/consumer tests, real participant data, new default dependency, empirical/model qualification or graph admission. Actual CI pending.

Next: bridge the versioned synthetic packet checkpoints to the existing event-journal source-time tracking interfaces with explicit relation-state validity/coverage. Unknown dyads and late/retracted revisions must remain unavailable, and no packet endpoint may be treated as evidence of continuous state between waves. Real source admission, identity authorization, actual retention and correction governance, plus independent semantic/activity measurement protocols remain separate unresolved gates.
