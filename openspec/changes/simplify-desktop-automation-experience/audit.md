# Desktop UX audit and acceptance matrix

Baseline 34b6d62, tag v0.2.0, on macOS; installed Daedalus 0.1.1 and IkaBot 0.0.0. Source inspection of desktop/app.py, task_page.py, production_page.py, pages.py, operation_manifest.py, reviewed_operations.py, reviewed_batch.py, client.py and worker-plan route. Manifest contains 49 entries; all currently have live_accepted=false. Manifest coverage is not evidence of usability.

## Test evidence, 2026-12-04

- Fresh isolated Python 3.11 venv with desktop/dev extras; no production credentials or accounts accessed. Offline tests only.
- Worker/planner/batch tests: 48 passed (test_native_workers.py, test_production_workforce.py, test_reviewed_batch.py). Validates legacy and priority worker plan, donor release/fallback, readback, fencing, and batch safeguards.
- Dedicated editor and native-operation tests: 77 passed (test_native_task_editors.py, test_native_attack.py, test_native_build.py, test_native_donation.py, test_native_grind.py, test_native_layout.py, test_native_military.py, test_native_station.py, test_native_vacation.py, test_native_notifications.py, test_native_policy_review.py). Synthetic Qt controls and API/engine tests; does not establish full per-command end-to-end or installed-app acceptance.
- Full desktop suite attempt: fatal segmentation fault at qframelesswindow/mac/__init__.py updateFrameless on first MainWindow test in test_desktop_account_scopes.py with QT_QPA_PLATFORM=offscreen. This is a test-environment blocker, not evidence that the production app crashes. Retest on native Cocoa, and use isolated QWidget tests meanwhile.
- Exact user's worker rejection not reproduced; known validation paths identified in design.md. Both a legacy percentage editor and resource-first production editor exist. Need build/backend pairing and sanitized error reproduction.
- All rows below are source-level findings and proposed acceptance criteria, not claims of manual walkthroughs. Evidence from targeted tests above applies to their tested behavior only. Add explicit actual results and screenshots per row during implementation. No live writes performed.

## Per-command audit

Each row SHALL be exercised with correct and invalid input, applicable one/selected/all scopes, differing city IDs, unavailable and disabled account, preview or read, cancel/confirm, simulated execution and receipt as appropriate. Every row is open for full GUI acceptance. A=account batch via independent review, R=read/manage, P=protected boundary, N=notification test (separate consent per destination). The 49 rows match the manifest.

| Operation | Scope | UX and specific acceptance |
| --- | --- | --- |
| activateMiracle | A | Show owned temples, real wonder, cooldown and eligible cities; select ready wonders, preview faith/cooldown and repeat rule; missing temple skipped explicitly. |
| activateShrine | A | Show actual shrine gods, favor, costs and cooldown, one-time versus repeat; hide count in indefinite mode; no shrine gets clear reason. |
| alertAttacks | A | One enable policy with configured notification destination health; explain ongoing monitoring and test message separately. |
| alertLowWine | A | Show hours threshold, current estimated remaining time, optional automatic transfer with amount/source; disable transfer fields unless enabled, preview actual effects. |
| attackBarbarians | A | Choose origin, actual village level and troops/ships, editable wave table and losses/limits; show verified account-specific targets and separate confirmation. |
| autoBarbarians | A | Choose grind goal, available military and caps; show prerequisites and recurring stop condition; no assumed fleet. |
| autoPirate | A | Select real missions and simple day/night schedule with local/server time labels; hide inactive fields; show capture/stop policy and next run. |
| buyResources | A | Show current offers, amount, price cap, gold, ship and storage constraints; each account has its own quote and explicit review. |
| checkForUpdate | P | Show actual installed and available versions in Settings; backend/client compatibility; do not pretend to update game worker. |
| consolidateResources | A | Select destination per account and all other or selected source cities; matrix of resources and reserves; preview routes, capacity and exclusions. |
| constructBuilding | A | Verified empty slots and available building choices, costs and requirements; map by available slot per city, not copied IDs. |
| constructionList | A | Select cities/buildings, target levels, reorder queue, show prerequisites/time/resources and optional suppliers; preview per city and queued conflicts. |
| decaptchaConf | P | Clearly explain protected CAPTCHA settings and supported human recovery; never promise automatic bypass. |
| developer | P | Separate advanced diagnostics; no raw terminal, credentials or arbitrary execution from normal automation. |
| distributeResources | A | Choose named resource and distribution goal, eligible cities and reserves; show per-city before/after and explain invalid producer policy for wood. |
| donate | A | Select island project, donation amount, actual available wood and remaining goal; prevent duplicate donation to same project without explicit intent. |
| donationBot | A | Set recurring donation rules, limits and city/project mappings; show schedule, cost and stop conditions. |
| dumpWorld | A | Choose bounded report area or whole-world mode; show progress, report output and world identity; avoid duplicate redundant scans where safe. |
| fillCityWarehouse | A | Choose destination, resource(s), source cities, ship type, reserve and fill target; show free storage, incoming cargo, planned quantity, queued fleet wait. |
| getStatus | R | Combined overview with account freshness and partial/unavailable results; no side effects. |
| importExportCookie | P | Protected session recovery/import only; explicit account identity, no secret display/export or batch credentials. |
| killTasks | R | Select actual running/queued jobs across accounts; distinguish cancel versus stop, show pending/confirmed status and prevent accidental all-stop. |
| loadCustomModule | P | Explain unsupported/protected code loading; no arbitrary module execution in normal GUI. |
| loginDaily | A | Show eligibility, actual daily reward options and intended collection, one-time versus recurring semantics; no duplicate claims. |
| logs | R | Account filter incl. all selected, severity/search, timestamps, redacted diagnostics; preserve last logs when refresh fails. |
| modifyAcademyWorkers | A | Dedicated scientists form, current/maximum/free citizens, percentage or maximum, explicit no-academy reason; independent city previews. |
| modifyProduction | A | One resource-first editor shared with Production; target mode/extra workers/available-only with donor impact, field-level errors and exact draft regression. |
| modifyTempleWorkers | A | Dedicated priests form, temple level, current/maximum/free citizens and eligibility; no irrelevant resource fields. |
| proxyConf | P | Verified per-account profile/status and protected editing; no secrets; explain why changing a busy worker is blocked. |
| reorganizeCityBuildings | A | Visual actual and desired layouts, verified template mapping, differences and unsupported slots; review before changes. |
| research | A | Choose research/experiment, available academies and actual crystal/cooldowns; fixed experiments require one academy as applicable; show cost. |
| resourceTransportManager | A | Plain consolidate/distribute strategy, source/destination and recurring schedule/retention; only show relevant fields; map each account's cities. |
| searchForIslandSpaces | A | Actual island/map area, resource filters and alert schedule; verify coordinate origin and output. |
| sellResources | A | Current quote or explicit price, quantity, reserve and trading capacity; preview proceeds and costs independently. |
| sendResources | A | Actual origins and verified destination (including external lookup), amounts, fleet, travel and storage; clear shipping receipt and no cross-account ID copying. |
| shipMovements | R | Combined shipments table grouped by account with destination, cargo, ETA and freshness; read only. |
| show_proxy | R | Read-only redacted profile/status and account labels; no secret fields. |
| stationArmy | A | Verified origin and destination, troop/fleet quantity and transport, per-city availability; show all origins only when reviewed. |
| tavernManager | A | Live tavern levels, current serving, wine stock and consumption, target hours and reserves; separate one-time/recurring, preview actual serving per city. |
| testDiscordBot | N | Choose verified configured destination per account; explicit test-message scope, prevent repeated duplicate notifications; display delivery success/failure. |
| testTelegramBot | N | Same destination-scoped test policy; no token/chat identifiers exposed. |
| trainArmy | A | Ground/naval unit table with actual unlocks, quantity and cost, per-city recruitment rules and maximum; show queue/shortfall. |
| update | P | Explicit app/backend update boundary in Settings, versions and release channel, no arbitrary engine update via automation. |
| updateDiscordData | P | Protected per-account notification configuration, masked values and explicit test; never copy secrets to other accounts implicitly. |
| updateTelegramData | P | Same protected notification configuration and per-destination verification. |
| UpgradeUnits | A | Actual workshop units, available upgrades, cost and current level; show unavailable units and per-account plan. |
| vacationMode | A | Clearly high-impact account-wide mode, duration and pending jobs/recovery consequences; stronger explicit confirmation and never default all silently. |
| viewArmy | R | Combined city military inventory for all/selected, separate land and navy, read-only freshness. |
| webServer | P | Explain deployment/admin boundary; do not expose raw game server or insecure engine port. |

## Screen-level audit

| Screen | Required improvement and acceptance |
| --- | --- |
| Overview | One global scope, clear account health and shortcuts into same editors. No stale checkmarks for lost sessions; show unknown vs unavailable. |
| Accounts | Distinguish saved login, verified session, attached worker and recovery status; actionable connect/reconnect, progress/error and multi-select for applicable actions. No secrets in reports. |
| Warehouses | Combined all/selected reports and familiar exact legacy island export; preserve table on unrelated health refresh; label partial/missing snapshots. |
| Production | Separate inventory and worker configuration; collapse advanced overrides, hide unused fields, resource-first editor and per-city review. |
| Military | Account-scoped inventory and movements, direct links into relevant training/station workflow; stale/empty distinct. |
| Automations | Single action list, one target selector, guided editor with inline validation and review; no competing bulk selector or manual review queue requirement. |
| Tasks | One durable task management workspace; batch grouping, child receipts, queued/running/uncertain distinction, stop/cancel and reconciliation. |
| Connection | Show client/backend compatibility, saved token presence without value, explicit success/failure, nonblocking. |
| Settings/appearance | Consistent accessible sections, protected admin boundaries, native dark/light, keyboard and small window. |

## Release gate

No row is considered accepted until exact build, environment, steps, actual/expected result, defects, scope and evidence are recorded. A passing pre-existing unit test is not manual acceptance. Do not deploy or mutate production accounts for this proposal. Keep open audit and implementation tasks unchecked.

## Additional per-command smoke evidence

A separate offscreen Qt smoke run instantiated a fresh TasksPage for each native action, loaded the actual AST-derived engine capability schema plus operation manifest (the same assembly as /api/v1/capabilities), supplied a synthetic account and two synthetic cities, and selected each command via select_task. **33 of 33 native editors opened successfully**, including both notification tests. Every A and N row above therefore has an editor-open result of PASS; this does not establish valid input, preview, visual clarity, or end-to-end execution for that row. Existing-view/protected entries were inventoried but not individually exercised.

For all three worker commands, selected a real fixture city and serialized the default fields. The resulting drafts passed validated_worker_draft: academy/temple percentage=100, production percentage=100/project=resource/overcharge=false. Thus the default legacy worker draft is valid on current source; the reported incident remains unresolved rather than attributing it to a guessed malformed field. The installed 0.1.1 vs source 0.2.0 gap is a concrete compatibility investigation point.

Reproduction outline: create QApplication offscreen; build operations from inspect_engine() and operation_workflow(); for each native operation instantiate TasksPage, set_accounts, set_capabilities, set_cities, select_task and dispose. For worker tasks set city picker to first fixture city and project to Forest, call _form_config and validate the draft after removing city_id. No preview/start signals were dispatched to a live client.

## Implementation increment — automatic maximum workforce

- Native macOS Cocoa run: 52 tests passed for new worker preset UI, existing worker validation, protected production and reviewed batch tests. A subsequent focused run passed 13 worker, warehouse and scope tests. The new maximum presets always send mode=maximum, amount=null and independently set overcharge false/true; regression tests cover actual upstream planner donor release, free-only mode, account-bound city IDs, and reviewed launch signal.
- Native Cocoa avoids the earlier offscreen frameless-window crash; the full combined suite progressed to 27% before a separate Qt/Fluent runtime theme segfault (test_desktop_theme.py, setTheme). No complete full-suite pass claimed.
- Live backend connection succeeded from the source Mac GUI using the normal approved connection flow: ten enabled accounts and ten attached workers. Production inventory fetched 16 city observations before bounded probe ended; independently fetched real worker inventory and real building inventory (19 rows in one city). Both normal and extra worker live previews returned HTTP 503, as did construction preview. Alert preflight on three attached accounts returned notifications_required; no alert launched. No real workforce assignment, construction, or attack was started.
- Mac screenshots (synthetic data, actual native source window): [maximum workers](evidence/mac-production-max-extra.png), [review](evidence/mac-production-review.png), [Automations entry](evidence/mac-automations-production.png). Do not infer live acceptance from them.
- The full command-scope mapping and overall redesign remain active. Do not mark unperformed tasks or live acceptance complete.


### Follow-up: explicit reviewed batches and planner errors
On native macOS, the selected-account reviewed-command workflow now advances to
the next account after approving an independent ticket. It prevents launching
a subset of an explicitly selected batch or mixing command types. It still
requires individual configuration for account-specific targets; common-policy
automatic remapping for all operations is not implemented. Worker and
construction preview errors are allowlisted by route and status to preserve
diagnostic messages without exposing arbitrary backend content.
The native client/task-page/preset regression run passed 69 tests.

### macOS native theme and window lifecycle regression (2026-12-05)

- Reproduced the supplied native stylesheet crash in a clean Cocoa process on Apple Silicon with matching PySide6/Qt 6.8.3 and Fluent 1.11.3. Isolated theme tests passed before the fix, but combined desktop tests crashed; a single library-version mismatch does not explain the failure.
- Keep one QApplication for the combined test session, establish Fusion before window construction, dispose transient top-level test widgets, and use Fluent lazy theme refresh. Bind queued callbacks to the owning Qt window and prohibit auto-reconnect after close. Test startup defaults to Cocoa on macOS, and local tests suppress saved connection access through cleanup. The isolated test process bypasses macOS's crash-window restoration prompt without changing system settings.
- Full native suite after lifecycle fixes: 1032 passed, 8 skipped, no failures or crashes (101 seconds). Additional production review and lifecycle regression run: 13 passed. The production review freezes exact account/city scope, reports individual HTTP failures, blocks incomplete or duplicate reviews and rechecks identity/expiry after modal confirmation.
- Added a combined native regression to desktop CI so future releases cannot rely on isolated theme tests alone. This source validation does not establish compatibility of every Qt version or an installed packaged app. No live game mutation or deployment performed. Full command parity and previously blocked live preview tests remain outstanding.

### Follow-up against the reported Qt release (2026-12-06)

- The supplied December 4 crash identifies PySide6/Qt 6.12.1. The isolated Apple Silicon environment was upgraded to the exact versions (Fluent 1.11.3); dependency verification passed. Combined native suite: 60 passed. Removed live application-style replacement and routed the synthetic capture harness through the same lazy theme helper as the desktop. The tests now isolate default configuration paths under a temporary synthetic directory.
- Full Cocoa suite with these lifecycle, isolation and warehouse regression changes: 1040 passed, 8 skipped, zero failures/segfaults (115 seconds). Follow-up production diagnostic change and final focused native/client regression: 57 passed. The warehouse regression confirms report rows, export and summary survive same-backend health/account refresh, while a changed backend clears old report data. Existing export parity tests passed. Per-account production failures now retain only allowlisted HTTP/status-specific planner and journal reasons; arbitrary details stay suppressed.
- Installed app still reports 0.1.1; no installed-bundle acceptance, production rollout, live planner fix or full operation parity is claimed. No new crash report was available beyond the original supplied incident and the earlier synthetic reproduction.

### Command scope and shared building workforce (2026-12-06)

- Command-local account overrides now survive command switching within the native workspace, with all enabled working-scope accounts inherited by default. Read-only status selection is independent and can include disabled accounts. Corrected Qt 6.12.1 dialog acceptance and the All accounts button. Single-account-only operations retain their explicit account boundary. Reviewed batch and single launch recheck scope, approval and expiry after the confirmation modal; batch receipts distinguish queued, accepted, blocked, uncertain and unattempted.
- Production and Automations now share resource, academy and temple editing. Academy and temple use one capacity percentage across selected verified cities, no donor/extra-worker controls, and existing worker-plan tickets. Per-account drafts use actual city IDs and optional additional_city_ids, not shared IDs. Missing eligible cities block the selected account until explicit exclusion. Partial successful production previews remain visible without granting launch consent.
- Actual Mac, Cocoa, Qt/PySide6 6.12.1: 119 focused native tests passed, zero failures. Ruff and diff validation passed. No live writes or game networking in tests. Full operation matrix, common-policy mapping for non-workforce commands, persistent parent receipts, installed bundle acceptance and live planner 503 diagnosis remain open.

### Responsive automation workspace (2026-12-06)

- Native main window now uses one searchable, categorized Fluent action list, a compact chooser-to-editor flow with Back and a wide split-pane layout. The list includes all 33 native commands advertised by the synthetic registry. Removed the duplicate action selector and gallery from this workspace; retained catalog, task monitoring, deep links and keyboard search. Review and preview actions remain in a sticky footer. Legacy standalone task widgets remain compatible.
- Approved account reviews carry source-verified, account-independent scalar settings forward for warehouse fill, consolidation, distribution, donation, transport policy and island monitoring. Account-specific city IDs, offers, coordinates, slots and compound live editors are never copied. This is partial common-policy support, not a complete implementation of every operation.
- Actual Mac Cocoa, Qt/PySide6 6.12.1: full offline suite 1054 passed, 8 skipped, no crashes; final visual refinement rerun 79 focused tests passed. Ruff and strict OpenSpec validation passed. Eight synthetic screenshots (900x650 and 1200x800, light and dark, list and editor) are in evidence/guided-workspace. Reviewed representative compact and wide screenshots; replaced default Qt list styling with the Fluent list. Screenshot harness uses a process-local macOS restoration override only. No production credentials or data used in screenshots.
- Remaining: complete per-command common-policy planning, every operation acceptance row, complete keyboard/visual review across all views, packaged app verification and live planner/backend diagnosis. No live mutations or deployment performed.

### Live preview diagnosis and non-destructive polling (2026-12-06)

- Normal approved desktop connection from actual Mac; source client and deployed API report 0.2.0, installed macOS bundle reports 0.1.1. Ten authenticated and attached workers. For one attached account: owned city inventory (9 rows), production inventory, and 19 building rows were available. Legacy worker draft (percentage integer 100, project resource string, overcharge boolean false) returned a valid preview; no original malformed draft reproduced. Both priority previews (mode maximum, amount null, normal/extra boolean, donor fallback allowed) returned 503 Worker preview unavailable. A one-level construction preview returned 503 Authenticated construction preview unavailable. No launch, worker login, game mutation or construction start performed.
- A second read-only check used the existing inventory projection and pure upstream-based priority planner locally. Both resource sites reported known integer normal and extra capacities but unknown current allocations; free citizens were known. The pure planner rejected both maximum modes with the same allocation-observation prerequisite. Exact original slider schema remains unverified: no private game HTML, cookies, credentials or raw server logs inspected. We do not infer counts from capacities or bypass the execution/readback journal. The construction failure still needs independent root-cause diagnosis.
- Desktop production target list now retains unobserved/unavailable cities, displays per-city readiness, and requires explicit exclusion before reviewing a subset. Known nonmatching resource/building rows are counted. Current allocations missing from the inventory projection are identified before issuing a priority preview. The typed engine/IPC/API failure exposes only a fixed reason, Current worker allocations unavailable, instead of arbitrary server text. This is an actionable failure diagnosis and safe UI handling, NOT a repair of the underlying live slider extraction.
- Unchanged account/worker observations no longer clear the editor, inventory or approval; actual account/session/attachment or backend changes still invalidate them. Production write receipts are retained across a same-client scope change, never across a client replacement.
- Focused native scope/production/editor regression: 116 passed. Engine/controller/client/desktop and upstream parity regression: 156 passed, 1 dependency deprecation warning, no failures. Final unchanged-account rendering regression: 54 passed. Ruff and strict OpenSpec 13/13 passed.

### Packaged application and complete catalog inventory (2026-12-06)

- The exact source-derived manifest has 49 entries, including 47 advertised AST operations and two auxiliary settings entries (`checkForUpdate`, `show_proxy`). Audit table names match the manifest exactly. The native chooser has 33 commands; the catalog lists all 47 advertised operations and now distinguishes one-account, multi-account, protected administration, protected local, task-management and read-only boundaries. The auxiliary entries remain settings policies, not fabricated dispatch capabilities. A test selects each advertised catalog row and checks that only the 33 native commands emit configuration navigation, never a launch.
- Shared per-account review now carries explicit scalar donation policy, map report delay, five-resource reserve/amount policy, and selected account-independent controls from academy, tavern, miracle, shrine, market and recruitment editors. These are operator-editable defaults on the next account, not copied city IDs, live offers, slots, unit counts, studies, coordinates or inventory-table selections. Distinct targets and valid reviews are still required; this is not full automatic shared-intent planning. An over-limit reviewed scope has an explicit 32-account explanation.
- 158 synthetic native screenshots captured on the actual Mac (Cocoa) across 900x650 and 1200x800, light and dark: 23 screen/section captures per size/theme plus 33 command editors per compact theme. All files decoded and met the minimum dimensions. Representative images inspected and stored in evidence/production-readiness; the final catalog default caption was subsequently clarified as read-only. Full capture remains in the local synthetic evidence folder. Baseline screenshots from the installed 0.1.1 build and comprehensive keyboard review remain outstanding.
- PyInstaller 6.22.3, Qt/PySide6 6.12.1: signed local 0.2.0 package from revision `21e08e2971e266b3a1fa2783b92cec39f2fae399`. Fixed frozen demo capability discovery using a build-time public AST metadata snapshot, used only by the synthetic read-only backend. 45 focused packaging/demo/registry tests passed. Actual compiled executable `--synthetic-smoke` exited 0 with two demo accounts, three warehouse rows, 33 command editors, navigation, dark theme and clean shutdown. Direct DMG checksum, mounted executable, source stamp, and strict code signature verified. App not installed over owner's existing 0.1.1; no notarization or public release claimed.
- Catalog/manifest focused run 62 passed; compound policy/editor focused run 95 passed. Synthetic journal and readback coverage is provided by the existing production workforce tests (including donor release, stale observation, exact readback, ambiguous receipt and reconciliation fences), legacy worker API tests, typed priority and GUI preview tests. No live mutation performed.
- Live root cause remains blocked by missing current-worker observations and an independent construction preview failure. The available server agent cannot read the deployed checkout (permission denied); the direct Desktop Commander server device is offline. No security restriction or protected write guard was bypassed. Complete per-command integrated acceptance, automatic shared-intent mapping beyond the existing workforce path, durable parent-batch history, live repair and release approval remain open.

Final combined Cocoa suite after restoring the read-only catalog caption: **1066 passed, 8 skipped, 1 dependency deprecation warning, zero failures and no segmentation faults**. Ruff and strict OpenSpec 13/13 passed. The preceding combined run caught one existing label assertion, fixed without relaxing the test.

Final functional revision `98024b9078b240a353edfb77bab552e7ab493882` rebuilt on the actual Mac after the full passing suite. Strict code signature verification and compiled `--synthetic-smoke` passed again. Direct 216 MiB DMG build, hdiutil verification and SHA-256 verification passed. Local package path: `~/daedalus-ux-work/package-acceptance/Daedalus-macos-preview.dmg`. This is a development preview, not a deployed or public release; the owner’s installed app remains untouched.

### Authorized server access restored and parser compatibility candidate (2026-12-06)

- SentinelX dedicated sudo script operation runs as root on `aiserver`; the regular exec allowlist blocks standalone sudo. Deployed revision 34b6d62, service active, clean tracked checkout. Git metadata has root-owned config, so unprivileged Git inspection fails; no permissions or credentials changed.
- Public source confirms the slider initial-value convention for temple observations. Shared parser now accepts bounded integral `ini_value` and legacy `value`, rejects ambiguous or malformed data, and retains existing allocation capacity checks. This is a candidate for the observed resource failure; live acceptance is required. Existing construction parser repairs cover canonical link separators, complete cost rows, localized duration units, and whole-content resource icon hashes. No game writes performed.
- Focused synthetic worker, production, construction and upstream parity suite: 72 passed, one dependency deprecation warning. Full native Cocoa regression: 1085 passed, 8 skipped, 1 dependency deprecation warning, no failures or segmentation faults. Ruff and strict OpenSpec 13/13 passed. Server staging evidence follows.

Server staging: exact functional revision `4f5d457cdedc31379f4492cd18474a74f089fd78` fetched through authorized SentinelX sudo and archived to `/home/debian/apps/daedalus-preview-4f5d457` (tracked source only, isolated synthetic HOME, unprivileged test runner using the installed Linux venv). Worker, priority planner, construction, API/client, IPC and upstream-parity tests: 150 passed, 1 warning, no failures. Production remained at 34b6d62, active/running.

Pre-cutover read-only API check: ten attached and authenticated workers, ten task inventories available, no engine task rows; 15 previously started receipts, one rejected, two operator-reconciled; ten telemetry pages available, zero active/waiting/attention/history reported. Historical started receipts are not proof of successful game effects. No request replay, reconciliation, login, service restart or game mutation performed. Hosted CI has no run on the unmerged candidate; the documented production rollout/owner approval gate and remaining OpenSpec acceptance items are still open.

### Durable native batch receipts and typed worker contract (2026-12-06)

- Opened draft PR #138 for hosted CI and review; it is intentionally not a merge or production approval.
- Native reviewed, production and direct account-independent batches now persist a parent batch ID, ordered member scope, fixed receipt states and each independently generated request ID in an owner-only local SQLite history. A dispatching observation is committed before sending each request. A storage failure prevents subsequent dispatch; interruption during a send remains unconfirmed, never retried. Completed recent summaries are bounded to 20 per backend, and uncertain records are not pruned by this retention rule. No preview tickets, task configurations, bearer tokens, cookies, raw account/player names or arbitrary exception strings are retained. Backend identity and account binding are hashed; a different backend, missing account or changed world/player cannot reveal the former batch in the active scope.
- The All accounts task view has a recent-batch selector and independent accepted/blocked/unconfirmed/not-attempted summary that is not overwritten by unrelated status refreshes. It shows the exact request ID for server-ledger lookup. This history is device-local dispatch evidence, not a synchronized server-side parent ledger, current task status, or a recovery/replay mechanism. Existing per-account server receipts remain authoritative.
- Added strict precheck scope validation, explicit unresolved-request checks, receipt identity validation for journal-backed launches, and typed HTTP contract tests for legacy percentage, maximum normal, and maximum extra. Tests assert exact route, JSON field types, wrong-account response rejection and rejection before network for malformed drafts.
- Native Cocoa suite: 1093 passed, 8 skipped, one dependency deprecation warning, no failures or segmentation faults. Final focused run after receipt validation refinements and HTTP contract additions: 134 passed. Ruff and strict OpenSpec validation passed. Earlier candidate hosted CI tracked in draft PR #138; new commits require their own checks. Live worker slider extraction and construction preview repairs, remaining per-command integrated acceptance, and synchronized server-side parent ledger are not yet certified. No production restart or game writes performed.

### Stable shared-policy baseline and opt-in destination mapping (2026-12-06)

- Freeze the common policy on the first independently approved account. Overrides on following accounts do not silently become shared defaults. Clearing reviews resets the baseline. Optional unique exact city-name destination suggestions for warehouse fill and resource consolidation use only the next account's own verified city inventory, including asynchronously loaded inventory. The operator may override each suggestion and must prepare a new preview. Missing/ambiguous names leave the city picker unselected; no foreign IDs, implicit first-city selection or game mutation. This is partial destination mapping, not automatic mapping of every command, building, shipment or external target.
- Qt tests exercise exact match with distinct IDs, missing/duplicate names, and a three-account review with an override that does not leak into the third account. Focused native editor/scope/redesign suite 108 passed, no crashes; Ruff and strict OpenSpec validation passed. At the earlier revision 47f1a26, five hosted workflows passed; the macOS preview workflow was still in progress.

### Authorized production backend repair and live preview acceptance (2026-12-06)

- Owner explicitly authorized the production restart. Pre-cutover normal desktop API checks: ten authenticated/attached workers, ten task inventories, no engine task rows or unresolved requests, zero active/waiting/attention entries. The prior exact revision 34b6d62 and its freshly built offline rollback wheel were retained in the private rollback source directory. Candidate 4f5d457 had 150 server-side synthetic tests and a successful isolated doctor smoke; backend-related hosted workflows on successor 47f1a26 succeeded (macOS preview canceled by the newer revision). This is a targeted repair deployment, not the complete coordinated release.
- Built wheels offline from tracked-only archives. Initial isolated staging wheel build hit source-directory ownership, corrected only in the isolated archive. No private configuration, receipt store, keyring, credentials or runtime logs were read or changed. Installed the candidate wheel, checked the new parser/IPC import, switched the existing tracked checkout to 4f5d457 and restarted the same service via authorized SentinelX sudo. A rollback-on-error guard covered package installation and startup. Production service active/running; all ten authenticated workers restored without manual sign-in.
- Live normal desktop connection: legacy typed worker preview, both maximum worker previews and one-level construction preview all succeeded (same previously failing paths). Further sampled one owned city per each of ten attached accounts: 10/10 city inventories, 10/10 warehouse reports totaling 65 rows, 10/10 workforce inventories, 10/10 maximum normal and 10/10 maximum extra previews, 9/9 eligible academy previews. No eligible temple in the ten sampled cities. A construction preview repeated successfully. Readiness observations are not execution receipts; no task started, game allocation changed or building upgrade initiated. The earlier allocation parser and construction reference candidate fixes are therefore live-verified at preview level.
- Explicitly selected disabled accounts remain visible and block launch across command switches. Account-selection dialogs discard stale selections when the command context changes. Expired reviewed batches cannot enable the launch control after refresh; stale post-modal approval displays a clear message. Focused Cocoa native suite: 110 passed; lint and diff checks passed.
- Remaining: full per-command integrated acceptance and all applicable shared intent mappings, server-side parent history if required, actual controlled game-effect checks, final merge/archival and coordinated versioned publication. No claim that all 49 operations passed live.

### Post-cutover native acceptance and updated installer (2026-12-06)

- Final functional revision `8102828267a7b8dbd793da83138dd5cc4b13658f`: full native Cocoa regression **1102 passed, 8 skipped, 1 dependency warning, no failures or segmentation faults**. Signed frozen bundle source stamp verified; compiled isolated smoke passed (two synthetic accounts, three warehouse rows, 33 native editors, navigation and theme). Direct DMG and SHA-256 verified. Owner's existing installation was not overwritten. Local preview installer: `~/daedalus-ux-work/package-live-fixed-8102828/Daedalus-macos-preview.dmg`. Hosted CI for this exact commit was still pending when checked.
- Actual Mac native source UI connected to the repaired production backend. Combined warehouses rendered 65 rows and retained all 65 after real account and connected-worker refresh. Sampled one owned city per ten accounts, populated validated live production inventory, invoked ordinary native preview button and API worker for both maximum modes. Each produced ten review rows across ten accounts with valid confirmation control, then canceled the review and verified no retained approval. The harness explicitly disconnected the mutation signal; no start, game changes, login or live screenshot persisted. All ten workers remained authenticated at connection.
- These tests verify the reported warehouse-refresh, maximum-worker review and prior construction-preview failures. They do not certify live execution or cancellation after a game mutation, all cities, temple availability, or every operation-specific UX requirement. The draft PR and active OpenSpec remain open; no coordinated release or Vercel promotion performed.

### Native validation, city-list mapping and reviewed receipt routing (2026-12-06)

- The guided native editor reports local validation inline at the approval footer using visible field labels, retains entered values, revokes prior approval and clears the error on correction/context change. The low-wine alert disables its transfer amount when automatic transfer is off, submits zero as defined by the existing upstream prepare function, and preserves the operator's draft value if re-enabled. No preview or launch on invalid settings.
- Optional shared city-name suggestions now cover warehouse destination, consolidation destination and sources, distribution city subset, donation city, layout target/template, and transport-policy owned-city fields in the selected strategy. Complete unique exact names are resolved only in the receiving account's own inventory. Ambiguous or missing names block an empty mapped selection; manual selection is required, never a partial list or implicit all-city fallback. In the guided editor, inventory refresh preserves an exact selected city list or requires reselection if a city disappears. Complex external destinations and live compound editors continue to require their own verified choices.
- Added a mock-transport parameterized matrix for all 29 reviewed command routes. Each case verifies the complete two-account precheck, distinct preview tickets and UUIDs, exact endpoint/payload (including worker task), started and queued receipts, and no unconfirmed or omitted member. This tests the real client and batch coordinator with synthetic receipts, not live task execution. Together with controller queue, history, and reviewed-batch tests: 103 passed, 1 dependency warning.
- Native editor/validation suite: 108 passed. Combined native suite encountered intermittent warehouse keyboard focus failure (150 passed, 1 failed); that exact test passed standalone without relaxing its focus assertion. Earlier 147-test run before city-list extension passed. Hosted CI for prior revision 209b350: all six workflows succeeded, including native smoke and macOS preview.
- Per-command full acceptance, complete common-intent mapping and owner/live mutation acceptance remain distinct from these transport contract and focused editor tests.

Final full native Cocoa suite at `75ac510`: **1137 passed, 8 skipped, 1 dependency warning, no failures or segmentation faults**. The existing keyboard-focus assertion passed in the full run; no assertion was relaxed.
