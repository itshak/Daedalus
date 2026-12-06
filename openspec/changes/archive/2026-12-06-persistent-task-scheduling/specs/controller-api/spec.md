## ADDED Requirements

### Requirement: Persistent reviewed conflict scheduling

The controller SHALL durably accept a reviewed transport or production task blocked by a known execution conflict, bind it to the original account identity and request ID, and preserve the approved configuration until execution or cancellation. It SHALL schedule in FIFO order within the applicable conflict lane without requiring renewed approval or login. It SHALL use the original engine preparation and execution path with fresh validation, and SHALL NOT replay uncertain dispatches, enlarge approved cargo, or interrupt existing work.

#### Scenario: Transport is occupied
- **WHEN** a confirmed warehouse review conflicts with an active transport operation
- **THEN** the controller records a queued receipt and dispatches only after the conflict and safety prerequisites clear.

#### Scenario: Restart or cancellation
- **WHEN** the controller restarts before dispatch or the operator cancels a queued request
- **THEN** the queued request survives restart or is durably canceled respectively, and a dispatching or unconfirmed request is never automatically replayed.
