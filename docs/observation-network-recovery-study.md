# R6f.5d — Prospective recovery by archived model-epoch reuse

Refs #23. Stacked on [R6f.5c PR #120](https://github.com/qigao/SocioLab/pull/120), [native CI #62](https://github.com/qigao/SocioLab/actions/runs/46326910297) SUCCESS at exact head `3c3ec7b74239158045d4a6f3d9a92786bce4008c`. The [retained phase evidence](experiments/2026-11-28-llm/native-run-62-network-adaptation-phases.json) shows that, in the transient regime-change reference variant, the recovery-phase Brier loss exceeds the fixed comparator by approximately .107, .137 and .099 for horizons 1, 2 and 3, respectively. Each value is a mean over two synthetic trajectories, not a population estimate. This motivates testing recovery, not tuning on those trajectories.

## One estimator and matched comparator

The existing adaptation tracker still issues, scores and summarizes its four original arms: fixed, expanding, rolling, drift-triggered. An explicitly registered recovery experiment attaches one additional recovery-aware arm using the same epoch and score arithmetic. All five arms share the canonical committed trajectory, monitor, horizon, origin risk, and target cursor. There is no new network generator or alternative predictor.

Register the recovery study with two to four adaptation scenarios, distinct schedules and disjoint new seeds, a contiguous shadow-origin count of 2–4, positive Brier gain and an archive capacity of 2–6 per horizon. Every scenario must contain a baseline-rate return and share the other frozen settings. The plan digest covers the scenarios and all decision parameters. The original selected monitor policy is reused unchanged.

## Archive and prospective shadow predictions

At initialization the archive retains the first fitted epoch. Each successful refit adds the newly fitted rolling epoch. On overflow, preserve the initial and new active epochs, evicting the oldest remaining inactive epoch with epoch hash as the deterministic secondary order. An archived model is an immutable trained probability table bound to its historical training cursors and hash, never a stored network topology or a regenerated fit.

At each committed forecast origin, issue the active model and save the complete set of retained epoch probabilities as shadow forecasts against the same current risk. An epoch can enter the shadow set only after it has actually been trained and activated. Score those saved predictions only when the canonical target matures. Scores bind forecast hash, origin index, horizon, target cursor, candidate coverage and complete-universe Brier. An evicted candidate cannot return unless a new refit creates another epoch; historical forecast and score records remain unchanged.

## Recovery-sensitive decision

Use only the latest completed monitor comparison for the current cursor. No latent phase labels or true generator rates enter the decision. At each horizon independently:

1. Require fresh estimable monitor evidence, the original minimum gap since the last **activation**, and complete recent history. Missing or stale evidence holds the active epoch.
2. Compare the current archive on exactly the last K contiguous scheduled, matured origin shadows. The last target cursor must equal the current committed cursor. Never skip an unavailable origin. An epoch must have a saved complete-universe score at every origin in that window to be comparable.
3. If the active model lacks complete prospective evidence, wait. This prevents repeatedly replacing a model before it has any matched observations of its performance.
4. If another retained epoch improves mean Brier over the active epoch by at least the registered margin, activate the best one. Tie order is lowest loss, oldest training end index, then epoch hash. Restoration is permitted even when the persistence sentinel is within threshold.
5. Otherwise refit only under the original fresh crossed-alarm rule and its complete rolling-history and supported-state gates. If neither condition is satisfied, keep the active model.

Record the exact comparison origins, shadow score hashes, availability counts, aggregate losses, monitor evidence, old/new active epoch hashes, decision status and eviction. Reuse changes activation time but performs no new logical training fit. The gap applies to both reuse and refit. The research archive is bounded; historical evidence retained in this finite experiment is not a production storage design.

## Evaluation

The existing full-universe Brier and exact phase partition are used for the added arm. Compare recovery-aware minus drift-triggered and fixed, including pure recovery-phase targets and boundary-crossing horizons. Summaries preserve null scores when any required origin is incomplete, and distinguish activation-origin phases from target phases. Report refits, reuses, evictions, waiting for prospective active evidence, and paired logical training work. Logical fit counts do not measure actual wall time or shadow-score overhead. A positive Brier difference is worse. No claim of restored social ties or recovery of the original topology follows from a return to the baseline transition-rate mechanism.

## Native acceptance

A substantive test on 12 newly registered trajectories (two seeds for each of three conditions in each of two scenarios), 12 actors, 20 waves, three horizons, 14 forecast origins, 42 matured scores per trajectory and 480 actual receipt commits. Transient and recurring pulses use onset w10, baseline .06, a .55 or .50 pulse, and explicitly registered baseline-rate intervals. Both observation-loss and stationary controls keep the baseline latent mechanism; loss hides three outgoing rows after onset. Reuse the #59 selected policy, initial/rolling history four, support eight, gap two, two contiguous shadow origins, gain .01 and capacity three.

Check exact immutable forecast/epoch/shadow hashes, archived candidate identity, chronological issuance and maturation, independent Brier reconstruction, matched full-universe evidence, archive eviction and preserved initial epoch, deterministic reuse, minimum activation gap, no switches on observation-loss windows and phase-matched aggregate reconstruction. Independent seeded arithmetic predicts the initial-epoch reuse at w14 on the one-step transient/recurring changed trajectories and renewed archived-epoch reuse at w16 on the recurring trajectories; verify these against actual receipt-derived execution rather than claiming them as measured results. Do not require general superiority of recovery or assert statistical qualification.

[Native CI #63](https://github.com/qigao/SocioLab/actions/runs/46328542154) completed successfully at `73ff9b9186aecc17fe404f4378a424622dd943ef`, but its network suite ran only the eight preceding methods: the new recovery test was accidentally declared at module scope and unittest discovery omitted it. Do not count #63 as recovery acceptance. Corrected the test declaration to be a method of NetworkHorizonForecastTests; the suite now contains nine discoverable methods. An independent local calculation of the fully observed changed trajectories confirms the predicted w14 and w16 one-step reuses and at least one archive eviction; this is not a native integration run. The corrected exact-head CI must execute the new test and emit NETWORK_RECOVERY_JSON before R6f.5d is accepted. GitHub clone remains blocked by DNS in the local execution environment. Existing CI workflow, dependencies, local raw receipt route, 20-wave and eight-wave live IPC limits unchanged. No production update. Next: evaluate recovery-aware policy parameters on a separately registered selection set and untouched held-out change schedules, accounting for shadow work, missed recovery and false switches before any deployment decision.
