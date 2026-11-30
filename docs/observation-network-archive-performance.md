# R6f.6k — Exact-byte archived verification and bounded performance acceptance

Refs #23, #25, #26. Stacked on [R6f.6j #132](https://github.com/qigao/SocioLab/pull/132)
at exact HEAD `5cf64a6ce6474217253d09e7c9c56d49aea25f2c`; [native CI #78](https://github.com/qigao/SocioLab/actions/runs/46359421381)
SUCCESS. [Retained actual evidence](experiments/2026-11-28-llm/native-run-78-network-durable-governance.json)
binds 2,095,232 committed checkpoint bytes, zero unchanged ancestor
semantic replays on restart, zero ancestor IPC in locked-journal mode,
and actual offline withdrawal gating.

## Remove redundant decoding, not integrity checks

A locked-journal ancestor still acquires the authoritative source's
existing exclusive lock, verifies ownership and directory identity,
enumerates the bounded contiguous committed journal and hashes every
exact private receipt file. Compare the complete ordered byte prefix
against the authenticated index before decoding a checkpoint.

For an unchanged, exactly matching prefix, the authenticated index
already binds the verified nonwithdrawn sampled head, registered pins
and retired child metadata. No initial or final receipt JSON decoding,
semantic replay, model expansion or publication is required. The
current head is established by the current locked byte proof, not by
unverified stale state. For a new or unindexed head, decode the initial
protocol and last receipt under the same lock, then use the existing
canonical full replay, anchor checks and sticky withdrawal handling.
A missing/backward head or modified indexed prefix fails before
descendant access. No fallback between authorities.

Do not use file size, inode timestamp or mtime alone as a content proof.
The locked unchanged path still reads and hashes all indexed bytes
on every check; it is a semantic/JSON-work optimization, not
sublinear byte verification. The live authority continues to use one
inspected service receipt per ancestor, with exact-file verification
on context open and changed heads under the existing immutable-source
contract. No schema, byte budget, storage engine, new dependency,
prediction engine or source write path change.

## Measured bounded fixture

Extend the existing 36-wave, three-generation actual IPC fixture.
Use the same completed tip, two drained ancestors and 24 MiB registered
chain budget for both authority modes. Measure eight repeated stable
refreshes in live mode and eight in locked mode after warm-up. Retain
each measured monotonic elapsed time, minimum, median and maximum,
actual service-call count, file-hash calls and exact fixture bytes
hashed. Timings include the existing test instrumentation and are
descriptive single-run observations; no SLA, speedup threshold,
production-scale or statistical latency guarantee.

Require zero receipt JSON decodes and zero semantic replays in both
stable modes, with three IPC samples per live refresh and one tip
sample per locked refresh. The locked mode must hash all historical
files, while the stable live mode must not. Measure cold locked
context open separately: require all historical hashes but zero
source JSON decodes, semantic replay and ancestor IPC. Measure
committed bytes using the existing report. Keep all retired checkpoint
files unchanged, and retain real changed-head, prefix tamper, lock
conflict, restart, and interrupted withdrawal controls.

The existing native suite and workflows remain the acceptance gate.
Exact new HEAD native CI pending; no full local native execution.
This is bounded synthetic engineering evidence, not empirical
prediction or causal qualification.

## Next scientific work

After exact-head native acceptance, move the main research emphasis to
mechanism discrimination and the existing [network-interference
causal research issue #25](https://github.com/qigao/SocioLab/issues/25)
and [model-conditional decision issue #26](https://github.com/qigao/SocioLab/issues/26).
Start with a frozen randomized-allocation, fixed-network synthetic
known-truth contrast, explicit own-treatment/neighbor-exposure mapping
and one independently defined outcome horizon. Do not infer a causal
effect from forecast error, a fitted SAOM parameter or centrality.
The existing empirical source-admission blockers remain separate.
