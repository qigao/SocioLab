# R5q.4 — Mutually authenticated remote observation service

## Verified starting point

[PR #86](https://github.com/qigao/SocioLab/pull/86), exact head b04b72374b454b0d6ea2f3fe688fee9257e73a21, passed [native CI #20](https://github.com/qigao/SocioLab/actions/runs/46248420724), job 141300793833: 512 test methods, twelve core workloads and four real RPC workloads. The [retained measured RPC results](experiments/2026-11-28-llm/native-run-20-observation-rpc-metrics.json) include the complete 1,000-actor case: 2.319 seconds for twelve live submissions, 103.857 ms median and 553.239 ms p95 acknowledgement, 552.052 ms p95 submission-start-to-event-received, and 1.415 seconds waiting for the live head analysis. Both subscribers received every committed event. These are IPC runner results, not TLS or WAN latency measurements.

## One service and two explicit transports

The existing serve and rpc commands and Python service entry points select private Unix IPC when no TLS configuration is supplied, or TLS over TCP when an explicit configuration is supplied. There is no plaintext TCP listener, TLS downgrade, alternate store, graph engine, request protocol or compatibility reader. The same dispatcher, seven methods, exact committed cursors, single durable writer, change feed and isolated compute process are used. The listener selection is transport-specific; all mutations and analysis results follow the original owner contract.

The TLS listener binds an explicit IPv4 address and port 1..65535, without automatic public binding. The client connects to host:port and verifies the explicitly configured expected DNS name or IP against the server certificate SAN. Python's standard SSLContext/OpenSSL provides encryption and mutual authentication; minimum TLS version is 1.3 on both sides, client certificates are required, each side trusts only its explicitly configured CA/CRL trust bundle, and common-name fallback is disabled on the client. Server TLS session tickets are disabled. There is no option to disable verification.

## Authorization

In addition to CA-chain validation, the server computes the SHA-256 digest of the authenticated client's leaf certificate DER bytes and admits only explicitly listed method names for that certificate. A trusted but unlisted certificate and an unauthorized method both return FORBIDDEN without reaching the mutation, query or long-poll operation. No wildcard, default role, inherited privileges, identity inferred from a certificate CN, or in-band grant changes. At most 128 principals. Permissions can be independently limited to submit; head/changes/next/analysis; health; or shutdown, or any explicitly authorized subset. Health is an independent method grant, not inherited from head, submit or shutdown. All successful outputs remain aggregate synthetic observations. This is per-method authorization for one store, not per-actor, per-tenant or multi-store authorization.

Certificate/key/CA-and-CRL trust bundle paths are required; each configured private key must be a regular nonsymlink file owned by the effective user with no group/other mode permissions. The configured files and directories must be protected by the operator. Key files must be loadable without interactive passphrase prompts. The trust and permission configuration is fixed at service startup; rotate certificates, update CRLs or change permissions by explicit controlled restart. A new leaf certificate has a new fingerprint and requires an explicit grant. [R5q.5b](observation-audit-credentials.md) directly replaces TLS configuration v1 with v2, requires chain CRL verification in both peers, and requires a fresh durable operation audit file per TLS listener. There is no automatic CRL fetching, OCSP service, key distribution or external identity provider.

### Server configuration

Example server.json (replace the fingerprint placeholder with the exact 64-character lowercase SHA-256 hex digest of the allowed client leaf certificate):

```json
{
  "schema": "sociolab.observation-tls-server.v2",
  "certificate": "/private/pki/server.pem",
  "private_key": "/private/pki/server.key",
  "trust_bundle": "/private/pki/client-ca-and-crls.pem",
  "audit_file": "/private/audit/listener-0001.jsonl",
  "permissions": {
    "<client-leaf-sha256-hex>": ["head", "changes", "next", "analysis"]
  }
}
```

Provision a separately authorized shutdown principal if remote graceful shutdown is required. The ACL is deny-by-default. Keep the private key and configuration outside the observation store.

### Client configuration

```json
{
  "schema": "sociolab.observation-tls-client.v2",
  "certificate": "/private/pki/reader.pem",
  "private_key": "/private/pki/reader.key",
  "trust_bundle": "/private/pki/server-ca-and-crls.pem",
  "server_hostname": "observation.example.internal"
}
```

```sh
# Server: explicit interface; only use a trusted network/firewall boundary.
python -m sociolab observation serve private-store 127.0.0.1:9443 \
  --tls-config /private/pki/server.json --checkpoint-key cache.key

# Client: server_hostname must match the deployed server SAN.
printf '{}\n' > params.json
python -m sociolab observation rpc 127.0.0.1:9443 head params.json \
  --tls-config /private/pki/client.json
```

The Python API is call_observation_service(address, method, params, tls_config=config). The existing IPC call remains the explicit local transport. No application credentials are transmitted in a request body. TLS failures propagate as transport errors; authorization errors are explicit service errors. A failed handshake cannot execute a request or consume a long-poll slot.

## Capacity and failure handling

TLS handshakes run in admitted handler threads after acquiring the same 16-client budget, never in the accept loop. A stalled or untrusted handshake occupies one bounded client slot and uses the existing 10-second socket timeout; excess connections close without spawning another handler. Handshake errors close the connection, not the owner. The eight-waiter budget, 5-second long-poll maximum, 1 MiB request and 64 MiB response limits and fail-stop durable mutation policy remain. One LF-framed request/response per connection; no plaintext half-close on the TLS client. An incomplete encrypted response fails; a lost acknowledgement is resolved by exact request retry, not speculative recovery. The successor [R5q.5 supervised runtime](observation-supervised-runtime.md) provides Linux kernel parent-death signaling, a 30-second compute watchdog and a separate 20-second socket lifetime watchdog. No unconditional latency SLA, hard storage-operation deadline, DDoS protection or public-network deployment claim is made.

## Native acceptance

Add three focused actual TLS regressions to the existing workflow, generating temporary EC certificates and two temporary CAs with the runner's openssl command. The actual CLI service and RPC client must work with a trusted, correctly named server; exercise independent reader, publisher and shutdown-only principals, trusted but unlisted certificate rejection, unauthorized mutations and shutdown, real concurrent delivery, idempotent retry, exact offline page and structural analysis equality. Reject incorrect server SAN, untrusted server CA, untrusted/missing client certificates, TLS 1.2 and plaintext TCP, and malformed ACL/private key permissions. Demonstrate that a pre-handshake stalled TCP client occupies the client slot and excess connections are rejected without killing the service. No mock TLS provider or new CI workflow. No new runtime dependency beyond the standard SSL module; openssl CLI is a test-fixture dependency only.

Retain the 512 existing regression tests, twelve core benchmarks and four real IPC service benchmarks. [CI #21](https://github.com/qigao/SocioLab/actions/runs/46249834539) passed all 515 tests and sixteen existing workloads at aaae14c642d9947cea9a73695202a5bc5eac45d9. The [native evidence](experiments/2026-11-28-llm/native-run-21-observation-tls-validation.json) records all three TLS tests and IPC timing, not TLS latency. This stage validates the encrypted remote interface on loopback, not WAN performance, production authentication lifecycle, external human observation admission or causal/empirical qualification. Next: hard execution/connection deadline and process-supervisor ownership, operational audit and credential lifecycle, followed by measured TLS service workloads.
