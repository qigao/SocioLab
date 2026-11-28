# R3z: Paired reasoning-mode diagnostic on the locked NLPCC sample

Refs #23. [R3y CI #1](https://github.com/qigao/SocioLab/actions/runs/46165307840) succeeded at `5edd02a4`: 150/150 tests and thirty genuine local Qwen3-8B nonthinking completions. The exact public training-release file was verified and decoded: 2,986 labeled rows, 20 duplicate rows collapsed, 2,966 eligible unique text/target pairs. The original report and plan are archived unchanged in `docs/experiments/2026-11-28-llm/native-run-1-nlpcc-stance.json`.

| Class | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| AGAINST | 0.80 | 0.80 | 0.800000 |
| FAVOR | 0.75 | 0.30 | 0.428571 |
| NONE | 0.50 | 0.80 | 0.615385 |

Accuracy 19/30 (63.33%), macro-F1 0.614652, all 30 resolved and zero invalid/incomplete output. Six of ten reference FAVOR cases were classified NONE; one was classified AGAINST. This is a descriptive error pattern on a balanced diagnostic, not population performance. Retain the unfavorable result without altering the original experiment.

## Controlled comparison

Rebuild and verify the original archived result and plan hashes and compare the complete freshly frozen plan to the archive. Use the same 30 text/target inputs in the same order and the same reference labels for both modes. No sample replacement, tuning, new examples, prompt changes, context augmentation or change of model weights. The original aggregate report contains no individual predictions, so re-run nonthinking mode in the same experiment rather than inventing an original paired outcome.

- Same pinned Qwen3-8B Q4_K_M GGUF and llama.cpp b12635 CPU server, context 8192, one slot, four CPU threads, no GPU offload.
- Same system prompt, exact text/target payload, output JSON schema, temperature 0, fixed seed, 1,536 output-token cap and declared 1,024 reasoning-token budget.
- Change only request enable_thinking and corresponding server --reasoning off/on. Both use the deepseek reasoning format. Execute off then on in fresh sequential local server processes; do not run competing inference loads simultaneously. No output text or reasoning text is published.
- Assert exact equality of the off-mode ordered request fingerprint with the archived plan, and bind both ordered request fingerprints to a new comparison plan. Historical off comparison is aggregate only; it cannot establish identical casewise behavior or eliminate runtime/order effects.

```sh
PYTHONPATH=src python -m sociolab.nlpcc_reasoning /private/taska_train.csv \
    docs/experiments/2026-11-28-llm/native-run-1-nlpcc-stance.json \
    --server /private/llama-server --model-file /private/Qwen3-8B-Q4_K_M.gguf \
    --port 18081
```

The native workflow verifies source and GGUF digests and the pinned runtime archive. The local provider checks the model file and loopback transport; the local server binding remains operator-declared, not attestation. The command owns each child server, polls readiness, and closes it after its mode. Server logs are temporary and outside retained artifacts. No inference retries or fallback.

## Evaluation

For each mode retain the original full-denominator classification metrics, including NONE, UNRESOLVED, invalid and incomplete outputs as distinct categories. Report accuracy, macro-F1 and class recall differences; paired both-correct, off-only-correct, on-only-correct and both-incorrect counts overall and by reference class; aggregate prediction transition matrix; and non-text completion telemetry. The comparison retains no per-case predictions in the output. Report elapsed completion time (excluding server startup and model hashing) and token totals only for fields actually reported, with per-field reporting denominators; missing token counts remain null. No significance claim, calibrated confidence, production threshold or automatic default-mode selection.

Both modes must actually execute and resolve at least one case, nonthinking must report no reasoning content, and thinking must report some reasoning content; these are runtime gates, not accuracy gates. All 30 cases per mode remain in the denominator. The outcome may be positive, neutral or negative. No graph or semantic annotation writes.

Seven new contract tests plus 150 prior methods (157 planned); 60 real completions on the locked 30 pairs, with a bounded 120-minute CI job. No new default dependencies or installer/consumer tests. This remains a repeated diagnostic on a public training release, not a blind or pretraining-decontaminated test. Actual paired results pending. If reasoning does not improve the support-recall failure, consider a separately frozen prompt/profile or larger model comparison, with an independent reference test set before selecting any default. Multi-message attribution and individual behavior prediction require separate validation.
