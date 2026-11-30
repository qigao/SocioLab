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

Next: S1e.2 — researcher-selected multistep scenario runs and
side-by-side observation timelines, then larger independently
acting societies. Dedicated pre-R7 evaluation removal audit remains
outstanding.
