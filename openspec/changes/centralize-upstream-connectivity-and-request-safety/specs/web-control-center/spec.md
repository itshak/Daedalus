## ADDED Requirements

### Requirement: Consistent protective suspension display
The web control center SHALL render the same authoritative availability and suspension semantics as the desktop.

#### Scenario: A suspended scope is displayed
- **WHEN** a scoped availability observation indicates suspension
- **THEN** the web control center SHALL show the reason and distinguish unknown authentication from process state
- **AND** it SHALL NOT offer a control that bypasses the suspension.
