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

### Queue implementation closure and integrated revision

T01–T03 are now checked: the real local Next.js/Chromium browser suite
passed all six scenarios, including `test_persistent_queue_receipt_and_management_browser`
(queued multi-account receipts, lane positions, boundary controls, stale
refresh, reorder, cancellation and account isolation) and
`test_logical_tasks_viewer_revocation_and_responsive_details`. No real game
traffic occurred. The build, lint and typecheck completed on the same web
code. The independently advanced review branch was rebased without losing
its source or acceptance evidence; at integrated revision `dae80ba`,
**315** combined native/controller/account-scope/client/hygiene tests and
Ruff passed on aiserver, including reviewed queue receipts, lane-specific
atomic reordering, independent inventory mappings and stale refresh.
The server-created revision was pushed through the existing authenticated
development connection; no credentials were copied to aiserver. Exact
hosted CI, full operation acceptance, live checks and rollout stay open.

### Exact baseline verification on aiserver

T04 verified against clean source `3d71cdf51b83d956e7b56ed9ea29ea93c06fcb88`.
Fresh isolated Python 3.13 environment, PySide6 6.12.1, Linux offscreen:
1251 passed, 8 skipped, one dependency deprecation warning, no failures
(233.17 seconds). Ruff passed. Initial combined installation/test job
exceeded its 120-second timeout; the clean rerun with installed dependencies
completed. Node 24: 112 web unit tests passed, typecheck, lint and production
build passed. Pinned OpenSpec 1.13.0 strict validation: 11/11 passed.
The synthetic in-process doctor smoke with the vendored source on PYTHONPATH
passed authenticated routes and warehouse reporting with zero game requests.
The bare doctor command did not import the vendored engine in the editable
environment; the explicit source-path smoke did. No production restart.

Exact-head hosted runs: [CI](https://github.com/itshak/Daedalus/actions/runs/47607645748),
[native](https://github.com/itshak/Daedalus/actions/runs/47607645781),
[engine](https://github.com/itshak/Daedalus/actions/runs/47607645735),
[web](https://github.com/itshak/Daedalus/actions/runs/47607645705),
[package](https://github.com/itshak/Daedalus/actions/runs/47607645669),
[security](https://github.com/itshak/Daedalus/actions/runs/47607645771),
[macOS preview](https://github.com/itshak/Daedalus/actions/runs/47607645718).
All seven concluded success; publication was skipped. This is historical
baseline evidence, not approval of any later revision or published DMG.

### Native observation and repeat-state refinement

Tavern rows show observed serving and hourly wine consumption together,
keep the inventory enabled in all-city mode while disabling individual
selection, and explain one-time/fixed versus recurring policy. Shrine
indefinite-repeat mode hides the unused initial activation count without
losing its finite-mode draft. Twelve focused native editor tests, Ruff
and whitespace checks passed on this change. No API, game engine,
scheduler, credential or production state changes. Remaining integration,
physical visual and actual-effect acceptance is not certified.

### Combined technical receipt history

Native technical history now supports the latest ten receipts for each of
2–32 working-scope accounts, with account labels and a bounded filtered
CSV containing account IDs. Older pages remain individually scoped.
Incomplete groups cannot export; malformed/foreign pages are rejected,
authorization revocation clears the group, and connection-wide transport
failure stops further requests. Scope/filter/backend changes invalidate
pending results; no new API endpoint, scheduler, or game operation.
The implementation uses only existing account activity GET routes.
Synthetic client, worker and Qt tests exercise these conditions and
preserve the existing single-account pagination and stale-page behavior.
Physical Mac visual and live receipt acceptance remain open.
