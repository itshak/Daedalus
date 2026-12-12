## ADDED Requirements

### Requirement: Explicit batch suspension and availability display
The desktop SHALL render authoritative availability separately from authentication and report skipped work explicitly, without automatically repeating suspended login attempts.

#### Scenario: Shared upstream outage
- **WHEN** the backend suspends a batch for an unavailable upstream dependency
- **THEN** the desktop SHALL show the reason and affected scope without describing skipped accounts as incorrect credentials
- **AND** it SHALL preserve prior snapshots with their freshness and coverage.
