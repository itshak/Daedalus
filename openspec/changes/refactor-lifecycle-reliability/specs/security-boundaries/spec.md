## ADDED Requirements

### Requirement: Protected lifecycle control and telemetry
Local control endpoints SHALL enforce narrow service and account scope, least privilege and existing authorization. No credential data, arbitrary shell execution, raw private responses or new authentication authority SHALL be introduced.

#### Scenario: Wrong identity or unavailable protected provider
- **WHEN** verification fails
- **THEN** the failure SHALL remain closed with a fixed sanitized diagnostic and no credential disclosure.
