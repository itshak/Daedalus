## ADDED Requirements

### Requirement: Lifecycle observations do not authorize operations
Local process management and lifecycle reconciliation SHALL preserve approved task scopes, durable receipts, cancellation and uncertain-outcome protections. Observational state SHALL NOT authorize external actions.

#### Scenario: Service restarts with unresolved receipt
- **GIVEN** an unresolved external-operation receipt
- **WHEN** the management API or lifecycle component restarts
- **THEN** the receipt SHALL remain durable and blocked from automatic replay.
