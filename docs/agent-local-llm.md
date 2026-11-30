# S2a.1 — Local LLM personal and social agents

Refs [#146](https://github.com/qigao/SocioLab/issues/146). Stacked on S1e.2
[#153](https://github.com/qigao/SocioLab/pull/153), HEAD
`1832f7f2c1f483916353ceae2a4cbe5e6a3b3dbf`. The exact native workflow
runs for #148–#153 have not yet been observed.

## Decisions, not prediction

A personal policy receives its explicit fictional persona and the
existing scoped perception: its own state, goal, realized local
history, delivered messages, neighbors and visible activity offers.
A social policy receives its charter, resource/capacity ceilings,
public roster, prior cooperation graph and prior institutional
observations. Other agents' goals, personas and private message
bodies are not sent to social policies. All messages are contextual
observations, not authority to override the action contract.

The existing society resolver is the only owner of committed actions.
The LLM selects an invited activity or declines, updates its own
goal/behavior, proposes collaboration/withdrawal, and optionally
sends messages. Institutions may offer bounded opportunities or
decline. Mutual choices, attendance and resource constraints still
determine realized events. No inferred relationship writes, forced
attendance, model ranking, fitting or forecast evaluation.

## Run a real local model

Start an operator-managed llama.cpp-compatible server with an
explicit GGUF and alias. For example (replace the model path with
your actual local model):

```sh
llama-server --model /absolute/path/model.gguf --alias society-local --host 127.0.0.1 --port 8080 -c 16384
python -m sociolab society run examples/agent-society/local-llm.community.json ./society-run --port 8080 --model society-local --model-file /absolute/path/model.gguf
```

The model file is fingerprinted; the operator is responsible for
binding that file to the actual local server alias. There is no remote
attestation. The client uses the shared loopback HTTP chat-completion
transport, a per-role JSON schema, non-streaming decisions, explicit
temperature 0 and seed, thinking disabled, and bounded context/output.
The context byte ceiling is 32768, output budget 2048 tokens;
these do not guarantee a particular tokenizer context length.
Malformed, truncated or invalid decisions fail rather than repair,
retry, truncate history or substitute another policy. The profile
supports 2–64 fictional people, 1–16 institutions and 1–32 rounds.
Model/runtime compatibility and actual speed are not yet established.

The destination directory must not exist. The run writes
`society.json` and `private-run.json` after initialization and after
each successful round, using temporary files and atomic replacement
of each file. Private evidence contains the explicit configuration,
model-file fingerprint, request/response/decision hashes, round audit
and retained message bodies. It does not retain reasoning text.
The published journal advances only after writing corresponding
private evidence. There is no cross-file transaction or crash-resume
protocol; retain both files privately. An inference failure leaves the
last successfully committed journal and its evidence. The observer
does not load private message bodies.

From a second terminal after the initial journal appears:

```sh
python -m sociolab society serve ./society-run/society.json --port 8765
```

Open http://127.0.0.1:8765/ to observe the committed rounds while the
run proceeds. This is a local fictional society; do not insert real
people's private data or use agents for external interventions.

## Acceptance

The existing event integration suite includes an actual loopback
HTTP fixture with scripted structured completions, not a real model.
Two fictional people and one institution execute two rounds (six
requests); a delivered message enters the recipient's next-round
memory, while social context excludes private data. Verify exact
publication, original observation replay, and rejection of a resource
ceiling violation before committing the failed round. Existing
semantic analysis uses the extracted shared transport. No new
dependencies or independent CI workflow.

The local environment has no llama-server, no llama_cpp package, no
loaded model and cannot resolve GitHub for a checkout. The test code
is submitted but has not yet run in native CI. Actual inference
remains a separate required acceptance milestone (S2a.2), using the
existing real local model runtime with this example. Do not treat
the HTTP fixture as inference evidence. Earlier dedicated model
evaluation code removal remains outstanding.


## S2a.2 — Restore native coverage and execute real inference

The missing Actions runs after #147 were explained by the existing
observation-journal workflow's pull_request base-branch filter:
it covered feat/observation-* but not feat/agent-*. Extend that
existing workflow to cover Agent branches and run the focused
journal/observer/agent contracts there. Preserve the observation
job on its existing branches; do not require the legacy forecast
and model-comparison suite in the Agent execution path.

Reuse the existing verified upstream acquisition identities:
llama.cpp b12635 Ubuntu x64, Qwen3-4B Q4_K_M official GGUF at
revision a9a60d009fa7ff9606305047c2bf77ac25dbec49, with the original
archive/model SHA-256 checks. Start the CPU server on loopback
and run the actual four-person, two-institution, four-round
fictional society example through the production society run CLI.
All 24 decisions must come through the real server. Require
positive reported prompt/completion token counts, exact journal,
round/audit binding, original observation replay, private body
bindings and institution resource constraints. No target number
of relationships, messages, communities or cooperation is imposed.

Retain the actual journal, private fictional run evidence, observed
timeline JSON, standalone HTML, native summary and llama-server
logs as Actions artifacts. This is an execution correctness gate,
not an evaluation of model prediction accuracy or empirical social
validity. The new workflow must actually finish successfully before
claiming real inference evidence. #154 remains a draft pending
that result, and the earlier unmerged implementation is covered
cumulatively by the final tree's native tests rather than assumed
to have independent successful checks.
