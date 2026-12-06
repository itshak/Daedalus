# Upstream engine parity audit — 2026-11-26

## Baselines and method

Compare tracked source against `ba6aaba`, the merged public IkaBot 7.7.2 stable baseline plus experimental CLI/IPC PR #499. Stable-only import `ab070fb` is NOT the merged baseline. Public PR #499 is still open at `55d88778182159ee22918dd50585e1643f4df015` (checked via GitHub). Do not silently upgrade to that unreleased revision.

Compared all tracked engine source modules and function/class-method AST definitions, including duplicate top-level function names. The following inventory records the pre-audit delta (main `5d34af5`) and the consolidation decisions. Raw diff size includes necessary integration modules, not just gameplay changes.

## Operation-module decisions

| Module | Disposition |
| --- | --- |
| `activateMiracle.py` | Account/world-scoped caches; preserve upstream cooldown and activation. |
| `attackBarbarians.py` | Native reviewed mission plan and validation; keep upstream mission engine. Reviewed execution remains a live acceptance gate. |
| `autoBarbarians.py` | Native policy adapter and checks; mission logic remains upstream. Live outcomes unverified. |
| `autoPirate.py` | Native eligibility and human challenge handling; retain upstream scheduler. |
| `buyResources.py` | Keep upstream buy routine, reviewed quote guard; unify resource selection. |
| `constructBuilding.py` | Keep upstream price/block parser; extract one original read and mutation form, used by both callers. |
| `constructionList.py` | Native supply/review policy and exact target checks; retain original queue and cost helpers; use fleet arrival estimate. |
| `distributeResources.py` | Reviewed routes and ownership checks around upstream route planner/executor. |
| `donate.py` | Shared original donation mutation; reviewed island and amount checks. |
| `dumpWorld.py` | Managed reports/status and cancellation; preserve upstream scanning. |
| `fillCityWarehouse.py` | Local feature: planner and verification policy only; shared upstream sendResources executor. |
| `loginDaily.py` | Read-only reward inventory; unchanged original scheduler. |
| `modifyAcademyWorkers.py` | New native wrapper around modifyProduction worker-assignment helper. |
| `modifyProduction.py` | Shared original assignment requests; local read-only slider/plan validation. |
| `modifyTempleWorkers.py` | New native wrapper around modifyProduction worker-assignment helper. |
| `nativeMarket.py` | Read-only quote projection and prepare adapter; calls upstream offers/market helpers. |
| `reorganizeCityBuildings.py` | Keep upstream move algorithm; share original dialog and write form. |
| `research.py` | Reviewed research choice guard; retain upstream research experiment/cooldown functions. |
| `resourceTransportManager.py` | Replace duplicated fleet polls with shared wait; retain original recurring schedules and locks. |
| `searchForIslandSpaces.py` | Verify returned island coordinates match request; retain upstream search. |
| `sellResources.py` | Review quote/stock before existing upstream sell/list logic. |
| `sendResources.py` | Reviewed route/recipient validation, fixed-transfer journal and shared execution entry; retain original cargo form. |
| `stationArmy.py` | Shared original deployment view and sendArmy; preserve strict native inventory parsing. |
| `tavernManager.py` | Reviewed fixed serving policy delegates original TavernManager setter; retain recurrence. |
| `testDiscordBot.py` | Thin native wrapper for original notification test. |
| `testTelegramBot.py` | Thin native wrapper for original notification test. |
| `trainArmy.py` | Reviewed per-round policy delegates original waitForTraining and train; retain original CLI planTrainings. |
| `vacationMode.py` | Native review delegates original activateVacationMode; explicit no-replay. |

## Remaining integration changes and risks

- Retain account ownership, IPC registration, typed reviews, fixed-transfer recovery journal, managed report lifecycle, safe session recovery and human challenge policy. These features are not supplied by the pinned upstream CLI.
- The verified-cookie session adapter still differs from upstream session authentication. Original upstream queue and audited inventory read forms now go through one bounded same-world adapter; form validation lives in a dedicated local helper. The already working protected cargo submission is unchanged.
- The protected cookie adapter now recognizes reviewed new-building, upgrade, recruitment, layout, resource/academy/temple assignment, donation, fixed wine, study, workshop, miracle and shrine forms. Exact forms use the original caller, fresh account/city context and one bounded POST, with no relogin or automatic retry. Tavern reads preserve their original absent request-token field. Other state-changing POSTs still use their existing session path unless explicitly covered. Source/payload parity does not establish live cookie-session compatibility; remaining forms require individual audit, not a generic mutation proxy.
- The custom reviewed policy guards and journal in planRoutes cannot simply be removed without losing allocation caps, idempotence and uncertain-result handling. Further extraction is possible, but preserve the existing upstream cargo form and the currently verified shipment.
- Native preview projections are stricter than interactive menus by design. Reject stale/missing/ambiguous state rather than guess, and retain original game semantics.
- Previous waiting audit compared the stable-only import for its AST inventory; this audit uses the actual merged CLI/IPC baseline.

## Exact source definition inventory

Definitions changed/added/removed relative to the merged upstream baseline. This is an exhaustive machine-generated source inventory, not a claim of runtime acceptance.

### `config.py`
- Imports, constants, formatting or top-level registration only.

### `function/activateMiracle.py`
- Changed: `obtainMiraclesAvailable`.

### `function/attackBarbarians.py`
- Changed: `do_it`, `load_troops`, `loot`.
- Added: `_native_attack_city`, `_native_attack_inventory`, `_native_attack_plan`, `native_attack`, `native_attack_inventory`, `prepare_native_attack`, `preview_native_attack`.

### `function/autoBarbarians.py`
- Changed: `do_attack`, `loot`.
- Added: `_native_grind_plan`, `native_grind`, `prepare_native_grind`, `preview_native_grind`.

### `function/autoPirate.py`
- Changed: `do_pirate_missions`, `prepare_autoPirate`.

### `function/buyResources.py`
- Changed: `buy`, `chooseResource`, `do_it`.
- Added: `select_market_resource`.

### `function/constructBuilding.py`
- Changed: `constructBuilding`.
- Added: `_building_ground`, `_native_build_options`, `_native_build_plan`, `_submit_building`, `native_build`, `native_build_options`, `prepare_native_build`, `preview_native_build`.

### `function/constructionList.py`
- Changed: `do_it`, `expandBuilding`, `getResourcesNeeded`.
- Added: `_construction_supply`, `_run_supplied_construction`, `prepare_constructionList`, `preview_native_construction`.

### `function/distributeResources.py`
- Changed: `do_it`, `prepare_distributeResources`.
- Added: `preview_distribution`, `reviewed_distribution_routes`.

### `function/donate.py`
- Changed: `donate`.
- Added: `_submit_donation`, `execute_native_donation`, `prepare_donate`, `preview_native_donation`.

### `function/dumpWorld.py`
- Changed: `do_dumpWorld`, `do_it`.

### `function/fillCityWarehouse.py`
New local module.
- Added: `FillPreviewError.__init__`, `_WarehousePolicy.__init__`, `_WarehousePolicy._has_space`, `_WarehousePolicy._observe`, `_WarehousePolicy.after_send`, `_WarehousePolicy.before_send`, `_WarehousePolicy.before_wait`, `_WarehousePolicy.limit`, `_amount`, `_city`, `_free_space`, `_owned`, `_target`, `fill`, `incoming_amount`, `prepare_fill`, `preview_fill`.

### `function/loginDaily.py`
- Added: `preview_daily_rewards`.

### `function/modifyAcademyWorkers.py`
New local module.
- Added: `execute`, `prepare`.

### `function/modifyProduction.py`
- Changed: `modifyAcademyWorkers`, `modifyProduction`, `modifyTempleWorkers`.
- Added: `_read_worker_slider`, `_submit_worker_assignment`, `execute_native_workers`, `native_modify_production`, `prepare_modify_production`, `prepare_native_workers`, `preview_native_workers`.

### `function/modifyTempleWorkers.py`
New local module.
- Added: `execute`, `prepare`.

### `function/nativeMarket.py`
New local module.
- Added: `_amount`, `_market_city`, `_name`, `market_snapshot`, `prepare_buyResources`, `prepare_sellResources`, `preview_native_market`.

### `function/reorganizeCityBuildings.py`
- Changed: `reorganizeCityBuildings`.
- Added: `_open_layout_dialog`, `_review_layout`, `_submit_layout`, `native_layout`, `prepare_native_layout`, `preview_native_layout`.
- Native preview exposes existing current/template/projected slot observations; ordered moves, fingerprint and original write form are unchanged. The harness validates the projection independently.

### `function/research.py`
- Changed: `do_it`, `prepare_research`, `study`.
- Added: `native_study_choices`, `reviewed_study`.

### `function/resourceTransportManager.py`
- Changed: `do_it`, `do_it_distribute`, `do_it_unified`, `prepare_resourceTransportManager`.

### `function/searchForIslandSpaces.py`
- Changed: `islandIdFromCoords`.

### `function/sellResources.py`
- Changed: `do_it`, `do_it1`, `do_it2`.

### `function/sendResources.py`
- Changed: `do_it`, `prepare_sendResources`.
- Added: `_TransportIdentity.__init__`, `_TransportIdentity.handle_starttag`, `_destination_id`, `_eligible_destinations`, `_transport_timing`, `_verify_recipient`, `execute_prepared_shipments`, `native_island_destinations`, `preview_native_shipments`.

### `function/stationArmy.py`
- Changed: `getArmyAvailable`, `sendArmy`.
- Added: `_deployment_view`, `_station_batch`, `_station_plan`, `native_station`, `prepare_native_station`, `preview_native_station`.

### `function/tavernManager.py`
- Changed: `TavernManager._apply_level`, `TavernManager._get_tavern_data`, `do_tavernManager`, `prepare_tavernManager`.
- Added: `_fixed_row`, `_review_fixed_servings`, `_run_fixed_servings`, `native_serving_options`.

### `function/testDiscordBot.py`
- Added: `native_test`, `prepare_native_test`.

### `function/testTelegramBot.py`
- Added: `native_test`, `prepare_native_test`.

### `function/trainArmy.py`
- Changed: `do_trainArmy`, `train`.
- Added: `_reviewed_training_round`, `_run_reviewed_training`, `_validate_reviewed_training`, `available_trainable_units`, `prepare_trainArmy`.

### `function/vacationMode.py`
- Changed: `activateVacationMode`.
- Added: `native_vacation`, `prepare_native_vacation`, `preview_native_vacation`.

### `helpers/apiComm.py`
- Changed: `getNewBlackBoxToken`.

### `helpers/botComm.py`
- Added: `_native_notification_destination`, `native_notification_ready`, `native_notification_test`.

### `helpers/decorators.py`
- Changed: `task`.

### `helpers/fillProgress.py`
New local module.
- Added: `mark`, `snapshot`.

### `helpers/fixedTransferJournal.py`
New local module.
- Added: `FixedTransferJournal.__init__`, `FixedTransferJournal._db`, `FixedTransferJournal._pending`, `FixedTransferJournal._transition`, `FixedTransferJournal._verify`, `FixedTransferJournal.confirmed`, `FixedTransferJournal.rejected`, `FixedTransferJournal.remaining`, `FixedTransferJournal.reserve`, `_verified_uuid`, `canonical_transfer`.

### `helpers/fleetAdvisor.py`
New local module.
- Added: `advisor_data`.

### `helpers/ipc.py`
- Changed: `IPCServer.__init__`, `IPCServer._list_cities`, `IPCServer._start_task`, `IPCServer.handle_request`, `_run_ipc_task`, `get_ipc_file_path`, `get_ipc_lock_path`.
- Added: `IPCServer._attack_units_existing`, `IPCServer._build_options_existing`, `IPCServer._existing_session`, `IPCServer._list_academies_existing`, `IPCServer._list_buildings_existing`, `IPCServer._list_existing_sessions`, `IPCServer._list_existing_tasks`, `IPCServer._list_miracles_existing`, `IPCServer._list_pirate_fortresses_existing`, `IPCServer._list_taverns_existing`, `IPCServer._list_trainables_existing`, `IPCServer._list_workshop_upgrades_existing`, `IPCServer._market_quotes_existing`, `IPCServer._military_overview_existing`, `IPCServer._preview_attack_existing`, `IPCServer._preview_build_existing`, `IPCServer._preview_construction_existing`, `IPCServer._preview_donation_existing`, `IPCServer._preview_grind_existing`, `IPCServer._preview_layout_existing`, `IPCServer._preview_station_existing`, `IPCServer._preview_vacation_existing`, `IPCServer._preview_workers_existing`, `IPCServer._ship_movements_existing`, `IPCServer._shrine_status_existing`, `IPCServer._stop_existing_task`, `IPCServer._task_entry`, `IPCServer._task_preflight_existing`, `IPCServer._validate_session_existing`, `IPCServer._warehouse_snapshots_existing`, `_existing_city_id`, `start_dedicated_ipc_server`.

### `helpers/nativeAdminStatus.py`
New local module.
- Added: `administrative_status`.

### `helpers/nativeChallengePolicy.py`
New local module.
- Added: `configure`, `status`, `stop_at_challenge`.

### `helpers/nativeExtensions.py`
New local module.
- Added: `_approved_directory`, `_bounded_read`, `_inventory`, `_private`, `_registration`, `set_registration`, `status`.

### `helpers/nativeNotificationSettings.py`
New local module.
- Added: `_aad`, `_apply`, `_decode`, `_encode`, `_identity`, `_provider_accepts`, `_prune`, `_save_global`, `begin`, `complete`.

### `helpers/nativePolicyReview.py`
New local module.
- Added: `preview_recurring`.

### `helpers/nativeProxyProfiles.py`
New local module.
- Added: `_approved_path`, `_busy`, `_check_connectivity`, `_inventory`, `_private`, `_scope`, `_snapshot`, `configure`, `status`.

### `helpers/nativeReadForms.py`
New local module.
- Added: `_id`, `_position`, `validate_params`, `validate_url`.

### `helpers/nativeWorldReports.py`
New local module.
- Added: `_directory`, `_files`, `_integer`, `_metadata`, `_private_directory`, `_read`, `ensure_capacity`, `list_reports`, `project_world`, `read_report`, `save_report`.

### `helpers/pedirInfo.py`
- Changed: `read`.

### `helpers/planRoutes.py`
- Changed: `executeRoutes`, `sendGoods`, `waitForArrival`.
- Added: `transport_feedback`.

### `helpers/serverIdentity.py`
New local module.
- Added: `_OwnerHeader.__init__`, `_OwnerHeader.handle_data`, `_OwnerHeader.handle_endtag`, `_OwnerHeader.handle_starttag`, `_name`, `attest_player_from_world_html`.

### `helpers/sessionStorage.py`
- Changed: `write_json_file`.

### `web/session.py`
- Changed: `Session.__ask_password_if_needed`, `Session.__load_new_blackbox_token`, `Session.__login`, `Session.from_saved`, `Session.get`, `Session.logout`, `Session.post`.
- Added: `Session._daedalus_cookie_advisor_post`, `Session._daedalus_cookie_only_get`, `Session._daedalus_cookie_queue_post`, `Session._daedalus_cookie_read_ajax`, `Session._daedalus_reviewed_transport_post`, `_can_request_manual_auth`.

## Regression protection

The test fixture records exact source hashes of preserved upstream queue, parser and calculation helpers extracted from the merged baseline, independent of Git access in CI. New parity tests compare the original CLI and reviewed adapter request forms. Any future intentional upstream update requires reviewing and refreshing the guard.

Live acceptance remains separate: the first 81,500-wood shipment was previously observed; later fleet cycles and unrelated game operations remain unverified.

Workshop cookie-only requests stop on uncertain responses or when the next upgrade queue cannot be observed; the original CLI path retains its behavior. These tests use synthetic original request forms only, not game submissions.


### Reviewed production compensation
The production executor continues to use the shared upstream worker assignment form and wait helper. The cookie-only session adapter emits a typed local refusal only for pre-POST identity, city-context or token preflight failures. This proves the reviewed write was not submitted, unlike an HTTP response, timeout or unchanged slider. The production journal allows a bounded compensation stage only following a verified refusal and fresh exact city readback; a complete compensation requires a confirmed restore receipt. No workerPlan server-rejection code is inferred from transport feedback. Synthetic rejection, changed-readback, incomplete-restoration and ambiguity cases are covered in `tests/test_production_workforce.py`. Real game response semantics remain a separate acceptance gate.


### Final protected cookie boundary audit

The existing shared upstream station sender and reviewed empty-market listing
executor supply the only new mutation forms. Exact form validators and original
upstream submitters are regression tested through the actual protected Session;
no second game algorithm or arbitrary request proxy is added. Previously
unrecognized POST forms now fail before the legacy session pipeline. Exact
original town hall, city, building reference, economic research, and map
quadrant reads retain bounded same-world transport. Existing GET reads with
the shared token placeholder obtain a fresh verified token; GET actions are
not allowed to bypass the POST boundary. Protected shrine favor reads no
longer disguise malformed responses as zero. Optional free speedup is
skipped only on cookie-only workers; the original normal construction wait
and ordinary CLI behavior are retained and tested. Unsupported legacy
mission, reward, trade, experiment, recurring donation and vacation writes
are explicitly gated; see BETA-OPERATION-SCOPE.md. Live response evidence is
required before enabling those variants.

### Distribution preview consistency (v0.1.2 regression)

A read-only producer-wine preview on a live six-city account returned five
routes but failed the existing strict stock consistency validator: repeated
source-city reads saw ongoing production. The distribution preview now reuses
one request-scoped set of original upstream GET observations, computes the
allocation once, and discards the cache before launch. It retains the original
upstream allocation, stock/recipient checks and exact reviewed-route approval.
Optional timing is skipped near the preview deadline; the UI has an explicit
preview timeout. No shipment or game mutation was performed during diagnosis.

The follow-up audit identified the same repeated-stock comparison in direct
shipments and repeated destination-space comparison in construction supply.
Warehouse fill, recurring transport, multi-city military deployment and
multi-city worker reviews also repeat city or global fleet reads. All eight
review entry points now share a request-local read observation helper. It
caches only original root, owned-city and merchant-fleet GET forms, bounds
review time, permits only already audited read AJAX forms, rejects mutation
requests, and discards observations when a review returns. Nested review
calls reuse that scope; each new call obtains fresh observations. The
existing game allocation functions and strict controller validators are
unchanged. No cache participates in execution, waits, receipt checks or
compensation. Separate review/launch drift may still intentionally require
a fresh confirmation; never silently alter approved cargo.

Regression coverage includes a producing origin shared by five recipients,
multiple fixed routes with changing stock/fleet observations, construction
material supply with changing target storage and donor stocks, and isolated
review lifetimes with explicit mutation refusal. The other single-city
review paths (market, donation, layout, construction without supply and
vacation) were inspected for repeated stock-equality comparisons; no
equivalent comparison was identified. Unsupported experimental tasks and
real game effects remain outside this offline certification.

### Account-wide shared settings in web automations

When more than one enabled account belongs to the current working scope,
account-wide workflows expose "All selected accounts" in the account
selector. Resource distribution resolves all owned cities separately for
each account, never sharing numeric city IDs across worlds. Tavern
management, miracles, shrine activation, owned-island monitoring, world
reports and alerts use the same shared-settings concept; fixed tavern
servings are derived from each account's actual available options. Operations
requiring a specific source, destination, building or unit retain their
single-account editor. Unsupported protected-worker paths are not enabled
by this scope control. Independent reviews use existing strict validation,
the existing reviewed-batch check and existing account-bound launch tickets.
No task starts until every selected account has a valid preview and explicit
approval. Scope/settings changes invalidate approval, and unknown receipts
halt the remaining launches without replay or rollback.

### Reviewed distribution launch feasibility and batch receipts

Live read-only Ais observations produced two valid eight-route previews with
different allocations within six seconds; the earlier cargo still fit the
later source stock and destination space. The prior launch-side equality
requirement could therefore reject a valid reviewed operation. The reviewed
distribution prepare hook and child now validate the original fixed routes
using fresh owned-city observations and upstream shipment validation,
including selected city membership, producer eligibility, aggregate stock,
the original wine reserve and aggregate destination space. They never
recompute or enlarge the approved cargo. The existing upstream route
executor and per-chunk reads/waits remain unchanged. Genuine infeasibility
stops the operation; no execution is inferred from a process-start receipt.

The shared reviewed-batch client checks the existing account-scoped durable
activity API once after a failed or mismatched launch response. Only an exact
matching started or rejected receipt resolves uncertainty. A definitive
rejection is shown separately and independent approved accounts may continue;
an unknown outcome still stops further dispatch. No launch is retried.

### Warehouse transport conflict preflight

Warehouse filling already excludes overlapping managed transport jobs to
preserve its fixed-cargo journal and incoming-space accounting. Apply the
same controller predicate before review and before dispatch. Report the
typed transport_conflict prerequisite (including a deterministic HTTP 409
when a conflict appears after review) rather than suggesting an uncertain
launch. Do not interrupt, replay or automatically stop existing transport
jobs. Zero currently free vessels remains compatible with a reviewed
warehouse transfer when the account otherwise meets the prerequisites.

### Production preview observation diagnostics (2026-12-06)

Live capacity observations can be valid while both current allocations are unknown. The priority planner already refuses to calculate a donor release from that state. The existing refusal now has a typed exception and one fixed IPC error code, without raw exception strings or game responses. The API/client preserve that specific reason. This changes only the failure projection, not upstream request forms, production calculations, waiting, assignments, or reconciliation. No alternative slider key or current count is guessed. Actual extraction of current counts from the live game remains an acceptance blocker; a source-backed field observation is required before changing the parser.

### Workforce initial allocation and construction reference compatibility (2026-12-06)

The deployed workforce inventory showed unknown current allocations despite known normal/extra capacity. The shared existing slider reader now recognizes an explicitly reported `ini_value` as well as the previous `value` projection. Public Ikariam client integration source provides an independent example of `js_TempleSlider.slider.ini_value` (https://greasyfork.org/en/scripts/459367-valkazaar-ikariam-developer-tools-v0-5-0/code); the resource slider's live field still requires acceptance. The reader accepts bounded integral counts or ASCII decimal integer strings, rejects conflicting/malformed fields and retains the capacity bound. No mutation form, donor/reconciliation policy or wait helper changes.

The existing construction reference reader has narrow correctness repairs: normalize a missing/trailing link separator before adding the existing query fields; require complete ordered level and resource columns for noninteractive cost estimation; support complete English and abbreviated Cyrillic duration tokens without accepting partial or duplicate units; compute the existing CDN icon digest from all response chunks with bounded size and timeout, and reject unknown icons. No alternate game transport or cost formula. Synthetic canonical read-form tests exercise both separators and complete localized durations. The exact deployed construction failure still needs live read-only acceptance.

### Read-only tavern observation extension
The existing IPC tavern inventory optionally projects already parsed city wine spendings, bounded press level and owned-city resource metadata. No new game request or alert execution is introduced. The desktop shows a separately labeled alert-model duration and possible producing-city observation, not a verified donor or shipment. Older controllers may omit these inputs.
