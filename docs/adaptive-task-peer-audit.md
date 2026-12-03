# R6e.4b.2 — Reviewed peer-stage coverage for the adaptive task candidate

Refs [#106](https://github.com/qigao/SocioLab/issues/106) and #23.

## Verified predecessor

[PR #107](https://github.com/qigao/SocioLab/pull/107), [native CI #45](https://github.com/qigao/SocioLab/actions/runs/46277464373), exact head `d6d33ceaa655397dfb56e9155358abd77deb0ebc`, passed 536 methods and twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-45-adaptive-source-audit-validation.json). This is an engineering result on fictional local files, not actual archive admission.

## Rechecked source and retrieval blocker

The [original PNAS article](https://pmc.ncbi.nlm.nih.gov/articles/PMC7260971/) describes a stage sequence in Experiment 1: independent estimate, social exposure and revision, final estimate, feedback, then the dynamic arm selects up to three neighbors for subsequent rounds. At round 11, the experiment changes the signal-quality assignment. Neither a selected peer nor a potential information link is a measured friendship, trust or causal influence. A selection after round t cannot be an exposure during round t.

The [Dataverse catalogue](https://doi.org/10.7910/DVN/EOYZKH) again advertises corrected version 7.1, the 34-variable/28,460-observation file, CC0 1.0 label and October 16, 2024 removal of mislabeled alter-estimate columns. The DOI redirect, version-specific landing page and native metadata API did not yield the exact file identity, metadata or DDI. Direct HTTP retrieval from the development runtime also failed to resolve the remote host. No raw individual rows were obtained, no actual peer-column encoding or eligibility verified. These retrieval failures do not establish that the archive is unavailable to a caller with normal access.

## One source audit, explicit stage, no guessed parser

Extend the existing `source adaptive-task inspect` API. R6e.4b.2 introduced v2 peer review and report; [R6e.4b.3a](adaptive-task-metadata.md) replaces these schemas with v3 and requires local version metadata/DDI correspondence. Directly migrate the fictional fixtures. No legacy adapter or duplicate audit.

A new mandatory `peer_review` field is either null (no reviewed peer evidence, both peer coverage fields null) or an object:

```json
{
  "stage": "CURRENT_ROUND_EXPOSURE",
  "source_columns": ["reviewed_column_name"],
  "definition_ref": "reviewer reference to verified codebook and stage definition"
}
```

The only other stage is `NEXT_ROUND_SELECTION`. The example column name is illustrative, **not an actual Dataverse column**. The declared source columns must exist in the original header, with at least one distinct peer-evidence column. The reviewed meaning and decoding are not inferred from names or authenticated by the audit.

If peer_review is nonnull, require an additional fingerprint-bound local file `peer_rows.json`. Its only top-level field is rows, containing entries such as:

```json
{"source_row": 1, "status": "COMPLETE", "peers": ["reviewed-group-local-peer-key"]}
```

source_row is the one-based parsed **data record** ordinal in the exact fingerprinted TSV (header excluded, count before arm/roster filtering), not a physical text line or re-numbered selected subset. The review extract must be produced from independently reviewed source fields. The audit binds the extracted lists to the actual selected entry-group/actor/round keys, but does not itself establish that the list values faithfully decode the original fields. No public or row-level export; keep the source and review extract private.

Allowed states:

- COMPLETE: known complete list of zero to three distinct group-local peers. Empty means explicitly no choices/exposures under this declared stage.
- PARTIAL: known positive list of zero to three peers, remaining exposure/choice coverage unknown.
- UNKNOWN: null peer list; never an observed zero.

Reject duplicate extract indices, source rows from other arms or outside the declared entry roster, self choices, group-external choices, repeated peers, more than three peers, missing or unbound fields and fingerprint mismatches. A missing entire source row, duplicate source slot, omitted extract, unknown, and partial observation are distinct unavailable categories. Local actor keys are interpreted within the reviewed entry group, not as cross-group identities.

## Round coverage

For CURRENT_ROUND_EXPOSURE, report declared exposure coverage for the same source/target round. For NEXT_ROUND_SELECTION, retain a distinct selection report: a source record at round t aligns with target round t+1. The first target round has no previous choice in the supplied sequence, and choices after round 20 are counted as out-of-schedule extract rows, not inserted into round 20. Next-round selection does not establish realized exposure; its exposure coverage remains null.

Each target round retains planned roster slots, stage-unavailable, missing/duplicate source rows, missing extract, unknown, partial and complete slots; known-empty complete slots and positive listed choices (complete plus partial); complete peer groups and the intersection with complete scalar groups at the target round. Positive counts are listed directed peer choices, not inferred full graph degrees. Counts of complete groups are coverage evidence only, never a future-complete-case cohort-selection rule.

All output remains aggregate. Source identity, peer encoding, column semantics, authorization, roster and receipt availability independently verified flags remain false. The report stays NOT_ADMITTED even with complete declared coverage. It does not infer missing relationships, reconstruct removed alter-estimate fields, fit a model, or create an external journal. This is a bounded reviewed row-linked extract contract, not a verified official raw-file decoder. Other actual archival representations require a source-specific review, not an automatic fallback.

## Native acceptance

Extend the existing two scalar audit fixtures for the new required peer-review field. One new substantive local-file method checks both stages, known empty vs partial vs unknown, omitted extract, absent and duplicate source rows, next-round alignment and out-of-schedule selections, complete group intersection and exact per-round denominator conservation; also rejects self, repeated, outside-roster and invalid row references, unbound columns, fingerprint mismatch and verifies aggregate-only deterministic output. All raw fixture values and source column names are invented. Existing native CI runs the same source test file; no new workflow, dependency, model or external-data admission. [Native CI #47](https://github.com/qigao/SocioLab/actions/runs/46280038130) passed at exact head `ae7634487e706242c1351a7b72931813a3aef77b`: 537 methods and twenty workloads after the duplicate test repair. [Retained native evidence](experiments/2026-11-28-llm/native-run-47-adaptive-peer-audit-validation.json). No actual archive qualification claimed.

## Next

[R6e.4b.3a](adaptive-task-metadata.md) provides explicit metadata-only acquisition and correspondence checking. Actual corrected archive, file-level metadata, DDI, entry eligibility/consent and use authorization remain required. Once a reviewer obtains those, independently check source fingerprints, documented stage and encoding, then verify the reviewed peer extraction against the original records in a private workspace. No retrospective or prospective real-data forecast before these gates, verified independent outcome measurement/availability and a predeclared missingness policy. If the necessary evidence is unavailable, keep NOT_ADMITTED rather than expanding guessed adapters.
