# R3x: Locked CEDAR nested schema and topic-grouped evaluation source

Refs #23. [R3w inventory CI #1](https://github.com/qigao/SocioLab/actions/runs/46163199814) succeeded at `912feb52`: all 134 tests plus the original pinned CEDAR ZIP audit. The release contains one 82,868,267-byte JSON member, 600 root match objects, and all 600 expose topic, debate and result. The actual source inventory report is archived in `docs/experiments/2026-11-28-llm/native-run-1-cedar-inventory.json`.

## Exact source lock

The previously verified upstream commit is `cb46d01672c9f1fd203eca6ee57bca4f4bc9fbb7`; ZIP size 21,326,349 bytes; Git blob `711ca03fcbb6dfab20806b9eb4c643603f0ecd25`; SHA-256 `c7f903292feec69b1aba98ae96843881708c94700f6d36b039ff685dd2a3abdd`. The new gate refuses different bytes, checks the archive again and computes the decoded JSON member's exact byte digest. Read one JSON member without extracting files. Reuse existing bounded ZIP/member checks. Reject duplicate JSON keys and nonfinite JSON constants.

```sh
PYTHONPATH=src python -m sociolab.cedar_schema /private/CEDAR.zip /private/metadata.json
```

## Nested source schema

The [CEDAR paper](https://aclanthology.org/2026.acl-long.238/) describes debate-scoped speaker role identifiers and a three-way utterance stance task (pro, con, no explicit stance). These are the authors' measurement definitions, not SocioLab's six social action labels. Do not assume a participant actually holds their assigned side, or map match victory to a personal outcome. The actual nested release structure still needs native inspection; the fixed field vocabulary in the audit is a set of hypotheses, not a claim that every field occurs.

Traverse all match objects with explicit node, depth and structural path budgets. Aggregate JSON kinds and array lengths, string codepoint totals and blanks at each allowlisted field path. Suppress arbitrary keys and all raw string values; count only fixed role identifiers and recognized stance representations (integer or string -1/0/1 and a few fixed named categories). Other labels are counted by JSON type, never printed. Retain counts at each stance-field path and each potential numeric-stance-and-text object path. These candidate counts are structural, not verified utterance labels or claims of semantic alignment. No corpus decoder or automatic annotation.

## Frozen topic holdout

For nonblank string topics, normalize with NFKC and collapsed whitespace; group exact normalized topics. Sort groups using a fixed seeded SHA-256 ordering and allocate ceil(20%) of the groups to test; all other groups are development. Match indices are only release-local positions, not real person or conversation identity across matches. Report group/match counts and assignment digest without exporting individual topic names, hashes, assignments or text.

Check exact decoded debate object duplicates across partitions and exact text duplicates among potential numeric-stance/text objects. Count rather than silently delete duplicates; if the actual schema is not eligible for this narrow topic-string profile, explicitly report no partition. This is a topic-grouped holdout, **not** a near-duplicate, paraphrase-family, speaker-identity or pretraining contamination guarantee. No model fitting, sample selection by outcome or performance-dependent split. Before using these groups in a stance experiment, establish exact utterance/label alignment and decide a separate frozen duplicate-content policy from the actual results.

## Validation

Eight new contract tests plus 134 prior native methods (142 planned), followed by actual locked nested schema and topic grouping. Unit fixtures exercise exact source lock, nested allowlist, role/label representation, no raw output, bounded traversal, normalization and duplicate checks. The original full archive and metadata remain temporary runner inputs; aggregate reports only. No new dependencies, LLM download, installer/consumer tests, graph writes or empirical qualification. Local network still cannot resolve the raw GitHub host; actual nested schema, partition counts and possible overlap remain pending the new CI. Next: implement the narrow CEDAR statement-level reference decoder from observed paths, select a fixed held-out evaluation subset, and measure actual local LLM stance output against source labels without exposing the debate roles, reference labels or match results to the model.
