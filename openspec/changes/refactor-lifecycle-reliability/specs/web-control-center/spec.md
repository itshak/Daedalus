## ADDED Requirements

### Requirement: Shared operational status semantics
The web client SHALL use the same scoped lifecycle status contract as the native client, respecting authorization and capability negotiation.

#### Scenario: Older backend or stale observation
- **WHEN** the new contract is unavailable or its observation is stale
- **THEN** the web client SHALL display an explicit compatibility or freshness limitation rather than invent an authenticated state.
