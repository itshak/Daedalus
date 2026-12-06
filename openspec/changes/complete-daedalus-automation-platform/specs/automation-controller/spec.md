## MODIFIED Requirements

### Requirement: Durable logical task identity and evidence-aware statistics
The controller SHALL track logical tasks independently of engine processes and receipts, with account-bound execution runs, typed activity observations and operation-specific statistics. Telemetry MUST NOT authorize or replay operations.

#### Scenario: An approved task is safely restored
- **GIVEN** a task with a trustworthy logical identity and an authorized recovery receipt
- **WHEN** a new engine run is registered
- **THEN** its activities attach to the same logical task and confirmed totals do not reset or double count
- **AND** an uncertain prior dispatch remains governed by existing recovery policy

#### Scenario: Events arrive twice or are missing
- **WHEN** a duplicated or out-of-order observation arrives or telemetry is unavailable
- **THEN** duplicate events do not increase totals and gaps or uncertainty are explicitly represented
- **AND** telemetry failure does not cause a game action or retry

#### Scenario: A task has several shipments
- **WHEN** actual upstream observations confirm multiple dispatches
- **THEN** the task shows distinct shipment count and resource totals at each supported evidence level
- **AND** dispatch confirmation MUST NOT be represented as delivery

### Requirement: Independent command batch review

The controller and versioned client SHALL support resolving shared command intent into individually validated account-bound plans for applicable commands. All included accounts SHALL pass independent prerequisite and ticket validation before mutation. Read-only and protected local/admin commands SHALL retain appropriate boundaries.

#### Scenario: Review account-specific cities
- **GIVEN** a shared task policy for selected accounts
- **WHEN** the controller reviews the command
- **THEN** each plan is bound to that account's verified current identifiers and produces its own preview receipt

#### Scenario: Stale or blocked plan
- **WHEN** any included review expires, changes materially or is blocked
- **THEN** dispatch is prevented until the user reviews a replacement plan or explicitly approves a changed scope

### Requirement: Durable batch outcome and bounded dispatch

The controller SHALL retain existing per-account idempotency, queue and reconciliation guarantees and SHALL expose per-account outcomes for one confirmed batch. Batch size limits SHALL be explicit and never silently truncate scope.

#### Scenario: Uncertain dispatch
- **GIVEN** some accounts in a confirmed batch have been accepted
- **WHEN** another account returns an uncertain dispatch receipt
- **THEN** the batch reports accepted, uncertain and not attempted accounts, halts according to the uncertainty policy, and does not automatically replay the uncertain request
