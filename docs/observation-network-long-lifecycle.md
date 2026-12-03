# R6f.6b — Long-schedule live model restoration and owner restart

Refs #23. Stacked on [R6f.6a PR #123](https://github.com/qigao/SocioLab/pull/123), [native CI #66](https://github.com/qigao/SocioLab/actions/runs/46332666507) SUCCESS at exact HEAD `2536a7dd48855ddcf146135fc4f50a09c9209042`. [Retained native evidence](experiments/2026-11-28-llm/native-run-66-network-live-lifecycle.json) confirms actual IPC initialization, refit, immutable issuance and withdrawal; the previous short fixture did not have enough scheduled origins to restore an archived model.

## Capacity contract

The raw registered observation protocol permits twenty waves; the fixed
network tracking registration already limits the number of simultaneous
registered views to sixteen. Each bridge wave occupies one such view.
Expose the existing fixed-view limit as MAX_REGISTERED_VIEWS and derive
the bridge wave limit as min(protocol.MAX_WAVES, MAX_REGISTERED_VIEWS).
This replaces the separate old eight-wave bridge cap; it does not increase
the underlying tracker limit or admit an unbounded view schedule. The
checkpoint budget (65 including initialization), derived journal budget
(12,000 combined records), actor limit (1,000), transport byte budgets and
ownership contract are unchanged. These independent budgets are not a
guarantee that their maxima can be attained simultaneously.

Use the existing owner and incremental projection. There is no second
writer, window rollover, protocol rewrite, alternate estimator, new
checkpoint format or additional CI workflow. The 17-wave control is
valid for the raw protocol but rejected by the bridge. The actual native
fixture uses all sixteen bridge views and 48 ordinary receipts before
withdrawal (two packet submissions and one closure per wave).

## Actual recovery and recurrence control

Use the previously selected Compact policy, unchanged monitor thresholds,
three initial and rolling waves, one direct forecast horizon, support
eight and activation gap two. Register 16 waves for four pseudonymous
actors. The synthetic source supplies two disjoint directed four-edge
cycles A and B; observed endpoint states are:

| Wave indices | Observed network |
| --- | --- |
| 0–5 | A |
| 6, 7, 8 | B, A, B |
| 9–10 | B |
| 11–12 | A, B |
| 13–15 | B (one missing dyad at 15) |

No generator phase label is supplied to the live consumer. At w6 the
rolling two-transition training history has one stable and one changed
endpoint pair, yielding conditional present probabilities .25 and .5 for
the absent and present strata. At w8 both training transitions change,
yielding .5 and 0. The older w6 epoch is evicted, preserving the initial
and newly active epoch within the capacity-two archive.

Expected activation schedule (arithmetic control, not a measured result
until CI actually runs):

| Origin | Action | Epoch |
| --- | --- | --- |
| w2 | Initialize | Initial |
| w6 | Refit | First changed epoch |
| w8 | Refit | Sustained change epoch; evict w6 |
| w10 | Reuse | Initial |
| w12 | Reuse | Sustained change epoch |
| w14 | Reuse | Initial |

The two matured contiguous shadows at each reuse supply matched complete
risk comparisons and satisfy the registered Brier gain. An epoch's
probabilities and training cursors never change upon reactivation. The
two actual cycles of shocks and stable intervals exercise both directions
of model reuse, not merely the ability to perform another refit. The w15
loss withholds complete Brier and cannot retroactively authorize a switch.

## Restart boundary

After w8, stop and restart only the observation-service owner, retaining
the original caller-process NetworkForecastConsumer. The owner replays
its authoritative receipts; the existing consumer resamples the same
head and continues. No duplicate fit, score or activation is allowed.
This verifies source-owner restart with a surviving consumer, not a
persistent model registry or recovery after consumer process loss.
R6f.6a still blocks cold initialization after the original first issuance
opportunity. A later durable consumer registry must bind the exact
issued artifacts, activation history, pinned receipts and withdrawal
status without manufacturing a forecast at an old origin.

## Native acceptance

One substantive additional test in the existing network suite (twelve
discoverable methods). Use real private IPC, all sixteen views, 13
canonical and lifecycle issuances and 13 matured targets, the above exact
activation controls, archive-capacity eviction, archived-model reuse,
immutable forecast and score hashes, actual owner shutdown/restart and
sticky withdrawal clearing. Preserve all prior tests and benchmark
workloads, including the existing checkpoint and derived-record limits.
No installer/consumer project or redundant workflow. No real-source
admission, production model qualification or latency SLA.

[Native CI #67](https://github.com/qigao/SocioLab/actions/runs/46334325792) SUCCESS at exact HEAD `d00b9d17374bc65cb3f55464835fc770c7ab63e9`. All twelve network tests executed. [Retained native evidence](experiments/2026-11-28-llm/native-run-67-network-long-lifecycle.json) confirms the six prescribed initialization/refit/reuse actions, thirteen issued and matured forecasts, 48 ordinary receipts, owner restart with the surviving consumer and withdrawal clearing.

## Next R6f.6c

[Authenticated lifecycle checkpoint](observation-network-lifecycle-checkpoint.md) preserves genuine issued artifacts across consumer-process loss and maintains the exact source receipt boundary. No backdating or production qualification.
