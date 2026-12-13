## ADDED Requirements

### Requirement: Versioned operational lifecycle status
The API SHALL expose scoped, bounded and versioned process, authentication, policy, freshness and readiness observations. Liveness SHALL NOT imply account availability. Existing clients SHALL receive compatible status fields without secret material.

#### Scenario: Controller healthy with unavailable accounts
- **GIVEN** a responsive controller and a disconnected synthetic worker
- **WHEN** health and account readiness are queried
- **THEN** the controller SHALL report liveness separately from the unavailable account, with a sanitized reason and observation timestamp.

#### Scenario: Stale or unauthorized status query
- **WHEN** an observation expires or a request exceeds account scope
- **THEN** stale data SHALL be explicitly identified and unauthorized data SHALL NOT be returned.


#### Scenario: Local process evidence independent of the game network
- **WHEN** the fixed owner supports managed local worker inspection
- **THEN** the authenticated account listing SHALL provide a scoped process-only status captured without an additional upstream request
- **AND** SHALL NOT treat local process status as proof of game authentication or automation readiness.
