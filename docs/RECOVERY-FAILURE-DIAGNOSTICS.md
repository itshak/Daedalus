# Recovery failure diagnostics

Recovery status is not token validity. The saved-session worker's reachability
preflight is only a network observation; a worker is authenticated only after
its existing identity attestation succeeds.

The durable recovery journal records a fixed outcome reason. In particular:
- `token_unavailable`: the configured provider reported no usable credential.
  This does not establish remote expiry or revocation.
- `credential_check_error`: the provider raised an error. The claimed epoch
  is resolved to failed rather than being stranded in attempting.
- `network_error` / `ipc_unavailable`: existing bounded retry policy applies.
- `challenge_required`, `identity_mismatch`, `needs_assistance`,
  `rate_limited`, `task_ambiguous`: retain existing safety fences.
- `verified`: the existing verification path succeeded.

Each committed outcome emits a sanitized account reference, phase, reason and
attempt count. The saved-session restore loop additionally emits aggregate
reason counts, distinguishing supervisor-owned recovery from missing
bindings, owner conflicts, unreachable worlds, and startup failures.

No raw exception messages, credential values, email addresses or cookies are
included. No retry policy, session ownership checks, rate limits or task
reconciliation fences are relaxed. A failed epoch requiring operator
intervention stays failed until an authorized recovery action.

Regression tests use synthetic state and mocked providers, never the game
network. They cover durable provider failures, absence of credential leakage,
and classified skips without worker startup. Existing full CI covers the
journal, retry bounds, restarts and task receipt fencing.

## API availability and concurrent failure handling

Authenticated recovery-status reads include `server_credential_status`
(`available`, `unavailable`, `provider_unconfigured`, or `provider_error`).
The older boolean remains for compatibility, but only indicates local
availability, never actual remote validity. A provider exception for one
account no longer prevents other accounts' status from being returned.

An unexpected worker-start exception is recorded as `worker_start_error`
and remains terminal. Recovery approval revocation during either the
availability check or worker startup is respected. No credential or raw
exception details are returned, and existing session-ownership, retry and
task-replay rules remain unchanged.
