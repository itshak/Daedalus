## MODIFIED Requirements

### Requirement: Native task monitor parity
The native application SHALL offer the same logical task summaries, account scope, activity detail, statistics and recovery/receipt access through the versioned controller API, with accessible Qt/Fluent layouts.

#### Scenario: Operator reviews a recovered task on Mac
- **WHEN** the task is selected
- **THEN** the client presents the same observed cumulative statistics and execution runs as the website
- **AND** legacy controllers retain compatible limited-history presentation

### Requirement: Single guided automation workspace

The desktop SHALL expose one searchable categorized action chooser, one command-specific editor, and one review/start flow. Technical details and optional fields SHALL be progressively disclosed. Task management SHALL remain accessible through the Tasks view.

#### Scenario: Choose a command on a compact Mac window
- **GIVEN** a 900x650 native window
- **WHEN** the user searches and opens a resource automation
- **THEN** one editor shows only applicable fields and an accessible preview action without horizontal clipping or duplicated action selectors

### Requirement: Command-local account targeting

Every applicable command SHALL offer All, Selected and One account scope, inherited from the global scope unless overridden, and SHALL clearly display its effective targets, excluded accounts and per-account city selection.

#### Scenario: Shared policy for several accounts
- **GIVEN** three eligible accounts with different city IDs
- **WHEN** the user chooses All and configures a common policy once
- **THEN** the editor produces independent account-bound targets without requiring duplicate configuration or reusing foreign IDs

#### Scenario: Unavailable account
- **GIVEN** one selected account cannot be reviewed
- **WHEN** the batch preview completes
- **THEN** the unavailable account is named with a reason and the user must fix it or explicitly exclude it before confirming the remaining scope

### Requirement: Resource-first workforce editing

Production and Automations SHALL use a shared resource-first worker editor with named resources, two automatic capacity choices (Maximum normal workers and Maximum including extra workers), without requiring numeric worker input, and donor impact preview. The default SHALL use available citizens followed by reviewed donor reallocation; available-only SHALL prohibit donor changes.

#### Scenario: Maximize crystal across accounts
- **GIVEN** selected cities producing crystal with insufficient free citizens
- **WHEN** the user selects Maximum including extra workers
- **THEN** each preview shows target and donor assignments, approved release/restoration and shortfall before dispatch

#### Scenario: Invalid worker value
- **GIVEN** percentage is below 100
- **WHEN** extra workers are requested
- **THEN** the form explains the constraint beside the field and prevents an invalid draft without losing the other settings

### Requirement: Verified command acceptance

Every exposed operation and desktop screen SHALL have an auditable acceptance record covering discovery, valid and invalid input, account scope, preview or read behavior, feedback, and applicable recovery. Tests SHALL distinguish source inspection, synthetic GUI/API exercise, packaged macOS exercise and live acceptance.

#### Scenario: Command fails validation
- **WHEN** a valid-looking input is rejected by the controller
- **THEN** the desktop identifies the affected field or prerequisite with a sanitized actionable reason and preserves the draft

#### Scenario: Construction priority changes
- **WHEN** the operator reorders selected, independently verified building targets
- **THEN** the native editor SHALL display their order, preserve it when mapping named buildings to another account, and invalidate prior approval before requesting the existing upstream planner in that order

#### Scenario: New building across accounts
- **WHEN** the operator carries a named building and surface to another owned city
- **THEN** the editor SHALL suggest only a unique ready option from that city's freshly verified empty-slot inventory, never copy the previous slot or authorize launch before independent preview
- **AND** missing or ambiguous options SHALL require manual choice

#### Scenario: Review layout changes
- **WHEN** a scoped layout preview returns verified swaps
- **THEN** the editor SHALL show the ordered moves, including displaced buildings, and preserve them in the confirmation summary
- **AND** changing scope or draft, or receiving an unavailable preview, SHALL clear the obsolete swap table

#### Scenario: Tavern stock duration
- **WHEN** owned-city wine stock and current serving consumption are observed
- **THEN** the native editor SHALL show the constant-serving stock duration, distinguish missing and zero consumption, and identify the estimate as excluding production, incoming cargo and other consumption

### Requirement: Stable report and feedback state

The desktop SHALL retain last successful reports during refresh and distinguish loading, partial, unavailable, empty and stale data. It SHALL not infer missing accounts or completed operations from unrelated health responses.

#### Scenario: Background health poll during warehouse results
- **GIVEN** a populated combined warehouse report
- **WHEN** a connection health refresh completes without a warehouse snapshot
- **THEN** the report remains visible and its freshness is represented accurately

#### Scenario: Refresh military observations
- **WHEN** an authorized account's read-only military report is refreshed
- **THEN** its previous observations SHALL remain visible with an explicit refreshing state and UTC observation time until a verified response arrives
- **AND** failed or identity-invalidated observations SHALL be removed, unavailable accounts SHALL not count as zero, and movement countdowns SHALL be identified as values at observation time

#### Scenario: Review resource distribution balances
- **WHEN** a verified distribution preview includes complete per-city inventory observations
- **THEN** the editor SHALL show observed stock, outgoing and incoming reviewed cargo, and projected stock for each selected city, including unchanged cities
- **AND** projections SHALL exclude future production, consumption and unrelated cargo; older controllers without these observations SHALL explicitly indicate the unavailable balances
- **AND** changing the draft SHALL invalidate its preview and approval

#### Scenario: Review recurring transport capacity
- **WHEN** a consolidation or transport policy has a verified current stock, destination and fleet observation
- **THEN** the review SHALL illustrate one pass in draft order, respecting reserves and shared observed stock and storage, and show projected owned-city balances
- **AND** unknown external storage, busy fleet, and the exclusion of future production, consumption and incoming cargo SHALL be explicit
- **AND** the illustration SHALL NOT authorize fixed cargo, reserve fleet capacity, or replace upstream execution checks

#### Scenario: Review academy research budget
- **WHEN** independently verified academy stock and eligibility are available
- **THEN** the editor and confirmation SHALL show current-stock affordability using the upstream experiment threshold, fixed-count planning budget and shortfall, and cooldown or readiness state
- **AND** automatic mode SHALL not imply a fixed spend, study cost and completion time SHALL remain unknown if not observed, and the budget SHALL not be represented as a verified game debit
- **AND** changed selections SHALL invalidate approval and a missing shared study SHALL not fall back to an earlier experiment selection

#### Scenario: Review warehouse fill consequences
- **WHEN** the verified warehouse fill plan is displayed
- **THEN** the review SHALL distinguish current stock, incoming cargo, planned transfer, projected destination and source stocks, and unfilled storage
- **AND** incoming overflow, a busy fleet, and the lower bound on separate-source loads SHALL be explicit when applicable
- **AND** the projection SHALL NOT imply reserved capacity, an exact completion time or confirmed delivery

#### Scenario: Limit warehouse fill sources
- **WHEN** the operator enables selected-source mode
- **THEN** the preview SHALL require a nonempty explicit set of owned sources excluding the destination, and reject incomplete or foreign observations
- **AND** only the frozen reviewed cargo SHALL reach execution and recovery; unavailable selections SHALL never silently expand to all cities
- **AND** all-other-owned-city mode SHALL remain the default

#### Scenario: Limit warehouse fill stock
- **WHEN** a supporting controller advertises source reserve and destination stock target controls
- **THEN** the review SHALL bound exact cargo by owned source stock above reserve and the destination target including observed incoming cargo and physical storage
- **AND** the approved limits SHALL survive queueing and recovery and be checked again before loading
- **AND** missing controls on an older controller SHALL not imply support for these limits

#### Scenario: Manage a selected task from the unified monitor
- **WHEN** a dispatch-capable client operator selects a current queued or running logical task
- **THEN** management SHALL obtain a fresh account-scoped managed-task and queue observation before offering an action
- **AND** cancellation and reordering SHALL use the exact queued request in its current scheduler lane, while stop SHALL use only an exactly mapped running managed-task identifier
- **AND** scope, selection, permission and request generation SHALL still match after confirmation; missing, ambiguous or stale mappings SHALL remain read-only
- **AND** the client SHALL report the receipt without asserting a terminal execution state until refreshed

#### Scenario: Revise an independently approved account
- **WHEN** the operator reopens a selected account's review from the batch
- **THEN** the old approval SHALL be removed immediately, while all other account approvals and the original common policy remain unchanged
- **AND** prior account-specific policy values SHALL be restored only as editable suggestions; owned names SHALL require current independent resolution, and construction targets SHALL require manual reselection
- **AND** no batch SHALL start until a fresh independent review for that account is approved again

#### Scenario: Share optional warehouse stock limits
- **WHEN** the operator approves the first warehouse-fill account in a batch
- **THEN** the common policy SHALL retain the selected reserve and optional stock target, distinguishing blank from explicit zero
- **AND** independent overrides SHALL NOT change the common values for subsequent accounts
- **AND** city identifiers, cargo observations and tickets SHALL NOT be copied

#### Scenario: Share mission and NPC target preferences
- **WHEN** the operator reviews a mission policy across accounts
- **THEN** the common count, schedule and conversion preferences SHALL carry as editable suggestions, with hours identified as game schedule settings
- **AND** optional shared fortress and active mission selections SHALL match a unique current owned fortress and every selected mission; missing or ambiguous matches SHALL leave targets unselected
- **AND** shared NPC city names SHALL resolve only to current independently owned cities; troop plans and observations SHALL remain account-specific
- **AND** no shared preference SHALL grant an approval or bypass any game challenge

#### Scenario: Share a market listing price without sharing a live quote
- **WHEN** the operator shares an explicitly selected listing price across accounts
- **THEN** that price SHALL be an editable suggestion only after independent current price bounds have been observed
- **AND** a price outside those bounds SHALL require explicit replacement; a refreshed observation SHALL NOT silently resolve an invalid selection
- **AND** buyer/seller quotes, city IDs and approvals SHALL remain independent

#### Scenario: Independent donation and stationing review
- **WHEN** the operator reviews a donation or stationing policy across accounts
- **THEN** the common project/quantity or troop-category and origin-scope settings SHALL remain editable while each account's owned city IDs, stock or capacity and approval are independently verified
- **AND** donation previews SHALL distinguish stock shortfall, remaining project need, and upgrading state, showing projected balances only when ready

#### Scenario: Explain policy costs and uncertain future observations
- **WHEN** an operator reviews verified recurring or fixed policies
- **THEN** the review SHALL identify the exact observed scope, configured recurrence, requested fixed budgets and applicable current-stock shortfalls without predicting unobserved future costs or completion times
- **AND** low-wine alerts MAY show a separately requested current gross serving snapshot for the selected account, identifying that it is not the engine's trigger estimate or a verified donor allocation
- **AND** invalid or unavailable observations SHALL be reported explicitly, without granting approval or relaxing independent readiness checks

#### Scenario: Compare observed city building slots
- **WHEN** an account-scoped layout preview includes complete current, template and projected slot observations
- **THEN** the client SHALL display a schematic slot comparison and ordered reviewed swaps, retaining the target city's building levels and explicitly identifying unchanged or busy slots
- **AND** inconsistent projections SHALL invalidate review; older controllers without the optional projection SHALL continue to display verified swaps and disclose the unavailable slot inventory
- **AND** the comparison SHALL clear when its draft or account changes and SHALL NOT alter the upstream execution or fingerprint

#### Scenario: Independent complete command acceptance
- **WHEN** a supported command is reviewed for multiple accounts
- **THEN** independent owned targets, overrides, stale and unavailable data, cancellation, launch and receipts SHALL be exercised through actual synthetic controls before release
