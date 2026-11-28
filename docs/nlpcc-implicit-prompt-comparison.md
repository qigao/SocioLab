# R4a: Implicit-stance prompt comparison on a new public diagnostic sample

Refs #23. [R3z CI #1](https://github.com/qigao/SocioLab/actions/runs/46165876088) succeeded on `2d1b1b12`: 157/157 contract methods and 60 real Qwen3-8B CPU completions.

## Actual preceding result

| Metric | Off | On |
| --- | ---: | ---: |
| Correct | 19/30 | 19/30 |
| Macro-F1 | 0.614652 | 0.622857 |
| AGAINST recall | 0.80 | 0.80 |
| FAVOR recall | 0.30 | 0.30 |
| NONE recall | 0.80 | 0.80 |
| Unresolved | 0 | 1 |
| Invalid/incomplete | 0 | 0 |
| Completion seconds | 225.020242 | 2476.194220 |
| Reported completion tokens | 228 | 12449 |

Three cases improved and three regressed; sixteen remained correct, eight remained incorrect, seven changed their predicted output. Off reproduced the original aggregate metrics. Thinking did not increase accuracy or support recall, despite approximately eleven times the elapsed completion time. The minor macro-F1 increase does not establish an improved default. Retain the exact source JSON numeric representations and original result fingerprint in [native-run-1-nlpcc-reasoning.json](experiments/2026-11-28-llm/native-run-1-nlpcc-reasoning.json). No raw individual predictions were retained. These are diagnostic results, not an empirical population estimate.

## New single-variable prompt hypothesis

The original NLPCC task allows the stance target to be absent from the text. See [Xu et al. (2016), original task overview](https://doi.org/10.1007/978-3-319-50496-4_85) and [target-specific stance classification](https://ijcai.org/proceedings/2017/557). The original prompt might underrecognize text-supported implicit approval or disapproval. That is a hypothesis, not an adjudicated explanation of the six missed support cases.

Freeze one revised diagnostic prompt before new inference. It explicitly allows implicit target-relevant evaluations, negation, rhetorical questions and irony; distinguishes absence of a target-related stance from unresolved attribution or conflicting expression; and disallows unsupported beliefs, unrelated sentiment and quote attribution. It introduces no keyword classifier, topic-specific rules, corpus examples or retrieval. No modification of the formal social-action admission protocol.

## New sample and controls

Rebuild the original 30-case sample and verify both archived plans/result fingerprints. Use the same exact locked NLPCC public Task A training release, but exclude every group whose NFKC/collapsed-whitespace text equals a prior diagnostic text. Group the remaining rows by normalized text, exclude groups with conflicting exact target or label, collapse duplicates using a deterministic original-text representative, and exclude inputs over the existing byte budget. Select twenty cases per reference class using the new fixed seed, order by input-only fingerprint. Report excluded and eligible counts, prior-normalized-text overlap zero, sample and ordered request hashes. The model still receives exact original text and target, not normalized text or reference labels.

This is a new balanced 60-case **within-public-training-release diagnostic**, not an official held-out test or independent source. The disjointness check does not exclude paraphrases, shared targets, authors or pretraining contamination. Do not use an additional sample after observing performance or select defaults from a favorable result.

Run the old prompt and the new prompt on the identical 60 cases in the same order. Use fresh sequential local CPU servers, both reasoning off, Qwen3-8B Q4_K_M, pinned llama.cpp b12635, identical JSON schema, temperature, seed, token budget and input. Only the system prompt changes at the request level. Reuse the original completion and paired-score implementation; emit only aggregate accuracy, macro-F1, class precision/recall/F1, full confusion matrix including unresolved and output errors, paired correctness/transition counts, elapsed completion time and reported-token coverage. Primary metric: macro-F1 across all sixty selected cases. Explicitly examine FAVOR recall and losses in the other classes rather than optimizing recall alone. No significance or production-qualification threshold, no fallback, no inference retries or automatic default change.

```sh
PYTHONPATH=src python -m sociolab.nlpcc_implicit /private/taska_train.csv \
    docs/experiments/2026-11-28-llm/native-run-1-nlpcc-stance.json \
    docs/experiments/2026-11-28-llm/native-run-1-nlpcc-reasoning.json \
    --server /private/llama-server --model-file /private/Qwen3-8B-Q4_K_M.gguf \
    --port 18081
```

Eight new contract tests plus 157 prior (165 planned), and 120 actual local completions after the original source lock and CEDAR audit. Native execution gates require a resolved output in both modes and absence of reasoning-content flags, not an accuracy improvement. Results pending. No new default dependencies, installer/consumer tests, raw source/response retention or graph mutation. A favorable diagnostic alone cannot qualify multi-message semantic attribution or longitudinal behavior prediction. Prioritize an independent evaluation source or independent human review before any production semantic admission.
