# R6f.6j — Durable governance index and explicit locked historical source

Refs #23. Stacked on [R6f.6i #131](https://github.com/qigao/SocioLab/pull/131)
at exact HEAD `0ff42adbfe123cb08753df7b627afa78b605658d`; [native CI #76](https://github.com/qigao/SocioLab/actions/runs/46354675823)
SUCCESS. [Retained actual evidence](experiments/2026-11-28-llm/native-run-76-network-archived-governance.json)
binds 19 unchanged checks, one changed ancestor replay (50 receipts),
actual withdrawal gating and zero resident ancestor readers.

## One authenticated manifest

Replace the supervisor manifest/report schema with v2. The existing HMAC
and runtime/source/plan/owner binding now cover an optional verified
archive index: complete inspected receipt digest, ordered exact receipt
file SHA-256 hashes and authenticated child metadata. The manifest's
existing head and pins identify the index's source prefix. It is
published only after canonical exact replay, full deadline pins and all
windows drained. A changed head invalidates the previous index unless
the publication itself verifies and replaces it; withdrawal clears it.
No compatibility decoder, new store or model representation. The index
is charged to the existing 64 KiB manifest reservation. Existing child
checkpoints and chain budgets remain unchanged.

On a new context validate the index against current receipt fingerprint,
source identity, all exact indexed file bytes, pins and authenticated
child metadata. At unchanged head no semantic receipt replay or model
expansion is necessary. Within a live context the unchanged complete
service receipt retains the existing immutable-source contract and skips
file reads. A backward or contradictory head, changed indexed byte
prefix or mismatched child identity fails immediately. New head requires
canonical exact replay and withdrawal handling before a new index is
published. No historical model/forecast transfer or silent recovery.
The index is not an independent rollback-proof ledger.

## Explicit source authority

An ancestor configuration with an address uses the live service as
before. An explicit address of None selects its authoritative local
journal, not a disconnected-service fallback. The current tip must have
a live address. Acquire the existing exclusive source writer lock for
each local check, verify directory identity and private receipt files,
enumerate the bounded committed prefix and compute its byte hashes.
Reconstruct the same inspected receipt from the frozen protocol at
sequence zero and the exact last checkpoint. Later checkpoints contain
requests rather than a duplicated frozen protocol; the initial protocol
must match the registered plan.
unchanged indexed bytes permit reuse of verified metadata, while an
advanced head requires the sole existing exact reader under the lock.
Hold the lock through verification and local manifest/tombstone
publication. Release it before proceeding to later generations. There
is no simultaneous cross-source transaction or freshness claim beyond
the sampled authorized prefix. A live writer holding the lock rejects
local authority; do not reconnect or fall back. An authorized writer
may explicitly acquire the journal later and commit a correction or
withdrawal; the next local sample must observe the new head. The
historical service need not stay online, but its private authoritative
journal must remain present and available. No proactive offline erasure,
wall-clock retention override or external authorization attestation.

## Native acceptance

Extend the existing real 36-wave, three-service chain. Keep 19 unchanged
checks and one genuine late ancestor replay, but require zero ancestor
semantic replay on restart with unchanged indexed files. Confirm the
index is in the measured manifest bytes. Reject local archive selection
while its source service holds the writer lock. Stop both historical
services, reopen explicitly in locked-journal mode, and verify zero
ancestor IPC calls and semantic replay with one live tip sample. Inject
a byte-only change in a private indexed historical receipt, reject it
before descendant access, restore the fixture. Reopen the original
authorized writer, commit actual sticky withdrawal and stop it again.
The local authority must discover the changed head, block the tip and
follow existing interrupted-tombstone/resume acceptance. Preserve both
descendant file sets. No added dependency, workflow or redundant source
fixture. Native CI #77 passed 13 of 14 network methods; the locked-journal
path incorrectly expected a frozen protocol in a nonzero checkpoint.
Use the initial protocol and the actual final checkpoint under the same
lock instead; preserve all original acceptance checks. Exact corrected
HEAD native CI pending, no full local native run.
