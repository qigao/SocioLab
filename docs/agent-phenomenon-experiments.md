# S1e.1 — Selected phenomena and independent fictional experiments

Refs [#146](https://github.com/qigao/SocioLab/issues/146). Stacked on
[S1d.2 #151](https://github.com/qigao/SocioLab/pull/151), exact
`024e722b6655b432ca308b3ef176feb5449da3a8`. S1b–S1d.2 native
exact-head acceptance remains unobserved and prerequisite.

## Research starts with an observation

Select a reported change at a noninitial tick in the existing
workbench. The selection consists of tick, transition kind, index
within that transition kind, and exact journal-prefix hash.
The workbench offers component splits/merges, changes in articulation
and isolation, individual behavior changes, simultaneous behavior/
degree change, and increased/decreased behavior dispersion.
No automatic ranking of interestingness or model selection.

The read-only live endpoint returns exact case JSON. The offline
workbench displays the CLI command for exporting the same case:

```sh
python -m sociolab society case society.json --tick 2 \
  --kind component_splits --index 0 --anchor sha256:REPLACE_WITH_FRAME_HASH \
  > phenomenon.json
```

`select_phenomenon(dataset, tick=..., kind=..., index=..., anchor=...)`
reconstructs the original observer, validates the selected transition,
and retains the two adjacent full observation frames, exact committed
events and evidence identities. It does not suppress other actors or
invent a cause. The case is stable as later ticks append because its
anchor is the selected historical prefix, not a moving head. No future
frames or raw message bodies enter the case export.

## Independent experiments

Use the Python interface to create a separate fictional execution:

```python
from sociolab.agent_experiments import fork_phenomenon_experiment
from sociolab.agent_society import advance_society
from sociolab.agent_observer import SocietyObserver

fork, inherited, lineage = fork_phenomenon_experiment(
    original_journal, case, run_id="scenario-expanded-resources",
    bodies=original_private_bodies)
new_journal, audit, new_bodies = advance_society(
    fork, alternative_social_policies, personal_policies,
    bodies=inherited)
result = SocietyObserver().refresh(new_journal)
```

The case is re-derived and compared exactly before forking. The new
run copies only committed records through the tick immediately before
the selected phenomenon, with their original evidence identities.
The new dataset and tick clock carry a distinct run identity. The
manifest binds the source case, source prefix, receipt cutoff and new
initial journal hash. The caller supplies actual body bytes for the
committed prior content; later content and source actions are excluded.
The original journal is immutable and not modified.

Alternative personal and social policies are explicit caller-supplied
policies passed to the same existing society execution API. They see
only the new run's actual prior observations and local memory, not
the parent's later observations. Retain the private policy settings,
manifest, audit, journal and content mapping to reproduce an experiment.
The library does not claim reproducibility of opaque or nondeterministic
external policy callbacks. There is no automatic policy optimization,
causal claim, forecast scorer or second world engine. These are
fictional alternate trajectories, not empirical intervention estimates.

## Native acceptance

Extend the existing four-actor fixture. Select the actual tick-2
component split; verify case equality before/after later source append,
exact live/CLI export, rejection of wrong anchor/index and rehashed
case alteration. Fork twice from tick 1 with distinct run IDs and
the exact prior message, excluding the future B-to-C message. Execute
identical personal policy callbacks under two different institution
budgets (2 vs 4 units at cost 2 per attendee). Expected: one attendee
B vs two B/C; original AB tie retained in both; one vs two cooperation
edges, and three vs two connected components. Check the parent journal
unchanged. These are test expectations, not a new native CI result.
Embedded JS syntax checked; browser and full native execution pending.

## S1e.2 — Multi-round experiments and aligned observation

Starting from the same verified pre-case state, run two to eight
independently named fictional scenarios for one to thirty-two rounds
(within the existing 256-tick observation bound). Each scenario
provides its own named social and personal policy maps. Callbacks
must be stateless or have separate branch-local state; the engine
does not isolate arbitrary callback closures or authenticate policy
identity.

```python
from sociolab.agent_experiments import run_phenomenon_scenarios
from sociolab.agent_observer_html import render_society_html

artifacts, comparison = run_phenomenon_scenarios(
    original_journal, case, bodies=original_private_bodies,
    scenarios=[
        {"run_id": "limited", "description": "Limited resources",
         "social_policies": limited_social_policies,
         "personal_policies": limited_personal_policies,
         "organization_policy": None},
        {"run_id": "expanded", "description": "Expanded resources",
         "social_policies": expanded_social_policies,
         "personal_policies": expanded_personal_policies,
         "organization_policy": None},
    ], rounds=3)
```

Retain the private artifacts: exact journals, content-body mappings,
fork lineages and per-round audits. Each round sees only its own
committed history. The observer materializes new rounds through
the existing canonical observer. A comparison contains all realized
trajectories, aligned by elapsed ticks starting at the common fork.
It neither ranks policies nor computes an empirical causal effect.

For saved experiments, create a JSON manifest with schema
`sociolab.society-scenario-manifest.v1`, `rounds`, and a
`scenarios` array. Each entry has exactly `run_id`, `description`,
`journal` (path relative to the manifest directory), and the full
saved `lineage` object. Save each journal's `to_dict()` separately.

```sh
python -m sociolab society compare society.json phenomenon.json scenarios.json > comparison.json
python -m sociolab society compare society.json phenomenon.json scenarios.json --format html > comparison.html
```

The compare command reconstructs and verifies each exact fork prefix
and lineage, checks equal completed round counts, and replays only
observations. No policies execute and no body bytes are required.
The same self-contained workbench renderer provides a shared elapsed
time slider, selected network layer and actor focus, parallel network
views, behavior and institutional summaries, and the selected
scenario's detailed trajectory and event evidence. No external
frontend dependency or new simulation engine.

### Native acceptance

The existing integration fixture now executes two independent
three-round scenarios with identical stateless personal policies and
different resource budgets. A new realized cooperation changes
subsequent personal behavior; a new delivered message is retained
only in the expanded scenario. Expected cooperation edge histories
are 1/1/1/1 and 1/2/2/2; C's behavior histories are 0/0/0/0
and 0/0/1/2. Verify unchanged parent, future-memory exclusion,
exact saved replay and CLI JSON/HTML parity, rejection of duplicate
run IDs, wrong round count and altered fork lineage. These are
test expectations, not actual new native results. Viewer JS
syntax parsed; full native and browser execution remain pending.
S1b–S1e.1 corresponding exact-head runs remain unobserved.

S2a.1: [local LLM personal and social agents](agent-local-llm.md)
adds a real-server decision interface and incremental journal publication.
Actual model inference acceptance and a larger independently acting
society are next. Dedicated pre-R7 evaluation removal audit remains
outstanding.


## S3a.1 — Actor-centered coupled observations

Observation v19 adds three selectable transition kinds:
`goal_changes`, `relationship_changes`, and `actor_coevolution`.
The first includes exact before/after declared goal record IDs.
The second includes realized positive-edge additions, removals and
weight changes in the cooperation and directed trust layers, with
the current relation-change receipt IDs (including explicit zero
declarations). A null endpoint strength means there is no positive
edge in that observed state; it does not imply an inferred attitude.
Evidence-only changes are excluded. Both endpoints must be present at
both instants; the population boundary remains its own phenomenon.

The actor-centered candidate requires changes in two or three of
personal behavior/goal, relationships, and actual organization
affiliation. It includes before/after cooperation degree so same-degree
rewiring is visible, and keeps the directed source/target of trust.
Organization affiliation may change because of other members' actions;
no claim of individual choice or causal attribution is made. Each
selection uses the original exact tick anchor, adjacent complete frames,
and existing independent experiment fork API. No rank, prediction or
model evaluation is added. The HTML workbench displays and selects
these observations.

The existing deterministic social-opportunity fixture exercises B's
same-degree partner replacement with changed behavior and goal.
The adaptive environment fixture exercises a three-dimensional
coupled observation at B's voluntary membership acceptance and
directed trust declaration, followed by an unchanged tick. The
population fixture ensures departures are not counted as observed
tie withdrawals or new actors' behavior changes. These fixtures
demonstrate the observation mechanics, not empirical social validity.


## S3a.2 — Researcher-selected evolution sequences

Observation v20 records one actor_evolution step per continuing actor
with a changed behavior/goal, realized relationship or actual
affiliation. The existing actor_coevolution selection is derived by
filtering these steps to two or more dimensions in one tick. The
observer does not create another independent trajectory or score.

Select an explicit baseline, end tick and actor from the baseline
roster. The index is the zero-based position in that frame's ordered
personal roster, not a model-ranked result. The actor must be observed
throughout the interval; at least two distinct ticks and two dimensions
must have recorded changes. The interval may contain quiet ticks and
has no automatically inferred lag, causal direction or time threshold.

    python -m sociolab society case public-society.json --kind actor_sequence --start-tick 1 --tick 3 --index 1 --anchor sha256:REPLACE_WITH_END_FRAME_HASH

The HTML viewer uses the focused actor, explicit baseline control and
current end tick to show the same chronological steps. In live mode it
links to the anchored case; in offline mode it shows the CLI selector.
The case v12 format uses before, intermediate_frames and after for all
selections (single-tick cases have no intermediate frames). The
complete selected interval preserves other actors, events and anchors;
it never includes future observations or private message bodies.
Independent scenario execution and comparison start from the exact
before frame rather than assuming end tick minus one. No second
experiment engine, history database, prediction or scoring is added.
The ordinary discovery catalog continues to enumerate actual single
tick transitions; it does not enumerate all possible intervals.

Deterministic fixtures exercise a multi-tick behavior/relationship
sequence, a three-dimensional sequence with quiet ticks, replayed
case tampering, population departure exclusion, and actual independent
scenario execution from a baseline earlier than the final transition.


## S3b.1 — Information relay cases

Select information_relays at a committed tick using the existing
phenomenon selector. Each observation identifies its original speech
act and chronological chain of delivered forwards, with exact record
IDs, endpoints and ticks. Independent equal-content utterances remain
separate roots. The HTML workbench displays the delivered chain; private
message bodies do not enter case/report exports. A subsequent behavioral
change is a separate observation, not automatically inferred adoption.


## S3b.2 — Expressed opinion changes and restatement cases

The existing selector and workbench expose information_stance_changes
and information_restatements. A stance case includes exact before/after
delivered expression sets, reference and speech record IDs, and audiences.
An information root follows only exact forwarding links; a restated
message has a new root with explicit source evidence, not an inferred
equivalent idea. Actor evolution sequences can include a stance revision
even if numerical behavior and goals are unchanged. No private message
text enters the report. The six-round deterministic fixture covers
first expression, disagreement, changed and simultaneous stances,
repeated unchanged stance, silence, a distinct restatement and its
later relay, blocked delivery, and independent trust/behavior updates.
These are observed fictional acts, not empirical belief measurements.


## S3b.3 — Actual group expression changes

Observation v23 adds root-specific information_profiles and the
selectable information_group_changes transition. Each profile retains
the first observed reception evidence for each currently active
recipient and partitions the complete society roster and every formed
organization with an actual recipient. No hypothetical exposure,
semantic similarity, or group inferred from matching opinions is used.
The scope reports shared and unanimous definite expressed stance
separately. Uncertain, mixed and silent actors are never counted as
definite agreement. A scope starts when it becomes relevant to the
information, so its first profile is not proof of a newly formed
organization. Scope changes distinguish roster changes from a
continuing pair's observed switch between opposing and matching
definite expressions. Original exact adjacent frames retain all stance
and membership evidence. No causal attribution, model ranking or
additional persistence is introduced.

The extended deterministic stance experiment forms an actual voluntary
two-member reading organization whose members initially disagree,
then express the same definite position while other society members
have no observed receipt. A mixed-expression round breaks unanimity;
a later definite revision restores alignment, followed by renewed
opposition and a population departure that dissolves the organization.
A restated message remains a separate information root. Tests check
exact scope partitions, no false convergence from changed rosters,
quiet-tick stability, exact historical case selection and HTML output.
No empirical or real-model claim is made by this fixture.

## S3c.1: Cooperation circle lifecycle cases

The v24 observation reports structural cooperation circles and
`cooperation_circle_changes` candidates. Selection retains exact adjacent
observations and the existing journal anchor. Independent alternatives
fork immediately before the selected transition, using the existing
experiment mechanism, without inheriting later records.

A deterministic nine-round exercise uses actual mutual cooperation and
withdrawal decisions to build two internally biconnected circles joined
by a bridge, retain them, merge them, split them, reorganize them, and
rewire internal ties. It also exercises population departure, an actor
shared between two circles, disappearance of a circle, replay and
historical case selection. These are structural observations of a
fictional society, not empirical claims or forced agent affiliations.

## S3c.2: Organization formation context cases

Observation v25 adds organization_formations candidates for actual
formed organizations only. A case begins immediately before its original
proposal, not just before its final acceptance, and retains every
intermediate observed frame. An independent experiment forks that exact
preproposal prefix so alternative agents can choose whether to propose,
consent, or pursue other actions. Existing case and fork contracts are
reused. No future records, storage engine, or causal score are added.

The deterministic fixture forms a three-member cooperation circle,
proposes an organization, loses the circle before all invitees consent,
and forms the organization only after separate commitments. A second
organization forms without an antecedent cooperation tie or circle.
Tests verify source participation and acceptance records, goal changes,
proposal/formation anchors, exact replay, historical selection, and an
alternative that declines to propose. Cancelled proposals are not reported
as formations. No real-model or empirical causality claim is made.

## S3c.3: Collective activity feedback cases

The organization_activity_feedback selector exposes an execution phase and
one next-round phase after the subsequent round actually commits. Quiet
follow-ups, cancelled offers and activities without mutual cooperation are
retained rather than treated as missing or failed observations. An activity
case starts just before execution, preserving the actual authority already
committed at that point; a follow-up case also includes the execution frame.
Alternative executions may change attendance and personal choices, not
retroactively change the inherited authorization. No future outcomes are
included in an execution observation. The existing case/fork API is reused.

The existing deterministic governance, joint-activity and delegation tests
exercise resource-denied attendance, partial and empty participation,
internal and cross-organization cooperation, repeated delegated execution,
next-round declared behavior changes, exact replay and anchored experiment
selection. The association is temporal, not an identified causal effect.

## S3c.4: Organization pair evolution cases

The organization_pair_changes selector reuses the adjacent-frame case
and fork contract. The bilateral agreement, alliance, joint activity
and open membership fixtures cover agreement activation/termination with
persistent resource flow, coexistence of alliance and conflict, realized
cross-organization cooperation and unchanged personal trust whose
cross-organization context changes with affiliation. Replay and the
workbench use the same transition. No new storage, model or CI workflow;
these are fictional temporal observations, not causal estimates.

## S3c.5: Researcher-selected organization sequence

Use `organization_sequence` with an explicit baseline and at least
two subsequent committed rounds. The index identifies an unordered
pair of organizations formed at the baseline, in lexicographic
combination order of formation record IDs. The existing case, fork,
CLI, live evidence endpoint and HTML timeline are reused. Quiet
intervals are valid; later dissolution or loss of all pair connections
does not invalidate the selection. Each step has the original
journal anchor. Independent experiments inherit exactly the baseline
prefix, never the later source decisions. Tests extend the existing
alliance and open-membership fixtures for layer coexistence, quiet
rounds, behavior and affiliation changes, dissolution, exact forks
and invalid baseline selection. No actual-model or causal validation
is claimed.

## S3c.6: Organization structure cases

The organization_structure_changes selector uses the ordinary anchored
transition and fork contract. It exposes separate formal, member
cooperation and shared-membership structures in the workbench.
The four-organization deterministic policy fixture realizes two separate
groups, merge, split, two-to-two reorganization, rewiring, disappearance
and a quiet round through actual personal cooperation and withdrawal.
Existing alliance, joint-activity and open-membership fixtures verify
that formal authorization, trust, dual affiliation and personal
cooperation are not interchangeable. Exact replay, historical case
selection and fork prefixes are checked. These are observed fictional
trajectories, not real-world effect estimates.

## S3d.1: Norm proposal and expression cases

The existing information_group_changes selector includes explicit
norm proposals and subsequent expressed uptake, identified by root
act, sender and tick. A norm-root case retains the whole interval
from immediately before its original proposal, allowing an
independent replay from that prefix. The workbench identifies
norm-root profiles and group expression changes. A deterministic
fixture exercises blocked delivery, independent equal-content
proposals, exact relay, shared support, later divergence, distinct
restatement, quiet observations, unchanged relationship and
organization states, exact replay and pre-proposal fork. Actual
conformity/violation of a norm is not inferred from a scalar behavior
or an endorsement; behavior-linked evidence remains a separate
subsequent research step.

## S3d.2: Conduct and feedback cases

The existing case/fork path exposes `norm_conduct_feedback` for a
delivered self-report, delivered expression about a report, or its
next committed-round context. The interval starts just before the
original norm proposal. Preserve all intermediate rounds and actual
event references. A deterministic fixture covers an attended,
cooperating actor and an absent actor, direct and forwarded norm
references, expressed approval/disagreement, trust and subsequent
behavior changes, exact replay and pre-proposal forks. Reject an
ordinary-message reference in both runtime and journal admission.
No semantic conformity judgment or causal effect is asserted.

## S3d.3: Norm alternative evolution cases

The norm_alternative_changes selector anchors a case immediately before
the original referenced proposal and retains the complete interval. The
workbench exposes the separate support groups, positions and actual ties.
Deterministic acceptance covers an explicit alternative, unrelated equal
text, forwarding, simultaneous support for both norms, stance change,
withdrawal and trust removal, conduct reporting against the alternative,
quiet observations, population departure and exact historical forks.
Runtime and journal admission reject references to ordinary statements.

## S3d.4: Norm institutionalization cases

The norm_institutionalization_changes selector preserves the source norm,
actual motion, decision, adoption and subsequent linked activity observations.
Its baseline precedes the referenced norm root. The existing constitution
fixture exercises rejection of an alternative, adoption of a received norm,
subsequent member behavior, realized activity and cooperation under the
adopted constitution, forwarded provenance, replacement by an independent
amendment, historical replay and independent forks. Invalid ordinary
speech references fail at runtime and journal admission.

## S3d.5: Cross-organization norm evolution cases

The norm_organization_diffusion_changes selector anchors the existing case
before the original observed norm proposal. A deterministic four-organization
fixture exercises exact cross-organization forwarding, separate adoption and
rejection of one norm, adoption of an explicit alternative, replacement by
an independent constitution, exposure by joining with a prior receipt, and
a dual member's subsequent actual delivery. Historical receipt context is
retained when the person leaves. Quiet rounds, exact replay, historical
selection and independent experiment prefixes are checked. The workbench
exposes exposure and independent governing authority separately.

## S3d.6: Norm persistence interval cases

Use `norm_sequence` with an explicit baseline and at least two subsequent
committed rounds. The index identifies a norm_proposal or norm_alternative
in sorted information record ID order at the end tick. The existing
case/fork contract and CLI/live endpoint are reused. The workbench shows
reception and latest expression buckets, new communication and actual
authority separately. The evidence case retains exact start/end anchors,
clipped authority intervals and every quiet frame. Extend the constitution
fixture to distinguish repeated endorsement, subsequent disagreement by
all prior endorsers, continued formal authority and activity under that
constitution, and eventual independent replacement. Validate historical
selection, baseline clipping, exact fork and invalid norm index.

## S3e.1: Cross-layer evolution cases

Select cross_layer_evolution through the ordinary anchored case selector.
The baseline precedes the observed change, or the exact linked execution
or norm proposal if present. Its transition_indices refer to arrays in
the case's after frame. The existing constitution fixture links actual
behavior change and cooperation under a norm-derived constitution. The
four-organization fixture links a specific new personal cooperation tie
to a merge of organization cooperation components, excluding an unrelated
same-tick behavior change. Structural-only changes do not qualify for
this selector. Historical replay and workbench integration reuse existing
mechanisms. No ranking, prediction, or inferred causal attribution.

## S3e.2: Cross-layer sequence cases

Use `cross_layer_sequence` with an explicit baseline and an end tick.
Index selects a seed in chronological frame/transition order strictly
inside the interval. The selected seed must have a subsequent committed
observation. Every step includes the focus relationship, endpoint state,
actual affiliations, seed organization and authority context, and indices
into that step's canonical transition arrays. Other incident relationship
indices reference the ordinary relationship_changes array separately.
The existing organization structure fixture exercises merge, split,
new partners, later restoration/removal of the focus tie and endpoint-only
behavior change. The constitution fixture retains the actual execution's
next-round feedback and later authority replacement. Workbench and CLI
use the existing anchored case interface. The sequence describes ordered
observations, not an identified causal feedback mechanism.

## S3e.3: Macro structure interval cases

Select `structure_sequence` with a baseline and an end tick. Index selects
an observed nonempty structural transition strictly inside the interval,
in chronological order (personal cooperation circles, then organization
structure transitions at each tick). Follow the exact canonical overlap
through formation, stability, merging, splitting, reorganization, rewiring,
turnover and disappearance. The seed context is retrospective; prior frames
do not claim the later structure already exists. After disappearance retain
historical participants' observations, without automatically attaching any
reappearance. Member changes are contextual, not attributed effects. Extend
the existing circle and four-organization fixtures to verify stability,
branching, turnover, complete disappearance, independent reappearance,
post-disappearance member changes, exact historical selection and fork.

## S3e.4: Environment interval cases

Select `environment_sequence` with a baseline and end tick. Index selects
an external institution in sorted order among actual environmental limit
records in the selected interval. The case retains exact limits, offer and
participation evidence, other opportunities, and indices into canonical
social transitions. Extend the existing reactive environment fixture with
a member-funded activity during external closure, and a population-only
boundary without a new environmental decision. Verify actual funding,
attendance, persistent social relationships, historical selection and
independent replay prefixes. Reuse the existing workbench and CLI.

## S3e.5: Constraint episode evidence in environment cases

The existing environment_sequence case now includes constraint_episodes.
Each episode records the prior explicit limit record, the contraction,
fixed pre-contraction cohort, original ties, baseline organizations,
first observed restoration of both ceilings (or null), and ordered
subsequent observations. The main interval still retains all frames,
including any gap between explicit environmental observations. A new
contraction after restoration starts a new episode. The evidence separates
restored ceilings from reorganization, restored baseline ties, and
unobservable ties caused by population departure. The reactive fixture
checks persistent cooperation during an unclosed contraction; a second
realized scenario checks different partners after restoration, subsequent
return of a baseline tie, population boundary and organization dissolution.
Historical selection and exact fork use the existing contract, v18.

## S3e.6: Scenario divergence evidence

The existing scenario execution/replay comparison now contains divergence:
shared_prefix identities, first_observed_differences by pair/domain,
and aligned pair observations with branch-local references. Pair values
are ordered by the requested scenario order, never ranked. Organization
member references carry run scope for non-inherited actors. Compare exact
shared-root expressions, not inferred equivalence of branch-local norms.
The workbench exposes the aligned differences and separate local identities
at the selected tick. Extend the existing resource-divergence acceptance
and add a shared-prefix experiment with an inherited organization dissolved
in only one run, different positions toward an inherited norm, and matching
branch-local IDs with different content. Verify independent journal replay.

## S3f.1: Observe first, select later

The open workspace configuration and seeded reactive CI experiment specify
initial conditions and local policies, not the expected network or
phenomenon. After execution, use the existing unranked phenomenon catalog
and anchored case selection on the actual journal. The CI artifact contains
observations, catalog and an example observed case if one exists; it does
not make any particular emergence a passing criterion. Actual local LLM
experiments remain distinct from this deterministic validation fixture.

## S3f.2: Observed membership/cooperation divergence study

The realized S3f.1 run [CI #219](https://github.com/qigao/SocioLab/actions/runs/46616255225)
(HEAD `94e9267e`, [artifact 15470397568](https://github.com/qigao/SocioLab/actions/runs/46616255225/artifacts/15470397568))
is a seeded reactive simulation, not actual LLM inference. The retained
journal hash is `sha256:7803ab7f1e05057edd3c2c22fda1bf77220dff4048ab5a6ffbf529e8e1a772c0`.
The six-person society reached four cooperation ties, fifteen directed
trust ties and two formed organizations at T16. These are observations,
not success criteria.

The selected case is T9, `cross_layer_evolution`, index 0, anchor
`sha256:b4b7868c611eec8749ea196d0dc74ede3a483a9243feb5393abaa5ea0e1279c3`.
The exact pre-case anchor (T8) is
`sha256:e95fbc8928f56e5fd59a71c1a3e758d80070bfc06a4655a45a0c2deab6131f3e`.
At T8 A and C separately proposed groups inviting D (agent:8:30 and
agent:8:31). D accepted both at T9 (agent:9:16 and agent:9:17), while
withdrawing the A-D cooperation tie (agent:9:20). At T10 A-D membership
remained formed; at T11 A withdrew from the group (agent:11:38), dissolving
it, and A-D actual cooperation returned (agent:11:43). Membership and
personal cooperation do not require simultaneous evolution.

The follow-up study forks the actual pre-case prefix at T8. Two runs vary
only D's initial accept/reject decision for A's existing proposal, then
execute six rounds of independent state-reactive decisions. Both use
fixed external opportunity ceilings from T8 and identical per-role,
subject and tick random seeds, with no adaptive environment agent during
the fork. This is an explicit changed research condition, not a replay
of the parent's later environment or RNG state. No result topology,
organization count, or relative success is prescribed. The test verifies
exact inherited prefix, intervention delivery, aligned replay and
unchanged parent, rather than requiring any subsequent emergence.

The existing CI artifact retains consent-case.json, consent-study.json,
consent-comparison.json/html, branch journals and consent-manifest.json.
The existing `society compare` command replays the retained branches.
No new runtime, observer schema, model evaluation, or storage is introduced.

## S3f.3: Observed governance and personal network divergence

The completed [CI #221](https://github.com/qigao/SocioLab/actions/runs/46617358616)
(HEAD `d50b6cfe`, [artifact 15470203585](https://github.com/qigao/SocioLab/actions/runs/46617358616/artifacts/15470203585))
contains both actual simulated branch journals and the v12 comparison.
Its comparison hash is `sha256:da776a6b94795c239ef3497959827499baf01e6c629c72971110e06031dbfaa7`.
This is one paired seeded simulation, not LLM inference or an empirical
causal finding. Both branches have fixed external opportunity ceilings.

The complete cooperation edge sets match at every observed tick, T8–T14.
A-D cooperation disappears at T9 in both, while the inherited A-D group
(agent:8:30) forms only in the accept branch. At T10 both networks acquire
B-E cooperation. They retain A-C, B-D, B-E and C-D through T14. The
accept branch has D simultaneously affiliated with the A-D and C-D groups;
the actual shared-membership projection retains their connecting edge from
T9 through T14. The reject branch never has that projection. The existing
v12 comparison shows organizational differences from elapsed 1 and personal
relationship differences only at elapsed 6: directed trust A→C appears
with strength 2 in reject at T14 (agent:14:22), absent in accept. The
compared personal state and inherited norm positions do not diverge.

Governance paths, grounded in run-scoped event records:

- Reject: C proposes a member activity in the C-D group (agent:10:27).
  C and D approve at T11 (agent:11:18, agent:11:19), each pledging one
  unit. At T12 the motion executes (agent:12:26; opportunity
  agent:12:19), but no member attends. Two units remain available.
- Accept: D proposes a member activity in the A-D group (agent:12:27).
  A and D approve at T13 (agent:13:12, agent:13:13), each pledging one
  unit. At T14 the motion executes (agent:14:18; opportunity
  agent:14:11); A attends, D does not, one unit is spent and one remains.
- In both branches E leaves the B-E organization at T12, dissolving it.
  Its personal cooperation tie remains. This is another observed
  distinction between membership, governance and interpersonal relations.

These paths motivate comparing the existing organization structure layers
and realized execution outcomes explicitly, rather than judging the
branches by cooperation counts or adding a performance score. The v13
comparison projects each existing layer onto inherited formed organizations
(retaining connectivity through other formed organizations), and compares
realized activity outcome observations associated with inherited groups.
Branch-local executions retain exact transition indices and authority IDs;
new motion or activity IDs are not matched across branches. No next-round
feedback is counted as another execution. The underlying decisions,
observation state and experiment execution are unchanged. Replay the
original journals with the current comparison implementation to obtain
v13; the v12 source artifact and its hash remain historical evidence.

## S3f.4: Study of dual membership and competing organizational commitments

Source: [CI #223](https://github.com/qigao/SocioLab/actions/runs/46618328029),
HEAD `423e3c99fdb1a5b0883a69d69c7e68045ddd0200`,
[artifact 15472135539](https://github.com/qigao/SocioLab/actions/runs/46618328029/artifacts/15472135539).
The v13 consent comparison hash is
`sha256:f9e570ad96755b3bb42621d5b740c4a3112648b6c7bd29c47ef244a8c0166ae0`.
In the actual accepted branch, D belongs to A-D (agent:8:30) and C-D
(agent:8:31) from T9 through T14. D proposes a two-unit A-D activity at
T12 (agent:12:27). At T13 A and D each pledge one unit
(agent:13:12 and agent:13:13). Execution at T14 (agent:14:18) is held,
only A attends, and the activity spends one unit. The A-D cooperation
edge is still absent. The C-D treasury remains zero. These observations
show that membership, proposal, contribution, participation and personal
cooperation need not coincide. They do not establish an empirical
causal effect of multiple membership.

The next study selects the pair through the existing organization_sequence
case (T11–T14), starting from the retained accepted-branch journal
`sha256:a7cf314a40ea6a99078ef090c4c69cde3c43fcae570cad288abf447660f569e2`.
Its actual T11 prefix anchor is
`sha256:5f318812a5405e6128538826ddae7b79fb31a354866b5ae31a2f9a51f90771e0`.
Both follow-ups start there. D submits the same activity terms at T12,
but one branch targets A-D and the other targets C-D. Subsequent votes,
attendance, spending, relationships and membership are chosen by reactive
agents, not prescribed. Fixed external ceilings and matched role/subject/tick
random seeds reuse the earlier consent experiment policy. No additional
organization advisor, adaptive environment or forced inter-organizational
agreement is introduced. The study observes actual votes, resources,
executions, shared membership, pair context and personal relations.
Pledges and treasury accounting are the existing fictional mechanisms,
not a model of bounded personal wealth.

The test verifies exact nested fork provenance, the selected proposal,
source isolation and aligned replay. Outcomes after the proposal are
not asserted to take a particular shape. Artifacts include membership-case,
-study, -comparison (JSON and HTML), and -manifest JSON, plus the two
branch journals. Use the retained workspace-consent-accept.json as the
parent for the existing society compare command. The experiment remains
a seeded simulation rather than actual LLM inference.

## S3f.5: Observed commitments and resource allocation

[CI #225](https://github.com/qigao/SocioLab/actions/runs/46619667524) passed at
HEAD `56f645248cdcec08385593076e3c8b31712f7a29`; retained
[artifact 15472506665](https://github.com/qigao/SocioLab/actions/runs/46619667524/artifacts/15472506665).
Historical comparison hash:
`sha256:cb9e33881e86d351c4cdaa188e07ecb84c2b276d5ccab074966002a6140b7d7b`.
Both branches retained D's memberships in agent:8:30 and agent:8:31 and
cooperation with B and C throughout T11–T16. The T12 activity proposal
(agent:12:27, branch-local) received two units at T13 in each branch;
D's one-unit vote is agent:13:13 in AD and agent:13:14 in CD.
At T14 the AD execution held with A attending and spent one unit; the CD
execution was cancelled with no attendees and spent zero. At T16 AD had
three units remaining in agent:8:30 (two reserved), zero in agent:8:31;
CD had two units reserved in agent:8:30 and two available in agent:8:31.
CD also acquired A→C trust of strength 2 at T14, unlike AD. Neither
branch established agreements, alliances or interorganization resource
transfers. These are realized simulated observations, not a wealth model,
causal estimate, or ranking.

Extend the existing organization_sequence case (v19) with per-group
canonical treasury states, changes in motion status, actual new ballots,
and credits only when the committed motion's credited_units increases.
Individual pledges and credited contributions remain distinct. Activity
feedback now includes both individual and joint organization executions,
with the existing phase and exact authority/record IDs; follow-up is not
another execution. The workbench uses the same historical pair selection.
Validate against the actual nested experiment branches, preserving the
original simulated decision policies. No additional state owner or
resource model is introduced.

## S3f.6: From shared membership to organizational negotiation

Source: [CI #227](https://github.com/qigao/SocioLab/actions/runs/46621022840),
HEAD `55a90e889ce113352963806f9ee33996b957b237`,
[artifact 15473825139](https://github.com/qigao/SocioLab/actions/runs/46621022840/artifacts/15473825139).
The v19 membership experiment retains the comparison hash
`sha256:8bbbd74092bce0e3ed7abe881c10c1467b3135953a3c5b7b93e269276cee41d3`.
In the CD branch, the T14 activity was cancelled; C-D retains two available
units at T15. A-D has zero available units and a pending activity motion
(agent:15:28). D belongs to both groups, but neither has made a formal
agreement. At T16 C expresses disagreement (agent:16:21) with the same
shared-resource norm root agent:10:23 previously endorsed at T15
(agent:15:26). Use this observed information_stance_changes case to anchor
the exact T15 fork, not as evidence that the expression causes funding.
The source journal is
`sha256:720c034691a23c415e46b5199623fc09ad4705571b22088e0908c6d7e6e76d60`,
and its T15 prefix anchor is
`sha256:6ef333572ff6fdbf733b0b1820a5ca62425343f9ab48cd6b88b5a82ce37f0ac5`.

Two independent seven-round continuations change only D's first motion:
one offers one unit from C-D to A-D, the other abstains. Both use the
existing matched role/subject/tick reactive policies and fixed external
ceilings. Agreement ballots carry zero resource pledges, with independent
approve/reject decisions. A's receiving-side policy can propose acceptance
of an actual positive offer when its group is eligible and it has not chosen
another motion. No acceptance, transfer, cooperation edge or eventual
outcome is imposed. A shared member cannot enact a bilateral agreement
without both groups' independent authorizations. The existing resolver
handles concurrent motions, rejection, membership/authority loss and
actual resource sufficiency. The fixture verifies exact nested prefix,
initial proposal intervention, recorded votes, conservation, any settled
transfer's bilateral evidence, and independent replay. Retain case, study,
comparison and manifest plus journals under negotiation-* in the existing
artifact. The parent for replay is workspace-dual-membership-CD.json.
This remains a seeded simulation and local policy experiment, not an LLM
run, a bounded personal-wealth model or a causal finding.

## S3f.7: Observed agreement lifecycle and post-dissolution society

Source: [CI #229](https://github.com/qigao/SocioLab/actions/runs/46623429301),
HEAD `2796eed3a9c563b4f52aa20b69be0c43e59e9036`,
[artifact 15473622795](https://github.com/qigao/SocioLab/actions/runs/46623429301/artifacts/15473622795).
The historical comparison hash is
`sha256:ed261c1420b4bc0f9de13dfdf820ecce238ac56aa168510a4e3e65ef9246c5ff`.
In the offer branch, D's C-D to A-D motion agent:16:25 is ratified by C
and D at T17 (agent:17:28, agent:17:29). A's acceptance motion
agent:18:25 is ratified by A and D at T19 (agent:19:26, agent:19:28).
One unit actually transfers at T19. The C-D organization dissolves at T21,
terminating the agreement, and A-D dissolves at T22; the settled transfer
is retained. At T19 D loses both cooperation ties (B and C), at T21 D
cooperates with F, and at T22 D has no positive cooperation tie. Directed
trust to C persists. The retain branch exhibits the same listed D
cooperation/membership course without a formal agreement or transfer.
Both organizations end with frozen balances, three each in the offer
branch versus two and four in retain. These are simulated observations;
no causal claim that the agreement produced dissolution or personal ties.

Extend the existing organization_sequence case (v20), not a separate
agreement analysis engine. Each step retains exact bilateral agreement
rows regardless of active status, changes with transfer deltas (settlement
counted once), governance motion terms linking acceptance to the offer,
and actual incident relationships of all participants observed in the
selected organizations since the baseline. Former active members are
explicitly distinguished from current members; their later personal
state and ties remain observable after dissolution. This is historical
context, not a continuing membership or causal path. Baseline has no
new change events. The same workbench displays these records. Validate
against the realized negotiation and existing bilateral acceptance,
termination, unfunded, rejection and membership-cancellation fixture.
No new state owner, persistence, model evaluation or resource mechanism.

## S3f.8: Social reconstruction after organizational dissolution

Source: [CI #231](https://github.com/qigao/SocioLab/actions/runs/46624887637)
at HEAD `2a84d82829b8c1fd2c7346dce22b825cc3b57ccb`. The actual offer
branch journal ends at T22 with hash
`sha256:a3eae80292d292833d0ce41c3d7bc04fd6c9346b0455f3d4707cffcf3b69ecbf`.
At T21 C-D is dissolved, the agreement has terminated, and A-D is still
formed; D cooperates with F. At T22 A-D has dissolved, both treasuries
are frozen, and D has no cooperation edges. Directed trust D to C remains
at strength 2 (evidence agent:15:30), and C to D remains at strength 2
(evidence agent:17:31).

Select the actual T22 organization_status transition through the existing
organization_changes case. Both independent continuations start at the
exact T21 prefix
`sha256:96b3c403006db93bdf858ce1cb4b15368fd3ee3cae87944ce8dae02944851e94`.
They reexecute T22 with the same negotiation/reactive policies rather than
inheriting the parent's future records. Check the realized starting
organization, treasury and personal relation/trust state against the
source. At T23 only D's existing declared trust toward C is varied:
retain it by making no update, or withdraw it with strength zero.
The existing trust contract permits updating one's previously declared
trust without a new shared activity. All subsequent behavior, cooperation,
membership, organizational proposals and norm expressions are reactive,
with the earlier fixed external ceilings and matched per-role, subject
and tick seeds. Both branches execute eight rounds through T29.

Retain incident personal relations for the historical A/C/D cohort, old
organizations and newly proposed organizations with their own IDs,
actual formation and membership transitions, and observed information
and norm changes with exact frame anchors. Do not infer an organizational
successor from roster overlap, count new organizations as recovery of
dissolved ones, prescribe a reconstructed network, or evaluate policies.
The existing comparison, CLI, replay and HTML remain the primary
observation contracts. Keep the reconstruction case, study, comparison,
HTML, manifest and branch journals in the existing artifact directory.
The parent for replay is workspace-negotiation-offer.json. This is one
seeded simulated experiment, not actual LLM inference or a causal finding.
No production engine, persistence, observer schema or CI workflow changes.

## S3f.9: Observed reconstruction and norm exposure through membership

Source: [CI #233](https://github.com/qigao/SocioLab/actions/runs/46627341560)
at HEAD `3375572f356f13e48c352397c1a3c5f2555285b4`,
[artifact 15476370371](https://github.com/qigao/SocioLab/actions/runs/46627341560/artifacts/15476370371).
Historical comparison hash:
`sha256:27185fb14b3333b3a1e1c5d254a2a735e2010468629e4bdcd5afba2cff2e1353`.
Both seeded branches reproduce the dissolution at T22. D's directed trust
toward C is 2 versus 0 at T23, but both have strength 1 from T24 through
T29. The incident cooperation edges of the A/C/D cohort match throughout:
A-C and C-E at T22, only C-E at T23–T28, none at T29. Their declared
behavior levels match; A and D decline to zero, C remains at four.
The reactive provider uses current neighbors and contacts for choices;
it does not use the numeric trust level to choose cooperation or group
proposals. This experiment therefore does not establish that trust has
no social effect, nor demonstrate empirical or LLM behavior.

E's earlier proposal agent:21:27 forms a B-E group at T22 in both runs
while A-D dissolves. Later C proposes agent:28:21 at T28 and E accepts
at T29 (agent:29:22 in each run). C-E membership forms while its personal
cooperation edge is withdrawn. The new organization is a distinct
branch-local identity, not a successor of A-D or C-D. At formation C
carries observed receipts for A's norm root agent:10:23 (T10) and D's
root agent:18:22 (T18), from their prior affiliations. The canonical
norm diffusion transitions identify membership exposure; no observed
constitutional authority establishes either norm as the new group's
rule. The two branches share the listed observations but have distinct
journals and anchors; equal generated IDs after a fork do not establish
shared identity. Retain the source artifact unchanged.

Extend the existing organization_sequence selection (case v21) with
other_member_affiliations, other_member_membership_changes,
other_member_formation_refs and other_member_norm_exposures. Track only
the historical cohort accumulated through the selected original pair;
do not absorb every new co-member, infer succession or attribute
authority from a previous receipt. Include actual other memberships
even if present before the selected pair dissolves; retain canonical
formation/diffusion transition indices and prior receipt evidence.
Baseline has no new transition evidence. Migrate the existing HTML
organization timeline. Validate against the actual T15–T29 interval
of both reconstruction journals, including the observed C-E formation
and both carried receipts. No new observation state, execution policy,
storage, model evaluation, dependency or CI workflow.

## S3f.10: Transmission and independent deliberation of a carried norm

Source: [CI #235](https://github.com/qigao/SocioLab/actions/runs/46629559397)
at HEAD `d513038b00afc7cfa3410649cec98d2f7f58ffe4`,
[artifact 15476843722](https://github.com/qigao/SocioLab/actions/runs/46629559397/artifacts/15476843722).
The retained reconstruction-retain journal ends at T29 with hash
`sha256:ed4fdd5d7f440653de4ca073bdaeabeeabbeae21ce915d2bd3e334464d060e01`.
C proposes agent:28:21 at T28; E accepts at T29 (agent:29:22).
At formation C has received D's norm root agent:18:22 at T18 and
expresses uncertainty at T29. E has no observed receipt of that root.
The canonical member exposure is not a delivery to E or an authorized
constitutional rule. Earlier delivered C-to-E norm proposals (agent:2:23
and agent:3:19) also establish prior contact independently of the lost
cooperation edge.

Select the realized organization_formations case. Its existing contract
includes the proposal and consent, so both follow-ups start at T27:
`sha256:00c6b81d85583c6ddfd81d5e522e15acb74d0de3610ba1ad205e98b95c28e93b`.
Reexecute T28/T29 using the same local reactive policies, without
inheriting later records. Verify the common formation and actual
receipt boundary. At T30 C either forwards the exact previously received
root agent:18:22 to E or sends no message; the intervention replaces C's
ordinary message choice for that round in both branches. Both retain
the same fixed external ceilings and matched role/subject/tick seeds.
After T30 E can propose a constitution referencing an actual received
forward when eligible, if its ordinary policy has not chosen a competing
motion and it has not proposed a constitution in that group. Its
proposal is a study-specific local decision policy, not automatic
institutionalization. Votes use the existing independent approve/reject
draws with zero resource pledges for constitutional motions. No
adoption, support, further expression, activity, relationship or
membership outcome is required. Both independent branches run through
T35. The charter is a fictional study proposal, not a recovered rule
from a dissolved organization.

Use the existing norm_sequence and aligned scenario observations for
the actual receipt chain, expressed positions, membership, motion,
vote and governing authority evidence, including dissolution or authority
replacement if observed. Retain norm-transfer case, study, comparison
(JSON and HTML), manifest and branch journals in the existing artifact.
Replay parent: workspace-reconstruction-retain.json. New record IDs
remain branch-local. Verify exact prefix, delivery intervention, parent
isolation, authority provenance and independent replay. This is a
seeded local policy simulation, not actual LLM inference or empirical
causal evidence. No production engine, observer schema, persistence,
model evaluation, dependency or CI workflow changes.

## S3f.11: Independent authorization and subsequent social evolution

Source: [CI #237](https://github.com/qigao/SocioLab/actions/runs/46630910046)
at HEAD `4a9d66c9d6bfc84e3252f2b7d7fe785a1e315bee`,
[artifact 15478143109](https://github.com/qigao/SocioLab/actions/runs/46630910046/artifacts/15478143109).
Historical comparison hash:
`sha256:129b11922b3b006f3dbc0de88556f6e5c1dd1b87e6d3c7153d08295b09beb34d`.
In the forward branch, C delivers D's T18 norm to E at T30
(agent:30:16). E has a receipt but no observed expressed stance through
T35; C remains uncertain. Both branches ratify a member activity at T31
and execute it at T32. E proposes a norm-linked constitution at T33
(agent:33:25), referencing the exact forward. C votes approve at T34
(agent:34:27), E votes reject (agent:34:28). No governing interval
begins, and the founding constitution remains in force. In the silent
branch no linked proposal occurs. A separate activity proposed at T34
is rejected at T35. C and E remain members in both runs, without
a C-E cooperation edge. At T35 C-F cooperation appears in both.
The seeded policy does not establish a motive for E's change in
position; it samples votes independently of initiating a proposal.

Select the existing norm_sequence from T33 to T35 in the actual
forward-branch journal
`sha256:a41f61d5395a95bb42f2f2b149b15250508145df2cd4fe6b68185a5ddc237f36`.
Fork the exact T33 prefix
`sha256:2a73b8865dfe1bf953bf9c82deebf1c120e4203db5a68b49a6959245a0156de8`.
Both continuations inherit the pending motion and receipt chain. At
T34 vary only E's vote on that motion, approve versus reject. C's
vote and all subsequent choices use the same local reactive policy,
fixed external ceilings and matched seeds. The existing resolver
determines ratification, continuing authority, and subsequent actions.
Run through T41, retaining actual governing intervals, expressions,
membership, personal states and relations. For activities, trace the
execution authority back to its own motion's constitution_record_id;
do not treat unrelated activity or next-round feedback as a new
execution under the selected constitution. Check the existing norm
observer's exact links against canonical activity feedback.

Retain norm-authorization case, study, comparison JSON/HTML, manifest
and branch journals in the existing artifact workflow. Replay parent:
workspace-norm-transfer-forward.json. Verify exact prefix, isolated
parent, intervention vote, actual authority provenance and replay.
No required downstream topology, behavior, expression or execution
outcome. The local seeded policies do not interpret the new charter's
natural language; a ratified charter is not proof of compliance or
causal effect. This is not actual LLM inference or empirical evidence.
No production engine, observer schema, storage, model evaluation,
dependency or CI workflow changes.

## S3f.12: Current charter as a voluntary decision context

Source: [CI #239](https://github.com/qigao/SocioLab/actions/runs/46632758084)
at HEAD `794c754272fd3d6a5e3d7f74e7a05a33b535fe52`,
[artifact 15478414482](https://github.com/qigao/SocioLab/actions/runs/46632758084/artifacts/15478414482).
The historical comparison hash is
`sha256:fffc3605acf9e26150a86eb249b615a91d22203b20560ebb8dbf41684ce8ea3a`.
E's approval results in adoption of agent:33:25 at T34; rejection
retains the founding charter. Both C/E behavior and incident
cooperation trajectories match through T41. Both propose a member
activity at T40 (by C) and approve it at T41; the actual execution
is outside the observed interval. The approving branch's activity
motion references the adopted constitution; the rejecting branch's
references the founding one. Neither has a new observed norm
expression or executed activity under the selected constitution
by T41. These are observations, not a finding that institutions
are ineffective. The earlier policy does not interpret charter text.

The existing personal_collectives perception already exposes the
current committed charter, constitution record, motion history,
strategy and actual opportunities to members. The local LLM prompt
now explicitly distinguishes current commitments from pending and
historical information and asks agents to consider them in autonomous
decisions. It does not compel adherence, attendance or cooperation.
No new perception contract or production decision mechanism is needed.

Select the T33–T35 norm interval of the actual approval journal
`sha256:39cc83d4c7cd03b41783c32de039bda5d3b242a4316938ebf28f1cf35c5b91fc`.
Both follow-ups fork the exact T33 prefix
`sha256:164be49b896aa63d9804ed3b2607371f0aebd0f277ec5940b149bc9c1ca6b9e0`.
Change only E's T34 vote, with the same explicit charter-sensitive
local policy for C and E in both branches. When the current charter
expressly calls for discussion of resources, independently selected
activity motions in that group use a resource-sharing discussion
purpose instead of generic member work. Capacity, resources and
votes are unchanged by this rule. If an actual invited discussion
is offered, the local policy focuses on it but can still decline.
No activity or cooperation is created by a charter alone. This
narrow study interpretation is not a general natural-language
interpreter. All other decisions reuse the earlier local policies,
matched seeds and fixed external ceilings.

Execute through T43, including the previously observed T40/T41
proposal and approval window and later actual execution if it
occurs. The study retains the exact prior committed charter seen
by each member, decisions, actual motion/authority and attendance
evidence, member behavior and relations, and governing intervals.
Check perceived charter against the prior journal frame and
decision against the existing round audit. Verify exact fork,
independent vote, replay and parent isolation; no required
adoption, activity attendance or social trajectory. Retain
charter-feedback case, study, comparison JSON/HTML, manifest and
branch journals. Replay parent: workspace-norm-authorization-approve.json.
No new storage, state owner, observer schema, model evaluation,
dependencies or CI workflow. Actual LLM inference and browser
execution remain distinct from the seeded validation.

## S3f.13: Conduct feedback, alternative norms and independent revision

Source: [CI #241](https://github.com/qigao/SocioLab/actions/runs/46636792532)
at HEAD `cd279fe98377433a7fa1d147e4a6b54c258c1992`,
[artifact 15482925559](https://github.com/qigao/SocioLab/actions/runs/46636792532/artifacts/15482925559).
Historical comparison hash:
`sha256:7e475f0664eecc488768fe54b0c35e7714db4cdff379b539d4d5ff55c9fa62f3`.
Both branches approve an activity at T41. In the charter-sensitive
approval branch C and E attend the resource-sharing discussion at T42;
two resource units are spent. In the rejection branch C alone attends
ordinary member work, spending one unit. Neither activity yields
realized cooperation actions, and neither creates a C-E cooperation
edge. The actual authority in the first branch is the adopted
constitution agent:33:25, and in the second the founding constitution.
The seeded preference explicitly changes the purpose and invitation
focus, so these observations do not establish a general causal effect
of charter language or actual LLM behavior.

Select the actual organization_activity_feedback execution at T42 from
the approval journal
`sha256:b9472527cd95f75b9eef0c2e412cc783779f100e9bf60d4877b241342dac95d9`.
Its exact T41 prefix is
`sha256:bf168e55432d6a1f05a23a544b333829bd9866f17fce8974600e97b3610103c6`.
The execution anchor is
`sha256:ceb2fcebd1cc71e37feced4d259625c8372f75c290b71e399eeacf86ecc72b2c`.
Both continuations reexecute the already authorized activity with the
same charter-aware policies, without inheriting future records.

At T43 E either communicates a new alternative norm to C, referencing
the earlier exact received forward of D's norm, or sends no message.
The selected conduct context motivates this researcher-defined
intervention; it does not prove that attendance causes an alternative.
The alternative permits independent resource work and voluntary meetings.
In both runs C may propose a constitution referencing the actual
received alternative when eligible and without a competing chosen motion.
Independent votes remain reactive, constitutional votes pledge zero
resources, and no revision, attendance, relationship or membership
outcome is imposed. Run through T49 with matched seeds and fixed ceilings.

Observe the distinct original and alternative norm roots, exact receipt
and constitutional authority, actual activity evidence, member state
and relations. Preserve authority intervals, including replacement or
dissolution if observed. Verify source isolation, exact prefix, replayed
activity, delivered intervention, vote/authority provenance and independent
replay. Retain conduct-revision case, study, comparison JSON/HTML,
manifest and branch journals. Replay parent: workspace-charter-feedback-approve.json.
No production engine, schema, storage, dependency, evaluation model or
CI workflow changes. This remains a seeded study-specific policy, not
actual LLM inference or empirical evidence.

## S3f.14: Linked norm trajectories, authority replacement and dissolution

Source: [CI #243](https://github.com/qigao/SocioLab/actions/runs/46638241024)
at HEAD `d50e37895dbb7941d64c51507f61c93494767bc5`,
[artifact 15485015051](https://github.com/qigao/SocioLab/actions/runs/46638241024/artifacts/15485015051).
Historical comparison hash:
`sha256:a0523b532f3ca12c1c8836cdd8b7754e6246388f95e079bb1ddb6781ab592ed1`.
In the alternative branch E's T43 message agent:43:34 explicitly
references the earlier received norm. C proposes agent:44:23 at T44;
both members approve at T45 (agent:45:34, agent:45:36), replacing
agent:33:25. The original root remains observable, and neither
root's adoption implies expressed unanimity. The alternative is
governing at T45 and T46. Both branches initiate an activity at T46
which is cancelled on membership loss and C-E dissolution at T47
despite affirmative votes. At T49 C-D and E-F personal cooperation
remain, but C-E has not returned. The linked norms remain observable
in the society after the organization disappears; neither is still
governing in that organization. Both branches have the same listed
C/E behavior and incident cooperation trajectories despite differing
institutional histories. This is a seeded study with explicit local
policies, not a causal estimate of institutional replacement or an
empirical/LLM observation.

Extend the existing norm_sequence (case v22) with per-frame
linked_norm_pairs. Only directly and explicitly linked originals and
alternatives qualify. Reuse canonical norm_alternatives positions
and support groups, exact state/transition indices, and the actual
institutionalization rows for both roots (including pending, rejected,
replaced and dissolved authority). Select either root to observe the
same pair. Do not infer opposition or endorsement from proposal
authorship, silence or constitutional ratification. Keep the
existing selected-root authority intervals; when authority ends
because the organization dissolves, replacement_constitution_record_id
is null, not the retained historical charter ID. The original
constitution remains visible in the committed group history.

Migrate the existing HTML norm sequence to show explicit paired
positions and authority states. Validate against both actual
T41–T49 revision journals, including the T45 handoff, T47 dissolution,
and T49 persistent personal norm context. Preserve historical CI #243
artifacts and hashes; the case schema is migrated, not a parallel API.
No new policy, storage, state owner, model evaluation, dependency or CI
workflow.

## S3f.15: Post-dissolution transmission through overlapping affiliations

Source: [CI #245](https://github.com/qigao/SocioLab/actions/runs/46640024385)
at HEAD `0aef5ab9f31fd2a71018b1d929cf3f0f796f5312`,
[artifact 15486022034](https://github.com/qigao/SocioLab/actions/runs/46640024385/artifacts/15486022034).
The v22 revision comparison hash is
`sha256:3f65ae68168ae20d0fd0cb02fba8dd6f45d019bb947a640df4e14ac3416066f1`.
In the alternative branch, the C-E organization dissolves at T47.
The alternative root agent:43:34 remains received by C, and its
observed stance is uncertain at T49. C is still affiliated with
A-C (agent:40:29) and C-F (agent:39:21); E is affiliated with
B-E (agent:39:20). A and F have no observed receipt of the alternative.
Overlapping membership therefore establishes a possible communication
context, not delivery, consent, or a transfer of authority. C-D and
E-F personal cooperation and C-E directed trust remain at T49.
Neither constitution of the dissolved C-E group is governing.

Select C's observed T49 alternative-norm stance change from the
actual alternative branch journal
`sha256:48404a542cb40a86267e4634be75985ad260afe6be5ec0ce1a69abf5a556e9bb`.
Both continuations fork the exact T48 prefix
`sha256:49e3ab0b7c5967eaed9589bfb4df9ca825d9673981dd17baaf4f42ba4a982242`
and replay T49. At T50 C either forwards the exact earlier received
alternative to A or sends no message. Prior contact between A and C
is independent of their current cooperation edge. The earlier
norm agent:10:23 was delivered from A to C. Both runs reuse the
same local policies, fixed external ceilings and matched seeds.
If A actually receives the forward, A may propose a linked charter
in the distinct A-C organization when eligible and without a
competing chosen motion. Its activity approval rule is unchanged.
Independent constitutional votes, voluntary participation and the
existing resolver determine subsequent outcomes. No old organizational
authority or resources transfer by forwarding. No adoption, continued
membership, support, or cooperation outcome is prescribed.

Run through T56. Observe exact relay and receipt, linked norm
positions, actual organization scopes and authority, member activity
and personal relations. Verify exact inherited prefix, replayed
receipt context, delivered intervention, independent authorization
and parent isolation. A new charter requires its own organization
and receipt reference; the C-E authority remains terminated.
Retain post-dissolution-norm case, study, comparison JSON/HTML,
manifest and branch journals in the existing artifact workflow.
Replay parent: workspace-conduct-revision-alternative.json.
The CI log summarizes actual steps; detailed evidence remains in
the study artifact. This is a seeded local policy study, not an
empirical causal finding or actual LLM inference. No production
engine, observer schema, storage, evaluation model, dependency or
CI workflow changes.

## S3f.16: Norm reception across changing organization networks

Source: [CI #247](https://github.com/qigao/SocioLab/actions/runs/46641603598)
at HEAD `22492feb58e914c413e295bf3a1fc87845200932`,
[artifact 15486007786](https://github.com/qigao/SocioLab/actions/runs/46641603598/artifacts/15486007786).
Historical comparison hash:
`sha256:5761b9b45804dcda20258f2a15769e14e6e130d5a9d7d4f2da41a8d68cb97fac`.
In the forward branch C delivers alternative root agent:43:34 to A
at T50 (agent:50:23). A and C have both received it in A-C; the
silent branch retains only C's receipt. A does not propose a linked
constitution in the observed interval. Both branches authorize
ordinary member work at T50; at T51 no one attends and no resources
are spent. Both A-C organizations dissolve at T52 while a new activity
motion is cancelled on membership loss. C-E cooperation returns at
T50, but its former organization remains dissolved. By T56 A-E
and E-F cooperation exist and C has no positive cooperation edge.
A retains the receipt in the forward branch without an active
organization affiliation; C retains the receipt and affiliation
with C-F (agent:39:21). Neither branch has a governing interval for
the alternative within T48–T56. No new independent authorization
is observed, and no claim of a causal effect of transmission on
cooperation or dissolution is made.

Extend the existing norm_sequence (case v23) with
organization_diffusion, the selected root's canonical committed
diffusion state, and recipient_context, the actual active recipients'
personal state, affiliations and incident cooperation/trust evidence.
An absent diffusion row means no observed institutional context,
not absence of personal reception. A historical dissolved organization
retains its observed first affiliated delivery and motion history
without current member exposure or authority. Receipt is not stance,
and affiliation is not delivery. The recipient context uses active
receipts from the existing information profile, not the author as an
inferred recipient or an inferred inactive person's state. Keep
unchanged and quiet rounds; never duplicate transition evidence at
the baseline. No new derived-state owner or observer schema.

Migrate the existing HTML norm sequence, showing receipt IDs,
personal/affiliation context, actual incident ties, independent
organization scopes, first affiliated delivery and motion authority.
Validate against both realized T48–T56 diffusion journals, including
T50 reception and actual delivery, T52 dissolution, and T56
persistent individual receipt without organizational affiliation.
Preserve CI #247's historical artifacts. This is observed seeded
simulation, not actual LLM inference or empirical causal evidence.
No new production policy, storage, dependency, evaluation model or
CI workflow.

## S3f.17: Open longitudinal continuations without scheduled interventions

Source: [CI #249](https://github.com/qigao/SocioLab/actions/runs/46644012231)
at HEAD `7265936ac827f260caf3665d49c87def311c67da`,
[artifact 15486378711](https://github.com/qigao/SocioLab/actions/runs/46644012231/artifacts/15486378711).
Historical v23 comparison hash:
`sha256:83c6d1cc1784336360238004d2b4ffd94f3bf6279cad93eff421e8ddfb438a85`.
At T54–T56 in the actual forward branch A and C retain the alternative
norm receipt, A has no active affiliation, C remains in C-F, and E
has a new affiliation. A-E and E-F cooperate; C has no positive
cooperation edge. Both prior C-E and A-C organizations are dissolved.
The selected history is a starting condition, not a required future.

Select the existing T54–T56 norm sequence of the retained journal
`sha256:553d0ad3c022c9cf57feaa64ca62b1df38e54164447c4fa040105cb7de9ab673`.
Both continuations fork the exact T54 prefix
`sha256:3e47cac687bd43f294162fcc5db55d72c706c57d031199ad9130f8a468939b2b`.
They run sixteen rounds through T70 with independent seeds 27 and
71, the same local decision rules and earlier fixed external resource
ceilings. The existing scenario constructor accepts a seed, preserving
the exact previous seed string for historical fixture runs. No choice
is assigned to a named actor, organization, norm or target tick.
The earlier researcher-selected interventions are not used in either
new continuation.

The local seeded study policy reuses ordinary voluntary participation,
behavior, proposals, membership decisions, messages and votes. It
uses prior declared trust and cooperation neighbors as probabilities
for choosing eligible collaborators. Actual cooperation still requires
mutual choices and realized participation. A local agent can randomly
choose an exact previously received norm to relay to an eligible
peer, without repeating the same earlier forwarding reference/target.
A member may independently propose a constitution based on a received
norm when eligible and without a competing chosen motion. It retains
the existing activity rule and independent ballots, with zero pledges
for non-activity votes. These are explicit bounded simulation choices,
not learned preferences, general language interpretation or claims
about actual LLM behavior. No output trajectory, minimum emergence,
norm adoption, cooperation or organization count is an acceptance
condition. The two seeds are independent fictional continuations,
not an intervention-effect estimate or policy ranking.

Retain actual personal trajectories, incident network edges,
organization identities/memberships, carried receipt evolution,
norm authority, and anchored formation/relay/institutional transition
references. Use the existing comparison and replay HTML for complete
observation and historical case selection; the compact study summary
does not create a second state owner. Verify exact prefix and parent
isolation, committed round count and independent replay. Retain
autonomous-case, -study, -comparison (JSON/HTML), -manifest and
branch journals. Replay parent: workspace-post-dissolution-norm-forward.json.
No new production engine, observer schema, storage, evaluation model,
dependency or CI workflow. The external ceilings and fixed roster remain
study constraints; adaptive environment and population are not exercised
in these continuations. Actual LLM runs are a separate research condition.

## S3f.18: Researcher selection from open longitudinal observations

Source: [CI #251](https://github.com/qigao/SocioLab/actions/runs/46647504043)
at HEAD `430b07f1c82f0cb79aa0026b08bd631ee471ad16`,
[artifact 15488837164](https://github.com/qigao/SocioLab/actions/runs/46647504043/artifacts/15488837164).
Historical comparison hash:
`sha256:5631e8dbe02f84354a4061466a660ddd40f3455e4450a2924594f11f08cf58be`.
Both runs start with A-E and E-F cooperation and two formed organizations.
The following observations come from the actual committed T54–T70
trajectories, not scheduled interventions or expected outcomes.

Seed 27 (journal
`sha256:4484dbc5c4b698c675cbc1cc4cd77292d84e513bcea11a71b5e35be630de50b4`):
C forwards the carried alternative agent:43:34 to F at T60
(agent:60:24); A forwards its earlier receipt to B at T64
(agent:64:21). The latter chain is E→C→A→B, with the original
and intermediate records retained. C-F dissolves at T62; the new A-E
organization forms at T59 and dissolves at T64. E-F independently
adopts a different norm (agent:24:15) at T66 through motion agent:65:25,
then dissolves at T68. A-C cooperation returns at T66, and a distinct
A-C organization agent:68:21 forms at T69. At T70 there are five
cooperation edges, D-E and A-C organizations, 75 norm roots and four
observed recipients of the carried alternative. No authority for that
alternative has been established in this interval.

Seed 71 (journal
`sha256:1fb7fc0ae7e8b65b214932f3a181b35268a10815d5986fbf7200cf97fdabbcca`):
C-F's linked alternative proposal agent:57:28 is cancelled on
membership loss at T58. A-E forms at T58, adopts a different norm
(agent:48:35, motion agent:65:35) at T66 even as A-E cooperation
disappears, and dissolves at T68. The carried alternative's subsequent
motion agent:67:32 is cancelled on that dissolution. At T66 two
distinct organizations agent:65:32 and agent:65:33 form with the
same B/C roster; one dissolves at T68, while the other remains.
Their identical membership is not evidence of identical institutional
identity or an automatic merger. A-E cooperation returns at T69
after organizational dissolution. D-F forms at T68 and adopts norm
agent:61:19 at T70. At T70 there are three cooperation edges,
B-C and D-F organizations, 74 norm roots and two observed recipients
of the carried alternative.

The two histories are independent seeded simulations. Counts describe
observations, not scores, and neither seed is a superior policy.
The decisions remain based on narrow fixture preferences, not actual
LLM inference or empirical causal evidence.

Use existing case selection after execution to retain observed
multi-hop carried-norm relays, distinct same-roster organization
pairs with later asymmetric survival, and actual norm authority
intervals where they occur. Do not require any of these to emerge.
The existing autonomous-observed-cases.json artifact groups the
ordinary case objects by their actual source run; each has the
exact frame anchor and source dataset identity. A case may contain
earlier inherited context. No new discovery API, observer schema,
state owner or evaluation model.

Enable existing anchored case and interval CLI commands in the
offline scenario comparison workbench. They refer to the currently
selected Detail scenario journal (replace the example path with
the matching manifest entry), not the parent journal. Keep live
links disabled for comparison, and do not present the shared
baseline as a new post-fork transition. Pair choices show exact
organization IDs as well as names. No new storage, dependency,
decision policy or CI workflow.

### Native CI #253: remove redundant history materialization

[CI #253](https://github.com/qigao/SocioLab/actions/runs/46649712763)
at HEAD `62e6f3f2d10a5cb80eb8dd4770423ffcc4fb713c`
was cancelled during the long open-workspace study, before the
autonomous continuation finished. No failing assertion was reported.
The prior CI #251 ran the 53 event tests in 486.134 seconds. The
cancelled attempt reached the post-dissolution study after more
than eight minutes. Do not infer a behavioral failure or merge
an unverified HEAD.

The offline scenario runner never publishes intermediate reports;
its personal and social policies receive committed journal/perception
rather than the observer report. Maintain one branch-local
SocietyReplay for the decision resolver and build the full read-only
SocietyObserver report once from the final committed journal. This
avoids repeatedly hashing, copying and rebuilding discarded reports.
Keep the public API, historical records, comparison schema, validation,
and separate live observer unchanged. The existing independent replay
comparison still checks the output against the committed journals.

The seeded open-workspace fixture also had two social policies replaying
the same prior journal independently each round. Use one branch-local
incremental public SocietyReplay for those reads. It remains separate
from the decision resolver and is never shared across runs. Preserve
the same actual observed cooperation graph, resource ceilings and
matched seeds. No historical test, selected-case verification, artifact,
or CI timeout is removed or relaxed. Exact-head CI must verify
the change; no measured speedup is claimed before validation.

## S3f.19: Independent lifecycles of overlapping organizations

[Issue #230](https://github.com/qigao/SocioLab/issues/230).
Source: [CI #255](https://github.com/qigao/SocioLab/actions/runs/46652693544)
at HEAD `c1dc3b8d7b90d4b4851c08f771e1a76a01532283`,
[artifact 15490411994](https://github.com/qigao/SocioLab/actions/runs/46652693544/artifacts/15490411994).
All 53 event tests passed in 472.849 seconds, versus 486.134 seconds
in CI #251 (different runner conditions; not an isolated benchmark).
Both autonomous journal hashes and the comparison hash
`sha256:5631e8dbe02f84354a4061466a660ddd40f3455e4450a2924594f11f08cf58be`
are unchanged after the offline replay optimization.

In the realized seed 71 journal
`sha256:1fb7fc0ae7e8b65b214932f3a181b35268a10815d5986fbf7200cf97fdabbcca`,
the two independently proposed B-C organizations agent:65:32 and
agent:65:33 form at T66 (anchor
`sha256:a34d479932243a3b237852f4f9c05cb1062e12992a91caa2d5fb97e9a18d38fd`).
Both remain at T67. At T68 agent:65:33 dissolves, whereas
agent:65:32 continues through T70. B-C cooperation remains throughout
T65–T70. The remaining organization's identity is not inferred from
its roster and does not inherit the other organization's authority.
The actual observer, not a prescribed policy outcome, establishes
these facts. No causal effect of one organization on the other
or on B-C cooperation has been identified.

Extend the existing organization_sequence to case v24. Each selected
organization retains its own committed proposal and consent records,
formation/closure ticks, charter and constitution history, resource
account, current norm authority records, and member history within the
selected interval. An active person who leaves one organization but
remains in the other is a former member of the first, independently
of the aggregate pair cohort. Historical membership means membership
observed since the selected baseline; do not infer earlier membership.
Departed population members remain distinct from active former members.
The explicit roster_overlap partitions the actual current rosters;
two empty rosters do not establish an identical active membership.

Migrate the existing pair timeline to display independent identities,
consents, constitutional history, current/former members per party,
and actual overlap. Retain existing governance, activity, relation,
and affiliation observations. No inference of merger, competition,
succession, or shared authority from the overlap alone.

Validate against the existing selected same-roster case in the
autonomous continuation, including asymmetric survival and actual
per-party state at every tick. No additional long-run scenario, policy
intervention, storage, model evaluation, CI workflow, or production
state owner. A new run is not required to exhibit the selected
phenomenon. Keep the existing replay and anchored case artifacts.
The observed result is a seeded simulation, not actual LLM inference
or an empirical causal finding.

## S3f.20: Individual commitments across multiple affiliations

Source: [CI #257](https://github.com/qigao/SocioLab/actions/runs/46654737207)
at HEAD `6a6b16e318736c28ddcdc199f7a86590410a8541`,
[artifact 15491529236](https://github.com/qigao/SocioLab/actions/runs/46654737207/artifacts/15491529236).
All 53 event tests completed in 400.196 seconds. The realized
seed 71 B-C pair case hash was
`sha256:f550fa0a4ce794176b2307bd069e5fa6608023974d62384dd91ff73bc3bc6bbf`.
B proposed agent:65:32 and C proposed agent:65:33. Both formed
at T66 with zero initial treasury. At T68 B withdraws from
agent:65:33, which dissolves, while both actors remain in
agent:65:32. C proposes an activity in the surviving group
(agent:68:38); at T69 B votes approve with one pledged unit,
C rejects and no contribution is credited. B proposes another
activity at T70. The B-C cooperation tie has retained the
same evidence agent:62:38 throughout the selected interval.
One organization's dissolution, an unsuccessful pledge, and
the personal cooperation tie are independent observations.

The earlier dual-membership study is a complementary realized
example, from the same CI artifact. D remains in A-D and C-D
through T11–T16. In both branches D's T13 one-unit vote on
the T12 activity motion is actually credited to the selected
organization. At T14 D does not attend that activity in either
branch; A attends in the A-D branch (one unit spent) and no
one attends in the C-D branch (zero spent). The proposal
destination was an explicit study intervention, not a spontaneously
chosen organization. The autonomous B-C case is a separate
open seeded continuation; neither is actual LLM inference.

Migrate the existing organization_sequence to case v25:
each historical member has a per-round member_commitments
projection with prior and current actual affiliations, recorded
ballots in the selected pair, newly credited contributions in
those organizations, and all observed invitations/attendance
across the society. Participation retains the committed
opportunity/attendance references and actual executing motion
and organizations when present. A joint activity is one
attendance event even if its participant belongs to both parties.
Resource used for attendance is the activity's realized resource
cost, not a debit from the individual's own account or a division
of joint treasury charges among organizations. A vote pledge is
not credited unless the existing resolver credits it. An
absent record does not establish a private choice or motive.
Baseline has no new decision or participation transitions.
The selected pair's existing agreement, resource flow, activity
and relationship observations remain authoritative.

Migrate the existing HTML pair timeline to show those individual
observations in the same row as organization governance and
roster state. Validate the existing dual-membership cases,
including D's actual contribution and nonattendance, and retain
the enriched observed same-roster case. No extra long-run
experiment, new production decision policy, observer state
owner, storage, dependency, model evaluation or CI workflow.
This is an observational projection of the existing committed
journal, not a resource allocation optimizer or causal model.

### Native CI #259: eliminate repeated observation reconstruction in case selection

[CI #259](https://github.com/qigao/SocioLab/actions/runs/46656948142)
at HEAD `929d22557cb34ea1118df2dd4cec65725628afc0`
was cancelled during the existing autonomous study after the post-dissolution
result, with no reported assertion failure. The same long research chain
had completed in CI #257. The exact cause of cancellation was not
identified from the available log; do not infer a behavioral regression.

The existing aligned scenario reports already contain actual committed
frames with absolute tick and branch-specific journal anchors. The
independent replay comparison checks those frames and the complete
report hashes before subsequent case selection. Previously each
research selection materialized the entire journal again, often several
times for the same branch. Reuse the canonical internal case projection
on the already observed interval. Translate absolute tick indices
relative to the first observed frame in all existing sequence projections.
Retain exactly the same case schema, anchors, selected bounds, and
payloads. Reject selections whose required baseline is outside the
observed interval. The public journal-based selection and independent
scenario validation are unchanged. The reconstruction study explicitly
starts before its aligned window and therefore still uses the
journal-based selection. HTML checks use the existing actual comparison
rather than building a redundant full report for static assertions.

The existing short organization case verifies that a clipped observation
produces exactly the same case as full journal replay, and rejects a
missing baseline. All independent scenario replay comparisons, committed
record checks, research artifacts and required outcome-independent
checks remain. No new state owner, storage, report cache, parallel
case API, dependency, CI workflow, timeout extension or additional
long-run experiment. Exact-head native CI must confirm output and
performance; no speedup is claimed until measured.

## S3f.21: Formal cooperation, resource flows and personal networks

Source: [CI #261](https://github.com/qigao/SocioLab/actions/runs/46660528765)
at HEAD `ddb66d6c9efb1a14e7a3807c31d0db9f54ea3b85`,
[artifact 15494672420](https://github.com/qigao/SocioLab/actions/runs/46660528765/artifacts/15494672420).
All 53 event tests passed in 319.706 seconds; CI #257 took 400.196
seconds. These are different runner conditions, not an isolated benchmark.

Three existing realized fixture histories distinguish actual layers:

- Bilateral agreements journal
  `sha256:604b04efdb9f9e7f09069644ac0c3dad3b095eea6e500b9e01f43abe5475f95b`:
  studio transfers three units to library at T10 after both
  authorizations; the agreement ends at T12. Cumulative transferred
  resources remain three. The later unfunded, rejected and
  membership-cancelled agreements transfer nothing. No personal
  cooperation edge occurs. Studio dissolves with seven units frozen.
- Organization relations journal
  `sha256:37aa3a56e5f5e988e3f4eb9209da506d00fea20fa6321191725ba818048c9ebd`:
  three organizations authorize an alliance at T8, while formal
  competition and conflict coexist. Guild exits at T10; library
  dissolves at T17 and the alliance terminates. No personal
  cooperation or actual resource transfer occurs. The T10 alliance
  remains active for the other parties; the removed pair does not
  retain current alliance membership.
- Joint activities journal
  `sha256:0ecac67fd43e9a0dba2a82b98c761cf25271cf2edd654b7a0089ffdd77c8b8b8`:
  the T14 bilateral workshop (agent:10:0) consumes four units,
  charged three to studio and one to library, with A and C
  attending and forming a personal cooperation tie. The later
  three-party forum at T19 consumes zero of six reserved units;
  subsequent unfunded, declined and relation-cancelled offers
  do not execute. The observed A-C tie persists through T32.
  Joint activity charges are expenditure, not a bilateral
  transfer or a charge to the attendees' personal accounts.

These are realized scripted fictional fixtures, not autonomous
emergence, actual LLM inference or empirical causal findings.

Migrate the existing organization_sequence to case v26. Keep
canonical stances, alliances, joint activity and cumulative
resource-flow records concerning the selected pair in
formal_cooperation; preserve all original parties, authorizations,
allocations, actual charges and historical outcomes. A multilateral
record involving both selected parties is not a bilateral record,
and a former party's presence in historical evidence is not current
membership. formal_cooperation_changes records actual changes
relative to the previous observation, with no transition at baseline.
The existing agreements and agreement_changes remain the
canonical bilateral settlement observations. Preserve independent
formal, member-cooperation and shared-membership components
in organization_network_context, including isolated endpoints,
without treating personal ties as formal agreements.

Migrate the existing HTML timeline and extend existing bilateral,
alliance and joint-activity tests to inspect these same committed
observations. Retain the selected joint-activity pair case in its
existing artifact directory. No new simulation, state owner,
storage, dependency, evaluation model or CI workflow.


## S3f.22: Personal relationships through changing organizational context

Based on merged [#233](https://github.com/qigao/SocioLab/pull/233)
(`4f0df938`), [native CI #263](https://github.com/qigao/SocioLab/actions/runs/46666308357)
passed its deterministic agent society job; the unrelated bridge job
was skipped. The existing open-membership history records a directed A→C
trust tie of strength three entering the selected pair context on C's
admission at T12, changing its affiliation context at T13 and leaving
that context at the library's dissolution at T21. The individual tie
remains present; these are not new trust declarations or withdrawals.
The joint-activity history instead records actual A-C cooperation at T14.

Migrate the existing organization sequence to case v27. Each nonbaseline
step retains changed personal connections in the selected pair, with
both canonical pair-context rows, both underlying actual graph edges,
the canonical relationship transition if present, and the actual endpoint
membership and population changes. Undirected cooperation retains its
canonical endpoint identity; directed trust is never reversed. Absence
from the pair context is not absence from the society graph. Evidence-only
updates without a changed pair context are not new pair observations.
Quiet rounds and baseline have no pair-connection transitions.

Migrate the existing timeline and extend the existing open-membership
and joint-activity tests against their committed observations. No extra
simulation, decision policy, state owner, storage, dependency, model
evaluation or CI workflow. The projection describes scripted fictional
observations, not causal attribution or actual LLM inference.


## S3f.23: Direct and indirect connections across organization network layers

Based on merged [#234](https://github.com/qigao/SocioLab/pull/234)
(`c6af719b`), [native CI #265](https://github.com/qigao/SocioLab/actions/runs/46668566532)
passed its deterministic agent society job; the bridge job was skipped.
The existing four-organization member cooperation fixture observes
actual merge, split, reorganization and rewiring after independent
personal collaborator choices. At T4 organizations A and G share the
A-C-E-G connected component without a direct edge. At T7 A-G is an
actual member-cooperation edge. Formal cooperation and shared membership
remain absent in that fixture. These are committed scripted fictional
observations, not empirical causal estimates or actual LLM inference.

Migrate the existing organization_sequence to case v28. Enrich each
existing organization_network_context layer with direct, indirect,
disconnected or inactive pair connectivity, an explicit before/after
transition only when connectivity changes, and the indices of canonical
organization_structure_changes touching either selected organization.
The inactive state is distinct from a formed but disconnected pair.
The existing complete component rows and their actual ties remain the
evidence; an indirect connection is not a new formal agreement, personal
relationship, or a claim of transmission. Component rewiring can be
observed with unchanged pair connectivity. The baseline has no change
or transition references. Each reference resolves within the same
committed frame, not a new inferred structure event.

Migrate the existing timeline and extend the existing four-organization
structure and open-membership fixtures, without another simulation,
observer state owner, storage, model evaluation, dependency or CI
workflow. Exact-head native CI required before merge.


## S3f.24: Norm exchange and independent institutional evolution of a pair

Based on merged [#235](https://github.com/qigao/SocioLab/pull/235)
(`7478c969`), [native CI #268](https://github.com/qigao/SocioLab/actions/runs/46680189542)
passed its deterministic agent society job; the bridge job was skipped.
CI #267 had one incorrect test expectation: C rejoined Studio at T17
while remaining a Library member. At T21 the shared-membership layer
therefore changes from direct to inactive, whereas the formal and
member-cooperation layers change from disconnected to inactive.
The correction retains all production logic and fixture policies.

The existing norm diffusion fixture records a norm relayed from B to C
across organizations A and C at T4, followed by independent
constitutional motions: A adopts it and C rejects its linked motion at
T6. C later adopts a separately identified alternative through its own
vote at T9. In the same history C joins G at T13 with an earlier receipt
from T4, without a new delivery, and forwards the norm to H at T14 while
belonging to both C and G. These are scripted fictional observations,
not actual LLM inference or causal institutional transfer.

Migrate the existing organization_sequence to case v29. For each
canonical norm diffusion transition concerning the selected pair, retain
the exact norm identity and transition index, complete before/after
organization rows for both selected parties, actual deliveries with a
cross-pair affiliation assignment at the preceding observation, and
prior receipts carried into either organization on joining. A delivery
is included once, even when it is also internal to a shared organization.
A delivery to a third party is not a pair delivery. Retain independent
motion outcomes, exposure, expression and governing status; neither a
receipt nor a shared norm implies common institutional authority. Do
not invent a transition at baseline or on a quiet observation. Reuse
canonical public observations without exposing private message bodies.

Migrate the existing timeline and extend the existing cross-organization
norm fixture with exact historical cases for A/C and C/G. No new
simulation, decision policy, state owner, storage, dependency, model
evaluation or CI workflow. Exact-head native CI required before merge.


## S3f.25: Aligned observation of inherited organization pairs

Source: the two realized seeded continuations in [native CI #268](https://github.com/qigao/SocioLab/actions/runs/46680189542)
(HEAD `0372a9ed`), the `AGENT_WORKSPACE_AUTONOMOUS_STUDY_JSON` output.
Both histories inherit the same two formed organizations at T54:
C/F (agent:39:21) and E/F (agent:53:14), sharing F, with an observed
E-F personal cooperation edge. Seed 71 loses the E-F edge at T56,
while both organizations and their shared membership remain. The C/F
organization dissolves at T58, followed by the E/F organization at T63.
In seed 27 the C/F organization remains formed through T61 and dissolves
at T62; the E/F organization dissolves at T68, while the E-F personal
cooperation edge persists through T70. Thus loss of an individual
cooperation edge and dissolution of an organization are distinct observed
changes. These are independent state-reactive seeded fictional runs,
not controlled causal interventions, actual LLM inference, or empirical
findings. The policies and their random seeds are unchanged.

Retain the existing v29 organization_sequence case for each formed pair
at the inherited baseline in each already executed continuation, with
the same observation interval T54–T70. Preserve the exact independent
journal anchors, identities and quiet observations. The current baseline
has just one pair; no pair is selected by the extent of its divergence.
Add its case to the existing autonomous-observed-cases.json artifact,
and retain a compact aligned summary in autonomous-study.json with
organization statuses, shared members, independent connectivity layers,
actual personal connections and changes, and references to the norm
transitions. Reuse the existing case selector and report frames; do not
run another simulation or introduce a ranking, predictor, new case
schema, state owner, dependency, storage, or CI workflow. No particular
divergence is an acceptance condition. New exact-head native CI must
verify the retained observations; the source evidence above is from
CI #268, not a new S3f.25 execution.


## S3f.26: Former members, continuing personal relations and later organization formation

The successful [native CI #268](https://github.com/qigao/SocioLab/actions/runs/46680189542) provides the source observation, not a new S3f.26 execution. In seed 27, the inherited C/F organization closes at T62 and a distinct A/C organization forms at T69. In seed 71, C/F closes at T58 and two distinct B/C organizations form at T66; E/F closes at T63 and a D/F organization forms at T68. These observations motivate examining the continuing personal network and subsequent memberships rather than inferring organizational succession from overlapping members.

Retain the canonical formation case when a newly formed organization includes at least one member from the final observed formed roster of a previously dissolved organization. Use only closures observed within the aligned continuation and strictly earlier than formation. Retain the formation case only when its complete preproposal baseline lies within the same observed interval. A proposal need not postdate the earlier dissolution; the actual proposal and formation ticks remain separate.

For each overlapping prior organization, retain its distinct identity, final formed roster, closure tick and anchors, the overlapping founders, and the observed former cohort's personal states, actual affiliations and incident cooperation/trust edges from the last formed observation through the new formation. These are bounded observations of actual memberships and ties, not inherited authority, legal succession, an inferred cause, or a forecast. The same formation may overlap multiple dissolved organizations; retain one canonical formation case and its separate prior-organization contexts.

Append the compact references and trajectories to the existing autonomous-study.json artifact and retain the canonical cases in autonomous-observed-cases.json. Reuse the existing seeded histories, no new simulation, decision policy, case schema, storage, model evaluation, dependency or CI workflow. No particular closure, overlap or later formation is an acceptance condition. Native CI must validate the new exact HEAD.


## S3f.27: Joint observation of founder behavior, relationships and institutional evolution

Source: [native CI #274](https://github.com/qigao/SocioLab/actions/runs/46745464532) passed S3f.26 at HEAD `ea91bfb9`. The realized post-dissolution study includes two distinct B/C organizations (agent:65:32 and agent:65:33) formed at T66 in seed 71. At T68 the latter dissolves and the former remains; B and C both retain behavior value 4 and their personal cooperation edge. The D/F organization (agent:67:31) forms at T68 and adopts norm agent:61:19 through motion agent:69:33 at T70. In seed 27, A-C cooperation returns at T66, before their organization forms at T69. These are bounded observations from independent seeded runs, not evidence of a causal effect of formation, dissolution or norm adoption.

Extend the existing post-dissolution formation summaries with an aligned follow-up, from the frame immediately before proposal through the last observed frame. Keep the founder cohort fixed and separately retain actual organization membership, status, constitution identity and norm authority. Observe founder states (including behavior and goals), actual affiliations and incident cooperation/trust edges even after withdrawal or dissolution. The proposal, formation and subsequent observation phases are distinct; a pending proposal is not a formed organization. Preserve quiet rounds and exact per-frame anchors, and reference existing actor, relationship, membership and norm transitions by their canonical indices. The initial frame has no new transition reference. The formation case itself still ends at formation; the later follow-up is a separate research summary, not future data in that case.

Reuse the previously realized continuation, formation case, and autonomous-study.json artifact. No additional simulation, decision policy, production case schema, storage, model evaluation, dependency or CI workflow. Do not require any particular change or survival outcome. Exact-head native CI must validate the new follow-up.


## S3f.28: Personal trajectories across simultaneous organization affiliations

Source: [native CI #277](https://github.com/qigao/SocioLab/actions/runs/46751404406), exact S3f.27 HEAD `c3e74396`. In seed 27, F remains a member of both C/F and E/F through T61, with behavior value 4 and cooperation degree 1. In seed 71, F still belongs to both organizations at T56–T57, but the E-F cooperation edge disappears at T56 and F's behavior changes from 4 to 3 at T57. The overlap ends at T58. In seed 71, B and C both belong to the two distinct B/C organizations at T66–T67. At T67 B attends the workshop while C attends commons; at T68 one of the organizations dissolves. At T69 B approves the surviving organization's activity motion agent:68:38 with a one-unit pledge, while C rejects it; no resources are credited by that motion. The observations distinguish simultaneous membership, participation, voting and personal network changes; they do not identify the cause of those changes.

Select every individual actually observed with two or more simultaneous affiliations during each existing continuation. Retain their complete aligned trajectories, including rounds with fewer affiliations, absence from the active population if observed, and quiet rounds. Each row retains the original journal anchor, prior and current actual affiliations, personal behavior and goals, incident cooperation and trust edges, and indices of existing actor, relationship and membership transitions. Retain actual participation records with opportunity and execution evidence where applicable, and actual ballots with their organization, motion status and aggregate motion-credited units. Aggregate credited units are not attributed to an individual voter, and a pledge is not a credited contribution. Activities outside a collective execution do not acquire an organization identity merely because an attendee belongs to an organization. The baseline contains no new ballot, participation or transition reference.

Append the aligned observations to the existing autonomous-study.json artifact. Reuse the already executed seeded continuations and canonical observations; no new simulation, production API, case schema, storage, model evaluation, dependency or workflow. No particular membership overlap, behavioral change, attendance or voting outcome is required. The source evidence comes from CI #277; native CI must validate the new exact HEAD.


## S3f.29: Personal cooperation restructuring and organization affiliation context

Source: [native CI #279](https://github.com/qigao/SocioLab/actions/runs/46753645804), exact S3f.28 HEAD `1c5b30e1`. The realized seed 27 continuation adds observed D-E cooperation at T64, A-C at T66 and B-C at T68. The seed 71 continuation loses E-F cooperation at T56 while both remain in organization E/F, establishes B-C cooperation at T62 and D-F cooperation at T64, loses A-E cooperation at T66 while both still belong to organization A/E, and observes A-E cooperation again at T69 after that organization dissolves at T68. New personal cooperation can precede formation, and existing cooperation can disappear or return independently of formal organization status. These are observed fictional trajectories, not evidence of organizational causal effects.

Select every undirected personal cooperation edge with an actual canonical relationship transition during each retained continuation. Retain its entire observed interval, including the baseline, quiet rounds, and intervals with no positive edge. Record both endpoint states, actual cooperation evidence, their respective affiliations, shared organization identities and cross-organization assignments at each committed frame. A cross-organization assignment is an affiliation context for two people, not a newly authorized organizational relation. Multiple assignments do not duplicate the underlying personal edge. Preserve active endpoint status separately from the existence of an edge.

For each actual canonical cooperation transition retain its existing relationship_changes case, evidence IDs, prior affiliations and observed prior positive tick where available. Distinguish appearance within the retained window, reappearance after an earlier observed positive edge, loss, and strength change. Appearance is not a claim that the relationship never existed before the observation window. Population turnover and changes of affiliation alone do not constitute canonical personal relationship transitions. Keep exact before/after graph and journal evidence; do not infer a change from organizational status or a different source record alone.

Append the aligned edge trajectories to autonomous-study.json and their canonical cases to autonomous-observed-cases.json. Reuse the already executed continuations, existing graph observations and Case v29; no additional simulation, decision policy, production API, schema, model evaluation, storage, dependency or CI workflow. Do not require any particular kind or number of changes to occur. Source observations come from CI #279; the new exact HEAD must pass native CI.


## S3f.30: Whole-society cooperation network emergence

Source: [native CI #279](https://github.com/qigao/SocioLab/actions/runs/46753645804), exact S3f.28 HEAD `1c5b30e1`. The committed cooperation-edge trajectories permit the following structural observations. Both seeded continuations start at T54 with component A/E/F and isolated B, C and D. In seed 27, D joins that component through D-E at T64, C joins through A-C at T66, and B joins through B-C at T68. The resulting six-person connected graph is a tree, with five bridge edges and articulation actors A, C and E. In seed 71, loss of E-F at T56 splits the initial component; B-C and D-F appear at T62 and T64, A-E disappears at T66, and A-E reappears at T69. Three two-person components remain at T70. These descriptions are structural consequences of the realized fictional edge sets, not empirical causal conclusions or an evaluation of either seed.

Retain the canonical observed components, bridges, articulation points, isolated actors and cooperation circles at every aligned frame. Preserve the actual membership distribution of each formed organization across the personal cooperation components, using component indices local to that frame, rather than treating connectivity as organization identity. Reference canonical relationship and organization membership transitions in the same committed frame. Retain existing anchored cases for actual component splits, component merges and cooperation-circle changes. Quiet rounds and the inherited baseline remain visible without invented transitions. No particular network shape or transition count is an acceptance condition.

Append the aligned structural trajectories to autonomous-study.json and selected cases to autonomous-observed-cases.json. Reuse existing observers, Case v29, and the two already executed continuations; no additional simulation, graph algorithm, production API, case schema, prediction, model evaluation, storage, dependency or CI workflow. The new exact HEAD requires native CI.


## S3f.31: Information diffusion across the evolving cooperation network

Source: [native CI #282](https://github.com/qigao/SocioLab/actions/runs/46757934028), exact S3f.30 HEAD `90a6284b`. Both continuations inherit norm alternative agent:43:34, with observed recipients A and C at T54. In seed 27, C forwards the same root to F at T60 (agent:60:24), while C is isolated in the personal cooperation graph and F belongs to component A/E/F. A forwards the root to B at T64 (agent:64:21), while A belongs to component A/D/E/F and B remains isolated. These are actual delivered speech acts across separate cooperation components, not inferred transmission paths through cooperation edges. At T68 the cooperation network becomes connected, with the same four observed recipients; seed 71 retains the two inherited recipients and has no new relay of that root in the retained interval. Receipt is not endorsement or institutional adoption.

Retain the same inherited norm identity and its aligned reception distribution across the canonical cooperation components at every committed frame, including components with no observed recipients. Preserve actual expressed-stance scopes and independently observed governing authority. For every actual relay of that root in the continuation retain the existing anchored relay case, exact delivered path, sender, target and speech-act evidence. Retain the preceding and resulting committed network contexts separately: endpoint components, direct cooperation edge, directed trust edges and actual affiliations. Do not reconstruct the unobserved intermediate ordering of same-tick actions, or reinterpret communication as cooperation. The baseline has no new delivery reference and previously inherited hops remain historical evidence only.

Append the aligned observations to autonomous-study.json and reuse canonical cases in autonomous-observed-cases.json without duplicating an already selected relay case. No new simulation, decision policy, production API, schema, graph algorithm, model evaluation, storage, dependency or CI workflow. No particular relay, reception expansion or institutional adoption is an acceptance condition. The source observations above are from CI #282; the new exact HEAD requires native CI.


## S3f.32: Expressed positions and personal relationship evolution

Source: [native CI #282](https://github.com/qigao/SocioLab/actions/runs/46757934028), which passed the existing scripted expression and norm-alternative fixtures. The original-information expression fixture (journal sha256:fd68da0c6cbb3b35bc1cd181ff7449bdef8e232e50afcb8f8f4409e3b41920b2) records B and C expressing opposed positions at T3, matching definite disagreement at T4, mixed versus definite expression at T5, matching positions again at T7, and opposed positions at T8. At T9 B departs the population. Their directed trust observation persists through the earlier expression changes, without a positive cooperation edge. In the norm-alternative fixture the B/C cooperation edge exists while their expressed positions subsequently diverge; B/D cooperate and have directed trust despite opposing positions at T4, then lose both ties at T5 without changing that opposition. These are scripted fictional observations, not actual LLM inference, statistical association estimates or evidence of causal effects.

Reuse both existing fixtures. For each exact information identity, select all pairs that actually express definite positions in the same observed frame. Retain their full chronological trajectories, including the earlier baseline, absent root, mixed/uncertain expressions, missing receipt, quiet rounds and population departure. Keep canonical receipts and delivered expression records separate from actual cooperation and directed trust edges, and preserve each endpoint's organization affiliations. Reference the existing canonical stance, group convergence/divergence, relationship, membership and actor transitions by same-frame indices. A change in expressed position does not itself establish a change in a relationship; population departure is not a withdrawal decision. Keep original, explicit alternative and restated information identities separate.

Add the two small research summaries to the existing CI evidence artifact output and validate them against the existing committed fixture observations. Do not add a simulation, decision policy, production case schema, graph algorithm, storage backend, evaluation model, dependency or CI workflow. No inference of private beliefs, common institutional authority or social causation. New exact-head CI must validate this change.


## S3f.33: Expressed positions and the evolution of actual group boundaries

Reuse the existing expression and norm-alternative fixtures and the aligned S3f.32 study summaries. The original-information expression fixture records an actual B/C reading organization whose members initially express opposing positions, then both disagree, subsequently express mixed versus definite positions, and later diverge again. Both people occupy separate personal cooperation components during these observations. The organization dissolves following B's departure. The norm-alternative fixture instead records a B/C cooperation component that expands to include D while the original norm has both supporting and opposing expressions within that component; it subsequently splits, with B and C still cooperating despite opposed expressions. These are observations from existing scripted fictional fixtures, not actual LLM inference or evidence of causal group formation.

At each committed frame retain the canonical society expression partition for the exact information identity, its intersections with actual cooperation components and cooperation circles, and each formed organization's actual roster and canonical expression scope where present. Retain the distribution of each organization's members across cooperation components. Keep frames before the information root is observed distinct from frames with no definite expressions. Reference the existing group-expression, component, circle, formation, membership and organization-status transitions by their canonical same-frame indices. Do not infer a group, organization, private belief or collective authorization from matching expressions. Do not treat an actual group's boundary changes as consequences of opinion changes without evidence.

Extend the existing two research summaries and assert the actual boundary and position histories in the existing fixtures. No additional simulation, production observer, API, schema, decision policy, graph algorithm, storage backend, evaluation model, dependency or CI workflow. Native CI must validate the exact new HEAD.


## S3f.34: Actual interactions across multilayer social boundaries

Based on merged S3f.32 [#244](https://github.com/qigao/SocioLab/pull/244) and S3f.33 [#245](https://github.com/qigao/SocioLab/pull/245), validated by [native CI #289](https://github.com/qigao/SocioLab/actions/runs/46768965859) and [#290](https://github.com/qigao/SocioLab/actions/runs/46769109534). Reuse their existing scripted expression and norm-alternative fixtures. In the expression fixture, B's delivered forward to C at T2 crosses cooperation components, while the attempted disagreement addressed to D is blocked. At T3 C's delivered disagreement to B and their voluntary organization formation occur in the same committed round. At T5 C repeats the already observed disagreement: this is an actual communication event but not a new stance transition. In the norm-alternative fixture, D expresses disagreement to C at T4 while a separate B-D cooperation and directed trust relation is established. The B-D relationships disappear at T5 despite their continuing opposed expressions. These are observations of the committed scripted fixtures, not causal findings or actual LLM inference.

Extend the existing exact-information-identity research summary. Retain actual delivered original acts, forwards and explicit expressions, including repeated expressions that do not alter the canonical stance. Resolve them by their committed speech-act record IDs, not semantic similarity, same position or an assumed transmission path. A separately identified restatement or alternative is its own root. Record each event once per selected information identity, with exact sender, target, act and reference, and independently retain its preceding and resulting committed contexts. The contexts retain endpoint positions, cooperation components, direct cooperation edges, directed trust edges, actual affiliations, shared organizations and cross-organization assignments. A communication can cross one boundary while remaining inside another. Do not infer the intra-round order or causal effect of simultaneous events.

Retain the actual cooperation and trust edges at every observation with their position and organizational context. A changed boundary does not itself create or remove a personal edge. No inferred communication or cooperation merely from group overlap; no interpretation of matched expressions as private belief or institutional authority. Baseline has no new delivery, and quiet rounds remain visible. Extend the existing two fixture artifacts and assertions; no new simulation, production observer, API, schema, graph algorithm, policy, storage backend, model evaluation, dependency or workflow. New exact-head native CI must validate this change.


## S3f.35: Longitudinal evolution of social structure and the formation of new institutions

Extend the two open S3f.17 continuations from 16 to 32 rounds, observing T54 through T86. Seeds 27 and 71 fork the same T54 prefix and use the existing local policies, fixed external ceilings and fixed roster. Each branch retains its own journal and record identities. Replay the journals independently and verify the common prefix and every committed round.

Keep the existing frame-by-frame observations of behavior, personal cooperation and directed trust, information receipt and expression, and organization membership. In `autonomous-study.json`, add contiguous observation intervals for personal cooperation components, actual organization rosters, governing norms, and three organization networks: formal cooperation, member cooperation and shared membership. Repeated configurations separated by a change occupy separate intervals. Every interval has inclusive tick bounds and exact journal anchors. An interval reaching T86 describes persistence through the last observed round.

For every organization formed during the continuation, retain the canonical formation record, founders and observed dissolution, if any. Link exact motions that adopted a governing norm and actual executions that followed organizational authorization. Retain held and cancelled activity statuses, attendance and resource use so readers can distinguish enacted activity from an authorized attempt. The two fictional trajectories provide bounded evidence of institutional formation and subsequent governance. The comparison makes no causal or equilibrium claim. Replay and evidence integrity are the acceptance conditions, regardless of how many organizations form or adopt norms.


## S3f.36: Norm and relationship trajectories after a governing organization dissolves

Start from the T54–T86 continuations validated by [native CI #295](https://github.com/qigao/SocioLab/actions/runs/46773289823). In seed 71, the A/E organization `agent:57:27` governed under norm `agent:48:35` at T66–T67 and dissolved at T68. The same two people founded two distinct organizations at T72. Their later motions governed under other information identities. In seed 27, dissolution of the inherited E/F organization at T68 ended its authority under norm `agent:24:15`.

For each dissolution that ends a governing norm, follow its exact information identity and the last formed roster from the preceding committed round through T86. Retain the former members’ observed receipt evidence, latest delivered expressions, actual affiliations, mutual cooperation and directed trust. Include any committed delivery of that root in the follow-up and resolve the ended motion and its authority interval to the dissolution anchor. A later authorization requires a governing interval for the exact same root beginning after dissolution in a different organization. An interval already in force or beginning in the dissolution round remains visible with its own timing.

Link existing subsequent formation cases that overlap the former roster and retain those organizations’ independently authorized norms with their exact information and motion identities. Reuse the canonical norm sequence, the formation cases and `autonomous-study.json`. Empty lists record the absence of that kind of evidence within the simulated observation window. Acceptance verifies the source anchors and actual transitions across both seeds.


## S3f.37: Cross-seed observations of long-run social evolution

Reuse the T54 prefix and T86 horizon validated in [native CI #297](https://github.com/qigao/SocioLab/actions/runs/46776459425). Retain seeds 27 and 71 and add seeds 101 and 149, fixed before execution. All four continuations use the same state-reactive decision rules, fixed roster and external ceilings. Replay every retained journal independently from the common prefix.

In `autonomous-study.json`, add one outcome row per seed. Retain the last cooperation partition, every consecutive interval of whole-population cooperation connectivity, the count of new organizations and their observed survival through T86, and actual norm adoptions. For dissolutions that ended a governing norm, count cases with a former member’s recorded receipt at T86 and cases with a subsequent authorization of that exact norm by another organization. A row carries its own journal and frame anchors. The full observations retain the underlying authorities, actors and transitions within each branch.

The four seeds show sensitivity to the seeded choices under a single starting condition. Each branch retains its own identities, and the study imposes no required network shape, formation count or later authorization outcome.


## S3f.38: Cooperation ties at whole-population connectivity transitions

Reuse the four T54–T86 branches from [native CI #300](https://github.com/qigao/SocioLab/actions/runs/46829594567). Select every change between one cooperation component and several components. An added tie is included when it crosses the prior disconnected partition. A removed tie is included when it crosses the resulting disconnected partition. The connected frame identifies which of these ties were individual graph bridges. Several lost ties can jointly disconnect the graph even when they were individually redundant.

In `autonomous-study.json`, retain the adjacent frame anchors and cooperation partitions, exact canonical relationship cases and change records, and whether each edge was a bridge in the connected frame. Record the endpoints’ membership before and after the transition, actual participation records, shared attended activity IDs, and observed cooperation action record IDs. These are observations in the same committed rounds. They support structural reconstruction and preserve the timing of membership and participation evidence.

In seed 101, A and B both attended the same activity at T71, formed a new cooperation tie and joined A to the other five people. In seed 149, B–C and C–F were both lost at T84 and C became isolated. Neither tie was a bridge in the preceding observation, and B and C retained a shared organization. The four branches retain their original decision rules and observation window.


## S3f.39: Social ties across a fragmented cooperation network

Follow every whole-population split observed in [native CI #302](https://github.com/qigao/SocioLab/actions/runs/46904749341). Keep the partition at the split fixed for comparison, and retain the preceding observation, the split, and each round through the first whole-network reconnection or the final observation. Each round carries its actual current cooperation partition alongside the original boundary.

The `cooperation_fragmentation_followups` rows retain actual directed trust edges, delivered speech-act identities and formed organizations that span the original split. Across-partition cooperation edges carry their exact observation and indicate whether the pair belonged to the original cut. A renewed cooperation edge across the original boundary can appear several rounds before the entire network reconnects.

All five split rounds retain cross-partition trust and delivered speech. Four episodes return to whole-network connectivity within the window. In seed 149, the T56 split has an A–F cooperation edge across the original partition at T60 and the full network reconnects at T74. After the same seed’s T84 split, C stays isolated in cooperation through T86, with cross-partition trust and delivered speech still observed. C and B retain shared organization membership over that interval.
