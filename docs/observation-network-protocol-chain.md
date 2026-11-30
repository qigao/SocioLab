# R6f.6h — Bounded multi-generation protocol renewal chain

Refs #23. Stacked on [R6f.6g #129](https://github.com/qigao/SocioLab/pull/129)
at exact HEAD `2e35736f27122da01f2043af83def2598c77c024`; [native CI #74](https://github.com/qigao/SocioLab/actions/runs/46351352630)
SUCCESS. [Retained actual evidence](experiments/2026-11-28-llm/native-run-74-network-protocol-renewal.json)
binds two protocols, 26 waves, eight genuine successor forecasts and eight
scores, with zero cross-protocol targets.

## One ordered registration and runtime

Replace the two-segment renewal entry point with one explicit list of
generation supervisor configurations, one ordered frozen renewal plan per
edge, and a full deadline pin prefix per predecessor. No compatibility
wrapper or duplicate engine. Each protocol remains frozen, synthetic,
chronologically nonoverlapping and limited by the existing live bridge
capacity. All source/checkpoint roots are disjoint and all keys lie
outside them. Distinct generations have independent plans, authorization
declarations, source receipts, forecast/score/model identities and
withdrawal scope.

Register a generation capacity (2 to 16) and total committed checkpoint
byte budget at the first renewal; subsequent appends must retain that
policy. Reserve each individual supervisor's registered budget against
the chain budget before opening or creating any generation. The maximum
16 generations is an explicit operational bound on concurrently held
directory locks and ancestor source checks, not a claim of unlimited
study length. The tip is initialized only against an empty source, all
prior generations must be fully drained. Each link authenticates the
previous owner's binding hash (including its own preceding link), final
pin, retired report hashes, and the same policy. Thus an existing prefix
can be extended prospectively without rewriting it, but a linked middle
generation cannot serve as an unbound root or change the reserved policy.
No migration decoder or external rollback-proof/fork-prevention ledger.

## Governance and resources

Check every ancestor, in order, before sampling the tip. Each uses its
own canonical exact source replay; no cross-protocol sampling
transaction. Old model state is not expanded. Release each ancestor's
reader caches and receipt indexes immediately after its check, while
retaining ownership locks and authenticated checkpoint identities. Only
the tip retains active model/replay state. This trades bounded resident
ancestor state for repeated bounded ancestor source replay per refresh;
it is not a throughput optimization. Every ancestor service must remain
reachable. The chain result includes separately scoped ancestor heads,
handoff identities, actual committed JSON bytes and reserved capacity;
no aggregate accuracy or cross-protocol statistical comparison.

An error or sticky withdrawal immediately prevents tip publication and
clears all open model/reader state. The affected protocol's own window
supervisor retains its existing coordinated tombstone/restart semantics;
other generations are not erased on inferred identity or consent.
Directory locks release on context exit. No proactive offline governance,
cross-source transaction, global retention deletion, autonomous service
or arbitrary chain fork detection. The root owner is trusted; a separate
source service can still accept independently authorized inputs.

## Native acceptance

Extend the same substantive IPC rollover/renewal control to three real
services and 16+10+10 waves. Append the third generation within the
original three-generation, 24 MiB reservation. Reject over-capacity,
over-budget, changed budget, and a truncated chain starting at the
linked second generation. Require the first two authenticated report
identities and file bytes to remain unchanged, one actual sampled head
per generation per refresh, no retained ancestor model/reader state,
measured committed JSON bytes within the reservation, independent
initialization and eight third-generation forecasts and scores.
Restart during the third-generation overlap. Withdraw the first
generation, interrupt its second tombstone, complete that protocol's
cleanup after explicit reopen, reject the full lineage resume, and
preserve both descendant file sets. Expect 36 waves, 26 genuine
forecasts, 46 scores and zero cross-protocol targets in this fixture.
Counts are distinct scoped test artifacts, not a pooled accuracy metric.

Exact new HEAD native CI pending. No full local native execution.
No new dependency, workflow, installer/consumer test or production model
qualification.
