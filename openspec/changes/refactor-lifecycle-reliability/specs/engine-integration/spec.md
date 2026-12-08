## ADDED Requirements

### Requirement: Lifecycle adapters preserve upstream boundaries
Process supervision and status observation SHALL remain in the Daedalus harness or narrow adapters. They SHALL NOT replace upstream game operations, introduce authentication flows or modify request/retry behavior.

#### Scenario: Engine process is observed
- **WHEN** the lifecycle manager reads existing local process status
- **THEN** it SHALL use bounded existing interfaces without additional game effects.
