## Why

The owner could not configure resource workers in the macOS app: the fields were confusing and the operation reported an invalid worker draft. The desktop has overlapping production and automation workflows, a crowded configuration workspace and multiple independent account selectors. Although reviewed batches already exist, they require manual account-by-account configuration and review rather than selecting accounts on the command itself. The goal is to make every exposed command understandable and usable without knowledge of upstream identifiers or JSON.

## What Changes

- Audit every desktop screen and operation against the manifest, with a per-command acceptance matrix and evidence; reproduce worker draft failure on the installed and current builds.
- Unify production worker configuration around a resource-first workflow, offering two automatic presets (maximum normal workers or maximum including extra workers), retaining priority reallocation, reviewed fallback, available-only and protected recovery.
- Redesign Automations around a searchable categorized action list, one task-specific form, one account scope and a single review/start flow. Move management/receipt details to Tasks, retain shortcuts into the same editor.
- Make All accounts and Selected accounts first-class command targets; allow per-account/city overrides and independent plans, with explicit exclusions and verified results.
- Preserve validated upstream operations, account ownership, preview tickets, durable queue and uncertainty safeguards. Do not duplicate gameplay calls or alter production in UX tests.

## Impact

- Desktop client, controller API/client, operation manifest, reviewed batch orchestration and synthetic Qt/API tests. Web contract compatibility is required; no web redesign is mandated.
- Existing task-monitor and persistent-task-scheduling changes remain active; reconcile overlapping requirements rather than superseding them.
- No release or implementation is implied by this proposal. Production/live acceptance remains open.
