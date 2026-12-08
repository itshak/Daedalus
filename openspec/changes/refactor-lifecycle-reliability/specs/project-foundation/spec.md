## ADDED Requirements

### Requirement: Independent lifecycle release verification
The project SHALL test local service restart, API-only upgrade, fault isolation, durable state migration and rollback using synthetic fixtures and subprocesses without production credentials or game networking. Required CI and exact revision evidence SHALL gate release.

#### Scenario: API-only upgrade in isolated environment
- **GIVEN** synthetic local workers
- **WHEN** the API is replaced by a staged build
- **THEN** worker continuity and status accuracy SHALL be tested independently of API liveness.

#### Scenario: Offline suite passes
- **WHEN** automated lifecycle verification succeeds
- **THEN** production authentication and owner acceptance SHALL remain separate, explicitly unverified until observed.
