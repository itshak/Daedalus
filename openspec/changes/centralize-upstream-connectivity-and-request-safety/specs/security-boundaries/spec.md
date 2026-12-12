## ADDED Requirements

### Requirement: Respect upstream access restrictions
Daedalus SHALL treat explicit provider denial, throttling, or challenge as a protective stop condition. It SHALL NOT circumvent restrictions, optimize requests to avoid detection, rotate network or account identities, or automatically probe for restriction expiry. Where scope is uncertain, the controller SHALL fail closed.

#### Scenario: Provider restriction is reported
- **WHEN** the upstream provider denies or restricts access
- **THEN** affected activity SHALL remain suspended until supported resolution and explicit authorization
- **AND** retry, recovery, restart and client controls SHALL NOT override the restriction.

#### Scenario: Reason is not established
- **WHEN** a transport timeout occurs without evidence of provider denial
- **THEN** the controller SHALL describe connectivity as unavailable or inconclusive, not claim a ban
- **AND** it SHALL NOT emit secrets or arbitrary upstream response details.
