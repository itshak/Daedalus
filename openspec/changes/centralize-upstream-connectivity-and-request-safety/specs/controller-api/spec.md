## ADDED Requirements

### Requirement: Authoritative scoped availability and suspension status
The authenticated API SHALL project the owner runtime's scoped availability and suspension state separately from service liveness and verified authentication. Status reads SHALL NOT initiate external requests.

#### Scenario: Client repeatedly refreshes status during suspension
- **WHEN** an authorized client refreshes status repeatedly
- **THEN** it SHALL receive bounded sanitized availability information without triggering upstream activity
- **AND** stale state SHALL NOT clear suspension.
