# Implementation tasks

## 1. Baseline and consolidation
- [x] 1.1 Inventory current lifecycle owners, API contracts, service units, SQLite schemas and active OpenSpec changes.
- [x] 1.2 Reconcile outstanding diagnostic/status branches against main and deployed revisions; record CI failures and required fixes.
- [x] 1.3 Add ADR-009 on independent local service lifecycle, authority and compatibility; approve dependency spike results.
- [x] 1.4 Write synthetic incident reproductions for stale failed history, live owner conflict and false readiness.

## 2. Canonical lifecycle observations
- [x] 2.1 Define typed observed process/authentication/policy/readiness model and explicit transitions.
- [x] 2.2 Establish one authoritative status writer, freshness rules and revision semantics.
- [x] 2.3 Introduce immutable historical attempt projection and sanitized reason taxonomy without changing authorization.
- [x] 2.4 Test email/player/world distinction and failure at each verification boundary using synthetic fixtures.

## 3. Service lifetime
- [x] 3.1 Implement narrow local process-supervision abstraction with synthetic process tests.
- [x] 3.2 Define systemd service packaging and independent API/worker deployment boundaries.
- [x] 3.3 Validate single-owner and protected IPC contracts; preserve existing authentication authority.
- [x] 3.4 Verify API stop/start, API-only upgrade and worker crash isolation without live accounts.

## 4. Persistence and compatibility
- [x] 4.1 Inventory and migrate local state transactionally using synthetic databases and schema fixtures.
- [x] 4.2 Prove cancellation, observation ordering, local request idempotency and recovery-history consistency.
- [x] 4.3 Preserve uncertain receipts, approved scope, pause policy and all existing task safeguards.
- [x] 4.4 Add bounded versioned status projection with compatibility adapter and safe errors.

## 5. Clients and telemetry
- [x] 5.1 Update native desktop status views and explicit unknown/stale states; retain warehouse snapshots.
- [x] 5.2 Update web status views using identical API semantics and scoped authorization.
- [x] 5.3 Add liveness/readiness/availability separation and sanitized per-component metrics.
- [x] 5.4 Exercise actual desktop/web views against synthetic changing state and older API fixtures.

## 6. Reliability verification
- [x] 6.1 Add Hypothesis stateful tests covering transition invariants, concurrency and conflicting observations.
- [x] 6.2 Add synthetic fault-injection harness for process termination, delayed IPC, network errors and database interruption.
- [x] 6.3 Test read-only observation, protected storage failure, identity mismatch, pause/revocation, unknown outcomes and no new authorization.
- [x] 6.4 Test API-only deployment continuity and interrupted deployment rollback with isolated services.
- [x] 6.5 Run complete Python, vendored-engine, desktop and web suites, packaging, lint, secret scan and OpenSpec strict validation.

## 7. Release and acceptance
- [x] 7.1 Prepare staged migration and rollback runbook and compatibility matrix.
- [ ] 7.2 Verify exact tested revisions and artifacts; resolve required CI failures before release.
- [x] 7.3 Run isolated shadow/status comparison and capture synthetic acceptance evidence.
- [ ] 7.4 Obtain owner approval for any disruptive migration and use supported human-operated authentication for acceptance if required.
- [ ] 7.5 Verify before/after operational readiness with read-only observations; report any unavailable account, no false success.
- [ ] 7.6 Record independent owner acceptance, update canonical specs and archive only verified engineering tasks; release v0.3.0 only after its required gates pass.

## 8. Native worker recovery incident (2026-12-24)
- [x] 8.1 Reproduce live-but-unauthenticated owner rejection, cross-thread lease retention, and first protected-cookie handoff without legacy metadata in offline tests.
- [x] 8.2 Implement exclusive idle-worker cleanup and bounded native handoff reservation with cancellation/expiry/failure cleanup; preserve exact attestation and task fences.
- [ ] 8.3 Complete full offline qualification and hosted synthetic CI on exact revision.
- [ ] 8.4 With owner-approved maintenance, verify deployment and human-supported recovery for the affected accounts; report unavailable accounts honestly.
