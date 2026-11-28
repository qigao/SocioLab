# R3y: Real Chinese text/target stance diagnostic

Refs #23. [R3x CI #1](https://github.com/qigao/SocioLab/actions/runs/46164872242) succeeded on `2138cee7`: 142/142 tests and real pinned CEDAR nested schema audit. Archive the actual aggregate report in `docs/experiments/2026-11-28-llm/native-run-1-cedar-nested-schema.json`.

## CEDAR blocker (actual released bytes)

The verified JSON member contains 600 match objects, 100,676 debate entries (32 empty debate arrays), 13,777 claim objects, 20,193 evidence objects and 20,126 rhetorical annotations. Its 13,777 claim-level stance values are **all blank strings**; no potential numeric-stance/text candidates were found. This release cannot serve as a labeled stance reference simply because the paper describes a stance task. 318 normalized topic groups produce 477 development matches / 254 topics and 123 test matches / 64 topics, with five exact decoded debate objects repeated across partitions. Preserve these findings; do not substitute debater role or match outcome for the missing semantic reference, and do not claim a zero-leakage split. CEDAR remains useful for later structural/argument mining research, not admitted as a stance reference here.

## Separate labeled source

Use the [NLPCC 2016 stance data card](https://huggingface.co/datasets/strombergnlp/nlpcc-stance) and [published loader](https://huggingface.co/datasets/strombergnlp/nlpcc-stance/blob/main/nlpcc-stance.py). The card states that the data are annotated Chinese microblog/target pairs, initially independently labeled by two students with third-annotator arbitration, and declares CC BY 4.0. This is the release's declared license and annotation provenance, not an independent rights/consent audit. Original task: Xu et al., *Overview of NLPCC Shared Task 4: Stance Detection in Chinese Microblogs* (2016), [DOI](https://doi.org/10.1007/978-3-319-50496-4_85).

The actual published file is [taska_train.csv](https://huggingface.co/datasets/strombergnlp/nlpcc-stance/blob/main/taska_train.csv); pin repository revision `dca814e1ce04213a6600c4e490c0018b2c7004ac`, 744,329 bytes and publisher-displayed SHA-256 `8d27fe452e00bbcb5f20c3d7eaac21ef9a6df27598db6c87b79353e2fdd96e41`. The card documents 2,986 rows in the public training release. Require exact size, hash, row count, unique declared fields and original label strings AGAINST/FAVOR/NONE; fail on undocumented labels instead of guessing numeric/string mappings or repairing data. Actual bytes, row count and eligibility remain to be checked in native CI. Do not execute the remote dataset loader; use Python's CSV parser.

**Public labeled diagnostic, not an official held-out test.** The source is the public training release; training contamination, paraphrase overlap, and external benchmark comparability are not established. Do not fine-tune or select prompts using the sample. Do not infer individual identity, private beliefs or behavioral outcomes, construct personal profiles, or export raw messages or individual predictions.

## Frozen zero-shot diagnostic

Run the previously verified CPU-only llama.cpp b12635 and Qwen3-8B Q4_K_M at pinned GGUF digest, nonthinking mode, temperature 0, fixed seed and exact single-field JSON response schema. Use only the input text and named target. Reference label, sampling label, case ID, demographic information and other columns are not included in the request. Interpret model UNRESOLVED separately from reference NONE.

Before inference, collapse exact duplicate rows; exclude exact text with conflicting labels or different targets, and over-budget input pairs. No truncation. Select ten eligible pairs per reference class using a deterministic input hash seed; order requests by input-only hash. Freeze model, prompt, schema, selected set and ordered request hashes; no performance-based resampling or label-based prompt variation. This deliberately balanced 30-case diagnostic is not representative of source class frequencies or performance on real conversations. Sample sizes and source distribution are reported separately. It measures target-specific stance of text, not attribution/negation/modality across multiple messages or the six social actions.

```sh
PYTHONPATH=src python -m sociolab.nlpcc_stance /private/taska_train.csv \
    --model-file /private/Qwen3-8B-Q4_K_M.gguf --port 18081
```

The local-only provider retains its existing hash and reasoning-profile guards. Output contains an aggregate reference/prediction confusion matrix, class precision/recall/F1 and macro-F1, accuracy, counts of unresolved/invalid/incomplete output and non-text completion telemetry. All 30 selected cases remain in the denominator; zero division is explicitly zero, abstentions and output failures count as misses, no retry or fallback classification. The balanced constant-class accuracy baseline is 1/3. CI requires actual completed execution with at least one resolved output and no reasoning-content flag; this is an execution gate, **not** a qualification threshold. All source data and server logs stay outside retained artifacts. No raw source or individual prediction rows exported, no graph or journal mutation.

## Validation

Eight new contract methods and 142 prior methods (150 planned), plus the locked CEDAR audit and 30 real local LLM completions on the separate labeled source. New native CI pending. No new default dependency, installer/consumer test, automatic semantic admission, empirical longitudinal outcome claim or assertion of production readiness.
