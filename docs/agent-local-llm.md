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
supports 2–64 fictional identities, up to 16 institutions and 1–255 rounds.
The memory window remains explicitly bounded to 1–32 ticks.
Model/runtime compatibility and actual speed are not yet established.

The destination directory must not exist for a new run. The sole durable
state is private society.sqlite3. Each closed tick appends its event suffix,
round decision evidence, newly encountered message bodies and head anchors
in a single SQLite transaction. SQLite WAL mode and FULL synchronous writes
are used. Private evidence contains configuration, model fingerprint,
request/response/decision hashes and message bodies, never reasoning text.
The live observer selects only public event and journal-head columns.
Use society export to produce a standalone public JSON journal. No complete
JSON checkpoint or per-round JSON projection is maintained. The writer holds
a nonblocking OS-owned exclusive lock for the invocation. This does not
constitute verified power-loss or cross-platform filesystem durability.

From a second terminal after the initial journal appears:

```sh
python -m sociolab society serve ./society-run/society.sqlite3 --port 8765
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

The current v7 local-run configuration requires `memory_ticks` (1–32) and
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

## Acceptance — deterministic simulation, not live model scoring

The required Agent society CI executes the existing production event,
snapshot, observer, case-selection, experiment and shared-chat contracts
with deterministic fictional policies. A scripted loopback HTTP service
returns explicit structured completions, exercising the actual LLM adapter
and action resolution without any model file, llama-server, inference
engine or external model service. Its small temporary fingerprint fixture
is not a GGUF model. Invalid structured decisions (including overspending
and collaboration with a person not invited to the selected activity) must
fail and leave the last fully committed observation head unchanged.

The four-person/two-institution fixture supplies actions, never final
graphs. The original resolver, event journal, observer and scenario
comparison produce the actual trace. Fixed receipt times make the main
fixture reproducible. The existing assertions cover network/behavior
feedback, delivered and blocked messages, offer and decline decisions,
resource and attendance constraints, memory, source evidence and exact
replay. Two alternative three-round scenarios share a verified starting
prefix and produce separate realized trajectories.

The existing native workflow exports the accepted trace under
`validation-results/simulated-society/`: summary, original journal,
observation, selected phenomenon, scenario manifests/journals,
private fictional evidence, and the original standalone observer and
comparison HTML pages. The artifacts are explicitly identified as
deterministic fictional policy inputs and production engine outputs.
No scripted result is passed off as actual LLM inference.

Run the same test locally:

```sh
PYTHONPATH=src:tests SOCIOLAB_TEST_ARTIFACT_DIR=validation-results/simulated-society \
  python -m unittest discover -s tests -p test_events.py -v
```

Real local models remain supported by the manual production
`society run` command above. Real model output is a research input,
potentially stochastic and potentially invalid; it is not a mandatory
software correctness gate. A failed inference or rejected decision is
not silently repaired, retried or replaced by a simulated one. The
simulation demonstrates executable mechanics and exact observation,
not a particular model's performance or empirical social validity.

## Historical native inference experiments

Native CI #92 completed successfully on HEAD
49f784dd606da961af86471273fe2f7efea4bf64 with 72 focused tests and
24 genuine decisions using pinned llama.cpp b12635 and Qwen3-4B Q4_K_M.
Its evidence is retained above. Native #93 passed the same 72 tests
and recorded three actual rounds before a rejected fourth-round decision.
These historical results remain actual-model observations.

[Native #99](https://github.com/qigao/SocioLab/actions/runs/46424976576)
passed all 72 deterministic tests, acquired the real model, and failed
in inference with `invalid personal collaborate_with decision`.
The exact rejected response was not retained. This illustrates the
distinction between a valid software contract and the behavior of a
particular probabilistic decision source. The mandatory Agent CI no
longer downloads or runs a real model. The previously pinned CI-only
real-run validator has been removed; journal and observation replay
remain available for manually collected research evidence.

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
rejects a flag for the already selected first invitee. Real model experiments using the revised invitation contract remain optional
research runs. The deterministic contract test is the required gate.
No mandatory emergence or model evaluation, no retries or substitute decisions.


## S2b.2 — Dialogue, negotiation and declared trust

Every personal decision now explicitly includes `trust_updates`, an
object mapping eligible actor IDs to self-declared integer trust
levels 0–4. An empty object means no update. Messages explicitly
declare `act` and `reply_to` in addition to target, exact text,
language and topic. The six acts are statement, proposal, accept,
reject, counterproposal and conflict. Accept/reject/counterproposal
must reference the exact received, earlier proposal or counterproposal
speech-act record, with reversed sender/recipient and the same topic.
Other acts use null reply_to. The original content and interaction
records remain authoritative; a speech-act record binds their exact
content ID and the prior proposal ID. No language classifier infers
a speech act or sentiment.

A previous cooperation tie or previously delivered message establishes
a contact for subsequent communication even if there is no new
activity. Otherwise communication requires actual coattendance; merely
being invited cannot deliver a message. A previously declared outgoing
trust tie can be updated or removed by its owner. New trust declarations
require actual contact. The trust layer is directed and independent of
the cooperation graph. Zero removes a positive trust tie, rather than
asserting hostility. Unobserved/missing declarations are not an
inferred psychological score.

An explicit conflict act generates a directed conflict event in that
round. It does not itself establish a lasting hostile relationship.
Rejection, acceptance, conflict and trust do not automatically change
cooperation, goals or another person's trust. Cooperation continues to
require both people to choose it while actually attending the same
activity. The observer exposes separate communication, cooperation,
conflict-event and persistent declared-trust layers, plus exact
negotiation references. Raw message bodies remain private.

S2b.2 introduced local LLM configuration/run schema v3 and fictional
society journal revision v5; S2b.3 supersedes them. Personal output schemas are built per
selected activity rather than combining invitees from unrelated
activities. Older personal decision shapes are not accepted and the
new observer does not silently reinterpret older journal revisions.
The original archived experiment artifacts are unchanged.

Deterministic acceptance adds a four-round dialogue trace with three
actors. Expected positive cooperation edges: 0/0/0/0/1; directed
trust edges: 0/1/2/1/1; conflict-event edges: 0/0/0/1/0. A and B
exchange proposals, counterproposal, rejection and acceptance before
cooperating. C's capacity denial blocks both a proposed message and a
trust declaration. The test checks exact reciprocal proposal references,
asymmetric trust and explicit removal, invalid reference rejection,
observer replay and export to `simulated-society/dialogue/`. These
are synthetic acceptance expectations until native CI passes. The
fixture verifies the real software pipeline, not empirical social
validity or real LLM quality. CI does not download or run a model.


## S2b.3 — Voluntary collective formation

Personal decisions additionally require `collective_proposal` (null
or an object containing name, charter and one to seven distinct
invitees) and `collective_responses` (an object mapping exact prior
proposal record IDs to accept, reject or withdraw; at most eight per
round). Empty responses and no proposal are valid. The proposal
author consents by proposing. The proposal is committed only when
all proposed recipients have actual contact with the author (prior
contact or actual coattendance); an invited but denied participant
does not establish contact. A blocked proposal stays in the private
round audit and never creates a group or appears in another agent's
perception. New proposals are not visible to any responding agent
until the next round.

Collective proposal and response facts are bound to the canonical
journal. One projection derives the pending, formed, cancelled and
dissolved states from these exact facts. Personal agents see actionable
groups they were invited to or are still members of, and their own
allowed actions. Each response is checked against the prior committed
state; same-round responses are resolved together. The following
simple initial consent rule is explicit, not an inference of social
consensus: all named participants must consent before formation; any
rejection or withdrawal before formation cancels that proposal.
Accepted members of a formed group may leave, and the group remains
formed while at least two members remain. Fewer than two dissolves it.
Cancelled/dissolved proposals cannot be reopened. Rejoining requires
a new proposal and fresh consent. A simultaneous rejection and
acceptance are both retained as events, but the proposal is cancelled.

Membership does not create trust or cooperation ties, require members
to attend activities, or create contact by itself. The group charter
is a declared fictional purpose, not an instruction that can bypass
individual autonomy. A formed collective is an observed association
and a possible organizational seed; it does not yet register or execute
a new autonomous social policy, own resources, conduct majority voting,
or govern another person. These are separate subsequent mechanisms.

S2b.3 introduced fictional journal revision v6 and local LLM
configuration/run schema v4; S2b.4 supersedes these. Migrate decision callers directly; no compatibility
fallback. The observer exposes each proposal, per-person consent,
current members, status, formation/closure ticks and exact response
records, without inferring a group from graph connectedness.

The deterministic fixture exercises four actors and five rounds.
Expected sequence for the studio group: pending, pending, formed,
formed, dissolved; members: none, none, A/B/C, A/C, none. Another
proposal receives simultaneous acceptance and rejection and is
cancelled. An unreachable recipient blocks a third proposal.
An outsider's acceptance and a repeated acceptance after formation
are rejected; no failed round is committed. The cooperation graph
remains empty throughout. Verify original journal replay and export
the actual execution to `simulated-society/collectives/`, including
the standalone observer. These are acceptance expectations until
the corresponding native CI completes; no real LLM inference is
required, no model accuracy or particular human behavior is claimed.


## S2b.4 — Member-governed activity and resource commitments

A formed collective can now act as a member-governed organizer without
a separately provisioned external social policy. The initial governance
rule is explicit unanimous approval, not a learned or inferred consensus.

A personal decision additionally declares `collective_motion` (null
or one object with proposal_record_id, activity_type, capacity and
resource_per_attendee) and `collective_votes` (an object mapping prior
eligible motion record IDs to {approve, resource_units}). S2b.4 introduced journal revision v7, local LLM configuration/run schema v5,
and observer schema v6; S2b.5a supersedes these.

* A motion can be submitted by a current member of a formed group
  with no pending or approved motion. It freezes the sorted current
  membership as its electorate. Multiple competing motions from the
  same round are all blocked and retained in the audit; no implicit
  ordering or automatic winner.
* Every member independently votes on a previously committed motion,
  including its author. A member may approve and pledge 0–125,000
  abstract resource units, reject with zero units, or abstain by not
  voting. No repeated or outsider votes. Any rejection rejects the
  motion; all members must approve before it becomes approved. A
  membership change cancels a still-unexecuted pending motion, even
  if all votes in that same round approve.
* A motion approved in one committed tick issues exactly one
  member-only activity offer in the next tick through the existing
  institution/activity resolver. The organizer identity is derived
  from the original group proposal, and its budget is exactly the
  sum of the committed pledges. It is not a financial ledger or a
  transfer of real assets. Seat capacity and the cost per attendee
  are as approved. Approval authorizes an offer, not attendance.
  The normal voluntary participation and resource-denial rules apply.
* The organizer cannot be spoofed by an external policy. Zero external
  policies are allowed, so a member-governed society can continue
  without the founding institution. The existing 16-institution
  round budget covers external policies and approved collective offers;
  exceeding it is an explicit capacity error, not silent dropping.
* Each tick reads the prior committed state. Withdrawal in the tick
  that an approved motion executes does not retroactively change its
  electorate or offer; subsequent decisions see the changed group.
  Executed motions are not repeated automatically. No automatic
  creation of cooperation ties, trust, authority over people or
  independent LLM policies.

Motion, vote and execution facts are committed to the original event
journal. The collective projection derives status and the approved
budget from votes and checks that the collective offer and execution
exactly match the previously ratified motion. The workbench exposes
the motion, electorate, individual votes, resource commitments and
execution evidence alongside actual attendance and resource usage.
No parallel world state or model scoring is introduced.

The new twelve-round deterministic fixture forms a studio of A/B/C,
blocks two concurrent motions, admits one subsequent motion, collects
approvals over two rounds and executes with a budget of four units at
two per attendee. A/B attend and C is denied by the resource limit.
A and B independently choose cooperation during this activity.
A subsequent motion is rejected; another is cancelled by B's
withdrawal despite all three votes approving. Neither is executed.
It also checks outsider/repeated vote rejection, reserved organizer
rejection, tampered offer rejection, unchanged prior committed
journals, exact replay and HTML export. Native CI #107 confirmed this twelve-round fixture and 75 focused tests
on the accepted S2b.4 revision. Its artifact path was
`simulated-society/governance/`.

This is an initial member-governed organizational execution mechanism,
not general governance, majority voting, a persistent resource economy,
or a separately reasoning organizational LLM. Those capabilities
remain distinct future extensions.


## S2b.5a — Persistent organizational resource accounts

The group charter and member-approved governance rule continue to
exist between activities. Resource ownership is now also persistent,
rather than reconstructing a new budget from scratch for every
activity. S2b.5a introduced journal revision v8, LLM configuration/run schema
v6 and observer schema v7; S2b.5b supersedes these.

A collective motion additionally specifies `resource_budget`, an
explicit requested allocation of 0–1,000,000 abstract resource units.
Member votes still state approval and bounded new pledges. On unanimous
approval, the organization's available balance plus these pledges
must cover the allocation. Otherwise the motion becomes `unfunded`
and no new pledges enter the account. Rejection or membership
invalidation also credits nothing. Funded approval credits the
pledges once and reserves only the requested amount, not all
contributions. Members can approve a future motion with zero new
pledges and use previously retained resources.

The original journal's ratified votes, execution and actual attendance
determine the organization's account. Each group has cumulative
`contributed`, `spent` and currently `reserved` units. The
observation projection derives `balance = contributed - spent`
and `available = balance - reserved` for formed groups. Execution
consumes exactly actual attendance multiplied by the approved unit
cost; the unused reservation is released. The existing resolver still
enforces approved seat capacity and allocation, and observation replay
verifies attendance outcomes against the authorized electorate and
ratified terms. There is no second resource owner or mutable ledger.

Withdrawal does not refund historical contributions. A dissolved
group's remaining balance is frozen, still recorded and unavailable
for new activities. Neither personal resource endowments nor real
monetary transfers are modeled; contributions are explicit fictional
inputs. No borrowing, interest, implicit transfers, automatic budgets,
or hidden reconciliation. Group rules remain unanimous approval;
charter/rule amendments and organization-to-organization agreements
are separate next steps.

The extended eighteen-round deterministic governance fixture expects:

- Eight credited units, four reserved, then four spent at T7.
- Rejected and membership-invalidated motions leave the account unchanged.
- A second motion reserves three of the remaining four units without
  any new pledge. One member attends and spends one unit at T14;
  the two unused units are released and the balance is three.
- An allocation of five with only four potential units is unfunded;
  the hypothetical pledge is not credited. The remaining three
  units freeze on dissolution at T17.
- Only the two ratified collective activities execute. Exact
  observation replay preserves balances and rejects altered allocation
  or over-budget attendance.

The existing governance fixture exports `AGENT_TREASURY_JSON`,
canonical journals and the standalone observer under
`simulated-society/governance/`. Native CI #109 confirmed the extended eighteen-round fixture and all
75 focused tests. No live LLM service is required.


## S2b.5b — Evolving organizational charters and approval rules

Organizations no longer have an immutable purpose or activity approval
rule. Current journal revision v9, LLM configuration/run schema v7,
and observer schema v8 directly supersede their previous contracts.
The founding proposal declares the first charter and initially uses
unanimous activity approval. A constitution history preserves that
original declaration and later adopted amendments by exact source
record and effective tick; organizational activity starts only after
the group forms.

There is one collective motion API: a motion has proposal_record_id,
kind and terms. An activity motion has kind `activity` and terms
(activity_type, capacity, resource_budget, resource_per_attendee).
A constitution motion has kind `constitution` and terms
(charter, activity_rule). Current callers migrate directly. A motion
freezes the eligible electorate, the governing constitution record ID
and the applicable approval rule at admission.

Constitution changes always require unanimous approval and no resource
pledges. Rejecting an amendment leaves the charter and rule unchanged.
A successful amendment takes effect in the committed tick in which
the final approval is recorded; it does not generate an activity.
The next tick sees the new constitution. Ordinary activity rules are
`unanimous` (any rejection vetoes) or `majority` (wait for every
member of the frozen electorate to vote, then require strictly more
than half to approve). An omitted vote remains pending, not implicit
approval, rejection or abstention. Even under majority governance
each person's decision to contribute and attend remains voluntary.
A majority cannot override the unanimous constitution amendment rule.

The existing ownership and funding contract remains unchanged:
only funded approved activity motions credit pledges and reserve an
allocation; rejection or membership invalidation credits nothing.
A constitution amendment cannot credit resources, spend resources,
alter individual state, manufacture relationships or authorize a
different motion. Membership changes still invalidate pending
motions. Simultaneous competing motions remain explicitly blocked.

The new seventeen-round deterministic fixture exercises a rejected
amendment, unanimous adoption of majority activity approval, staged
votes under the new rule, a 2–1 approved and funded workshop with
two actual attendees, a subsequent amendment veto despite majority
activity governance, unanimous restoration of the original approval
rule, and a rejected activity under restored unanimity. Expected
constitution history effective ticks are 1, 6 and 14. It verifies
the old constitution remains visible during a pending/rejected
amendment, the exact historical constitution binds later motions,
constitution votes cannot pledge resources, tampering with historical
authorization is rejected, and replay preserves the complete journal.
Only one collective activity executes, contributing and spending
four units. The test exports AGENT_CONSTITUTION_JSON and the original
observer and journal under simulated-society/constitution/.
These are acceptance expectations until native CI completes.

This phase enables member-authorized organizational purpose and rule
evolution, not arbitrary executable charters, general political
governance or organization-to-organization agreements. The next
phase adds explicit inter-organization agreements with both parties'
authorization and conserved resource transfers.


### S2b.5c — bilateral organizational agreements

Organization agreements reuse the typed collective motion and vote journal.
A formed organization unanimously authorizes an `agreement_offer` specifying
a distinct formed counterparty, purpose and bounded fictional resource units
from the source treasury. Only that counterparty may authorize
`agreement_accept` against the exact previously ratified offer. Both
authorizations use the governing constitution and frozen electorate, with
zero new pledges. A positive transfer is atomic when acceptance is ratified;
zero units establishes a cooperation edge without a transfer. Rejected or
unfunded authorization produces no edge or resource movement. A pending
source offer is invalidated by a change to its authorizing membership or
constitution, or dissolution of either party. Active agreements survive
ordinary membership or charter changes; dissolution or a ratified
`agreement_end` terminates them. The source may withdraw an outstanding
offer via the same end motion. End authorization takes precedence over
simultaneous acceptance. The outgoing batch for each source must fit its
available pre-transfer treasury; no same-tick incoming transfer can fund
another outgoing transfer. Previously settled transfers are never reversed
by termination. No real money, debt, automatic person-to-person ties or
implied authority over individuals. The personal schema exposes only
eligible counterparty and offer IDs. Current journal v10, LLM configuration/run
v8, observer v9 and current scenario/live contracts replace the earlier versions.


### S2b.5d — organization stances and alliances

Existing collective motions are the sole authorization mechanism. A
unanimously ratified stance_declare records a directed competition or
conflict from the declaring organization to a distinct formed target,
with a purpose. It requires no target consent and creates no obligation,
personal tie or automatic retaliation. One active stance per ordered
pair and relation is allowed; stance_end is restricted to the declaring
organization. Dissolution of either party terminates the stance.

An alliance_offer names two to seven distinct formed counterparties.
All parties, including the initiator, must independently and unanimously
authorize the exact offer. A ratified alliance_decline or authorized
withdrawal before activation cancels the entire pending offer and takes
precedence over simultaneous acceptance. A pending alliance is cancelled
when any party dissolves or a previously authorizing electorate or
constitution changes. After activation a ratified alliance_exit or
dissolution removes only the exiting member; the same alliance persists
while at least two members remain. New participants require a new offer.
No automatic pairwise cooperation, joint treasury or multilateral transfer
is introduced. Bilateral transfers remain the sole resource-transfer path.
All external relation motions require zero pledges.

Organization context exposes previous committed active stances, alliances,
bilateral cooperation and cumulative actual flows, without other groups'
private ballots. Personal and external social agents may respond through
their existing choices. The engine does not force behavior changes or
infer debt, dependence or causation. Journal v11, LLM v9, observer v10,
and scenario/live current contracts supersede earlier versions.


### S2b.5e — cross-organization joint activities

An active bilateral agreement or alliance makes its current parties eligible
for a joint_activity_offer. The offer binds the exact relationship, an activity
type, seat capacity, per-attendee cost and a maximum allocation for every
current party. All parties independently and unanimously authorize the same
terms with zero pledges; a decline or authorized withdrawal before approval
wins over same-tick acceptance. Loss of the relation, changed party set,
invalid prior authority or insufficient invitation capacity cancels a pending
offer. No reservation exists until every party authorizes the terms. After
ordinary collective activity reservations and bilateral transfer settlement,
all newly fully authorized joint activities compete as one batch: if a
sponsor's aggregate requested units exceed its available balance, no candidate
drawing positive units from that sponsor is approved. Other candidates may
approve without depending on ordering. No debit occurs for refused offers.
Every approved motion delegates one next-tick activity to the existing
institutional resolver using the distinct union of authorized member IDs.
The next tick follows the prior committed invitation contract, even if
membership changes during that tick; attendance and collaboration remain
voluntary. Actual cost is split proportionally to allocations (integer
largest remainders, stable organization ID ties); unused reservations are
released. Zero attendance incurs no cost. Joint costs are spent, not
inter-organization transfers. No joint treasury, new resource engine or
automatic social tie. A new public context reports recent approved and
executed joint activities without exposing private ballots. Current journal
v12, LLM v10, observer v11 and scenario/live contracts supersede earlier versions.


### S2b.5f — persistent organization strategies and advisory agents

A formed organization may adopt a declared goal, strategy and rationale
via a typed strategy motion. It binds the exact previous adopted revision
(or null before the first adoption) and requires unanimous member approval,
zero pledges, and the existing frozen electorate/constitution. The founding
charter remains separate. An organization policy can independently recommend
a strategy or explicitly abstain after observing the prior committed
organization's charter, treasury, recent decisions and actual costs,
aggregate declared member behavior, cooperation counts and public context.
No private personal messages or goals are supplied. The recommendation is
an instantaneous collective.strategy.advised observation, bound to the
prior group, constitution, electorate and strategy. It is not authority.
Members can choose their own strategy or adopt the exact currently eligible
previous advice by ID. Rejected or cancelled motions do not change the
strategy. Changes in prior authority or replacement/withdrawal of advice
invalidate its eligibility for a new proposal, but not an already admitted
motion whose terms are frozen. A dissolved organization's adopted history
remains historical and its advisor is no longer called.

The optional organization_policy callback is invoked once per prior formed
organization (up to sixteen per round). The local LLM configuration must
explicitly declare organization_advisor true or false; true invokes the same
provider with the organization advisory role. No automatic fallback or direct
world action. Scenario specifications include an explicit organization_policy
callback or None. Recorded advice and adopted revisions replay without
inference. Current journal v13, local configuration/run v11, observer v12
and scenario/live contracts replace earlier versions.


### S2b.5g — limited strategic execution mandates

Members can unanimously ratify a mandate_grant tied to the current adopted
strategy, exact constitution and electorate. It authorizes only one internal
activity type with a capacity ceiling, per-activity budget, lifetime budget,
maximum action count and expiry (1–32 ticks following ratification).
No funds are created or permanently reserved. An organization has at most
one active mandate. A mandate_revoke motion unanimously authorizes ending
the exact active mandate; strategy, constitution, membership or dissolution
changes automatically invalidate authority. Exhaustion and expiry close it.
A new grant requires a fresh motion. Authority changes apply after the
current tick's prior-committed actions, just like ratified activities.

The organization policy now returns both recommendation and delegated_activity
(null or an exact mandate_record_id and typed opportunity). The existing
advice journal binds that action to the prior authority; execution uses the
same collective motion execution record, ordinary invitation resolver and
treasury. Only distinct authorized member IDs can be invited. The available
budget is the minimum of prior treasury availability, remaining lifetime
budget and per-action ceiling. Actual attendance cost is charged, never the
unused ceiling; every offered activity counts even without attendance.
Out-of-scope actions fail immediately before the round is committed. A
mandate cannot authorize transfers, joint activities, external stances,
strategic/constitutional changes or any personal decision. No new engine
or compatibility path. Current journal v14, LLM v12, observer v13 and
scenario/live contracts replace previous versions.


### S2b.5h — bilateral organizational negotiation authority

A negotiation_grant is separately ratified by all members, with zero pledges,
for the current strategy, constitution, electorate and one named formed
counterparty. It specifies allowed action kinds, joint activity type (or null),
capacity, per-action and cumulative commitment ceilings, action count and expiry.
A negotiation_revoke closes the exact grant. The organization callback now
returns recommendation, delegated_activity and delegated_negotiation (nullable).
Negotiation choices name an exact mandate and one existing typed agreement
or joint activity action. No forged member votes: the canonical motion records
a null proposer and exact authority (mandate and same-tick decision records).
Ordinary member proposals take precedence when admitted in the same tick;
pending or approved member motions prevent delegated negotiation. Replay
reconstructs expected delegated motions from the committed prior authority,
same-tick decisions and ordinary governance proposals.

Only bilateral cooperation and its joint activities are delegated. Alliances,
stances, strategy and charter changes require ordinary member governance.
An organization's offer authorizes only its own proposed allocation, not the
counterparty's allocation. Each counterpart independently authorizes its own
acceptance. Each admitted action consumes an action count; the outgoing units
or own joint allocation consume commitment allowance even if the offer fails.
There is no permanent reservation or spending merely for publishing an offer.
Actual transfers and joint activity reservations use the existing atomic
settlement and available treasury checks. Pending delegated authorizations
expire or are cancelled on revocation, strategy/constitution/member change
or counterparty dissolution; completed agreements/transfers and approved
activity contracts are not retroactively undone. Action-count exhaustion
prevents new actions without cancelling still-valid pending commitments.
Journal v15, LLM v13, observer v14 and scenario/live v7 replace prior contracts.


### S2b.5i — scoped multilateral organizational negotiation

The canonical negotiation grant now names a distinct set of one to seven
formed counterparties, rather than one counterparty. It still requires
unanimous member authorization under the adopted strategy, constitution
and electorate. In addition to bilateral agreements, its allowed_kinds
may include stance_declare/stance_end, alliance_offer/accept/decline/exit
and joint activities under active bilateral or alliance relations. The
existing relation and activity option functions are the eligibility owner;
delegation filters those choices to the named scope and commitment limits.
A directed stance expresses the declaring organization only. Alliance offers
require at least two other scoped organizations, and each must separately
authorize the exact offer. Pending alliance authorizations are invalidated
by expiry, revocation or lost authority; already active alliances persist
until their existing authorized exit/dissolution rules apply. Exit from an
active alliance is scoped to its current members. Dissolution of any named
counterparty invalidates the grant. Every admitted action consumes one
action count; only its own resource commitment consumes the cumulative
resource authorization. No fabricated bilateral clique, pooled treasury or
implied personal ties. Joint activity approval requires all current relation
parties and uses the original atomic reservation and attendance settlement.
New journal v16, LLM v14, observer v15 and scenario/live v8 replace earlier
contracts; old scalar counterparty grants are not accepted.


### S2b.6a — open-ended environment-driven observation

The run configuration uses environment={mode: "adaptive", charter: "..."}
or environment={mode: "scheduled", agenda: [...]}. Scheduled mode is an
explicit controlled experiment input, not a fallback from inference.
Adaptive mode requests a separate environment decision each round from
the same provider, based only on prior committed aggregate behavior,
organizational relations, institutional activity outcomes and previous
environment. It can vary each external institution's resource and seat
ceilings within configured maxima (zero seats means no offer), and
supply a public context or null. It cannot assign personal actions,
organizational decisions or treasury resources. The single society
resolver enforces and journals these effective limits; observation
revalidates each external offer against the committed limits. Static
operator ceilings and provider decision traces remain in private run
evidence. The initial configuration and a finite execution horizon
do not prescribe the resulting social trajectory. No forecast,
ranking, real-world causal claim or mandatory model evaluation.


### S2b.6b — open membership within a fixed fictional population

An existing group may admit a nonmember through either an independently
committed application (apply) followed by a unanimous membership_admit
motion, or a unanimous membership_invite motion followed by the named
person's accept_invitation response. Applications can be withdrawn via
cancel_application or rejected by membership_reject. Invitations can be
rejected personally. Membership motions pledge zero units. The application
consents to the current charter; invitations bind the prior charter and
electorate. Rejoin after withdrawal requires fresh independent consent.
The personal decision contract still uses collective_responses; its public
membership_options list reveals own eligible outside-group actions without
exposing other members' private votes. Members see admission_options for
eligible candidates and pending application IDs. The canonical response
fact now includes reference_record_id, null for founding responses or new
applications, otherwise the exact prior application, invitation or admission
as appropriate. No founding-roster-only restriction on future electorates;
known-person references plus actual replay enforce current membership.
The maximum remains eight members; simultaneously accepted invitations that
exceed capacity all fail rather than assigning an ID-order winner. Exits
precede invitation acceptances and governance settlement; membership changes
invalidate frozen electorates and mandates, but do not undo prior committed
activities or completed transfers. Pending applications survive member changes
but not charter changes or dissolution. Pending invitations expire on any
change to their authority. An intervening application supersedes a proposed
invitation to the same candidate. No personal tie or resource contribution
is created by admission. Dissolution cannot be reversed. Society population
remains fixed in this stage. Journal v18, LLM v16, observer v17 and case/live
v10 replace the prior contracts.


### S2b.6c.1 — explicit dynamic population boundaries

S2b.6c.1 used population_schedule (an object keyed
by decimal tick strings). Empty means no lifecycle input. Each entry contains
arrivals (fresh actor ID to behavior, goal, persona profile) and departures
(active actor IDs). The caller declares these exogenous boundary decisions;
no inference chooses them yet. Population boundaries consume one closed tick,
with no personal, institution, environment or organization policy invocation.
Previously approved activities must have executed before such a boundary;
otherwise the run stops at its previous committed head. Scheduled context
must be null at a boundary tick. Surviving personal state is carried unchanged,
new profiles start without personal ties or private history, and departing
persons are never invoked again. New entrants become decision agents the
following normal round. The lifetime identity budget is 64, with at least
two active persons; retired identities are not recycled. Institution capacity
ceilings are bounded by the current active population. Existing organizational
membership, pending requests, frozen electorates and delegated authority
resolve against departure evidence. No historical messages, completed
activities or resource transfers are deleted. Public observations retain the
actual active population and exact entry/exit records. Behavior dispersion
compares mean pairwise differences, not sums across changing populations.
Journal v19, LLM v17, observation v18 and case/live v11 replace prior versions.
Autonomous admission/departure policy and long-lived execution remain future
work; there is no guessed schedule or automatic postponement on failure.


### S2b.6c.2 — autonomous population decisions

The v18 run configuration replaces population_schedule with a single explicit
population policy. Controlled experiments use {"mode":"scheduled",
"schedule":{...}}, with an empty schedule for a static population.
Open experiments use {"mode":"adaptive","charter":"...", "max_arrivals":1}
with a per-boundary arrival limit of zero to two and a lifetime limit of 64.

Adaptive population decisions observe only the previous committed state.
A separate population role of the environment proposes new fictional
profiles (behavior, goal, persona); the resolver allocates fresh identities
in the reserved @entrant: namespace. Every active person independently
chooses whether to leave, through its own departure role, with its own
declared state, bounded local experience, membership and message memory.
Neither role sees the other's current decisions. The environment cannot
remove people. Private rationales are declared reasons, not inferred causes.
All decisions and traces, including no-change decisions, are retained in
the corresponding private round evidence with its journal anchor. Private
personas and departure reasons are not added to the public observation.

The decision stage is not due at initialization, immediately following a
population boundary, or while previously approved activities must execute.
These reasons are explicit in private evidence; there is no fallback policy
or silently skipped approved activity. When due, the exact independent
choices form one simultaneous population batch. No change proceeds to the
normal decision round. A nonempty valid batch consumes one population-only
tick, using the existing advance_population owner. Invalid model output or
a batch violating the minimum of two active people stops the run at its
prior committed head; no ID-based winner, retry, forced stay or partial
boundary. New entrants first act on the next normal round. No consecutive
adaptive boundary ticks. Adaptive population requires adaptive environment
or a scheduled environment with only null contexts, so an explicit context
is never silently consumed by a lifecycle tick.

LLM configuration and private run evidence move to v18. The journal remains
v19, observer v18 and case/live v11: the same committed population and
organization events are observed without regard to the decision source.
A real local LLM execution, autonomous population scenarios with different
policies, and long-lived execution remain separate from deterministic CI.


### S2b.6d.1 — resumable long-horizon society

Use --steps on society run to pause at an exact closed-round count, and
society resume <run-directory> --port <port> --model <alias> --model-file
<absolute-GGUF-path> [--steps N] to continue. Omit --steps to run to the
original immutable configured horizon. Resume uses the exact retained
configuration, provider identity, initial anchor, ordered per-round
evidence hashes, decision-audit hashes and actual journal prefixes. The
active personal roster and entrant personas are reconstructed from recorded
population changes, not regenerated; message bodies remain content-bound.
Existing approved activities and grants continue through the original
resolver. Model or configuration mismatches and non-prefix publications
fail before new decisions. No already-committed tick is sent to a provider.
A failed uncommitted round can be attempted again on explicit resume; its
unpublished model output is not considered a realized observation.
The configured horizon is now bounded by the existing 256-frame observation
budget (initial state plus 255 rounds). The 32-tick memory window and context
byte budget remain unchanged. The checkpoint and public projection still
rewrite the complete JSON on each commit; incremental event storage and
longer/unbounded horizons are later work. Config/run v19 replace v18;
journal and observer schemas are unchanged. Checkpoints detect inconsistent
content, not malicious coordinated rewriting of all data and hashes.


### S2b.6d.2a — incremental event store

The SQLite store is authoritative. It contains immutable run metadata,
receipt-indexed event rows, one commit row per tick (including tick zero),
and one body per content hash. Commit rows bind the exact journal receipt
cutoff and private evidence hash. The writer inserts only the new event
suffix, one round of evidence and newly observed bodies, in one transaction.
Resume reconstructs the canonical journal and private evidence from rows,
then applies the existing exact replay/identity validation. A failed
transaction leaves the previous committed tick intact. No migration or
compatibility reader for the removed whole-file checkpoint is provided.
The in-memory runner still materializes complete EventDataset and evidence
objects; this slice improves disk writes, not the full cost of replay.

Observe the running store directly:

    python -m sociolab society serve ./society-run/society.sqlite3 --port 8765

Export a standalone public journal when needed:

    python -m sociolab society export ./society-run/society.sqlite3 > society.json

The existing observe/discover/case/compare commands accept either the store
or a standalone exported journal. The observer uses a read transaction and
retrieves only new event rows after its retained receipt cutoff; unchanged
heads do not reconstruct frames. The private evidence columns and message
body table are never selected by that read path. Long-term memory selection,
more efficient in-memory replay and horizons beyond 255 rounds are separate
work. Journal and evidence formats are unchanged; the database schema is v1.


### S2b.6d.2b — scoped long-term experience recall

LLM configuration/run v20 requires memory_recall with max_items (0–12)
and max_bytes (0–8192 UTF-8 serialized item bytes); both zero explicitly
disable archival retrieval for a controlled experiment. memory_ticks
remains the short-term window. The example enables 6 items / 4096 bytes.
No previous config adapter is retained.

A derived RecallIndex consumes each committed receipt suffix once and
is reconstructed deterministically on resume. It indexes own attribute
changes (not repeated unchanged state), attendance outcomes with exact
activity context, actual interactions, own trust declarations and
cooperation changes, own collective proposals/responses/votes, and exact
sent/received messages. Organization recall includes its recorded proposals,
membership responses, motions, strategy recommendations and executed
activity outcomes, not members' private language or goals. External
institution recall includes its own offer/decline and aggregate attendance
outcomes. Recorded proposals/advice/votes are labeled as their original
event types, not inferred successful actions. No other person's memory
is retrieved and no summary is invented. Only records strictly older than
the recent window are eligible. Match exact current related identities and
Unicode lexical terms from the current goal/charter/context and visible
opportunities (including Han bigrams). Rank matching records by identity
and lexical overlap, then newest receipt; skip oversized items intact.
No semantic embedding or model scoring is performed. Context limits
remain fail-fast, and archival retrieval never broadens action eligibility.

Each personal, departure, social and organization call receives its
scoped long_term_memory with candidate/selection counts, budget and
source record IDs. Private inference traces retain the retrieval policy,
query hash, exact selected IDs and archive hash. The personal JSON schema
can reference a retrieved older received proposal only if the existing
contact constraints permit it; the canonical resolver still validates
the original message and action. Population and environment admission
roles continue to see aggregate observations, never private memory.
The existing journal and SQLite store remain authoritative, with no
separate persistent memory database or inference-backed summary.


### S2b.6d.3a — incrementally resolved organizational state

The single organization round resolver now serves both exact historical
reconstruction and a process-local, append-only replay owner. The owner
retains resolved membership, governance, strategies, treasuries, alliances,
joint activities and mandates. It applies only the new tick batches rather
than replaying all earlier organization events for each observation. The
runner shares one prior observation across population/environment roles,
external institutions and the existing society resolver. Scenario runs use
independent lineage-local owners. The owner is reconstructed from the journal
on resume; no independent persisted organization state is introduced.
A fork stages changes with copy-on-write organization state, and returned
views are copies, not writable aliases. Receipt-prefix mutation and gaps
are rejected. The observer publishes its new frames and retained replay
only after the complete requested suffix materializes successfully.
The existing schema/hash/evidence contracts remain unchanged.

The 36-round resume fixture counts actual organization resolver invocations
and compares each retained organization state/network with exact historical
reconstruction. This improves organization replay and removes duplicate
current observations per runner tick; general temporal graph snapshots,
journal prefix verification, state copying, and private memory processing
still have history-dependent cost. This stage does not raise the 255-round
execution ceiling or claim constant-time total ticks.


### S2b.6d.3b — incremental personal and network evidence

The process-local SocietyState indexes closed receipt batches, carrying the
active/lifetime roster, last effective membership and relation changes
(including zero strength and every competing assertion at the latest tick),
coverage, current attributes, endpoint-specific history, activity windows,
and exact speech bindings. The existing temporal snapshot resolver consumes
this compact effective evidence, not the entire historical event collection.
Full receipt provenance and dataset hashes are unchanged and shared across
all six snapshots of one observation. The indexed contract is restricted to
owned, append-only fictional point events and open-ended coverage; generic
external observation journals retain the unrestricted temporal API.
Historical society reconstruction uses the same index built from its exact
receipt prefix. Current observations, personal/departure histories and
institution recent windows reuse the index. Newly encountered body bindings
are verified; retained bodies must remain identical. No writable independent
state or alternative graph semantics are introduced. The existing 36-round
experiment measures state batch counts and compares snapshot contents,
including source evidence, to the unrestricted materializer across decisive
trust, activity and population boundaries. Conflicting simultaneous facts
must still fail rather than silently select the last writer. Full prefix
hashes, provenance serialization/validation and immutable journal ingestion
still have history-dependent costs. Horizon and schemas remain unchanged.


### S2b.6d.3d.1 — incremental private evidence publication

The runner's publication callback now receives only the immutable journal and
a private commit delta (tick, initialization header at T0, one round of
evidence, newly introduced content-addressed message bodies). A resumed
runner publishes only newly closed ticks. Complete canonical run evidence
and its existing SHA-256 are materialized once for the explicit return value,
not on every storage publication. The store decodes only the appended public
receipt suffix and inserts it with the latest evidence in one transaction.

SQLite schema v2 replaces the old per-commit complete evidence hash with
`evidence_chain_hash`. The domain-separated canonical digest binds the
previous commit digest, tick, receipt cutoff, journal hash, initialization
header (T0 only), latest round and newly introduced bodies. Restart checks
every commit anchor, the content-addressed bodies, the full journal and
the existing independent society replay before new provider calls.
The public run evidence format and its canonical complete hash are unchanged;
the internal chain is not a second state authority or a signature.
No schema v1 migration or compatibility path is retained. Existing v1
databases cannot be resumed by this version.

Full historical in-memory evidence, body lookups, recall, public journal and
observer frame materialization are still retained. This step does not claim
bounded memory, history pagination, indefinite horizons or a wall-clock speedup.


### S2b.6d.3d.2 — paged derived experience history

The single recall index now owns a private disposable SQLite file per
execution invocation, with an explicit page-cache target and disk-backed
sorts. Only the current receipt batch and selected bounded context are
materialized in Python. Historical motion references are retrieved by exact
record ID. SQL computes the same scoped lexical/identity score, counts
matching candidates and orders compact IDs by score, newest receipt and
original insertion order; candidates are consumed in bounded pages and
oversized items remain excluded whole. There is no alternate in-memory
recall implementation. Failed indexing rolls back the staged batch;
the index is removed when the execution invocation exits, including on
failure. The authoritative journal and private evidence remain in the
original run store. Recall is rebuilt from admitted receipts on resume.

Receipt iteration decodes individual canonical records without allocating
a second full history; live suffix extraction uses the same iterator.
Private store restoration traverses commit anchors, exact tick receipts,
and introduced message bodies with cursors instead of duplicating all
anchors and body groups. Public journal hashes, private evidence format,
recall traces, and the durable SQLite schema v2 remain unchanged.

The scope is bounded candidate materialization and removal of duplicate
history loads in these paths, not a hard process RSS bound. The complete
EventDataset, organization and personal state, message bodies and
complete explicit evidence export still retain history, and the 255-round
limit remains. SQLite ranking may still scan the selected subject's
historical items. No claim of constant total runtime or indefinite execution.


### S2b.6d.3d.3 — disk-backed admitted simulation journal

Tick simulation EventDataset instances now share a private temporary SQLite
receipt file. The canonical record bytes and record-ID/latest-fact lookup
indexes live on disk, with bounded cursor pages and a page-cache target.
The immutable snapshot carries only its receipt cutoff, metadata, hash
context, and entity/identity state. Ordinary linear append reuses the file;
an append to a historical cutoff copies that prefix into a separate file,
not into a Python list. Each batch is admitted with the same shared validator
before the derived file transaction is published. Historical snapshots and
siblings remain isolated, including revised facts. External/general journal
admission remains on its existing representation. Public Journal JSON and
SHA-256, evidence, and durable SQLite schema v2 are unchanged.

The private file is released with the last referencing snapshot. It is a
derived representation, not a second durable authority. Explicit full
exports and independent external input validation still materialize complete
history. Society and collective replay still retain historical state and
some paths still request complete receipt lists. The change does not prove
a hard memory bound for the entire process or remove the 255-round horizon.


### S2b.6d.3d.4 — receipt-suffix replay and on-demand personal history

SocietyState and CollectiveReplay retain admitted Journal cutoffs rather
than duplicate full receipt tuples. Both consume bounded receipt ranges
and apply only new closed tick batches. Historical reconstruction follows
the same resolvers. The disk receipt index also records tick, kind and
endpoint/attribute actor fields, supporting exact cutoff-scoped personal
and recent history queries. Agent execution requests only the configured
recent personal event/attribute window; the canonical resolver retains
the full message eligibility needed for existing reply/contact semantics.
Direct personal-policy callers can still request their entire own history.

The live observer consumes receipt suffixes without materializing full
records. Society snapshots stream canonical prefix hashes and retain
the exact existing compact provenance list; generic external snapshot
materialization is unchanged. The durable store schema, public journal,
evidence, snapshot and report schemas and hashes stay unchanged.
Historical provenance, organization state, message eligibility and full
explicit evidence/report exports still have history-dependent costs.
The 255-round horizon is unchanged; no hard whole-process memory bound
or measured runtime improvement is claimed.


### S2b.6d.3d.5a — disk-backed private message bodies and exact speech lookup

The live LLM runner uses a disposable content-addressed SQLite body
archive with immutable linear cutoffs. Newly delivered bodies append once;
publication selects only the new body suffix. Complete explicit evidence
export still materializes the body mapping. Direct policy experiments keep
their existing owned-dictionary contract and independently validate those
mutable inputs. The durable store remains authoritative, and public
observers never open the private body archive.

SocietyState no longer caches the complete speech history, duplicate body
dictionary, or per-actor message lists. Receipt link/digest indexes support
exact endpoint-scoped speech joins, content-binding admission and contact
queries. Recent policy context loads only recent owned message bodies.
Historical reply authorization fetches the original speech act by exact ID
and validates receiver, sender, act and topic without loading its body.
The recall index still retrieves selected older messages with their exact
evidence. Previous immutable archive cutoffs cannot see new bodies; failed
body admission rolls back. The archive is closed and removed on exit.

This slice does not remove historical organization motion/constitution/
governance state, full checkpoint restoration, compact snapshot provenance
or observer history. Durable schema v2, public evidence and journal formats
and configured horizon are unchanged.


### S2b.6d.3d.5b — archived local governance and compact policy projection

The shared organization resolver now moves finalized local activity,
constitution, strategy and membership motions (with their complete
ballots and settlement evidence) to a private disposable SQLite
governance archive. It retains pending/approved motions, all external
offers and mandates, current authorities, current treasury, and the
latest four constitution and strategy entries. The archive versions
form immutable parent links; forked replays see only their ancestors.
A staged replay failure cannot publish a new archive version to an
existing observer. The durable event journal remains authoritative.

Full historical observations, direct policy experiments and observer
reports reconstruct the exact prior complete group projection. The
LLM runner instead requests a compact governance projection: at most
six archived local motions plus the current nonarchived motions, and
the latest four constitution and strategy entries. The existing
organization advisor's last-six motion / last-four strategy context,
current voting eligibility, membership, mandates, and treasury
semantics are preserved. Scoped long-term recall remains available
for older decisions. This is an intentional change to long-history
personal LLM context, not a claim that a real model produces identical
future decisions to the old unrestricted context. Resume of the same
implementation reconstructs the same compact projection.

Cross-organization offer history, active/expired mandates, response
records, admission history, complete evidence restore and observation
provenance still incur history-dependent work. Durable schema v2 and
public Journal, Evidence and observer report formats remain unchanged.
The configured 255-round horizon is unchanged.


### S2b.6d.3d.5c — terminal external governance and settlement history

Terminal agreement, alliance, stance, joint activity and mandate motions
now share the existing immutable governance archive. A terminal offer or
declaration remains resident while any unresolved motion references its
exact record ID. It is archived only after the dependent vote or
settlement has resolved. All active, offered, ratified, approved and
pending motions remain in the original resolver; no new authorization
path is introduced.

The compact policy organization network derives from current live
governance, aggregates archived settled bilateral transfers by exact
source/target, and merges the latest eight archived joint executions
with current joint activity state. This preserves the existing public
policy context totals and recent activity selection without restoring
all historical offer payloads. The complete observation path reconstructs
all original offers, votes, termination records and transfer evidence IDs.
The personal LLM governance projection now bounds recent terminal
motions across both local and external kinds; real model decision
equivalence to the older unbounded prompt is not claimed.

Member response/admission history, growing active organization state,
complete observation reports and full checkpoint evidence still incur
history-dependent costs. Durable schema v2, journal and full observer
formats, and the 255-round horizon remain unchanged.


### S2b.6d.3d.5d — terminal membership requests and response history

The same immutable governance archive now stores resolved admission
requests and per-round member response IDs. Carried organization state
retains only pending requests, exact current membership/admission
bindings, consent state, and current-round responses until they are
archived. A closed application referenced by an unresolved admission
motion retains the original cancellation semantics. Reconstruct full
admission history in original creation order, including requests
resolved in a different order. The compact LLM group projection exposes
pending applications/invitations and the latest eight response IDs;
historical responses remain available through observation and scoped
recall. On alliance dissolution the resolver fetches the complete
archived response chain plus current-round evidence exactly once for
that departure, preserving the original full evidence record order.

The existing membership fixture also exercises simultaneous applications,
closure out of creation order, pending motion cancellation, re-entry,
population/authority changes and exact full historical reconstruction.
The existing alliance fixture checks dissolution evidence against
independent full replay. No change to durable schema v2, event formats
or full observer/evidence output. The number of live organizations,
active obligations, full observation provenance and complete checkpoint
restoration still have history-dependent costs. The 255-round horizon
is unchanged.


### S2b.6d.3e.1 — incremental disk frames and anchored observer pages

The observer admits a journal suffix into a disposable SQLite frame table.
It retains only its replay state, frame count and copyable canonical report
hash context. Frame insertion is transactional across a complete catch-up:
a later invalid round rolls back every frame in the attempted suffix.
The original complete report hash is computed incrementally for every
closed prefix, and remains exactly compatible with the full canonical
report. Frame and metadata access are separate: refresh admits the suffix,
page and iter_frames consume bounded pages, head returns prefix anchors,
and report explicitly materializes the requested complete export.

The live HTTP root bootstraps one page (16 frames); anchored /updates
returns at most 16 subsequent frames and the report hash of that returned
prefix. It does not serialize or hash the complete history on polling.
Phenomenon cases read the exact adjacent two frames, catalog discovery
and private execution restore iterate frame pages, and scenario execution
exports only after its rounds complete. The browser still accumulates
received frames for its existing trajectory UI; browser-side bounded
history and lazy snapshot provenance remain separate work. Full explicit
report export intentionally remains available. The durable journal/evidence
schema, complete observation and update schemas, and 255-round limit are
unchanged.


### S2b.6d.3e.2 — lazy snapshot provenance and incremental record-array hash

The admitted simulation receipt file stores the exact canonical projection
of each record's provenance metadata alongside its canonical receipt.
The EventDataset retains an incremental SHA-256 context for the record
array as well as the original journal envelope, so current-head
known_records_hash and journal hash require no historical receipt scan.
Historical cutoff hashes stream canonical bytes. Branch cutoffs keep
their own hash contexts.

All owned society network snapshots reference the same immutable
admitted receipt prefix. The existing snapshot validator checks selected
effective assertions and coverage evidence through the admitted
receipt/fact indexes; external serialized snapshots still require
complete independent provenance validation. A lazy snapshot stores
only its other validated JSON fields and the prefix reference.
provenance_page reads up to 64 detached metadata rows; explicit
to_dict exports the complete original snapshot format. Graph access,
policy inputs and observer frames do not expand the provenance history.

The original exact snapshot content hash is preserved by streaming the
canonical metadata array into the canonical snapshot serialization.
Unlike the record-array hash, the full snapshot hash still needs a
historical metadata scan because changing current graph fields changes
the SHA-256 prefix. No constant-time full snapshot hash or total memory
bound is claimed. Durable schema v2, public schemas and the 255-round
horizon remain unchanged.
