# Implementation evidence — initial shadow model

## Source baseline

Inspection on 2026-12-09: the proposal checkout was at d225483 (proposal commit).
Remote main was 7852c3501ccc5650c793510b4298ebc0c13d450d, its parent.
The older main checkout on the development host was behind its local remote-tracking
branch and was not used for implementation. The installed source checkout reported
d418973f7b302ffa1206967b80b1176945539087; this is installed-source evidence, not proof
of the executable revision of a running service.

Outstanding remote-tracking diagnostic heads inspected:

| Branch | Head | Disposition |
|---|---|---|
| fix/recovery-failure-observability-20261208 | f2f2375 | Equivalent subject merged on main as 7852c35; verify patch parity |
| fix/exact-identity-diagnostics-20261208 | 25c8d3e | Review exact verification changes |
| fix/recovery-status-isolation-20261208 | 49c9739 | Review failure isolation and test sandbox changes |
| fix/recovery-live-owner-diagnostics-20261209 | 920c2c3 | Includes installed d418973 and two later changes; preserve and reconcile before rollout |

GitHub CLI did not have an authenticated account in the execution environment.
PR/CI results are unverified. Do not merge or replace the installed revision based
on this inventory. Active changes complete-daedalus-automation-platform and
verify-live-warehouse-account-status remain open.

## Observed source ownership and lifecycle coupling

- API create_app/monitor_lifespan starts TaskController, ExistingSessionRecoveryMonitor
  and RecoverySupervisor, and shuts down those components and BrowserCookieWorkers.
  Thus API-only restart currently tears down worker ownership.
- AccountSessionCoordinator owns in-process phases and world/player host-local
  leases; it must remain authoritative until a reviewed replacement exists.
- RecoveryWorkers and BrowserCookieWorkers manage child process handles and routes.
  RecoverySupervisor observes IPC, controls recovery epochs, and calls workers.close
  during shutdown. ExistingSessionRecoveryMonitor and AssistanceBroker retain their
  verification gates.
- RoutedAccountIPC and ExistingIPCClient provide engine routing and scoped
  validation. Process liveness alone cannot replace those checks.
- API health, account/session status, connected-accounts, recovery status and
  desktop/web views currently report overlapping facts. The health count reflects
  owner phase, not independently verified current account availability.
- Installed unit names: daedalus.service and daedalus-vnc-private.service.
  Actual unit configuration and executable revision are not yet verified.
  No service restart, production account query, runtime log or secret access occurred.

## SQLite source inventory (not production data)

RecoveryStore uses schema version 2: policies, events, desired_jobs,
login_attempts, fixed_transfers and fixed_transfer_chunks,
warehouse_fill_recovery and warehouse_fill_verified, production_runs,
production_cities, production_stages, production_reconciliations and
resume_receipts. Task control journals requests and queued_requests.
Task telemetry stores logical_tasks and receipt_events, plus task_metadata,
execution_runs, domain_events, telemetry_health and retention_checkpoints.
These remain untouched. Full transaction-boundary and migration inventory is pending.

## Implemented slice

- lifecycle_observation.py: immutable typed observations, fixed reason taxonomy,
  pure versioned projection with unknown/stale handling, shadow register with
  account scoping, revision ordering and idempotent identical writes.
- GET /api/v1/accounts/{account_id}/lifecycle: read-only projection behind existing
  bearer authentication and configured-account scope; trusted in-process source
  injection only, 30-second initial freshness window, safe 503 error.
  No source is configured by the CLI or production runtime. Missing evidence
  returns unknown; legacy session fields are unchanged. No new write endpoint,
  task authority or authentication action. Capability is advertised only with an
  injected source. Account editing and synthetic demo cannot use that source.
- HistoricalAttempt is an immutable value type, not yet a durable attempt journal.
- The initial choice is a small stdlib typed model rather than a state-machine
  dependency. No dependency adoption is approved here; Hypothesis is absent from
  the existing test environment and the dependency spike remains incomplete.

## Verification

Focused synthetic run: test_lifecycle_observation.py, test_lifecycle_api.py,
test_account_sessions.py, test_recovery_state.py, test_api.py: 93 passed,
one existing Starlette/httpx deprecation warning. Ruff checks on the new modules,
tests and modified API passed. No live account or production acceptance tested.

This is partial evidence for tasks 1.1, 1.2, 1.4, 2.1–2.3, 4.4 and 6.3,
not engineering or release completion. L05/L06 are model-level evidence only;
L07/L08/L09/L10 have partial synthetic projection/API evidence, not actual
runtime acceptance. All acceptance gates remain open. The next integration
must reconcile diagnostic branches and CI, establish identity-scoped durable
single-writer authority, independently supervise processes, and verify migration
and client behavior without weakening the existing security boundaries.
