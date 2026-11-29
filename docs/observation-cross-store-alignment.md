# R6d.2 — Explicit synthetic cross-store alignment

## Verified predecessor

[PR #98](https://github.com/qigao/SocioLab/pull/98) passed [native CI #37](https://github.com/qigao/SocioLab/actions/runs/46266497727) at `5b9d1669e6f45518f2cac93f8b493d9bc980a8ae`: 528 methods and twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-37-aligned-source-layers-validation.json).

## Binding contract

Reuse the existing R5 private receipt store and R6 semantic panel. Neither becomes authoritative for the other. The new offline derived report requires:

- The exact frozen R5 protocol hash and semantic plan hash.
- A caller-declared bijection from every opaque R5 actor token to every canonical semantic-plan actor. No matching by name, text, graph position or similar IDs.
- Explicit source clock: {"kind":"utc"} for a UTC journal; for a tick journal, its exact run ID, explicit UTC epoch at tick zero and positive integer seconds per tick. Arithmetic uses exact UTC microseconds. No clock guessing or resampling.
- Explicit mapping of every scheduled semantic wave to a consecutive ordered R5 planned wave. Each observation point must equal the mapped semantic window start; both window end and R5 receipt deadline must be no later than the semantic wave's declared availability. Preserve gaps rather than invent continuity.
- An exact strictly increasing R5 commit cursor for each issued semantic wave. The cursor must replay from the original store, close the mapped observation window, and have a declared receipt/advance instant no later than that wave's availability. These are selected prefixes, not proof of complete receipt inclusion or actual historical issuance.

The binding also carries the explicit cooperation and trust directions required by R6d.1. Its digest binds all settings including the private identity map; only the digest, not the mapping, is returned. Both source systems remain synthetic-only. The identity and clock declarations are not independently authenticated.

## API

```python
from sociolab.observation_alignment import analyze_cross_store_alignment

report = analyze_cross_store_alignment(
    observation_store_path, dataset, semantic_store, plan, panel,
    binding={
        "schema": "sociolab.synthetic-cross-store-binding.v1",
        "protocol_hash": frozen["protocol_hash"],
        "plan_hash": plan["plan_hash"],
        "actor_map": explicit_private_bijection,
        "clock": {
            "kind": "ticks",
            "run_id": dataset.clock["run_id"],
            "epoch_utc": explicit_tick_zero_utc,
            "tick_seconds": explicit_integer_seconds_per_tick,
        },
        "wave_map": explicit_planned_wave_mapping,
        "state_directions": {"cooperation": True, "trust": False},
    },
    cursors=exact_selected_r5_cursors,
)
```

## Analysis and governance

The R5 service must be stopped or the store otherwise exclusively available. Replay the entire R5 authoritative checkpoint chain once under its existing exclusive lock; capture the selected point measurements at the verified cursors. Release the lock before the joint calculations. Verify the semantic panel through the existing exact prefix replay. This is not a live RPC, cross-store transaction, synchronized clock service, or authenticated availability attestation. The report records the checked R5 head; a later commit or withdrawal requires a new evaluation. If withdrawal is already present anywhere in the replayed R5 history, withhold the entire joint report, even when older selected cursors preceded withdrawal. Semantic candidate revisions retain their original historical replay semantics; they are not participant-consent decisions.

Use the original R6b incident gains/losses to derive incoming/outgoing degree direction across two selected observation points, independently requiring complete relevant incident dyads. Use the original ordinal values for the behavior direction, with null for missing/late/retracted observations. A cross-source actor status disagreement at either R5 endpoint makes all three R5 measures unavailable for the pair. Reuse the original R6d.1 source-layer calculation with its exact native roster, coverage and exposure gates. Join in the explicit actor mapping order; no individual rows or raw measurements leave the analysis function.

For each adjacent issued wave pair, cross-tab each of the three R5 directions (ordinal behavior, incoming degree, outgoing degree) against each distinct semantic-layer direction (cooperation, trust, communication, conflict, participation and selected person/topic expression action counts). Retain the 3-by-3 tables, comparable actor counts and disjoint left/right/both missing counts. Each wave binds its R5 cursor and stream coverage, semantic wave hash and receipt cutoffs, window and aggregate source-layer measurement metadata. Preserve the R6d.1 result hash and pending slots. The source units remain separate. No inference of causal influence, personal motives, latent ties, continuous events or future prediction. Not public-release safe.

## Native acceptance

Add one substantive existing semantic-panel test using actual local R5 store commits and the existing semantic receipt/panel implementation. Exercise a nonidentity three-person bijection, exact tick conversion, genuine close cursors, two historical waves and a later partial wave; check direction tables, separately missing incoming/outgoing/ordinal counts, exact historical wave/table replay, identity/clock/wave/cursor mismatch and future receipt rejection. Then commit a real withdrawal after those selected cursors and require the whole joint report to withhold. Preserve all prior R6a–d.1 gates. No new workflow, dependency, persisted format or writer operation. 529 planned methods and the same twenty original workloads. [Native CI #38](https://github.com/qigao/SocioLab/actions/runs/46267640103) passed at exact head `7bd10f2eb3ade3116b704b7d4dda318bc2420488`: 529 methods and twenty workloads. [Retained native evidence](experiments/2026-11-28-llm/native-run-38-cross-store-alignment-validation.json).

## Next

[R6d.3](observation-live-alignment.md) supplies a bounded live consumer using exact committed observation cursors and explicit semantic issuance, without a second writer or a falsely atomic combined view. Independent scientific reference and out-of-time validation still belong to R6e; no real human data admission or empirical qualification is claimed.
