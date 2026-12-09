# Change: Refactor lifecycle reliability (v0.3.0)

## Why
A healthy HTTP controller is not evidence of operational readiness. Recent incident evidence shows that controller restarts interrupt verified workers, historical recovery events can contradict live ownership, and successful browser assistance can leave inconsistent recovery state. Repeated symptom patches have not established restart correctness. A rejected exact-identity handoff also remains unexplained.

## What Changes
- Separate API lifetime from local worker supervision, using systemd for Linux service supervision and a narrow platform abstraction for local desktop use.
- Establish one authoritative lifecycle read model and reconciliation authority; retain historical recovery events as history, not current authentication.
- Preserve SQLite, existing upstream engine integration, task receipts and the current protected authentication boundaries.
- Provide consistent process, authentication, policy, freshness and readiness status to desktop and web clients.
- Add model-based and synthetic subprocess fault-injection tests, independent service rollout and rollback gates, and explicitly separate offline evidence from owner acceptance.

## Impact
Affected capabilities: account-sessions, controller-api, automation-controller, desktop-client, web-control-center, engine-integration, security-boundaries, project-foundation.
Affected code: lifecycle adapters, process supervision, state persistence, local control protocol, API status models, desktop/web status views, service packaging, deployment tooling, tests.

## Non-goals
No new authentication mechanism, credential import or extraction, expanded unattended login authority, CAPTCHA/MFA circumvention, identity-verification relaxation, or automatic replay of uncertain external effects. No new gameplay features or replacement of upstream IkaBot. No Temporal, Kubernetes or additional database service for this release. No live account activity in CI or initial migration.

## Dependencies and provenance
Follow ADR-001, ADR-003, ADR-004, ADR-006 and ADR-008. Review existing active changes complete-daedalus-automation-platform and verify-live-warehouse-account-status; preserve their outstanding gates. Reconcile the outstanding diagnostic/status branches and their actual CI evidence before code integration; do not overwrite the deployed improvements. Retain GPL/MIT provenance and exclude all real account metadata, secrets and production logs from public artifacts.
