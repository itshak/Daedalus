# Historical evidence

See [reconciliation](../../../docs/AUTOMATION-PLATFORM-RECONCILIATION.md) for preserved sources, original 42 checked tasks and 13 transferred tasks. The native audit and acceptance matrix retain operation-level evidence. All historical test results require candidate-specific verification.

## 2026-12-06 — isolated aiserver verification

- Baseline checkout `83c738d` from the published review branch; development in
  `/tmp/daedalus-consolidated-83c738d` as the authorized unprivileged service
  account, not the production installation. Synthetic Python logging used a
  new private temporary directory to avoid the upstream shared /tmp log.
- Linux Python 3.13 with desktop extras: complete controller/native pytest
  run **1,224 passed, 8 skipped**, before the final pagination-error
  refinement and browser-fixture changes. The subsequent focused native,
  HTTP and archival suite passed **77 tests** after that refinement.
- Earlier combined native/editor/controller regression: **241 passed**;
  Ruff passed. Web **112 tests** and typecheck passed; earlier Next.js
  production build passed. Final browser and exact candidate CI remain
  distinct verification gates until independently recorded.
- Queue and telemetry refresh now preserve only authorized, explicitly
  unavailable same-account observations; stale counts/exports/actions are
  restricted, scope changes invalidate prior observations, and native
  pagination releases its polling guard. Unverified account responses
  fail closed. Tests: `test_same_scope_authorized_stale_refresh_and_pagination_retry`,
  `test_logical_scope_retains_only_authorized_group_unavailability`,
  `task-telemetry.test.mjs`, `task-queue.test.mjs`.
- No production service restart, actual game operation, credential export,
  or live acceptance was performed. Owner/release gates stay open.
