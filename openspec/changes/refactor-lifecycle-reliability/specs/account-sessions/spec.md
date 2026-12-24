## ADDED Requirements

### Requirement: Independent local process and authentication lifecycle
Daedalus SHALL distinguish observed process state from independently verified authentication and historical recovery state. Existing authentication, lease, pause and assistance safeguards SHALL remain unchanged.

#### Scenario: Management service restarts
- **GIVEN** a verified local worker and an API-only restart
- **WHEN** the API returns
- **THEN** it SHALL observe the existing worker without creating a competing session or asserting authentication without verification.

#### Scenario: Historical failure conflicts with current ownership
- **GIVEN** a historical failed attempt and a currently verified owner
- **WHEN** lifecycle status is reconciled
- **THEN** the historical failure SHALL remain auditable and distinct from current status
- **AND** the historical record SHALL NOT authorize another login or replay.

#### Scenario: Verification is inconclusive
- **WHEN** an observation is missing, stale or inconclusive
- **THEN** authentication SHALL be represented as unknown or unavailable until independently verified.

### Requirement: Recover idle unauthenticated managed workers without competing owners
When unattended recovery is disabled or has exhausted attempts, an explicitly authorized native sign-in SHALL support replacing an idle local managed process whose lease is already non-authenticated. The old process SHALL be verified stopped before its lease is released. A healthy authenticated owner, running or stopping operations, unresolved dispatch receipts, and inconclusive local task inventory or process cleanup SHALL remain blocking conditions. A host-local lock SHALL be releasable from the owner supervisor thread after acquisition by a request thread.

#### Scenario: An expired worker is still alive
- **GIVEN** a live local managed process with a needs-assistance, failed or paused lease, no unresolved dispatch, and an independently inspected idle task inventory
- **WHEN** the owner explicitly requests native browser sign-in and automatic recovery is disabled or exhausted
- **THEN** the backend SHALL stop that process and retain the lease until termination is verified
- **AND** reserve the exact identity during the bounded browser handoff, releasing on cancellation, expiry or failure
- **AND** authenticate any replacement only after existing exact server-side player and worker IPC verification.

#### Scenario: An explicit browser cookie has no old IkaBot profile
- **GIVEN** a protected, explicitly imported world cookie for a configured canonical world/player
- **WHEN** the upstream saved-session metadata is missing
- **THEN** the engine SHALL admit only a bounded TLS-verified, non-redirecting cookie-only check of that exact world's existing page
- **AND** require exact player attestation before any worker promotion, without writing a legacy cookie, contacting the lobby or weakening the ordinary saved-session path.

#### Scenario: Historical success after daemon restart
- **GIVEN** a historical restored recovery epoch, unattended recovery disabled, no active owner, and explicit saved-cookie restore consent
- **WHEN** the daemon starts again
- **THEN** it SHALL permit the existing read-only saved-cookie check rather than treating the historical epoch as a current recovery attempt
- **AND** it SHALL retain all active recovery, identity and task-replay restrictions.
