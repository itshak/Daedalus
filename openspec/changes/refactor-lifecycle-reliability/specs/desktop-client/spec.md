## ADDED Requirements

### Requirement: Consistent observed account status
The desktop SHALL render process, authentication, policy and observation freshness from the authoritative scoped status model. Existing warehouse reports SHALL survive unrelated status refreshes.

#### Scenario: Login receipt precedes fresh status
- **WHEN** a sign-in receipt is returned before a fresh observation
- **THEN** the desktop SHALL distinguish the receipt from observed authentication and present unknown or pending status without falsely reporting failure or success.

#### Scenario: Game verification unavailable while a local process is running
- **WHEN** fresh independent process-only evidence reports a local worker running but current game authentication or attachment is unavailable
- **THEN** the desktop SHALL show a distinct warning state with process liveness explained separately from authentication
- **AND** SHALL NOT infer authentication or dispatch readiness from process liveness; expired or failed process reads SHALL become unknown.
