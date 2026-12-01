# S1d.1 — Synchronized society observation workbench

Tracked by [#146](https://github.com/qigao/SocioLab/issues/146).
Stacked on [S1c #149](https://github.com/qigao/SocioLab/pull/149)
at `01ad8306c166b7a721d1b98616a2992a6c143fb9`.
S1b #148 and S1c #149 have not yet reported corresponding exact-head
native workflow runs. S1a #88 is the last confirmed accepted run.

## Read-only observation, not a model

`SocietyObserver().refresh(dataset)` consumes the current admitted
fictional agent journal. It accepts only consecutive closed ticks,
append-only assertions, and complete declared personal state at
each tick. Previously observed journal prefixes are immutable.
A historical frame binds the exact journal prefix at that tick,
not the full later receipt history. A new refresh materializes only
new ticks; the canonical journal remains the single source of truth.
It never invokes personal/social policies, fits a model, or computes
a forecast score. The first bounded implementation admits up to 256
ticks per replay (0–255), using the existing 64-person/16-organizer
simulation limits. Rejected input does not publish partial frames.

Each frame contains the original cooperation-state, communication,
cooperation-event and person/activity-incidence graphs (edge evidence
IDs and snapshot hashes), individual declared behavior and goal,
cooperation degree, changes against the prior cooperation state,
institutional invitations/capacity/attendance/resource use, and the
exact committed event payloads and receipt evidence. At tick zero,
interaction windows are marked NO_WINDOW, not inferred absent
historical observations. Body text is not loaded or exported;
the report includes private fictional actor goals and event metadata,
so it is not an anonymized or public data artifact. Observer outputs
are not a second world state.

## View a committed journal

Save the journal returned from the agent society owner via
`journal.to_dict()`, as UTF-8 JSON. Then run:

```sh
python -m sociolab society observe society.json > society-observation.json
python -m sociolab society observe society.json --format html > society-observer.html
```

Open the HTML file in a local browser. No network service, CDN,
third-party frontend dependency or backend model is required.
The page supports timeline slider, forward/back/play/pause,
stable actor positioning, layer switching, selecting an actor,
behavior and degree trajectories on separate aligned axes,
institutional activity/resource table, and receipt/event evidence
with actor filtering. All panels share the same selected tick.
The graph shows only the selected observed layer, not a forecast
of future ties. An association between behavior and degree is an
observation, not causal evidence.

The Python consumer supports caller-driven live refresh of committed
journals. The HTML artifact is a historical replay of its supplied
export, not a running web server or a push/live subscription.

## Acceptance

Extend the existing four-person, two-organizer, three-round journal
integration test. Require exact equality of incremental frames and
fresh replay; one frame construction on a new tick and none on an
unchanged refresh; previously observed prefixes retained; aligned
network, behavior, degree, institutional and receipt identities;
no raw message body export. Execute actual CLI JSON and HTML export
against the retained journal, parse the embedded JSON and verify it
is the same report. A fictional goal containing a script-closing
sequence must survive the JSON roundtrip without escaping the
script-data context. All viewer text is inserted as text, not HTML.
No new workflow/dependency. Browser JavaScript syntax was parsed
separately; interactive browser execution and full native suite
have not been performed locally (GitHub DNS unavailable; NDlib not
installed in the local container). Exact-head native CI required.

## S1d.2 — Live delivery and observed phenomena

The new branch starts at S1d.1 [#150](https://github.com/qigao/SocioLab/pull/150)
exact HEAD `a31775d498cb7993b3ba3a806c549ffc2f146f76`.
S1b/S1c/S1d.1 corresponding native workflow runs remain unobserved;
their acceptance is still required.

### Live observation

The existing society owner publishes its complete current journal as
UTF-8 JSON by writing a temporary file in the same directory and
atomically replacing the watched file. The owner retains its own
private content bodies and audit. The observer never writes that
journal, starts a policy, or changes the society.

```sh
python -m sociolab society serve society.json --port 8765
# Open http://127.0.0.1:8765/ in the local browser.
```

The standard-library HTTP server binds only IPv4 loopback. Its
read-only root page contains the same workbench as the offline
export. Browser polling once per second is caller-driven live
delivery, not WebSocket/SSE push. The browser asks for the suffix
after its exact retained frame count and last journal hash.
Unchanged files reuse the validated observer/report cache; accepted
new rounds materialize only new frames. The source file is reread
and hashed to detect new publications; a changed full journal still
requires original EventDataset admission and prefix verification.
The server does not implement another event store.

A failed journal admission or mismatched anchor returns HTTP 409,
never a falsely successful stale report. The page visibly stops
updates on error and can be reloaded after repair. The user can
follow the latest tick or inspect/replay earlier history while new
frames append. No CORS, external host binding, external frontend
dependency, authentication service or internet-facing deployment.
The private simulation report remains accessible to processes on
the same machine; use only authorized fictional research data.

### Phenomenon observation

Each new frame records upstream NetworkX connected components,
bridge ties, articulation points and isolated people in the
cooperation graph. Across adjacent ticks, record component split
and merge membership sets (including both when they coexist),
changes in isolation and articulation, per-person declared behavior
changes and simultaneous changes in behavior and cooperation degree.
Record the exact distribution of behavior levels and sum/count
of absolute differences over all unordered actor pairs. Compare
that distance on the same fixed roster to describe increasing or
decreasing observed dispersion.

These are factual descriptions of the committed fictional trace,
not classifications of human motivations, detected causal effects,
inferred social communities or predictions. Articulation is a
connectivity property, not a measure of a person's authority.
The original event and snapshot evidence stays attached to the
frame. Optional community/semantic/network analysis remains
available after a researcher selects a phenomenon of interest.

### Acceptance

Extend the existing four-person, two-organizer, three-round fixture.
Expected component counts 4/3/3/1, simultaneous split/merge at
tick 2, articulation C and three bridge ties at tick 3. Explicitly
vary D's own declared behavior in the controlled fixture to exercise
dispersion sums 0/0/3/0 and reconvergence; this is not a required
outcome of the general engine. Test the actual loopback HTTP server
using atomic publication, unchanged frame cache, skipped-tick catchup,
wrong anchors, incorrect host/cross-site rejection, partial tail and
rollback rejection, and later valid suffix equality to offline replay.
No new dependencies or workflows. Embedded JavaScript syntax checked
but browser execution and native suite are not locally verified.

S1e.1: [researcher-selected phenomena and independent experiments](agent-phenomenon-experiments.md)
adds exact case selection and pre-phenomenon fictional experiment forks.
No automatic prediction evaluation. The pre-R7 model-evaluation removal
audit remains outstanding.


### Organizational evolution (S2b.5c)

Every frame now includes an `organization_network` derived from committed
collective motions and votes: formed/dissolved organization identities,
current person–organization memberships, historical agreement states and
active organization edges. The organization panel presents these layers
alongside the existing personal networks, governance and activity views.
Each agreement references its exact offer and acceptance motion records;
treasuries separately expose member contributions, actual spending,
transferred in/out, reservations and remaining balance. The deterministic
fixture is fictional evidence only; it does not evaluate an LLM or infer
real-world causal effects.


### Competition, conflict and multilateral alliance observation (S2b.5d)

The organization network contains distinct directed stance histories,
active stance edges, alliance histories with exact authorizations,
departures and active organization–alliance memberships. An alliance is
represented by its own incidence node, not a fabricated clique. Actual
bilateral resource transfers are accumulated by ordered organization pair
and retain offer and acceptance IDs after termination. They describe
observed resource flow, not inferred dependency. A new deterministic
fixture follows three organizations, staged consent, coexistence of
competition and conflict with an alliance, exit, declined alternative,
dissolution and a personal policy responding on the following tick.


### Joint activities and realized feedback (S2b.5e)

The existing organization panel now shows joint activity offers, parent
relation IDs, independent authorization records, allocation ceilings and
actual charges, attendance, execution evidence and rejected or invalidated
states. The original person–activity and cooperation layers record only
actual voluntary attendance and mutual personal cooperation. There is no
implied cross-organization personal edge. A 32-round deterministic fixture
covers bilateral and alliance activities, proportional cost, no-attendance
release, insufficient funds, outsider authorization, decline precedence,
relation invalidation and a policy reacting to an actual joint activity.


### Organization strategy trajectories (S2b.5f)

The organization panel distinguishes observed advisory recommendations,
member-approved goal/strategy revisions, rejected motions and frozen
historical organizations. The committed public strategy is visible to
personal and external social agents on the next round; the observer
retains exact advice, motion and vote evidence. No strategic text is treated
as causal proof or as an executable command.


### Delegated organization activities (S2b.5g)

The organization panel records mandate scope, authority, resource ceilings,
actual spending, action counts, expiry, revocation and invalidation, with
the exact approval and execution evidence. The normal activity and personal
network layers still show only realized attendance and mutually chosen
cooperation. The public organization context includes current mandate
scope and remaining limits, not other members' private ballots.


### Bilateral negotiation mandates (S2b.5h)

Observation includes each grant's authorized counterpart, scope, remaining
commitment/action allowance, status and the actual resulting motion history.
Delegated motions are explicitly labelled as such, with mandate and decision
record IDs instead of imaginary member votes. Bilateral transfers and actual
joint attendance still appear in the existing treasury, organization and
personal network layers. Unsettled commitments do not represent spending.


### Scoped multilateral negotiation (S2b.5i)

Negotiation mandates display the named counterpart set, action scope,
consumed commitment allowance and exact delegated motion history. Alliance
authorizations and declared stances retain their authority references;
delegated departures retain the grant and decision record IDs. Existing
alliance incidence, directed stance, actual resource and individual network
layers remain independent. Active relations survive expiry of the mandate
that formed them; pending authorizations do not.


### Open-ended society discovery (S2b.6a)

The observer now records the effective external institution limits for each
round and enumerates changes in organization status, strategy, agreements,
stances, alliances, joint activities, affiliations and environment limits.
Simultaneous affiliation and behavior changes are separately reported as
co-occurrences, not causal effects. Use `python -m sociolab society discover
society.json` to obtain an unranked catalog of exact tick/kind/index/anchor
selectors. Each selector resolves through the existing `society case`
command and retains adjacent evidence frames. The HTML timeline exposes
the same new case types. Discovery does not call a model or run a policy.


### Open membership admissions (S2b.6b)

The timeline exposes independent application and recruitment requests,
their resolution and exact consent evidence. Organization change discovery
includes membership_request transitions alongside realized affiliation
changes and simultaneous affiliation/behavior changes. An application or
invitation alone never appears as an affiliation edge; a committed admission
adds the membership edge, and withdrawal removes it. The same person may
belong to multiple organizations with separate authorizations. No forecast,
ranking, or causal attribution is introduced.


### Dynamic population boundaries (S2b.6c.1)

Population transition frames show entrants and departures, active roster and
exact membership evidence. All earlier graph frames remain anchored to their
receipt prefix. A person's trajectory starts at admission and stops at exit;
absence is not zero behavior. Population changes are selectable unranked
phenomena through the existing case/discover API and live timeline. The
organization resolver releases memberships and stale authority without
fabricating personal withdrawal decisions. Previously approved activity
settlement must precede a population-only boundary.


### Autonomous population experiments (S2b.6c.2)

The existing population boundary view and population_changes cases now also
observe boundaries resulting from independent adaptive entry and exit
decisions. Public frames describe realized entrants and departures, not
private motives. The corresponding private runner round preserves the
decision provenance, including no-change and not-due outcomes. The read-only
observer does not run any policies or score models. No observer schema change
is necessary.


### Incremental society observation source (S2b.6d.2a)

A running experiment now commits to society.sqlite3. The observer reads its
public event rows and head anchor in one read transaction, fetches only the
new receipt suffix when polling, and feeds the existing exact observer cache.
No private message bodies or run evidence enter the observation. Exported
JSON remains a standalone observation and research-case input, not a second
run-state persistence path. The SQL file itself contains private evidence;
do not share the database as a public export.


### Incremental organization replay (S2b.6d.3a)

The read-only observer retains a derived organization replay owner in
addition to its previously published frames. Both historical rebuild and
live catch-up call the same organization batch resolver. A closed tick is
resolved once per continuous observer lineage; a new multi-tick suffix is
staged and only becomes current when all requested frames pass admission.
An invalid tail does not modify earlier organization state or frames.
Exact historical network/treasury/authority evidence and frame hashes are
preserved. General network snapshot construction still materializes from
the canonical journal and is not yet fully incremental.


### Incremental personal and relation evidence (S2b.6d.3b)

Each observation now retains the effective membership/coverage and dyadic
state evidence plus current-window activity and interaction facts. It uses
the existing general snapshot materializer, sharing full canonical prefix
metadata across layers. Historical snapshot hashes, selected evidence,
known zero and same-instant conflicts retain their original meaning.
Population exit changes current eligibility without deleting old events.
Invalid tails are staged and rejected without advancing the observed prefix.
