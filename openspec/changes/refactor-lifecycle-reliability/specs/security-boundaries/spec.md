## ADDED Requirements

### Requirement: Protected lifecycle control and telemetry
Local control endpoints SHALL enforce narrow service and account scope, least privilege and existing authorization. No credential data, arbitrary shell execution, raw private responses or new authentication authority SHALL be introduced.

#### Scenario: Wrong identity or unavailable protected provider
- **WHEN** verification fails
- **THEN** the failure SHALL remain closed with a fixed sanitized diagnostic and no credential disclosure.


#### Scenario: Upstream verification initialization fails
- **WHEN** a session initialization attempt raises a recognized transport, response, input, account availability or rejection error
- **THEN** the adapter SHALL report only an allowlisted failure category, SHALL retain the existing verification requirement and SHALL NOT expose upstream exception text or automatically retry a browser for a confirmed server-side infrastructure failure.
- **AND** unrecognized failures SHALL retain the generic fail-closed diagnostic.


#### Scenario: Missing or ambiguous upstream local account record
- **WHEN** the upstream engine reports a recognized missing or ambiguous local account record during verification
- **THEN** the failure SHALL distinguish these fixed operator-review categories without exposing any email, account list, raw exception or private metadata
- **AND** SHALL NOT create or alter account bindings, retry login or relax identity verification.
