# R6e.4b.3a — Version-pinned metadata acquisition and DDI correspondence

Refs [#106](https://github.com/qigao/SocioLab/issues/106), #23.

## Verified predecessor and retrieval limit

[PR #108](https://github.com/qigao/SocioLab/pull/108) passed [native CI #47](https://github.com/qigao/SocioLab/actions/runs/46280038130) at exact head `ae7634487e706242c1351a7b72931813a3aef77b`, 537 test methods and twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-47-adaptive-peer-audit-validation.json). CI #46's duplicate test fixture was repaired without changing production validation.

The [Dataverse catalogue](https://doi.org/10.7910/DVN/EOYZKH) continues to identify the corrected 7.1 round data, 34 variables and 28,460 observations, CC0 label and October 16, 2024 correction note. The DOI redirect, exact-version native API and DataCite direct retrieval did not return the required machine-readable records in this review. The real file ID, complete DDI, exact TSV bytes, source mapping and research authorization remain unavailable for independent review. No raw person records were downloaded.

## Explicit acquisition, not another guessed source adapter

Use the public [Dataverse native API](https://guides.dataverse.org/en/6.11/api/native-api.html#get-version-of-a-dataset) version endpoint with excludeFiles=false; select exactly the corrected filename from the released version's file list, then use its numeric dataFile ID at the documented [DDI metadata endpoint](https://guides.dataverse.org/en/6.12.1/api/dataaccess.html#data-variable-metadata-access). The response field names are based on the upstream native JSON contract (including [JsonPrinter](https://github.com/IQSS/dataverse/blob/develop/src/main/java/edu/harvard/iq/dataverse/util/json/JsonPrinter.java)), not guessed source data columns. No latest-version substitution, alternative mirror or guessed ID.

From a local machine with normal access:

```sh
python -m sociolab source adaptive-task metadata /path/to/fresh-review-directory
```

This is an explicit metadata-only operation. It requests two bounded public HTTPS responses, refuses redirects and does not use login credentials, download data rows, populate a research-use decision, or choose a cohort. Check released 7.1, persistent dataset ID, exact file label/name, declared public tabular status and file UNF. Parse DDI XML as bounded data, reject DTD/entity declarations, require the selected file ID, matching full UNF, consistent dimensions and unique file-linked variable inventory. Check the reviewed catalogue dimensions before writing anything to the fresh directory. Save response bytes unchanged as metadata.json and codebook.xml; report their SHA-256 and lengths. Do not overwrite an existing package. If retrieval or validation fails, propagate the error; no synthetic evidence, fallback, auto-retry or claims of acquisition.

The standard DDI endpoint identifies the numeric data file; its metadata labels may not be fixed to the historical dataset version. The public version API does not necessarily expose a version-specific fileMetadataId in the regular file list. This implementation checks file-level identity and UNF correspondence, **not independent version-specific label authenticity**. Review the actual DDI semantics and the correction history before mapping. Do not treat the UNF string as a computed cryptographic fingerprint of the downloaded TSV.

## Existing offline source audit

The same source audit now requires the supplied, fingerprint-bound metadata.json and codebook.xml to satisfy this documented local correspondence contract. Source review and report schemas become v3; migrate the fictional fixtures directly, no compatibility decoder. The declared review file ID must match the version metadata. Require the exact TSV header variable set to equal the DDI inventory; all scalar and peer role declarations must still bind actual columns. Compare the supplied row count and dimensions to the DDI and the reviewed catalogue separately. Shape mismatch remains visible for audit; it does not yield source identity or admission. The rest of scalar and peer-stage coverage stays unchanged. The original file fingerprints bind supplied local bytes, not a verified remote download of those bytes.

Even perfectly corresponding metadata, DDI and tabular dimensions cannot establish real study authorization, adult entry eligibility, faithful peer decoding, historical availability, independently recorded outcomes or withdrawal policy. All existing independence/authorization/admission flags remain false. A reviewer must provide independently supported entry_roster.json, authorization.txt, explicit role/unit/missing/stage mapping, raw corrected file, and any reviewed peer extract. No external observations enter the synthetic forecast pipeline.

## Native acceptance

Migrate the three existing fictional audit methods to invented but documented API/DDI-shaped local evidence. Add one substantive test for version and file-ID mismatch, DDI UNF and variable mismatch, prohibited XML declarations, row-count disagreement, metadata-only endpoint selection and exact saved byte fingerprints with simulated public responses, plus refusal to overwrite. The fixture's seven-column source is deliberately not the official catalogue shape; the separate metadata acquisition fixture uses 34 invented variable names and the catalogue dimensions but contains no participant records. No actual network request is made by CI. Existing source test file and workflow, no new dependency or alternate source adapter. [Native CI #48](https://github.com/qigao/SocioLab/actions/runs/46281162441) passed at exact head `6f520d404a980dc967b4222756f9d9f8894e6d31`: 538 methods and twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-48-adaptive-metadata-validation.json). No live successful metadata retrieval claimed.

## Remaining blocker

Run the explicit command where the public Dataverse endpoint is reachable, or obtain the same official response bytes manually from its interface. Retain the exact original source and verified metadata privately. Establish authorization, entry eligibility, correction identity, verified source field and stage semantics independently; no automatic approval from metadata. If evidence cannot be obtained, the real source remains NOT_ADMITTED. Next review the actual metadata and DDI before any source-specific decoder or empirical forecasting implementation.
