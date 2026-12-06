## ADDED Requirements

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
