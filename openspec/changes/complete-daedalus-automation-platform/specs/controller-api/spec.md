## MODIFIED Requirements

### Requirement: Persistent reviewed conflict scheduling

The controller SHALL durably accept a reviewed transport or production task blocked by a known execution conflict, bind it to the original account identity and request ID, and preserve the approved configuration until execution or cancellation. It SHALL schedule in FIFO order within the applicable conflict lane unless an authorized operator atomically reorders still-queued requests in that lane without requiring renewed approval or login. It SHALL use the original engine preparation and execution path with fresh validation, and SHALL NOT replay uncertain dispatches, enlarge approved cargo, or interrupt existing work.

#### Scenario: Transport is occupied
- **WHEN** a confirmed warehouse review conflicts with an active transport operation
- **THEN** the controller records a queued receipt and dispatches only after the conflict and safety prerequisites clear.

#### Scenario: Restart or cancellation
- **WHEN** the controller restarts before dispatch or the operator cancels a queued request
- **THEN** the queued request survives restart or is durably canceled respectively, and a dispatching or unconfirmed request is never automatically replayed.

### Requirement: Versioned scoped logical task read model
The controller SHALL expose bounded, versioned read-only logical-task summaries, detail, statistics and paginated events with account identity validation and evidence completeness. Existing task and receipt interfaces MUST remain compatible.

#### Scenario: Operator opens a task detail
- **GIVEN** an authorized account scope
- **WHEN** the client requests a logical task and its activities
- **THEN** the controller returns only that account's typed observations, run references and safe statistics with pagination and freshness

#### Scenario: Invalid or cross-account query
- **WHEN** a cursor, filter, task identity or account binding is invalid
- **THEN** the request fails closed without exposing other task data

#### Scenario: Scoped queue inspection
- **WHEN** a client inspects the existing scheduler through the authorized account scope
- **THEN** it receives current queue ordering and positions, and a cancellation or reorder is confirmed only by an authoritative receipt
