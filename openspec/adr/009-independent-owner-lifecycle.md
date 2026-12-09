# ADR-009: Independent owner runtime and API facade

**Status:** Accepted implementation direction; cutover is not approved.

## Decision

Keep one owner runtime for the existing IkaBot worker, lease, recovery, assistance,
queue and receipt authorities. On POSIX, expose the existing authenticated API
contract on a fixed, owner-only Unix socket. A separately installed loopback HTTP
facade forwards bounded versioned requests without retries; it never opens a game
session, holds a worker lease, or reads the protected credential store. Keep the
existing monolithic path available for rollback and platforms without Unix sockets.
The Linux systemd templates use independent cgroups and release roots, ordering
only (no PartOf, Requires, BindsTo, or stop propagation from facade to owner).

The existing domain route handlers remain inside the owner runtime. Transport-only
facade upgrades can preserve owner and worker processes. An upgrade to domain
handlers, engine or owner runtime is explicitly an owner maintenance operation,
not an API-only rollout. Further separation of domain handler implementations
requires a reviewed, narrow RPC contract; do not duplicate authorization logic.

Store versioned lifecycle observations and immutable attempt outcomes in an additive
SQLite schema-v2 extension. Existing policy, task, receipt and uncertainty tables
retain their authority. Observations never authorize a login or game operation.
Invalidate evidence on writer startup or policy changes, assign revisions in a
transaction, and project missing/stale evidence as unknown. A single opt-in
RecoverySupervisor writer reuses its existing exact identity validation, no extra
game requests. Legacy fields remain available for old clients. Use the initial
30-second freshness window conservatively; slow observation can produce unknown,
not a false positive.

## Dependency spike

Use stdlib enums, frozen dataclasses, an explicit projection and existing SQLite
transactions rather than adding python-statemachine to production. Reuse existing
filelock, FastAPI, Uvicorn and httpx (already server dependencies). A separate
workflow engine would duplicate existing approval and durable receipt authority.
Use Hypothesis only as a development dependency for stateful invariant tests.

Use existing structured logs and fixed-status counts, not a new telemetry
collector. No production dependency or upstream game code is changed by the
observation model. Platform support is explicit: systemd Linux; Unix transport
on POSIX; existing Windows monolithic mode until a protected equivalent exists.

## Consequences and gates

The owner process remains responsible for actual authentication and existing
authorization. A responsive facade does not establish account availability.
A failed or ambiguous forwarded write is not retried. Owner startup takes an
exclusive private runtime lease before account initialization. Existing world/player
leases are still mandatory. The user must approve an owner migration after exact
artifacts, CI, isolated continuity and rollback checks; the old installation is
not removed before acceptance. See the change's evidence and migration runbook.
