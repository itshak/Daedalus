## ADDED Requirements

### Requirement: Upstream availability suspension takes precedence over recovery
The owner runtime SHALL suspend new upstream-dependent activity when shared connectivity is unavailable or inconclusive, and SHALL stop affected batch attempts without replacing credentials or relaxing identity checks. Suspension SHALL override automatic recovery and retry settings.

#### Scenario: Shared route becomes unavailable during a batch
- **GIVEN** multiple accounts share a failed upstream dependency
- **WHEN** the owner detects unavailable or inconclusive connectivity
- **THEN** remaining affected batch attempts SHALL be suspended without additional upstream operations or browser launches
- **AND** authentication SHALL remain unknown where independent verification is absent.

#### Scenario: Suspended owner restarts
- **WHEN** the owner or API facade restarts while a scope is suspended
- **THEN** the suspension SHALL remain effective and no interrupted batch SHALL be replayed.

#### Scenario: Operator resolves the issue
- **WHEN** the operator has resolved the issue through supported channels and confirms authorization
- **THEN** any new activity SHALL require a new authorized request and existing exact-account verification
- **AND** previously interrupted or uncertain effects SHALL NOT be automatically repeated.
