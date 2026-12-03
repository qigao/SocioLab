# R5a: Longitudinal observation protocol and private collection preflight

Refs #23 and [R4m independent estimator reference](joint-rsiena-estimator.md).

## Numerical reference milestone

[Estimator Reference CI #1](https://github.com/qigao/SocioLab/actions/runs/46218964357) passed 304 core and 13 native methods on `192207065efe41a3b7118ee7a36cea07fcb45087`. Preserve the exact [native report](experiments/2026-11-28-llm/native-run-1-joint-rsiena-estimator.json), result hash `sha256:4001009b8f50cc5f1ee8b1478e06349678d1ca7eed2671a77cc6cf9dcaca28a0`. Both ordinary-calibrated independent optimizers converged on both generated panels; all four fixed-estimate crosschecks completed, and 0/60 cross-engine moment mean differences exceeded the registered four-MC-SE screen. The independent moment screen passed 4/4 for cusna and 3/4 for RSiena. One RSiena check had maximum absolute individual convergence ratio 0.10612685, above 0.1. This exception is retained; full estimator equivalence is not established.

The behavior similarity estimates remain weakly informed (panel B: cusna -5.6900894, SE 5.7080437; RSiena -5.8220820, SE 6.2026235). Numerical agreement is not evidence of a real influence effect. Stop increasing synthetic numerical budgets; address population definition, measurement coverage and actual longitudinal research readiness.

## Initial collection scope

This is a narrow, voluntary adult research protocol for nonsensitive shared-task observations, with a closed roster of 2–1,000 study-local pseudonymous actors and 4–20 equally spaced planned UTC checkpoints. The expanded synthetic observation bridge trial has additional bounds; see [R5o large sparse validation](observation-large-sparse-validation.md). The choice of four or more waves is a software profile, not a scientifically established minimum sample size. Researchers must establish applicable consent/authorization, source rights, independent measurement procedures, study purpose, data minimization, secure storage, retention, access and withdrawal procedures *outside* SocioLab. No participant data have been acquired. Do not use this example for covert monitoring, employment decisions, identifying or ranking real people, or infer sensitive beliefs/traits. No external documents, identities, contact information, message text, or identity mapping are accepted by this narrow packet format. The protocol includes only an opaque external decision reference, not the approval document or identifying information.

Keep research materials, identity mapping (if needed), and packets in the authorized private environment, not GitHub/CI artifacts. Pseudonyms and hashes are not anonymization. Even aggregate counts can disclose information for a small group; the preflight is private, not approved for public release. A syntactically valid research-use declaration is not verified consent or a legal determination. The module does not authenticate source independence or timestamps. Withdrawal blocks the candidate and requires the study's separately governed procedure; it does not automatically erase retained data or establish a right to use earlier observations.

## Collection and source boundary

Freeze the protocol before the first declared wave. Record a fixed population definition, nonsensitive task purpose, separate relation and behavior source-system identifiers, instrument revisions, relation definition, ordinal behavior specification and rubric reference, all wave observation times and receipt deadlines, authorization decision reference and declared retention deadline. The registered protocol hash binds actor order, both measurement definitions and the schedule. Do not extend or edit a frozen protocol without a separately reviewed new version.

Each wave has two independent **declared** source packets:

| Stream | Required payload |
| --- | --- |
| relation | Sparse directed rows in exact frozen actor order: `known` holds sorted, disjoint, nonadjacent half-open target-index runs; `positive` holds sorted unique positive target indices inside those runs. Known nonpositive targets are explicit zero; outside the runs is unknown. Self dyads are excluded. |
| behavior | One exact integer ordinal observation or null per actor, according to the frozen scale and rubric. |

Both packets contain the same explicit actor order, separate source revision, declared observation time, actual reported receipt time, and per-actor status (PRESENT, ABSENT, UNKNOWN, WITHDRAWN). Nonpresent actors have no known incoming or outgoing dyads and unknown behavior values; never fill missing rows with zeros. Repeated independent source revisions and multiple packets for one stream/wave are ambiguous in this first sealed-packet profile. Corrections must be handled and reviewed externally rather than silently overwritten. Do not infer directed ties from utterance counts, shared topics, sentiment, attendance, LLM labels or network projections. Keep all language analysis separate.

The [fictional example](../examples/observation/fictional.protocol.json) is invented, not a study approval. It uses future dates solely for a reproducible example.

```bash
PYTHONPATH=src python -m sociolab observation freeze examples/observation/fictional.protocol.json > frozen.json
PYTHONPATH=src python -m sociolab observation template frozen.json --stream relation --wave-id w0 > relation-w0.json
PYTHONPATH=src python -m sociolab observation template frozen.json --stream behavior --wave-id w0 > behavior-w0.json
```

The generated packet v2 templates are intentionally unfilled (all actor statuses UNKNOWN, empty relation runs/positives, null behavior values, null receipt and revision). They are private collection forms, not accepted evidence packets. In an actually authorized study, separate collectors supply exact actor order, states, measurements, source revision and receipt time according to the registered instrument. Assemble only the actually supplied, reviewed packet objects into a JSON array in private storage. A blank template is not a completed packet.

```bash
PYTHONPATH=src python -m sociolab observation preflight frozen.json packets.json --as-of 2027-01-30T00:00:00Z
```

The explicit analysis instant determines which receipt windows are closed; future receipts are rejected. Late packets are counted as late and do not enter the on-time candidate. Missing, unknown, explicit zeros, actor-status disagreements, open windows and withdrawal remain distinct. The preflight does not fit, create a network edge or admit an observation. If every planned wave is closed and complete with both sources aligned and all actors present, validate the original typed LongitudinalPanel and CoevolutionSpec locally. Require observed ordinal extrema to match the declared scale and reject wholly symmetric waves for the existing directed model profile. Return the candidate panel fingerprint only, not its rows. READY_FOR_SEPARATE_REVIEW is structural readiness, not approval to use the data. External declarations always retain authorization_verified=false, participant_consent_verified=false and observations_admitted=false.

The only accepted source packet schema is `sociolab.observation-wave-packet.v2`. See [sparse ingress](observation-sparse-ingress.md) for the active representation and scale gate. The v1 matrix input has been removed; the original historical evidence below remains historical.

## Verification and next gate

Twelve new tests plus 304 preceding (316 planned). Verify exact preceding independent fit archive, complete candidate binding to original panel, missing/late/unknown/zero distinctions, explicit roster order, independent source/instrument bindings, closed/pending windows, ordinal bounds, withdrawal, candidate model boundaries, duplicate rejection, frozen protocol replay and actual CLI invocation. Exercise the fictional protocol and blank forms in CI. No actual participant data are used. The existing fitting algorithms and default dependencies are unchanged; preserve dedicated previous numerical-reference workflows and archived actual evidence rather than rerun expensive numerical studies in this collection-protocol CI.

Next: obtain independently reviewed authorization and a concrete nonsensitive longitudinal research instrument, collect only voluntary authorized observations, and review the actual coverage and source provenance before any separate admission or analysis. Do not claim that a real study has started or any real observation is admitted.
