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

### Sequential verification: T05–T07

- T05: synthetic queue/restart/cancellation and no-replay coverage is verified;
  real queue execution remains unperformed. Existing owner-assigned issues
  [#60](https://github.com/itshak/Daedalus/issues/60) and
  [#124](https://github.com/itshak/Daedalus/issues/124) are open. This does not
  establish owner acceptance or authorize a production transition.
- T06: the full isolated Linux regression on exact revision
  `ba2d9c11c242e27b86b9496b9c3bb0272b6b0023` returned 1253 passed,
  8 skipped, one dependency warning, zero failures (280.69 seconds).
  Ruff and the in-process synthetic doctor smoke passed, with zero game
  requests. At successor revision `cbe2bb3468b1d22f7d58bb6a96ccaadc3d7701d4`,
  70 focused controller, telemetry, desktop-monitor, activity-history and
  archival-hygiene tests passed (10.32 seconds). The final candidate still
  requires its own full suite and hosted CI.
- T07: new regression
  `test_disabled_telemetry_stage_preserves_existing_journal_and_receipt_reads`
  verifies that a synthetic controller started without the telemetry flag
  advertises no telemetry version, rejects individual logical-task reads,
  returns explicitly unavailable group results, retains authenticated
  technical receipt reads, and leaves the prior telemetry journal byte-for-byte
  unchanged. All three activity-history tests passed. Production service
  status was active; no production restart, credential read, journal migration,
  real task execution or rollout was performed. Physical staging/live
  acceptance remains open.

### T09/T10 — Overview and getStatus freshness

The Overview distinguishes absent, partial, unavailable and stale reports.
Failed warehouse/task reads do not present earlier success as current;
warehouse rows are retained for inspection. Loss of a previously authenticated
session marks existing summaries stale and disables the unverified account's
automation action. Unknown session observations and a disconnected backend
cannot display a live-ready session. Account identity/scope changes reset
summary state, while synthetic preview sessions are explicitly labelled.
No new backend requests or game operations were added.

Six focused native Overview, navigation and warehouse-retention tests passed
on aiserver (Linux offscreen). Added
`test_overview_reports_never_claim_current_data_after_failure_or_scope_change`
and `test_overview_refresh_failure_labels_previous_report_without_discarding_rows`.
Ruff and whitespace checks passed. T09/T10 remain open for the remaining
per-operation evidence and physical acceptance.

### T09/T10 — checkForUpdate and update boundaries

Settings now distinguishes reported desktop/controller build equality,
version mismatch, unknown revisions and catalog offline/unavailable/empty
states. Comparison is not a compatibility attestation. A new check clears
the previous release link and disables duplicate check requests while
pending; replacement connections and failures clear prior metadata.
Only validated fixed-project release links can be opened, after an explicit
click. No installation, download execution or game worker update is added.

Four parametrized native cases and three release-catalog tests passed on
aiserver. Native URL opening was intercepted, and catalog calls were
synthetic or explicitly offline. Physical installed-app/owner acceptance
and final candidate verification remain outstanding.

### T09/T10 — Existing aggregate report export

The existing report reader distinguishes bounded-area reports from whole-map
reports. Pending list/export requests disable duplicate requests and selection
changes invalidate pending results. The native export validates the assembled
document against the currently selected metadata and existing aggregate-row
contract before offering a local save dialog. Incomplete or stale selections
cannot save. Six focused native Settings and world-report tests passed on
aiserver. Tests used synthetic report data and a temporary local CSV.
No new game reads, scan methods, or execution capabilities were introduced.
Physical visual and remaining report workflow acceptance remain open.

### T09/T10 — Protected read-only status

Protected status reads now require a pending request for the selected
account. Duplicate reads are disabled; changing selection invalidates the
pending display, malformed settings are rejected, and failure restores
the refresh action without showing prior values. The status text explicitly
distinguishes saved configuration from verified connectivity and confirms
the read-only boundary. Six focused native and administrative status tests,
Ruff and whitespace checks passed on aiserver. Tests use synthetic values;
no credentials, protected configuration changes or live worker operations.
Physical acceptance remains open.
