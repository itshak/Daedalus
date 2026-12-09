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
