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

Next: S1d.2 live delivery to the same observer interface and
phenomenon discovery, followed by on-demand analysis. Keep the
separate earlier model-evaluation removal audit active.
