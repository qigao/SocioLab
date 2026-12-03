# R4b: Paired 8B/14B model-scale diagnostic

Refs #23. [R4a CI #1](https://github.com/qigao/SocioLab/actions/runs/46199917330) succeeded at `97188636`: 165/165 contract methods and 120 real local Qwen3-8B completions.

## Preserve the adverse prompt result

| Metric | Original | Implicit |
| --- | ---: | ---: |
| Correct | 35/60 | 32/60 |
| Accuracy | 0.583333 | 0.533333 |
| Macro-F1 | 0.579636 | 0.522034 |
| AGAINST recall | 0.65 | 0.75 |
| FAVOR recall | 0.40 | 0.35 |
| NONE recall | 0.70 | 0.50 |
| Completion seconds | 406.079535 | 425.629274 |

All outputs resolved and valid. The implicit prompt corrected two cases and regressed five. It reduced macro-F1 and support recall. Do not promote it or optimize a new prompt on these cases. The exact aggregate [native report](experiments/2026-11-28-llm/native-run-1-nlpcc-implicit.json) is preserved, including original JSON numeric spellings. Prior reasoning mode experiment also did not improve the number correct. These diagnostics do not establish why the model made mistakes.

## Explicit model comparison

Compare two original Qwen releases under the original baseline prompt, nonthinking mode. Pin both exact GGUF SHA-256 fingerprints, model repository revisions, aliases and llama.cpp b12635. Register 14B as an explicit model profile only; no change of existing defaults, semantics, admission conditions or automatic model selection.

- [Qwen3-8B Q4_K_M](https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/6a569868d07d3bd59e8b97fb001bf8c0b254bb20/Qwen3-8B-Q4_K_M.gguf): SHA-256 `d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785`.
- [Qwen3-14B Q4_K_M](https://huggingface.co/Qwen/Qwen3-14B-GGUF/blob/530227a7d994db8eca5ab5ced2fb692b614357fd/Qwen3-14B-Q4_K_M.gguf): publisher lists about 9 GB, SHA-256 `500a8806e85ee9c83f3ae08420295592451379b4f8cf2d0f41c15dffeb6b81f0`.

14B resource viability on the current CPU runner remains unverified. Acquire only one model at a time via pinned curl download in a temporary directory, verify the complete digest using the existing LocalLlamaSemanticProvider before starting it, run sequential fresh servers (8192 context, one slot, four CPU threads, no GPU), and release the file before acquiring the next. No fallback model. Same original system prompt, source text, target, temperature, seed, output JSON schema, output cap and reasoning setting. Only model identity changes in the request. Weight/model differences cannot establish a pure parameter-count causal effect.

## Third fixed diagnostic sample

Replay the original 30-case and subsequent 60-case plans and actual aggregate fingerprints. Freeze twenty new cases per reference class, exclude normalized-text groups intersecting either prior sample, conflict groups and over-budget inputs; collapse duplicate groups deterministically. Use the previously verified public NLPCC training release (2986 labeled rows), same raw text and target, no reference labels in requests. Preserve normalized overlap zero with both earlier samples, source identity, selection and ordered request hashes. No parameter or prompt tuning based on the new sample. The published data info for the current [NLPCC release](https://huggingface.co/datasets/strombergnlp/nlpcc-stance/blob/main/dataset_infos.json) contains only the train split; no usable official labeled test set was verified for this stage. This is another within-release disjoint diagnostic, not an independent test source or exclusion of pretraining contamination, authors, or semantic paraphrases.

Report aggregate full-denominator accuracy, macro-F1, class P/R/F1, confusion matrix, unresolved/invalid/incomplete outputs, paired correctness counts, completion duration and available token totals. Primary metric macro-F1; include support-recall and precision trade-offs. No raw source, individual predictions or reasoning content retained. No graph mutation, production threshold, statistical significance claim or default model promotion.

```sh
PYTHONPATH=src python -m sociolab.nlpcc_model_scale /private/taska_train.csv \
    docs/experiments/2026-11-28-llm/native-run-1-nlpcc-stance.json \
    docs/experiments/2026-11-28-llm/native-run-1-nlpcc-reasoning.json \
    docs/experiments/2026-11-28-llm/native-run-1-nlpcc-implicit.json \
    --server /private/llama-server --download-root /private/models --port 18081
```

Seven new contract methods plus 165 preceding (172 planned), real locked source audit and 120 actual local completions. Exact-head CI pending; 14B runner resource and speed, download and classification quality are not yet established. No new default dependencies or installer/consumer tests. Irrespective of this comparison, independently reviewed multi-message action attribution and independent longitudinal outcome measurements remain necessary; additional training-release diagnostics alone cannot qualify the semantic-to-network path.
