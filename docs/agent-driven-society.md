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

## S1c — Independent social agents and concurrent opportunities

S1a native CI [#88](https://github.com/qigao/SocioLab/actions/runs/46397064604)
passed at exact HEAD `7866ef8014d4d35ff0ff59c2532982d1692aa4b7`.
[Actual evidence](experiments/2026-11-30-agent-society/native-run-88-s1a.json)
records four invented actors, edge counts 0/1/1/3, explicit withdrawal,
capacity denial and B's behavior 0/0/1/2. S1b [#148](https://github.com/qigao/SocioLab/pull/148)
at `7cf0c8d6` has not yet reported an exact-head native workflow run.

### Canonical round interface

`initialize_society(run_id, initial_agents)` declares each fictional
actor's initial behavior (integer 0–4) and own nonempty goal.
`advance_society(journal, social_policies, personal_policies, bodies=bodies)`
returns a new journal, private decision audit and content-addressed body
mapping. Start with an empty body mapping; neither old journal nor bodies
is mutated. This replaces the previous singular social-policy/boolean
attendance interface, with no compatibility layer.

Up to 16 named social agents each observe the same prior committed
fictional journal and independently propose one activity per tick or
none. Each proposal supplies an activity type, an ordered invitation
list, seat capacity, integer resource budget and integer per-attendee
resource cost. These are per-activity constraints, not a persistent
financial ledger or shared global resource allocation. No social
policy can impose attendance or set another actor's behavior, goal
or network tie.

Each of the 2–64 personal agents receives only its own current
goal, behavior, prior neighbors, own participation/interaction
history, sent/received committed language, and its visible invited
opportunities. It selects at most one activity ID or declines all,
updates its own goal and behavior, and specifies collaboration,
withdrawal and directed-message intentions. All policies use one prior
committed prefix, not concurrent decisions. No shared mutable side
effects. Social agents may coexist, offer competing activities and
alter their invitations and constraints based on earlier observations.

### Resolution and observation

Within each activity, admit willing invitees in the declared invitation
order up to min(seat capacity, floor(resource budget / per-attendee
cost)). Record capacity denial and resource denial separately in the
private decision audit. No fallback activity is automatically selected.
Different activities may be held at the same tick, but each actor can
actually attend at most one. Mutual collaboration is realized only
between two actual coattendees who both chose it; explicit withdrawals
take precedence. Coattendance alone does not establish a cooperation
tie. An utterance is delivered only on a prior cooperation tie or
between actual coattendees of the same activity; an overlapping
invitation list alone is insufficient. Blocked intent is audited,
not admitted as observed communication.

Record each proposed activity's organizer, ordered invitations and
constraints as an instantaneous `activity.opportunity.observed`
fact in the original EventDataset. Continue to use the original
`activity.observed` occurrence and `participation.observed` actual
attendance contracts. Derive resource use from observed attendance
and the declared unit cost, rather than maintaining another ledger.
Cancelled activities and nonattendance remain observable.

Delivered text uses the existing interaction and content contracts:
exact SHA-256, declared language and both UTF-8 byte and codepoint
lengths. Retain text privately by content hash and reconstruct local
memory by joining exact committed content and interaction IDs. No
direct language-to-relationship or latent motivation inference.
Goals and behaviors are separately committed own-state attributes.

`observe_society(journal, tick)` materializes cooperation, directed
communication/cooperation actions, participation, goals/behavior and
institutional activity/resource summaries from one original journal.
NetworkX, NDlib and semantic tools remain optional analysis tools for
observed phenomena. No mandatory forecast or model evaluation.

### Acceptance

Extend the existing three-round integration fixture with two independent
organizers. Both see the same prior journal. At tick 1, D is denied
because of seat capacity; the second offered activity is cancelled.
At tick 2, B and C choose the workshop, A chooses the community room,
and D is denied because the workshop resource budget is exhausted.
Two activities are held concurrently. An attempted message between
people attending different activities is blocked in the absence of
a prior tie. Preserve the original network/behavior trajectory and
two delivered messages; check two blocked messages, local memory,
resource consumption, exact historical replay and invalid resource
proposal rejection. These are expected test outcomes, not measured
S1c evidence. Local GitHub clone is blocked by DNS; full native
execution pending.

Retire the unmerged R7 model-centric stack #134–#145 by branching from
the already verified #133 observation foundation. Retain historical
PRs and experiment artifacts, do not merge the discarded evaluation
code. Earlier observation branches include evaluation orchestration;
audit and remove that separately without breaking shared observation,
temporal graph or on-demand analysis APIs. The existing README's
earlier research sections are historical capabilities, not new
mainline priorities.

S1d.1: [synchronized society observation workbench](agent-society-observer.md)
adds a read-only incremental observer and standalone HTML/JSON timeline.
Next: live delivery, phenomenon discovery, and richer institutions when needed.


S2b.2 extends the current fictional execution with explicit speech acts,
exact reciprocal proposal references, previously delivered contacts,
directed self-declared trust and a separate conflict-event layer.
See [the dialogue contract and deterministic acceptance](agent-local-llm.md).
The cooperation graph remains independent of speech acts and declared
trust; only realized mutual cooperation changes its positive ties.


S2b.3 adds explicit voluntary collective proposals and independently
committed responses. Formation, membership changes and dissolution
are projected from the original journal and do not create cooperation
or trust. A formed group is not yet an autonomous social agent.
See [the current collective consent contract](agent-local-llm.md).


S2b.4 permits a formed collective to authorize a one-round activity
through explicit member motions, unanimous approval and resource
pledges. The original society resolver executes the approved offer;
members retain voluntary choice of attendance and cooperation.
Collective governance is derived from the same journal, not a
separate state owner. See [the member-governed activity contract](agent-local-llm.md).


S2b.5a replaces single-use collective activity funding with persistent
organizational resources. Explicit motions reserve an approved
allocation, funded votes credit contributions, and actual attendance
consumes units. Unspent resources remain available across ticks;
dissolution freezes residual balances. Both treasury and governance
state are projections of the same committed journal. See
[the current organizational resource contract](agent-local-llm.md).


S2b.5b adds versioned organizational charters and explicitly ratified
activity approval rules. Typed motions bind the prior constitution,
unanimous consent governs amendments, and ordinary activities may
adopt majority approval. The same journal retains constitutional
history, governance and resource conservation. See
[the evolving organization contract](agent-local-llm.md).


## S3a.1 — Observe the three coupled dimensions

The external-storage cleanup (#188, CI #168) establishes the boundary:
the host retains admitted events and private evidence; the society
engine decides and resolves actions; the observer studies realized
changes. Development now prioritizes behavior, relationships and
organization evolution, not an embedded storage subsystem or model
score.

A person's cooperation degree alone cannot describe the evolution of
relationships. The observer records actual changes in declared behavior
and goals, cooperation and directed trust, and organization affiliation.
It identifies a coupled observation when the same continuing actor
changes in at least two of these dimensions at the same committed tick.
Neither degree change nor an inferred intent is required. A constant
degree can conceal replacement of a partner; a one-way trust declaration
is not reciprocal trust. Population turnover is reported separately,
not misidentified as a voluntary tie withdrawal. All changes are
descriptive candidates for a researcher to inspect, not causal effects
or predictions. The existing case and experimental fork mechanism
remains the single research path.


### S3a.2 — Ordered coevolution over researcher-selected intervals

An actor's relationships, goals and organization affiliations may
change at different ticks. The observer supplies exact per-actor steps;
the researcher chooses a baseline and end observation. The interval
retains the intervening evidence and unchanged observations, and
independent experiments start at that baseline. Temporal ordering
alone does not imply an effect. This is descriptive analysis of
realized fictional events, not a new model evaluation or storage system.


### S3b.1 — Communication and actual information dissemination

Agents may explicitly forward a previously received message to a
reachable third party. A forward preserves exact content, language and
topic and binds its earlier received speech act. The observer traces
the committed sender/receiver chain through these explicit references.
Identical independently produced text is not evidence of transmission.
Actual later individual decisions may depend on received messages, but
delivery does not establish belief adoption or automatically change
behavior, trust, cooperation or membership. Deterministic experiments
compare realized relay and capacity-blocked alternatives; no predictive
diffusion model, ranking, or automatic causal claim is added.


### S3b.2 — Expression, disagreement and information transformation

Receiving or forwarding information does not imply acceptance. Agents
choose explicit endorsement, disagreement, uncertainty and new wording
through their existing speech actions. The observer retains the exact
reference chain and compares delivered stance expressions over time;
multiple simultaneous expressions are preserved. Restatement links a
new expression to its source without assuming semantic identity. An
actor's declared behavior, relationship and organization decisions
remain independent. The researcher can select and investigate actual
stance changes and restatements through the existing phenomenon cases.


### S3b.3 — Expressed group alignment and divergence

The observer derives profiles of actual information reception and
expressed opinions for the society roster and relevant formed
organizations, not inferred opinion clusters. A profile becomes
observable when an information root is explicitly referenced by a
delivered information act or is itself a delivered restatement. Its
earlier original delivery and exact forwarding paths supply reception
evidence. Independent equal-content messages and restatements remain
distinct information roots. The original speaker need not have
received a message about its own expression; no observed receipt
does not establish ignorance.

The scope partitions each active member into endorsement, disagreement,
uncertainty, mixed expressions, reception without expression, or no
observed receipt. Shared definite expression requires at least two
expressers with the same single definite stance; unanimous expressed
stance additionally requires every member to have expressed it. These
are observations of delivered expressions, not shared private beliefs,
common knowledge, collective authorization, or a normative goal.
Convergence and divergence compare the same pair's definite expressions
at adjacent observations; membership additions/removals and unobserved
or mixed opinions cannot manufacture a pairwise reversal. The observer
does not cause opinion changes, prescribe consensus, or update any
agent's decision rules.

## S3c.1: Informal structural cooperation circles

A cooperation circle is a maximal vertex-biconnected block of at least
three people in the committed positive cooperation graph. Single-edge
bridges do not join circles, and an articulation actor may appear in
more than one circle. This structural definition does not infer social
identity, a clique, formal organization, or shared private intention.
Identical consecutive rosters retain their initial observation tick,
even when their internal ties change. The observer never assigns circle
membership or uses it to alter an agent's decisions.

Adjacent circles are associated by at least two common members. Every
qualifying overlap is retained; connected components of this bipartite
association graph distinguish formation, disappearance, split, merge,
many-to-many reorganization, membership changes, and internal rewiring.
Unchanged rosters and ties produce no change event. Population arrivals
and departures among the involved people are recorded separately. No
permanent group identity or causal explanation is asserted.

## S3c.2: Observed antecedents of voluntary organization formation

A newly formed organization exposes a formation context only at its
committed formation tick. The observation retains the original proposal,
independent accepting records, actual founding roster, and anchored
cooperation snapshots immediately before proposal, immediately before
formation, and at formation. Each associated circle shares at least two
founders; exact overlaps and both outside-member sets are retained.
No circle is necessary or sufficient for organization formation.

Observed founder coattendance (at least two founders attending the same
activity) and declared founder goal changes are listed chronologically,
with exact record references and journal anchors. Earlier rounds,
the proposal round, pending commitments and the formation round remain
distinct; coattendance is not an inferred cooperation tie or cause.
The existing organization resolver remains solely responsible for
proposal and consent. An organization may form without prior ties,
or after a previously observed circle has disappeared.

## S3c.3: Collective activity and member evolution

Observation v26 distinguishes authorization, actual attendance, realized
cooperation actions, and observed changes within the execution round and
its next committed round. All ordinary ratified, joint, and delegated
executions use one observation path bound to the original authority and
execution records. Invited but nonattending members are distinct from
members not invited. Public attendance does not expose private intent or
claim that a nonattendee voluntarily declined rather than being denied.
An executed offer can be cancelled with no attendees; a held activity
can have no cooperation actions.

The fixed scope is the union of participating organizations' actual
pre-execution rosters. Directed cooperation and trust changes among
these people retain the existing event evidence and identify whether
both, one, or neither endpoint attended and any shared party membership.
Declared behavior, goal, stance and membership changes remain separately
observed. For each organization, compare actual positive cooperation ties
and structural circle overlaps of the same continuously present execution
cohort, retaining the actual before/after organization rosters and
population departures separately. Cross-organization ties do not become
internal ties merely because a joint activity took place. No new cohesion
score, causal estimate, authorization or behavioral rule is introduced.

## S3c.4: Multilayer connections between organizations

An organization pair is identified by original formation records, not
names or inferred identities. Observation v27 compares adjacent committed
contexts: shared actual members, active bilateral agreements, directed
active stances, common active alliances, cumulative realized resource
transfers, and observed cooperation and directed trust whose endpoints
can be assigned to distinct organizations. A multiply affiliated actor
may belong to both parties. The same personal edge appears at most once
per pair, with actual endpoint affiliations. A shared alliance is not a
new bilateral agreement. Historical transfers survive termination; they
are not active commitments.

Only changed contexts become observations. Unapproved offers and quiet
rounds create no connection. Before/after personal projections remain
distinct from actual committed relationship changes, relevant affiliation
changes and population boundaries. Membership can alter cross-organization
context without altering a personal tie; dissolution can remove the
projection while the relationship survives. No aggregate score, inferred
formal relation or cause is assigned. The original resolver is unchanged.

## S3c.5: Organization pair trajectories and member evolution

Observation v28 materializes the same sparse pair context once per
committed frame; adjacent changes and interval observations reuse it.
A researcher selects two organizations already formed at the baseline,
ordered by their original formation record IDs. The interval retains
each committed frame, including quiet rounds, active and dissolved
organization status, actual rosters, pair layers, and each current
member's declared state. A missing pair context means no connection
in the six observed layers, not missing coverage. Dissolution does not
erase historical transfers or the organizations' original identities.

Member evolution includes the union of preceding and current members
for each step, with membership and population changes separately
reported. It can include an actor's interactions outside the selected
pair; it does not imply an organization caused that behavior. Joint
activity feedback is scoped to actual executions involving both parties,
including next-round observations. The baseline is state only; its
preceding transition is outside the selected interval. No score,
policy, model evaluation or additional persistence is introduced.

## S3c.6: Emerging multi-organization connectivity

Observation v29 derives three independent undirected connectivity
projections over currently formed organizations from the existing pair
contexts: formal cooperation (active agreements or common active
alliance membership), member cooperation (observed positive personal
cooperation with eligible distinct-organization endpoint assignments),
and shared membership. Directed stances and trust, historical resource
flows, and mere joint-activity authorization or attendance do not make
cooperation edges. An alliance projection is not a new bilateral
agreement; a component is not an inferred alliance or group identity.

Nontrivial connected components have at least two organizations. Each
layer retains exact pair edges, roster continuity, isolated organizations,
bridges and articulation organizations. A shared organization associates
adjacent disjoint components; singleton isolates are outside nontrivial
groups. Reuse the structural overlap classification already used for
personal cooperation circles (which require two common people instead).
Report formation, disappearance, membership change, merge, split,
many-to-many reorganization and rewiring only when the topology changes.
Retain original pair-change evidence for added/removed links and list
newly formed or dissolved organizations separately. Changes in the type
or multiplicity of supporting evidence without changed connectivity
remain pair observations, not new structural changes. No aggregate
score, new policy, storage or inferred causality is introduced.

## S3d.1: Explicit voluntary norm proposals and expressed uptake

A personal agent may choose a `norm_proposal` speech act to express a
candidate shared expectation of conduct. It is a delivered utterance
with exact content and an original record ID, not authority, a
collective motion, an automatically enforced rule or evidence of
actual compliance. Ordinary proposal/response authorization is
unchanged. Existing exact forwarding, endorsement, disagreement,
uncertainty and restatement are used without a new message format.
A restatement is a distinct expression, not automatically the same
norm or an explicitly proposed new norm. Identical independently
delivered proposals remain separate roots.

Observation v30 makes explicit norm proposals visible from their
first committed delivery, even without replies. The existing
information profile and group expression transitions retain root act,
sender and tick. Actual reception, silence, differing/mixed
expressions and shared expressed support remain separate. Failed
delivery is not reception. Support or disagreement does not
determine a person's private intention, behavior, trust, authority
or affiliations; the proposer need not have expressed a stance on
their own utterance. No population-wide consensus, automatic
normative enforcement, conformity score or model is inferred.

## S3d.2: Reported conduct and social feedback

Personal agents may express `norm_followed` or `norm_violated` about
their own preceding committed round, explicitly referencing a received
norm proposal or its exact forward. A forwarded ordinary message or a
restatement cannot substitute for that root. The existing speech binding
carries its derived root act into local and recalled memory and the
generated decision schema. These are self-reports, not objective
compliance or breach events. The norm's wording remains private content;
no interpreter turns natural language into mandatory policy.

Observation v31 retains the report, original norm receipt path, the
reporting actor's actual prior-round state, participation, realized
outgoing non-speech interactions and involved relationship evidence.
It identifies whether receipt preceded the conduct round. These are
contextual observations, not a claim that the records prove the report.
Existing endorsement, disagreement and uncertainty about a received
conduct report constitute expressed social feedback on that report.
Keep the original report and its evidence in the feedback round and its
next actually committed round, including quiet follow-up. Observe the
involved agents' actual state/relationship/membership changes without
causal attribution. Silence is not approval, and no feedback forces
trust, behavior, attendance or punishment. No new storage or score.

## S3d.3: Explicit norm alternatives and social relationships

A person may deliver a norm_alternative with new wording, preserving the
exact received proposal or forward reference and topic. This creates a
separate norm identity, not a rejection or a proven logical contradiction.
Independent proposals with the same topic or text are never implicitly
linked. Existing forwarding, stance and conduct reports apply to both
proposal types. Observation v32 compares explicitly linked roots, retaining
both actual stance buckets, overlapping definite support groups and the
actual cooperation, directed trust and affiliations of supporters. Changes
in a stance label are not relationship changes. Actual added, removed or
reweighted ties are taken from the existing relationship transition with
original evidence; population arrivals/departures remain separate.
No inference of private allegiance, causal exclusion, norm enforcement,
compatibility score, or required consensus is introduced.

## S3d.4: Voluntary institutionalization of social norms

A constitution motion has one required nullable norm_reference_record_id.
A non-null reference must be a prior norm proposal or exact forward
received by the member who proposes the amendment. Existing unanimous
authorization, frozen electorate, governing constitution and zero pledge
rules remain unchanged. Norm support and constitutional approval are
separate decisions. A rejected amendment has no governing authority.

Observation v33 tracks the exact norm source, motion, votes, status and
whether its adopted constitution currently governs. The next committed
round retains member evolution. Actual activity feedback is linked by
its originating authority motion's constitution record, not by coincident
timing or a shared topic. Replacement and dissolution end current authority
without erasing historical adoption. No automatic rule interpretation,
compliance judgment, new storage, or attributed social effect is added.

## S3d.5: Cross-organization norm exposure and institutional diffusion

Observation v34 reuses committed norm proposal/forward records, existing
information profiles and norm-linked constitutional motions. A delivery
retains the exact sender/recipient and their prior committed affiliations,
including shared membership and all distinct directed organization pairs.
This is a personal delivery in an organizational context, not an official
organization-to-organization message. Retain the first actual affiliated
recipient delivery per organization, even after membership changes.
Separately observe current members who received the norm, including an
already-informed person joining a new organization without a new message.

Every organization retains its independent norm-linked motion statuses
and current governing authority. Adoption, rejection, and replacement
are distinct. Directly linked alternative norms may govern different
organizations concurrently; no semantic incompatibility, inferred
institutional transfer, automatic adoption, or cooperation edge follows.
Only actual deliveries or changed observed context produce transitions.
No new state owner, model, prediction, or evaluation is added.

## S3d.6: Norm persistence and institutional evolution

A researcher-selected norm_sequence reuses committed observation frames.
Select the exact norm root from the end frame, and an earlier baseline
(which may precede the proposal). Every observed tick is retained.
Before the proposal the norm is not yet observed. The baseline contributes
state, not new activity. Direct delivery, exact forwards, repeated explicit
stance expressions, restatements, linked alternatives and actual conduct
reports/feedback are separated from later follow-up observations. A quiet
communication round does not erase earlier expressed positions, prove
private belief, or cause normative expiration. Independent governing
intervals are determined by actual constitution adoption and replacement
or dissolution; an interval already active at the baseline is marked,
and an interval still active at the end is open, not predicted. The
observer schema and society owner remain unchanged. No new persistence,
model, expiration threshold, or normative scoring is introduced.

## S3e.1: Evidence-linked cross-layer evolution

Observation v35 selects cross-layer cases around an actual changed
personal cooperation or trust tie. At least one endpoint must have
an actual personal state or expressed stance change. Organizational
context requires an observed endpoint membership change, pair projection
with the exact changed relationship, or realized collective activity
context containing the same relationship change. Organization structural
changes and personal circle changes are connected only through the
specific changed tie. An unrelated actor changing behavior in the same
round cannot create a case. Norm-linked authority is retained through
the exact existing activity provenance, and norm stance roots through
the endpoint's delivered expression changes. The references index the
canonical transitions in the same committed frame; no additional state
owner or duplicated evidence history is required. Co-observation is
not a causal path, and affiliation projection is not a new personal tie.

## S3e.2: Ordered cross-layer feedback context

The cross_layer_sequence research case selects a committed cross-layer
seed strictly between the baseline and the end tick. It retains every
frame in the interval, including earlier and quiet rounds. The original
relationship endpoints, seed organizations and norm roots stay fixed.
The focus relationship is distinct from other incident ties and an absent
endpoint is not a withdrawn tie. Organizational components and authority
are observed context; structural transition references require the exact
changed focus tie. Activity follow-up is linked by the original execution
record ID. Endpoint changes are observed even without a new cross-layer
case. No feedback effect, causal loop or ranking is inferred. Reuse the
existing frames and case/fork mechanism; no new persistent state.

## S3e.3: Macro structure evolution

The structure_sequence research case follows a nonempty committed structural
seed through existing cooperation-circle or organization-component overlap
transitions, one projection at a time. Exact tracked before rosters select
canonical transitions; their after blocks continue the observed trajectory,
including merger partners and split branches. Quiet unchanged blocks carry
over from the current frame. Complete disappearance closes the observed
trajectory; a later matching roster is not treated as the same identity.
Retain earlier context and subsequent behavior of the historical cohort,
actual affiliation and population boundaries, and exact structural evidence
separately from broader member evolution. Organizational structures are not
new formal institutions, and the observed trajectory does not identify
causation. No new observer state, persistence, or inference engine.

## S3e.4: Environment and social adaptation intervals

The environment_sequence case observes a selected external institution over
committed frames. Retain the actual limit record and compare only explicit
observations. Missing limit or decision records (including population-only
rounds) do not mean a closure, withdrawal, or zero resources. Distinguish
limits from realized offers, attendance, resource use and cooperation.
The historical invitee cohort grows only with actual invitations. Its
behavior, membership, cooperation components, related organization
structures, and independently realized opportunities are separate context.
Collective treasuries and ratified activities retain their own authority;
no automatic substitution or social effect is inferred. No new storage,
policy engine, forecasting or scoring.

## S3e.5: Observed contraction episodes and structural persistence

Extend environment_sequence, rather than introduce another case family.
An explicit decline in either environmental ceiling starts an episode
relative to the preceding observed ceiling and its active historical
invitees. Subsequent reductions remain within that episode until both
limits are explicitly at or above baseline; missing observations cannot
establish restoration. Continue observations after restoration until the
next decline or selected interval end. Compare actual cooperation and
directed trust among the fixed cohort with exact pre-contraction ties.
Separate present, missing, returned, new and endpoint-unobservable ties;
retain strength, actual relationship-change references, population context,
formed organizations and their later state. Baseline and new organization
membership is observed, not inferred identity or resilience. No recovery
score, forced adaptation, causality estimate or additional state owner.

## S3e.6: Realized scenario divergence

Extend the existing aligned scenario comparison (v12). Compare personal
state, positive cooperation and directed trust on comparable inherited
actors, inherited organization states and norm expression positions,
external institutions' observed limits and activities, and full-network
cooperation components projected onto common actors. Record the first
observed difference per domain and every aligned observation. A missing
endpoint is not a withdrawn tie. External organizer names identify
configured observation subjects, not inferred organization identity.
New people, organizations and norm roots remain scoped to their branch;
equal post-fork IDs or names never establish shared identity. Local
observations retain run and frame anchors. No ranking, causal effect,
forecast, or model evaluation is performed.

## S3f.1: Open workspace experiment

Use examples/agent-society/local-llm.open-workspace.json as an open fictional
research condition: six independent personal profiles, two external social
agents, adaptive resource limits, organization advice and bounded memory.
The initial cohort is fixed in this first study to separate social evolution
from population turnover. No target graph, prescribed organizational outcome,
or schedule of personal actions is specified. Declines, isolation and quiet
rounds are valid observations. The existing resolver, observer, discover,
case and fork interfaces are the only execution and analysis path.

CI runs the same configuration through a seeded state-reactive test provider
without a model server and exports the realized public observation and
private fixture evidence separately. It asserts committed execution/replay
integrity rather than a required social outcome. This is a simulated
experiment, not evidence of actual language-model inference or general
human social behavior. Actual model experiments use the existing local
server command and operator-owned publication boundary.
