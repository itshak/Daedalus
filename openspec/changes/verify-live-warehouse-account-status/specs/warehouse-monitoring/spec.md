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
