## ADDED Requirements

### Requirement: Current account authentication for warehouse success
Daedalus SHALL require current game-world player attestation and nonempty account-matching warehouse results before counting an account as successfully refreshed. Worker metadata alone MUST NOT establish current authentication.

#### Scenario: One expired account among nine attached workers
- **GIVEN** nine configured accounts have attached workers and one game session is expired
- **WHEN** the user requests all nine warehouse reports
- **THEN** the expired account is unavailable, only eight successful reports are counted, and the combined report is explicitly partial.

#### Scenario: Inconclusive session verification
- **GIVEN** a game-session verification request fails inconclusively
- **WHEN** the user requests a warehouse report
- **THEN** the account is not reported as authenticated or successfully refreshed and no new login is initiated by the probe.


### Requirement: Bounded web account inventory retrieval
The web gateway SHALL allow the read-only account inventory up to 115 seconds, below the owner transport and function ceilings, without weakening membership checks, changing account-session validation or extending unrelated operations.

#### Scenario: Eleven attached accounts require sequential attestation
- **GIVEN** an authorized web operator and eleven configured accounts whose independent attestations take longer than the ordinary 12-second gateway limit
- **WHEN** the web gateway requests the account inventory
- **THEN** it SHALL allow the bounded inventory-specific timeout and display returned account observations
- **AND** a timeout or unavailable response MUST NOT be represented as verified empty inventory
- **AND** unrelated reads and writes retain their existing request budgets.


### Requirement: Observation-only web refresh and bounded warehouse batches
The web SHALL refresh an explicitly supported observed account inventory without independent game requests. The legacy live account route and all operation-side current identity checks SHALL remain unchanged. Missing, stale, conflicting or unavailable lifecycle evidence MUST remain unknown. The dashboard SHALL limit warehouse reads to two simultaneous requests, allow each up to 115 seconds at the web gateway with a 90-second warehouse-only IPC budget, preserve partial results without false zeroes, and avoid automatically retrying a failed batch.

#### Scenario: Fresh observations expire without new game work
- **GIVEN** a responsive owner with independently verified lifecycle observations
- **WHEN** an authorized web operator opens the account dashboard and remains on it
- **THEN** the web SHALL refresh observed inventory regularly without requesting additional game validation
- **AND** evidence that is stale, unavailable or contradictory SHALL remain unknown.

#### Scenario: Eleven warehouse reports have independent results
- **GIVEN** eleven selected accounts, with one slow or unavailable warehouse response
- **WHEN** the web requests the combined report
- **THEN** it SHALL never exceed two in-flight account reads and SHALL allow the bounded per-account read budget
- **AND** verified responses SHALL appear individually, errors SHALL remain explicit, and exports MUST NOT portray an unfinished batch as complete
- **AND** failed reads SHALL NOT be automatically retried on a timer.
