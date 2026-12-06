## ADDED Requirements

### Requirement: Queued task receipt management

The website SHALL distinguish queued from started, rejected and uncertain receipts and SHALL allow authorized operators to cancel queued requests through the account-scoped controller. Queue acceptance SHALL NOT be represented as game execution.

#### Scenario: Accepted but waiting
- **WHEN** a reviewed request is durably queued
- **THEN** the website shows queued status and allows the operator to inspect or cancel it in Activity.
