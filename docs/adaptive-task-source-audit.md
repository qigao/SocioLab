# R6e.4b.1 — Adaptive-network task source review and scalar coverage audit

Refs [#106](https://github.com/qigao/SocioLab/issues/106) and #23.

## Verified predecessor

[PR #105](https://github.com/qigao/SocioLab/pull/105), [native CI #44](https://github.com/qigao/SocioLab/actions/runs/46275945118), exact head `faa511a9fd84ec4dfeb074220ee2cace1ab2da08`, passed 534 methods and twenty workloads. [Retained actual replication evidence](experiments/2026-11-28-llm/native-run-44-replicate-forecast-validation.json). Mean study-level clipped MAE across two synthetic paths per condition:

| Model (matched source features) | Stationary noise | Held-out shift |
| --- | ---: | ---: |
| OLS | 1.1423286463 | 3.9984885728 |
| Ridge | 1.0755151853 | 4.0382979159 |
| Lasso | 1.1623104489 | 3.9940784889 |
| Elastic Net | 1.1475138868 | 3.9178153687 |
| Gradient Boosting | 2.9723663573 | 9.0075539372 |
| Random Forest | 3.9787109375 | 9.6574358259 |

These descriptive synthetic results motivate independent evaluation, not real-person prediction.

## Source evidence and unresolved boundary

The [published PNAS study](https://pmc.ncbi.nlm.nih.gov/articles/PMC7260971/) reports two web experiments with 719 and 702 participants, twenty estimation rounds and a change in signal quality beginning at round 11. Experiment 1's dynamic arm allows up to three selected information neighbors. Feedback follows final estimation; subsequent peer selections must not be confused with current-round exposures. The paper reports original MIT ethics review and explicit consent, but this does not establish adult eligibility or authorization for our subsequent research use. Information access is not friendship, trust, cooperation, or identified causal influence.

The [official replication archive](https://doi.org/10.7910/DVN/EOYZKH) catalogue identifies version 7.1, CC0 1.0, and an advertised 34-variable, 28,460-observation file named all_studies_round_data.tab. Its October 16, 2024 file note records removal of previously mislabeled alter estimate columns for Study 1. These are reviewed *catalogue* facts, not verified file bytes or observed coverage. Direct versioned metadata/API retrieval did not provide the file identity or full DDI in this review. No actual round records, DDI, exact file ID or authorization evidence were obtained. No guessed original column names or peer encodings.

This first implementation is a review-package **scalar** audit, not an official source adapter, a verified extraction of that archive, or a forecasting admission. It deliberately cannot admit external observations. It can be exercised now against fictional local packages, and applied to reviewed caller-supplied files when available. The real source stays NOT_ADMITTED.

## Local review package

After authorization and manual review, assemble a private directory. Names below are the local contract, not claims about filenames in the official archive:

| File | Required local evidence |
| --- | --- |
| all_studies_round_data.tab | Corrected unmodified UTF-8 tabular file with header |
| metadata.json | Official file/version metadata retained by reviewer |
| codebook.xml | Official DDI or reviewed codebook evidence |
| entry_roster.json | Explicit reviewer-derived original entry-group/actor keys (not future complete cases) |
| authorization.txt | Documented research-use and eligibility decision evidence |
| review.json | Version, file ID, exact SHA-256 and byte length of all five evidence files, reviewed column and measurement policy |

Review JSON schema is now `sociolab.adaptive-task-source-review.v3`. Exact fields: schema, doi (10.7910/DVN/EOYZKH), version (7.1), file_id (declared numeric Dataverse ID string), files (one mapping per required non-review file, each with sha256 prefixed by sha256: and bytes), fields, arm, numeric, peer_review. Set peer_review to null for scalar-only review; see [R6e.4b.2](adaptive-task-peer-audit.md) for the optional, explicitly reviewed stage extract and its additional fingerprinted file.

The fields object maps the seven audit roles `study condition group actor round truth final_estimate` to seven distinct original column names verified by the reviewer. The arm object has study and condition string values for the reviewed Study 1 dynamic arm. The numeric object has truth and final_estimate entries, each with unit (the same declared measurement unit), minimum, maximum (finite decimal strings), and missing_tokens (exact distinct source encodings, including the empty string only when documented). No value, field, selector, range or missing code is guessed. If the real DDI requires a different encoding, review that evidence and change the contract explicitly rather than introducing silent fallback.

The entry roster evidence extract has exactly one groups array of objects with group and actors keys. The group key must uniquely identify the declared experimental group; actor keys are group-scoped. The reviewer must establish entry eligibility, linkage and scope independently. A repeated actor key across groups is not evidence of the same individual. Audit counts declared group-actor slots rather than claiming a count of unique people across groups. Never derive the roster from the union of the later round rows or future complete records. Retain original supporting evidence outside the repository.

Run:

```sh
python -m sociolab source adaptive-task inspect /absolute/path/to/private-review-package > /private/audit.json
```

or use `sociolab.adaptive_task_source.adaptive_task_source_report(directory)`. No automatic download, external source alteration, estimator or automatic approval. The reader binds actual local evidence bytes, reads the fingerprint-verified roster bytes, parses the exact declared scalar roles, and uses finite decimal bounds. Explicit source/header/row and group budgets limit input work. Malformed review, fingerprints, version, role aliases, mismatched units, row shape, entry roster or invalid round identifiers fail fast. Valid audit completion returns exit 0 even though admission is NOT_ADMITTED.

## Aggregate scalar coverage

For all 20 planned rounds, use the same declared entry roster and report missing row slots, duplicate row slots, uniquely present rows, separately known/missing/invalid truth and final estimates, paired scalar coverage and complete group counts. Count selected rows outside the declared groups or actors separately. Duplicate slots cannot supply a known value. If the uniquely supplied known truths within a group-round disagree, withhold its paired count and complete status. No truth copied from another participant, implicit zero, forward-fill or future roster selection. A complete scalar group across all rounds is not automatically a complete peer-exposure network or eligible model cohort.

Report file fingerprints, review and result hashes, declared and observed shape, aggregate counts and blockers; no actor IDs, row values, private column names or per-group records. A shape match is not identity authentication. Even a structurally complete supplied package retains source/column/roster/authorization/receipt verification flags false and NOT_ADMITTED. Peer coverage is null for scalar-only review; a declared peer extract is reported separately and never independently authenticated. The version metadata and DDI must now also pass the [v3 documented correspondence contract](adaptive-task-metadata.md); authorization remains a bound review document, not automatically interpreted or authenticated. Source review must remain explicit; aggregate output is not marked public-release safe.

## Native acceptance

Two substantive local-file tests exercise the real reader and CLI using invented source columns, metadata, authorization and group rows (not actual Dataverse artifacts). Check 20-round exact roster coverage, missing slots, duplicates, missing/invalid numeric fields, truth conflicts, group-external rows, declared source shape mismatch, exact fingerprint/version/column/unit rejection and aggregate-only deterministic output. Preserve prior source and synthetic forecast APIs. Add the tests to the existing native workflow; no new dependency, workflow, model, store or empirical-admission flag. [Native CI #45](https://github.com/qigao/SocioLab/actions/runs/46277464373) passed at exact head `d6d33ceaa655397dfb56e9155358abd77deb0ebc`: 536 methods and twenty workloads. [Retained actual native evidence](experiments/2026-11-28-llm/native-run-45-adaptive-source-audit-validation.json). No real archive audit claimed.

## Next R6e.4b.2

Obtain the actual corrected file, complete DDI, file ID, entry roster and research-use review. Verify original field definitions and peer-selection representation, stage order and availability; inspect missingness, withdrawals and source corrections in private. Extend the single source audit using the reviewed source semantics, preserving unknown peer exposure. If those inputs cannot be obtained or independently reviewed, retain NOT_ADMITTED and do not fit. A later retrospective continuous task-error evaluation must have a separate admitted contract, not falsely relabel the real data as synthetic or round the outcomes into an ordinal scale.
