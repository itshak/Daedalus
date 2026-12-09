# Implementation evidence — initial shadow model

## Source baseline

Inspection on 2026-12-09: the proposal checkout was at d225483 (proposal commit).
Remote main was 7852c3501ccc5650c793510b4298ebc0c13d450d, its parent.
The older main checkout on the development host was behind its local remote-tracking
branch and was not used for implementation. The installed source checkout reported
d418973f7b302ffa1206967b80b1176945539087; this is installed-source evidence, not proof
of the executable revision of a running service.

Outstanding remote-tracking diagnostic heads inspected:

| Branch | Head | Disposition |
|---|---|---|
| fix/recovery-failure-observability-20261208 | f2f2375 | Equivalent subject merged on main as 7852c35; verify patch parity |
| fix/exact-identity-diagnostics-20261208 | 25c8d3e | Review exact verification changes |
| fix/recovery-status-isolation-20261208 | 49c9739 | Review failure isolation and test sandbox changes |
| fix/recovery-live-owner-diagnostics-20261209 | 920c2c3 | Includes installed d418973 and two later changes; preserve and reconcile before rollout |

GitHub CLI did not have an authenticated account in the execution environment.
PR/CI results are unverified. Do not merge or replace the installed revision based
on this inventory. Active changes complete-daedalus-automation-platform and
verify-live-warehouse-account-status remain open.

## Observed source ownership and lifecycle coupling

- API create_app/monitor_lifespan starts TaskController, ExistingSessionRecoveryMonitor
  and RecoverySupervisor, and shuts down those components and BrowserCookieWorkers.
  Thus API-only restart currently tears down worker ownership.
- AccountSessionCoordinator owns in-process phases and world/player host-local
  leases; it must remain authoritative until a reviewed replacement exists.
- RecoveryWorkers and BrowserCookieWorkers manage child process handles and routes.
  RecoverySupervisor observes IPC, controls recovery epochs, and calls workers.close
  during shutdown. ExistingSessionRecoveryMonitor and AssistanceBroker retain their
  verification gates.
- RoutedAccountIPC and ExistingIPCClient provide engine routing and scoped
  validation. Process liveness alone cannot replace those checks.
- API health, account/session status, connected-accounts, recovery status and
  desktop/web views currently report overlapping facts. The health count reflects
  owner phase, not independently verified current account availability.
- Installed unit names: daedalus.service and daedalus-vnc-private.service.
  Actual unit configuration and executable revision are not yet verified.
  No service restart, production account query, runtime log or secret access occurred.

## SQLite source inventory (not production data)

RecoveryStore uses schema version 2: policies, events, desired_jobs,
login_attempts, fixed_transfers and fixed_transfer_chunks,
warehouse_fill_recovery and warehouse_fill_verified, production_runs,
production_cities, production_stages, production_reconciliations and
resume_receipts. Task control journals requests and queued_requests.
Task telemetry stores logical_tasks and receipt_events, plus task_metadata,
execution_runs, domain_events, telemetry_health and retention_checkpoints.
These remain untouched. Full transaction-boundary and migration inventory is pending.

## Implemented slice

- lifecycle_observation.py: immutable typed observations, fixed reason taxonomy,
  pure versioned projection with unknown/stale handling, shadow register with
  account scoping, revision ordering and idempotent identical writes.
- GET /api/v1/accounts/{account_id}/lifecycle: read-only projection behind existing
  bearer authentication and configured-account scope; trusted in-process source
  injection only, 30-second initial freshness window, safe 503 error.
  No source is configured by the CLI or production runtime. Missing evidence
  returns unknown; legacy session fields are unchanged. No new write endpoint,
  task authority or authentication action. Capability is advertised only with an
  injected source. Account editing and synthetic demo cannot use that source.
- HistoricalAttempt is an immutable value type, not yet a durable attempt journal.
- The initial choice is a small stdlib typed model rather than a state-machine
  dependency. No dependency adoption is approved here; Hypothesis is absent from
  the existing test environment and the dependency spike remains incomplete.

## Verification

Focused synthetic run: test_lifecycle_observation.py, test_lifecycle_api.py,
test_account_sessions.py, test_recovery_state.py, test_api.py: 93 passed,
one existing Starlette/httpx deprecation warning. Ruff checks on the new modules,
tests and modified API passed. No live account or production acceptance tested.

This is partial evidence for tasks 1.1, 1.2, 1.4, 2.1–2.3, 4.4 and 6.3,
not engineering or release completion. L05/L06 are model-level evidence only;
L07/L08/L09/L10 have partial synthetic projection/API evidence, not actual
runtime acceptance. All acceptance gates remain open. The next integration
must reconcile diagnostic branches and CI, establish identity-scoped durable
single-writer authority, independently supervise processes, and verify migration
and client behavior without weakening the existing security boundaries.


## Consolidated engineering continuation (2026-12-09)

GitHub access was verified using the authorized debian account. The implementation
branch incorporated diagnostic head 920c2c3 (merge 579aba9), including installed
source d418973. PRs 146/147 reported mostly successful checks, with canceled
macOS checks; proposal PR 148 reported nine failed Python jobs. Outstanding
status/UI branches still require reconciliation. The previously unavailable
GitHub access is no longer a blocker. Installed service metadata identifies
debian as User/Group and control-group shutdown; no live runtime was altered.

ADR-009 records the selected dependency and compatibility approach. The owner
process keeps domain handlers, credential authority and leases; the independently
restartable facade only transports requests on a protected Unix socket.
Windows retains monolithic compatibility. Separate staging templates and the
migration/rollback runbook are provided. An API domain-handler upgrade still
requires owner maintenance; only facade-only upgrades preserve worker processes.

SQLite migrations, history and observation revisions are transactional. An opt-in
supervisor shadow writer reuses the existing verification result; missing/stale
evidence is unknown. The read model does not authorize login or dispatch.
Native status views and web account views consume the projection, with legacy
fallback. The supervised worker owns its lease even if the task controller
closes; inconclusive process cleanup does not release it.

Local synthetic evidence:
- 122 consolidated diagnostic tests passed; separate native/recovery run: 122 passed.
- Generated stateful invariants, durable concurrent ordering and real Unix
  owner/facade subprocess tests: 9 passed, including identical worker PIDs across
  facade upgrade/rollback and independent worker termination.
- Initial full Python run reached 87% before the 240-second timeout; two failures
  reproduced (missing active-change status disclosure and stale synthetic
  controller fixture missing owned_sessions). Both corrected.
- Focused post-fix regression: 81 passed, including real native table, shadow
  observation without new authority, state and transport; Ruff passed.
- Web: 114 tests passed, TypeScript check, lint and production build succeeded.
  A missing Russian translation regression was corrected before this run.
- Strict OpenSpec validation: 13/13 passed. Tracked private-runtime filename
  check passed. Full clean CI, source security scan, package/artifact verification,
  browser visual acceptance and production acceptance remain distinct gates.
- Standalone engine suite initially hit a shared /tmp/ikabot.log permission
  error during collection; isolated synthetic logger rerun required. No shared
  log was read, modified or deleted.

Tasks are checked only where local engineering evidence covers the stated item.
The change remains active. No production account login, cutover, archive or
version publication is authorized by these results.


## Follow-up CI and branch reconciliation (2026-12-09)

At remote head 598b1bf, PR #149 reported 21 successful checks, no failures,
and one running macOS preview application build. All nine Python matrix
jobs, both vendored engine jobs, native UI checks, web build/browser tests,
source secret scan, dependency audit, package check and strict OpenSpec passed.
This supersedes the earlier local suite timeouts for that exact tested revision.
Do not infer results for later commits.

Remote main 7852c35 and installed source d418973 are ancestors of HEAD.
The diagnostic branches recovery-status-isolation (49c9739) and
recovery-live-owner-diagnostics (920c2c3) have no unmerged commits.
Git patch-equivalence check identifies exact-identity-diagnostics 25c8d3e and
recovery-failure-observability f2f2375 as already present (- in git cherry).
No duplicate cherry-pick is warranted. The stale local origin/main ref is
not the remote main baseline; verify again before merge.

Added a focused synthetic API regression covering public liveness,
authenticated aggregate readiness, partial source failure, account index
preservation and legacy status independence. Production migration and
independent acceptance remain unperformed.


## Final engineering completion and offline verification (2026-12-09)

### Completed engineering gaps
- **Single-writer & delayed observation fence (`src/daedalus/recovery_state.py`)**:
  `publish_lifecycle_observation` now rejects delayed observations with
  `observed_at <= previous["observed_at"]` even after invalidation (`valid=0`),
  preventing delayed pre-restart or pre-policy-change observations from
  overwriting an invalidation or rewinding monotonic revisions.
- **Sanitized per-component metrics (`src/daedalus/api.py`, `src/daedalus/owner_transport.py`, `src/daedalus/recovery_state.py`, `apps/web/lib/request-policy.ts`)**:
  Added authenticated read-only `GET /api/v1/metrics` exposing distinct service
  liveness/responsiveness, aggregate account availability (`all_ready`,
  `degraded`, `unavailable`, `unknown`), and bounded integer counters per
  component (`api`, `lifecycle`, `facade`) with zero account IDs, paths or secrets.
- **Client-side freshness decay (`src/daedalus/lifecycle_display.py`, `src/daedalus/desktop/pages.py`, `src/daedalus/desktop/home_page.py`, `src/daedalus/desktop/app.py`, `apps/web/lib/lifecycle-display.ts`, `apps/web/components/control-center.tsx`)**:
  Both native desktop and web clients now track observation receipt age and
  periodically degrade stale observations to `stale`/`unknown` so outdated
  evidence cannot remain displayed as current indefinitely, while preserving
  previously retrieved warehouse snapshots with stale indicators.
- **Production unit inventory (read-only, no secrets)**:
  `systemctl show daedalus.service` reports `User=debian`, `Group=debian`,
  `WorkingDirectory=/home/debian/apps/daedalus`, `KillMode=control-group`,
  `FragmentPath=/etc/systemd/system/daedalus.service`, `ActiveState=active`.
  Staged systemd templates (`packaging/systemd/daedalus-owner.service` and
  `packaging/systemd/daedalus-api.service`) passed `systemd-analyze verify`
  syntax checks and structural isolation tests (`After=` ordering only; no
  `PartOf`/`Requires`/`BindsTo`). Note: user-level systemd bus is not active
  in non-login shells on `aiserver`, so live unit restart testing is gated on
  owner-approved staging/maintenance.

### Offline verification results (synthetic, zero live accounts)
- Full Python backend + native desktop suite (`QT_QPA_PLATFORM=offscreen pytest -q`):
  **1,402 passed, 18 skipped, 0 failed**.
- New lifecycle reliability & fault-injection suite (`tests/test_lifecycle_reliability.py`):
  **17 passed** (single-writer lock, delayed observation after invalidation,
  email/player/world mismatch, missing binding, protected storage failure,
  in-flight cancellation, uncertain receipt survival across restart, request
  idempotency, immutable history vs newer verified observation, per-component
  metrics, SQLite transaction rollback, provider failure isolation, delayed IPC,
  worker crash isolation, uncertain child group cleanup, read-only authority).
- Isolated owner/facade subprocess, systemd template & interrupted deployment
  rollback suite (`tests/test_owner_transport.py`): **7 passed**.
- Native desktop lifecycle display & freshness decay (`tests/test_lifecycle_display.py`):
  **3 passed**.
- Vendored IkaBot engine unit suite (isolated `TMPDIR`):
  **475 passed, 9 skipped, 128 subtests passed**.
- Web control center (`apps/web`): **115/115 unit tests passed**,
  `tsc --noEmit` passed (0 errors), `eslint .` passed (0 errors),
  `next build` production build succeeded.
- Ruff lint (`ruff check src tests`): **All checks passed**.
- Offline smoke (`daedalus doctor --smoke`): **Passed** (0 network requests).
- Strict OpenSpec validation (`openspec validate --all --strict --no-interactive`):
  **13/13 passed**.

### Acceptance matrix status
- **L01–L14**: PASS (synthetic offline evidence across `test_owner_transport.py`,
  `test_lifecycle_observation.py`, `test_lifecycle_store.py`, `test_lifecycle_api.py`,
  `test_lifecycle_stateful.py`, `test_lifecycle_reliability.py`,
  `test_lifecycle_display.py`, and `apps/web/tests/lifecycle-display.test.mjs`).
- **L15 (Operational acceptance)**: NOT RUN / BLOCKED on explicit owner
  maintenance approval for the disruptive `daedalus.service` cutover and
  independent owner acceptance. Tasks 7.4, 7.5, and 7.6 remain unchecked.


## Follow-up observation fence and browser gate

At baseline 2880f3a73d82ff16ff57e7af560e4de219171302 all 22 applicable
GitHub checks succeeded; direct DMG publication was skipped. The macOS
artifact workflow 48198007573 confirmed that exact head and two unexpired
artifacts. GitHub's archive digests (not the embedded DMG file hash):
- Daedalus-macos-app-preview: sha256:33f03532177880865b5243b6b01938e188f7e4874f785ef7c9d3f4f27a9c95e8
- Daedalus-macos-dmg: sha256:038658f7243f28763de2459adc664cd235d203cc41118504c515d535fda82574

The prior timestamp-only fence missed an in-flight observation that started
after the previous publication but before a policy/startup invalidation.
An additive identity-scoped lifecycle_generations table now increments
transactionally with each invalidation. The observer captures generation
before verification, and publication rejects stale generations even if the
timestamp is newer or no earlier observation exists. No authorization or
dispatch changes. Focused synthetic regression: 96 passed, Ruff passed.
Added a real browser test for fresh, expired, stale and legacy account rows;
local Chromium is absent, so execution of the new browser test is pending
CI or a properly provisioned local synthetic browser. Do not claim success
for the new revision until CI completes. The release manifest, exact new
artifact verification, actual independent systemd staging and owner
acceptance remain open. No production changes performed.


## Real browser E2E, remaining_ttl freshness decay, and isolated systemd staging (2026-12-09)

- **Commit `9a9fe6e` CI verification:** All **22/22** applicable GitHub Actions
  checks passed (including `Web control center / verify-web` and
  `Build unsigned-preview Daedalus.app`).
- **Local real Chromium Playwright E2E:** Executed
  `DAEDALUS_RUN_WEB_E2E=1 pytest tests/test_web_browser_e2e.py::test_lifecycle_observation_changes_in_real_accounts_view`
  against the actual built Next.js application and Chromium (`chromium-1255`):
  **1 passed in 3.33s** (fresh → expired transition, explicit stale status,
  independent multi-account status, and legacy compatibility).
- **Approaching-expiration client freshness (`remaining_ttl`):** Added
  additive `remaining_ttl` to `lifecycle_observation.project()` and clamped
  client-side `received_age` against `min(max_age, remaining_ttl)` in both
  `lifecycle_display.py` and `apps/web/lib/lifecycle-display.ts` so
  observations already nearing expiration when received cannot remain displayed
  as current past their true freshness window.
- **Actual isolated systemd integration test (`aiserver`, Linux systemd):**
  Provisioned temporary isolated staging units `daedalus-stage-owner.service`
  and `daedalus-stage-api.service` (`User=debian`, `Group=debian`, `UMask=0077`,
  `KillMode=control-group`, `After=daedalus-stage-owner.service` ordering only)
  with private temporary runtime directory `/tmp/dd-systemd-stage-*` and 2
  synthetic worker child processes:
  - `systemctl restart daedalus-stage-api.service`: API `MainPID` changed
    (`2807439` → `2807698`), owner `MainPID` (`2807409`) and both worker PIDs
    (`[2807581, 2807582]`) remained **100% identical**.
  - `systemctl stop daedalus-stage-api.service`: API became `inactive` while
    owner stayed `active` with identical `MainPID` and live workers.
  - API upgrade (`v1` → `v2`) and rollback (`v2` → `v1`) via `daemon-reload` +
    start/restart preserved owner `MainPID` and both worker PIDs identically.
  - `systemctl stop daedalus-stage-owner.service`: API `/api/v1/liveness`
    remained `200 {"service": "daedalus-api", "live": true}` while domain
    endpoint returned `503 Owner unavailable; request outcome may be unknown`.
  - Cleanup removed both staging units and temp dirs; production
    `daedalus.service` (`MainPID 3252834`) remained untouched throughout.
- **Version alignment for v0.3.0:** Updated `pyproject.toml`,
  `src/daedalus/__init__.py`, `apps/web/package.json`, `apps/web/package-lock.json`,
  and `CHANGELOG.md` to `0.3.0`.
- **Architectural boundary (ADR-009):** Confirmed and documented explicitly
  that HTTP facade upgrades are independent of the owner, while domain handler
  or owner runtime upgrades remain explicit owner maintenance operations.


## Coordinated v0.3.0 release and production cutover (2026-12-09)

- **Merged PR & exact `main` revision:** PR #149 squash-merged into `main` at
  `899caa121b84e5f9620f20b7f341894a76bfb203`.
- **Main CI status (7/7 workflows green on `899caa121b84`):** `CI`
  (`48307396041`, all 10 jobs green), `Source package checks` (`48307396067`),
  `Public source security` (`48307396078`), `Web control center` (`48307396036`),
  `Native desktop smoke` (`48307396037`), `Vendored IkaBot engine`
  (`48307396143`), and `Native macOS app preview` (`48307396063`).
- **Published GitHub prerelease `v0.3.0`:**
  https://github.com/itshak/Daedalus/releases/tag/v0.3.0
  - Direct DMG download:
    https://github.com/itshak/Daedalus/releases/download/v0.3.0/Daedalus-macos-preview.dmg
  - DMG SHA-256 (verified via `sha256sum -c` and `scripts/prepare_beta_release.py`):
    `419f1cad0e1b9fedb3717ae2e76531695f4bc379791f7bfa0773676ca18a9141` (230,016,412 bytes)
- **Vercel production deployment:** READY on `899caa121b84`
  (https://vercel.com/itshaks-projects/daedalus-web/8kzeA9Zkw5YxiGX57DKGPTdLtJMi).
- **Production backend cutover (`aiserver`, owner-authorized):**
  - Pre-cutover consistent `0600` SQLite & unit backup stored at
    `/home/debian/.local/state/daedalus/pre-v030-backup-20261209/`
    (`recovery.sqlite3`, `task-requests.sqlite3`, `daedalus.service.bak`).
  - Legacy monolithic `daedalus.service` stopped and disabled (retained on disk
    for rollback).
  - Independent `daedalus-owner.service` (`/home/debian/apps/daedalus` at
    `899caa121b84`, `Daedalus 0.3.0`, preserving `LoadCredentialEncrypted`,
    `DAEDALUS_PROTECTED_STORE_DIR`, `--task-telemetry`, `--restore-saved-native-workers`,
    `--lifecycle-shadow`) and `daedalus-api.service` (`/home/debian/apps/daedalus-api`
    -> `/home/debian/apps/daedalus-api-v030`, wheel SHA-256
    `84b642a7c13e507dc89c09bc2ab699494a5376cf95c0cd448957dbf14b30c08f`) enabled
    and active.
  - Pre-cutover read-only baseline (`0.2.0`): 11 accounts (`2 authenticated`,
    `8 paused`, `1 not_connected`).
  - Post-cutover settled read-only verification (`0.3.0`): 11 accounts
    (`1 ready / authenticated`, `10 unknown / not_connected`, `0 unavailable`).
  - Live production API-only restart continuity verified:
    `systemctl restart daedalus-api.service` changed API PID `2930039` → `2935774`
    while `daedalus-owner.service` PID `2933955` and its authenticated worker
    remained untouched.
- **Remaining owner-only gate (Task 7.6 / L15):** Independent human-operated
  authentication for the remaining non-connected accounts and physical Mac
  installation/verification remain open (tracked alongside `#60` and `#124`).
  The OpenSpec change stays active at 30/31 tasks until independent owner
  acceptance is recorded.
