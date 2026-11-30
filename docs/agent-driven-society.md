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

## S1a executable bounded profile

`initialize_society(run_id, initial_behavior)` creates a fixed invented
roster (2–64), declared integer behavior levels 0–4, complete synthetic
observation coverage, and an initially empty cooperation network.
`advance_society(journal, social_policy, personal_policies)` resolves
one tick; the social policy receives the immutable prior journal and
tick. It proposes one activity, ordered invitation list and capacity
(or no activity). Each personal policy receives only its own prior
declared behavior, neighbors, own participation/interaction history,
and an opportunity if invited. It returns attendance intent, its own
new declared behavior, intended collaborators and ties it wishes to
leave. Policies must not share mutable side effects.

Invite order is the declared capacity priority, not a fairness
optimizer. A proposed collaboration realizes only if both parties
attend and choose each other. An explicit withdrawal takes precedence
over collaboration. The synthetic institution creates or ends an
undirected cooperation tie only on those explicit actions. Coattendance,
unilateral intent or an analyst's prediction does not create a tie.

The result contains the original immutable journal with appended
activity, attendance, interaction, explicit relation-change and
behavior facts plus a separate decision audit. Its decision hash is
bound into the realized event evidence. The audit is not a second world
state; callers retain it for reproducibility. The observer uses the
existing snapshot materializer for the cooperation network, person-
activity incidence, and actual directed cooperation events, plus
observed behavior levels at the same tick. A society state is the
committed event journal, not the internal state of an analytical model.

The bounded fictional rule is not an empirical claim about how
human relationships form. All data use simulation_export; no
real-person messaging, interventions, personal inference or authority.
There is no automatic evaluation, threshold fitting, model promotion
or forecast dependency in this execution loop.

## Acceptance and next

One substantive journal integration test runs three rounds on four
fictional actors. Expected network edge counts: 0, 1, 1, 3; B's
declared behavior: 0, 0, 1, 2. Test capacity denial, nonreciprocated
intent, explicit withdrawal, feedback from own prior history, exact
journal prefix/evidence retention, existing snapshots and descriptive
change analysis, and rejection of uninvited attendance. The numbers
are test expectations until native execution. Local GitHub checkout is
blocked by DNS; exact-head CI is required.

Retire the unmerged R7 model-centric stack #134–#145 by branching from
the already verified #133 observation foundation. Retain historical
PRs and experiment artifacts, do not merge the discarded evaluation
code. Earlier observation branches include evaluation orchestration;
audit and remove that separately without breaking shared observation,
temporal graph or on-demand analysis APIs. The existing README's
earlier research sections are historical capabilities, not new
mainline priorities.

Next: richer personal memory, explicit communication, and multiple
social agents/activities, then the synchronized observation workbench.
