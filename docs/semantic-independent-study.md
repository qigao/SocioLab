# R4c: Independent multi-message social-action measurement

Refs #23. [R4b CI #1](https://github.com/qigao/SocioLab/actions/runs/46201897789) succeeded at `41af5565`: 172/172 contract tests and 120 real local completions. Qwen3-8B versus 14B: 38/60 vs 39/60 correct, macro-F1 0.636018 vs 0.646753, support recall 0.50 vs 0.45, completion time 160.334439 vs 306.138128 seconds. The larger model corrected six cases and regressed five, improving NONE recall while reducing support and opposition recall. Both returned valid resolved classifications. Archive the exact aggregate [report](experiments/2026-11-28-llm/native-run-1-nlpcc-model-scale.json). Do not promote a new default. Prior NLPCC diagnostics remain public training-release diagnostics; none measures the full multi-message action taxonomy or qualifies actual behavior.

## Purpose and boundary

Stop iterating model size and prompts on public stance training data. Move to a private, independently reviewed, multi-message measurement study. The existing LLM action extractor, language-context source verification, review schema, and admission replay are authoritative; this module does not add a rule-based semantic parser, graph writer, behavior predictor, or new admission path. A source-rights reference, reviewer identity, independence, and blindness are caller declarations, not externally authenticated by hashes. Use authorized and appropriately minimized source text only. Do not publish the private case input, review packet, reference bundle, or model bundle. The aggregate evaluation alone contains no raw text, individual predictions, event or participant identifiers.

## Freeze exact study inputs

`freeze_action_study(cases, reviewers=..., model_key=..., reasoning_mode=...)` accepts 2–256 cases with both development and test partitions. Each case has exactly:
- case_id, partition, source_group, rights_ref, topic_families;
- the original EventDataset, exact frozen language context, original UTF-8 content bytes for exactly its selected messages, declared people and topics.

Use `topic_families` as a complete topic-ID-to-declared-family mapping. Source groups and family IDs are study-global declarations. The plan rejects cross-partition overlap of declared source groups, conversation, canonical persons and topic IDs within a dataset, topic families, record IDs, source content hashes, and normalized NFKC/collapsed-whitespace context text. Duplicate normalized target text is rejected across the whole study. These strict first-profile checks are not proof of disjoint underlying people across datasets or semantic paraphrase families; the source owner must establish those. No automatic identity resolution across datasets.

Replay the exact journal prefix, require canonical known persons, and bind content/case/role/topic catalogs, model input and exact request hash before labels. Do not reinterpret future revisions as available historical context. The frozen plan contains private source identifiers and hashes but not raw text. Model key and reasoning mode are explicit. No change to existing defaults. Only the test partition is measured by the new packet/evaluation API; the development partition is frozen for leakage checks, not used for automatic prompt tuning.

## Separate human and model artifacts

```python
from sociolab.semantic_study import (
    freeze_action_study, build_review_packet, seal_review_bundle,
    run_study_model, seal_model_bundle, evaluate_action_study,
)

plan = freeze_action_study(cases, reviewers=[
    {"kind": "human", "id": "reviewer-1", "version": "1"},
    {"kind": "human", "id": "reviewer-2", "version": "1"},
], model_key="qwen3-8b", reasoning_mode="off")

# Private handoff; independent humans receive only their own packet.
p1 = build_review_packet(cases, plan, reviewer_id="reviewer-1")
p2 = build_review_packet(cases, plan, reviewer_id="reviewer-2")
# Each decisions list is [{"case_id": ..., "decision": {"status": ..., "actions": [...]}}].
r1 = seal_review_bundle(cases, plan, p1, decisions_1)
r2 = seal_review_bundle(cases, plan, p2, decisions_2)

# Run separately, without any human labels passed to the model.
m = run_study_model(cases, plan, explicit_local_provider)
# Or seal existing exact-input model reports, [{"case_id": ..., "report": ...}].
result = evaluate_action_study(cases, plan, review_bundles=[r1, r2], model_bundle=m)
```

Review packets contain a fixed Chinese task guide, exact alias-bound message/catalog payload and the response schema, with no model identity or model output. Two distinct human method identities, complete case coverage, exact packet and reference replay are required. Each reviewer returns a full-utterance decision in the existing six-action schema, including exact quotes and flags for attribution, polarity and modality. Seal normalized evidence offsets with source digests. Model execution accepts no reference bundle; existing saved model reports must pass the exact input/response schema replay. All artifacts are caller-owned and private; no new file-storage or reviewer service. The separation supports a blinded workflow, but cannot prove that users followed it or actually registered before reviewing.

## Aggregate measurement

Report total planned test cases, exact agreed, disputed and unresolved reference cases, reference coverage, and all model-status counts. Compare reviewer candidate-emission overlap across every test case (first sorted declared reviewer is reference, second comparison); do not turn disputed or unresolved reference decisions into gold labels. Only cases where both reviewers make identical resolved full-event decisions form the agreed reference set. Do not silently count a missing reference as NONE, or invalid/incomplete/UNRESOLVED model output as correct no-action.

For agreed cases, score multiset intersections within each case at progressively stricter levels: action, actor/action, subject, topic, attribution, polarity, full semantic tuple including modality, and exact full event with evidence. Report precision/recall/F1 at each cumulative level and per-action exact-event metrics; null undefined denominators. These are descriptive cumulative field-match measurements, not individually isolated field accuracies. Partial unresolved candidate emissions remain visible in event metrics, while invalid/incomplete output emits none. Full-case exact and semantic agreement counts require resolved model output; report rates among agreed cases and the fraction of all planned cases, without treating unscorable references as model errors. No automatic threshold, default promotion or empirical qualification.

## Validation

Twelve new independent-study tests plus two archived CEDAR evidence replay tests and 172 prior methods (186 planned). Tests exercise exact study plan and review packet bindings, cross-partition group constraints, reference coverage, distinct reviewers, cumulative multiset scoring, evidence mismatch, partial/invalid model outcomes, tamper rejection, mock local transport without reference labels, exact prior model-scale archive hash, and actual previously archived LLM multi-action report replay against authored synthetic reviewer decisions. The authored reviewer fixtures are not human research evidence. No new model downloads, model calls against private participants, installer/consumer tests, dependency changes or source mutation. The first native run [CI #1](https://github.com/qigao/SocioLab/actions/runs/46204738579) passed the first 142 methods, then stopped when the previously verified CEDAR source metadata download returned HTTP 403. The new independent-study tests were not reached. The routine semantic-study workflow now runs all CEDAR contract tests and verifies the previously retained native inventory and nested-schema report fingerprints, upstream source lock, known empty stance-label blocker, and historical CI identities. It does not re-download the corpus. Dedicated original source-audit workflows remain available for actual source acquisition. Archived replay does not establish a fresh download. No fallback, skipped tests, or relaxation of qualification conditions. Corrected exact-head CI pending.

## Next gate

Run a genuinely independent human study with authorized, appropriately minimized multi-message Chinese cases and real reviewer submissions. An external operator must supply source rights, group identities, and review independence/blinding evidence. Do not fabricate human labels or reuse NLPCC stance labels as full social-action reference decisions. Until such evidence exists, real-data semantic admission and empirical individual longitudinal prediction remain unqualified.
