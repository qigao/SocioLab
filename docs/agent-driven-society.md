# Observation-first agent society (S1)

Tracked by [#146](https://github.com/qigao/SocioLab/issues/146). The
platform now studies the evolution of a society rather than operating a
mandatory prediction-evaluation system.

## Architecture

1. A personal agent has a declared initial state, local perception of
   past realized interactions and participation, and its current
   relationships. A policy may be a rule, a human-controlled fictional
   actor, or eventually an LLM with explicitly scoped tools. It chooses
   its own actions, not the network adjacency.
2. A social agent observes the committed fictional society and proposes
   activities and opportunities with eligibility, capacity and rules.
   It does not dictate attendance, private behavior or interpersonal
   relations.
3. A bounded resolution step admits feasible actions. A single
   authoritative existing EventDataset journal retains realized events
   and evidence. Intent and realization are different. Agent decisions
   may depend on the prior committed observations, not uncommitted
   concurrent decisions.
4. An observer materializes network structure, individual behavior,
   interaction and activity history from the journal. Inspect their
   coevolution along one source clock and select interesting phenomena
   for later investigation. NetworkX, NDlib, cusna and semantic
   analysis remain available when a concrete research question needs
   them. They neither drive the society nor gate the next round.

## S1b — Personal goals and language memory

The S1a native CI [#88](https://github.com/qigao/SocioLab/actions/runs/46397064604)
passed at exact HEAD `7866ef8014d4d35ff0ff59c2532982d1692aa4b7`.
[Actual evidence](experiments/2026-11-30-agent-society/native-run-88-s1a.json)
records four invented actors, edge counts 0/1/1/3, explicit withdrawal,
capacity denial and B's behavior 0/0/1/2.

The canonical society interface now accepts
`initialize_society(run_id, initial_agents)`, where each actor has
exactly a declared integer behavior level 0–4 and a nonempty goal.
`advance_society(journal, social_policy, personal_policies, bodies=bodies)`
returns the new journal, private decision audit and new content-addressed
body mapping. Start with an empty mapping. The prior mapping is not
mutated. This replaces the S1a interface; there is no compatibility layer.

The fixed invented roster is 2–64. The social policy receives the
immutable committed journal and proposes one activity, ordered
invitations and capacity, or no activity. Each personal policy receives
only its own current goal, behavior, neighbors, prior realized local
interaction/participation history, sent/received committed language,
and an opportunity if invited. It returns attendance intention, own
new goal and behavior, collaborator/withdrawal intentions, and a
bounded list of directed messages with target, exact text, declared
language and topic. All choices use the same prior committed prefix;
current-round messages become available on the next round. There is
no shared mutable policy state.

Invitation order is explicit capacity priority. Collaboration requires
mutual choice and realized attendance; a withdrawal takes precedence.
An utterance may be delivered along a previous cooperation edge or
between two actual coattendees. Intent without realized contact is
audited but not written as a communication event, and its text is
not retained as a delivered body. Language itself does not create
a cooperation edge. No semantic label, behavior interpretation or
actual human motivation is inferred.

Each delivered utterance is recorded through the original
`interaction.observed` and `content.observed` contracts. The journal
binds the exact SHA-256 of its UTF-8 bytes, declared language and both
lengths. Caller-retained private text is deduplicated by content hash;
it is only evidence content, not a second social world or agent state.
Reconstruct local memory by joining committed content to its exact
interaction. Reject missing, changed or unbound bodies before running
the next decision. Raw message text is not duplicated in the decision
audit; proposal and delivery identities retain its hash. Goals and
behavior are committed as separate own-state attributes in the same
journal. They are declared fictional state, not inferred latent traits.

`observe_society(journal, tick)` materializes cooperation, directed
communication/cooperation actions, participation and the contemporaneous
declared behavior and goals from the original journal. The simulated
society runs independently of NetworkX analysis, NDlib prediction,
forecast ranking, calibration or model promotion. NetworkX views and
existing semantic-analysis tools are available to observers on demand.

## Acceptance and next

Extend the substantive four-actor three-round S1a fixture. Retain
its exact edge and behavior trajectory. Expect two actual delivered
messages (one Chinese and one English), one blocked message to a
capacity-denied actor, communication edge counts 0/1/1/0, B's goal
change following its received message, and no leakage of a message
to unrelated actors or of blocked intent to the intended recipient.
Check exact journal prefix, body bindings, old snapshots, changed/missing
body rejection, explicit withdrawal and original descriptive graph
analysis. These S1b expectations are not actual native evidence until
the new exact HEAD passes CI; no full local native execution.

Retire the unmerged R7 model-centric stack #134–#145 by branching from
the already verified #133 observation foundation. Retain historical
PRs and experiment artifacts, do not merge the discarded evaluation
code. Earlier observation branches include evaluation orchestration;
audit and remove that separately without breaking shared observation,
temporal graph or on-demand analysis APIs. The existing README's
earlier research sections are historical capabilities, not new
mainline priorities.

Next: S1c, multiple social agents/activities and bounded resource/institutional
constraints, followed by the synchronized observation workbench.
