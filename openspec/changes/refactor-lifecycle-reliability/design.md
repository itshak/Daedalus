# Design

## Context and decisions
The current API, cookie worker manager, supervisor, owner coordinator, assistance broker and task controller overlap in lifecycle reporting. We choose separation of process lifetime, observation and management rather than new authentication or execution logic. This design preserves all existing approval, authentication and receipt safeguards.

### D1 — Independent process lifetime
Use systemd's native service supervision on Linux for independently managed local processes. Keep a single lifecycle authority; avoid competing supervisors. API-only deployment shall not stop unrelated verified local workers or change their authorization. Use explicit maintenance windows for worker/runtime updates. On desktop/local hosts provide an equivalent narrowly scoped process adapter; unsupported capabilities are explicit. Never adopt an unverified or foreign owner. A process restart alone cannot prove remote authentication.

### D2 — Canonical read model
Represent desired local service state, observed process state, verified authentication state, policy/pause, credential availability (nonsecret), readiness, reason code, observed_at and observation revision separately. A stale or missing observation is unknown, not disconnected or authenticated by inference. Historical attempts are immutable audit records. Reconciliation of conflicting observations must not create a new authorization, permit replay or clear unresolved receipts. Existing session-ownership and assistance mechanisms remain authoritative at the authentication boundary.

### D3 — Durable local state and contracts
Keep SQLite and existing journals. Inventory schemas, ownership of writes, transaction boundaries and migrations first. Prefer a single write authority, transactional state updates, monotonic observation revisions and idempotent local management requests. Evaluate a transactional outbox only for actual cross-process delivery needs; no new generic job broker. Local service protocol is versioned, bounded, authenticated/authorized, account-scoped and uses an OS-protected endpoint. No arbitrary command execution or secret fields. Preserve API compatibility through additive fields and capability negotiation. Never change remote operation semantics based on a local status observation.

### D4 — Diagnostics and UI
Separate process liveness, controller readiness and aggregate account availability. Return safe fixed reason codes for failed verification, provider failure, missing binding, unknown observation and conflicting state; do not include observed private identity or raw exceptions. Distinguish player, world and email fields. Show last verified observation, freshness, process status and policy independently in both clients. Preserve existing report snapshots on unrelated status refreshes. A successful sign-in receipt is not a guarantee of future authentication.

### D5 — Testing and release
Evaluate python-statemachine against a small explicit typed transition table; choose the simplest auditable model based on dependency/license review. Adopt Hypothesis rule-based state-machine tests for local lifecycle and observation invariants; use synthetic subprocesses and fake session verification, fake clocks and temporary SQLite stores. Exercise actual local process boundaries, API compatibility, cancellation, stale observations, crash/restart, competing ownership and protected-path denial. Never use live credentials or game traffic in CI. Use existing structured logs and counters first; evaluate OpenTelemetry for nonsecret operational metrics. Keep process and deployment health separate from authenticated account counts.

### D6 — Migration and rollback
Inventory current service ownership, schemas and component revisions without reading secrets. Record read-only baseline, then validate migrations on synthetic copies. Preserve existing journals, policy and pending/uncertain receipts; never reset history to force recovery. Run a compatibility/read-only shadow model before changing ownership. Test rollback, schema compatibility, API-only upgrade continuity and interrupted deployment recovery. Gate cutover on passing CI, reviewed release manifest, offline lifecycle acceptance and an owner-approved maintenance/acceptance plan. Verify before/after account status through authorized read-only interfaces; any unexplained loss blocks operational acceptance. Do not silently substitute an older build. Record remaining owner acceptance separately from engineering completion.

## Alternatives
- systemd + SQLite: selected for single-host Linux scale; local process supervision and transactions without a new distributed control plane.
- Supervisord: duplicates existing systemd responsibilities.
- Temporal: defer until a concrete distributed workflow requirement justifies operations and licensing costs.
- Kubernetes: defer; use the desired/observed reconciliation pattern, not a cluster.
- python-statemachine versus typed transition table: implementation spike; preserve explicit invariants either way.

## References for implementation review
- https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html
- https://www.sqlite.org/lang_transaction.html
- https://kubernetes.io/docs/concepts/architecture/controller/
- https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/
- https://hypothesis.readthedocs.io/en/latest/stateful.html
- https://python-statemachine.readthedocs.io/
- https://opentelemetry.io/docs/
- https://docs.temporal.io/

References are design inputs, not evidence that this implementation is complete. Verify supported versions, licensing and platform compatibility before dependency adoption.
