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

## S2b.1 — Institutional memory and explicit public context

The S2a.2 run [#92](https://github.com/qigao/SocioLab/actions/runs/46417352516)
completed all 24 actual local-model decisions and 72 focused tests.
The retained summary is
[the original experiment](experiments/2026-11-30-agent-society/native-run-92-real-llm.json).
Its audit recorded eight institutional decisions with no proposed
activity, no held activities, no delivered messages and four
isolated people throughout. Two agents changed their declared
behavior levels. Inactivity is a valid result, not a failed model
score. The historical run is bound to its original source revision.

Record every current institutional offer or decline as a journal
event, independently of actual attendance. At a tick, the social
policy receives `(journal, tick, public_context)`; the personal
policy receives its visible opportunities, public context and own
past state observations. A null public context is valid. This is
the current contract; there is no old-signature fallback. An offered
activity may still have no participants, and a decline must not
invent an activity.

The v2 local-run configuration requires `memory_ticks` (1–32) and
`public_agenda` (one public description or null per round). Each
personal context includes its own interaction, state and message
history restricted to the declared inclusive recent-tick window;
current goal/behavior, network neighbors and currently offered
activities remain visible. Institutions receive their own prior
offer/decline history and associated activity status within that
window, public roster, current graph and previous activities. No
personal memory or private messages are exposed to institutions.
The original committed journal and content bodies remain retained;
there is no silent truncation if the bounded model input is still
too large.

The new example uses a public workshop space and community open-day
agenda, with a three-tick memory window. This is an explicitly new
experimental condition, not an intervention applied retroactively
to the baseline. Both context and institutional choices are bound
to realized round events and the observer shows them with source
evidence. A refusal remains a valid outcome, including all-round
inactivity. Differences from #92 cannot by themselves establish
a causal effect because the decision-memory interface and agenda
both changed.

## Acceptance

The existing event integration suite includes an actual loopback
HTTP fixture with scripted structured completions, not a real model.
Two fictional people and one institution execute three rounds (nine
requests); an offered activity, an explicit decline, and a renewed
offer exercise actual committed decisions. A delivered message enters
the recipient's next-round memory and expires from its recent prompt
window while remaining retained privately. Social context excludes
private data. Verify exact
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
validity. Native CI #92 completed successfully on HEAD
49f784dd606da961af86471273fe2f7efea4bf64. The earlier implementation
was covered cumulatively by that exact tree's focused native tests,
not by independent successful checks of every historical PR.
S2b.1 requires a new actual run before claiming any new observations.


### S2b.1 native result and invitation contract repair

[Native #93](https://github.com/qigao/SocioLab/actions/runs/46419489304)
passed all 72 focused tests. The actual Qwen3 run committed three of
four planned rounds before the fourth-round opportunity was rejected.
The [retained partial evidence](experiments/2026-11-30-agent-society/native-run-93-partial-real-llm.json)
records 18 committed decisions, cooperation edge counts 0/3/3/1,
component counts 4/2/2/3, and B voluntarily withdrawing both prior
ties despite attending the third activity. D remained isolated.
This is partial observed evidence, not a successful complete run.

The original error combined duplicate/ineligible invitations and a
capacity-to-invitation-count bound; the rejected raw response was not
retained, so its exact invalid field cannot be inferred. The old
array grammar did not encode unique invitees, and the old capacity
rule conflated available seats with invitation count.

The current social LLM protocol represents an invitation with a
first eligible actor and an exact boolean flag for each other actor.
The grammar selects the matching actor-keyed object; the first
invitee gets priority and additional invitees follow canonical
roster order. Decode this explicit choice to the canonical ordered
invitation list. Duplicate/unknown actor choices and malformed flags
are rejected, never deduplicated or repaired. The first invitee
makes every non-null proposal nonempty. Declining remains legal.

Seat capacity is the declared number of available seats, bounded
by the institution and society roster; fewer invitations than seats
is valid. It is neither reduced to the invitation count nor used to
invite additional people. Only explicitly invited people who elect
to attend may consume seats and resources. Resource ceilings,
voluntary cooperation and withdrawal semantics are unchanged.
The original admission error is now separated by invalid field.

The focused HTTP fixture additionally checks an offer with one
invitee and two seats, preserves the declared capacity and observes
exactly one attendee. It checks ordered priority selection and
rejects a flag for the already selected first invitee. Actual local
model execution on the revised invitation contract still requires
a new exact-head successful CI. No mandatory emergence or model
evaluation, no retries or substitute decisions.
