# Observation incremental journal admission (R5k)

R5j evidence: PR #77, exact head 06034510d79bbc0b8c0bf3bbd47b77d066ac9033, native run 46231265734 (#9), 478 tests and all six workload cases passed. The archived run-9 report preserves the original JSON numeric representations and result hash.

## Scope

The private synthetic observation projection now owns one fixed-roster admission state per network and behavior journal. The original public EventDataset constructor, importer, full replay, and serialized recovery boundaries retain full validation. The new owner is built only after that validation. Its supported facts are the existing immutable initial person roster plus relation, membership, coverage, and actor attribute observations.

The public validator and private append path share the same per-receipt admission logic: canonical record shape and values, contiguous receipt sequence, nondecreasing receipt time, unique record IDs, exact source/fact/kind revision identity, current-head predecessor checks, and reference validation against the already admitted immutable roster. Raw input validation and exact source-content duplicate handling remain in both paths. New entity declarations and identity mapping changes are outside the incremental profile.

## Atomic admission and persistence

The private owner maintains record-ID and fact-head dictionaries, the previous receipt time, and the admitted dataset. A batch stages only its new entries in temporary overlays; it publishes the new dataset and updates the owner indexes only after the entire batch passes. Failed or duplicate-only appends leave the admitted dataset unchanged. Indexes are never accepted from a serialized caller. Authenticated recovery reconstructs them from the fully validated journal; the previous snapshot, receipt and checkpoint schemas, canonical encodings, and hashes remain unchanged.

## Validation gates

- Full initial validation: four calls (two empty envelopes and two initial roster journals), rather than the R5j expectation of four plus two per closed observation point.
- Live admission visits every accepted receipt exactly once, including initialization, as measured by the shared receipt admission function; the number of private append calls is twice the number of waves in the six fixed workloads.
- Clean and authenticated-tail restart admit both persisted journals fully once; replayed tail appends use incremental admission.
- Public full replay and all R5i/R5j configuration, correctness, and work fields must match exactly.
- Direct tests compare valid and invalid batches against the public importer, verify revision/retraction/restoration, exact duplicate semantics, atomic rejection, frozen roster restriction, and one-record admission after a 120-record prefix.

No wall-clock SLA is asserted. CI records actual durations with the existing six cases. The original full canonical dataset serialization, snapshot materialization, receipt history, and point-index construction still impose prefix-dependent work. This change reduces validation work; it does not make the entire observation stream O(delta). R5l should address remaining serialization and shared-prefix costs with separate evidence.

## Native evidence

- [R5i CI #6](https://github.com/qigao/SocioLab/actions/runs/46230039435)
- [R5j CI #9](https://github.com/qigao/SocioLab/actions/runs/46231265734)
- [R5j exact archived report](experiments/2026-11-28-llm/native-run-9-observation-owned-reuse.json)
