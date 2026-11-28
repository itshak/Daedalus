# Beta operation scope — 0.1.x

This is a source-backed option inventory, not a live support certification. Registry fields below are upstream task contracts, including hidden derived fields; they are not all editable or directly accepted as a raw launch payload. All 49 operations retain partial coverage or a protected-local boundary. Experimental legacy submission paths are not certified for cookie-only sessions. Do not assume a launch receipt establishes success or retry an uncertain outcome.

The reviewed desktop and web forms expose bounded selections; the upstream engine remains authoritative. Exact protected request parity is documented in [engine audit](UPSTREAM-ENGINE-PARITY.md), and generated contract drift is tested in `tests/test_cross_platform_parity.py`. Owner acceptance is [issue #60](https://github.com/itshak/Daedalus/issues/60).

| Operation | Registry fields / native controls | Beta scope and limits |
| --- | --- | --- |
| `activateMiracle` | `wonder`, `iterations` (derived), `island` (derived) | Reviewed wonder and iteration selection; bounded protected temple activation. Real cooldown and effect pending. |
| `activateShrine` | `godids`, `mode` (derived), `times` (derived), `selected_gods` (derived), `wait_time` (derived) | Reviewed god selection, mode and repetition; protected favor donation; fresh read token and malformed-favor refusal; actual activation and favor semantics remain owner checks. |
| `alertAttacks` | `minutes` | Polling interval; requires configured notifications; delivery not live-accepted. |
| `alertLowWine` | `hours`, `auto_transfer`, `transfer_amount` | Threshold and optional transfer; transfer effect and long-running notification acceptance pending. |
| `attackBarbarians` | `city_id`, `target_city_id`, `waves`, `expected` (derived) | Reviewed city and target, bounded ordered waves; mission submission is unavailable on protected cookie workers; ordinary upstream session only. |
| `autoBarbarians` | `city_id`, `target_city_id`, `send_notifications`, `expected` (derived) | Reviewed target and upstream preset; mission submission unavailable on protected cookie workers; ordinary upstream session only. |
| `autoPirate` | `pirateCount`, `pirateSchedule` (derived), `pirateMissionChoice` (derived), `pirateMissionDayChoice` (derived), `pirateMissionNightChoice` (derived), `dayStart` (derived), `dayEnd` (derived), `nightStart` (derived), `nightEnd` (derived), `autoConvert` (derived), `convertPerMission` (derived), `maxRandomWaitingTime` (derived), `piracyCities` (derived), `manual_challenge` (derived) | Mission/day-night schedule and human-stop challenge policy; no automatic challenge solver; mission/conversion paths unavailable on protected cookie workers; ordinary upstream session only. |
| `buyResources` | `city`, `offers` (derived), `amount_to_buy` (derived), `reviewed_market` (derived) | Reviewed offer/quantity and live quote check; purchase submission unavailable on protected cookie workers; no reliable matching transport receipt. |
| `checkForUpdate` | Existing view / no settings | Read-only fixed project release catalog; no updater. |
| `consolidateResources` | `limits`, `sourceCityIds`, `destinationCityId`, `intervalInHours`, `shipType` | Owned sources and target, retain limits, interval and fleet selection; no automatic restoration of ambiguous effects. |
| `constructBuilding` | `city_id`, `position`, `building_id` (derived), `expected` (derived) | Owned eligible slot and building choice; protected original build submission; actual cost and building effect pending. |
| `constructionList` | `city_id`, `city_name`, `buildings`, `shipments`, `expand_overall`, `wait_resources`, `construction_queue`, `total_time`, `supply_review` | Owned city, targets and optional supply; build-only/supply-only/both; exact upgrade adapter; full multi-route ETA not certified; optional free speedup skipped on protected workers, which use the normal upstream wait. |
| `decaptchaConf` | Existing view / no settings | Human challenge policy only; automated solver configuration excluded. |
| `developer` | Existing view / no settings | Redacted diagnostics; no raw session/cookie dump. |
| `distributeResources` | `resource`, `mode`, `cities_ids`, `useFreighters`, `routes`, `reviewed_routes` (derived) | Reviewed distribution modes and allocations; no authoritative delivery guarantee or automatic replay. |
| `donate` | `city_id`, `project`, `amount`, `expected_island` (derived), `expected_level` (derived), `expected_donated` (derived), `expected_required` (derived) | Owned island resource/luxury project and amount; protected original donation submission; effect pending. |
| `donationBot` | `cities_dict`, `waiting_time`, `donate_method`, `cities_ids` (derived) | Reviewed policy by city, method and interval; recurring donation unavailable on protected workers because inventory fallback can count unobserved effects. |
| `dumpWorld` | `waiting_time`, `coords`, `radius` (derived), `shallow`, `non_empty_islands`, `show_progress` (derived), `managed_report_id` (derived) | Bounded area and aggregate report only; raw player data excluded; live scan completion pending. |
| `fillCityWarehouse` | `destination_city`, `resource`, `useFreighters`, `reviewed_sources` (derived) | One owned destination and resource; shared upstream cargo and fleet wait; checkpointed remaining cargo may restore after a verified reconnect (up to 40 reviewed sources); uncertain or legacy loads require review. |
| `getStatus` | Existing view / no settings | Managed account and task status, not raw process inspection. |
| `importExportCookie` | Existing view / no settings | Protected local handoff only; no web raw cookie import/export. |
| `killTasks` | Existing view / no settings | Managed task stop only; no arbitrary PID or kill-all. |
| `loadCustomModule` | Existing view / no settings | Host-approved hash-bound extension registration only; no remote code upload or execution. |
| `loginDaily` | `wine_city`, `wood_city`, `luxury_city`, `favour_tasks`, `collect_ambrosia` | Reviewed reward destinations, favor tasks and optional ambrosia collection; collection/claim paths unavailable on protected cookie workers because legacy retries cannot establish effect. |
| `logs` | Existing view / no settings | Bounded sanitized activity and receipts only; raw engine logs host-local. |
| `modifyAcademyWorkers` | `city_id`, `percentage`, `expected` (derived), `additional_city_ids` | Verified academies and percentage across selected owned cities; protected assignment; effect pending. |
| `modifyProduction` | `city_id`, `percentage`, `project`, `overcharge`, `expected` (derived), `additional_city_ids` | Verified forest, luxury or both projects, percentage and overcharge; protected assignment; effect pending. |
| `modifyTempleWorkers` | `city_id`, `percentage`, `expected` (derived), `additional_city_ids` | Verified temples and percentage across selected owned cities; protected assignment; effect pending. |
| `proxyConf` | Existing view / no settings | Host-approved network profiles only; arbitrary endpoint or credentials excluded. |
| `reorganizeCityBuildings` | `city_id`, `template_city_id`, `expected` (derived) | Owned template and target city only; protected layout submission; effect pending. |
| `research` | `cities_ids`, `qty` (derived), `mode` (derived), `experiments` (derived), `automatic` (derived), `cities` (derived), `info` (derived), `study_choice` (derived) | Study selection has protected request parity; repeated academy experiments unavailable on protected cookie workers until a reliable completion receipt is available. |
| `resourceTransportManager` | `mode`, `origin_cities`, `destination_city`, `island` (derived), `interval_hours`, `resource_config`, `useFreighters`, `send_mode`, `notify`, `origin_city`, `destination_cities`, `info` (derived), `telegram_enabled` (derived), `notify_on_start` (derived), `recipient` (derived) | Reviewed recurring owned/external allocations; no generic replay or automatic restoration of unobservable transfers. |
| `searchForIslandSpaces` | `time`, `islandList`, `fights` | Reviewed coordinates or owned islands, notification checks; live monitor acceptance pending. |
| `sellResources` | `mode`, `amount_to_sell` (derived), `offers` (derived), `resource_type` (derived), `city_to_buy_from` (derived), `price` (derived), `sell_market_capacity` (derived), `city` (derived), `reviewed_market` (derived) | Reviewed existing buyers or offer creation, stock/price constraints; protected single empty-market listing with original five-slot form and quantity readback; selling to buyers unavailable on protected workers without attributable transport receipts. |
| `sendResources` | `routes`, `useFreighters`, `transfer_id` | Reviewed routes and fleet choice, bounded external lookup; only confirmed owned fixed cargo is eligible for automatic missing-work recovery. |
| `shipMovements` | Existing view / no settings | Account-scoped read-only movement inventory; actual values pending owner comparison. |
| `show_proxy` | Existing view / no settings | Read-only approved profile status; no credentials. |
| `stationArmy` | `city_id`, `destination_city_id`, `ground`, `expected` (derived), `all_origins`, `both` | Reviewed owned origin/destination, all ground/fleet or both; protected exact upstream deployment form, verified source context and single attempt per distinct reviewed route; actual movement acceptance remains unverified. |
| `tavernManager` | `run_hours` (derived), `cities_ids`, `cities` (derived), `notification_mode` (derived), `check_now` (derived), `fixed_servings` (derived) | Equilibrium or fixed serving mode; bounded run duration and verified cities; fixed wine setter protected; recurring result pending. |
| `testDiscordBot` | Existing view / no settings | One fixed message, protected configured provider; delivery pending. |
| `testTelegramBot` | Existing view / no settings | One fixed message, protected configured provider; delivery pending. |
| `trainArmy` | `city`, `tranings` (derived), `trainTroops` (derived), `replicate` (derived), `countRepeat` (derived), `cityTrainings` (derived), `units` (derived), `reviewed_jobs` (derived) | Reviewed owned city, unit/fleet inventory, ordered rounds and repeats; protected recruitment; actual queue and resource effects pending. |
| `update` | Existing view / no settings | Reviewed release instructions only; no automatic engine update. |
| `updateDiscordData` | Existing view / no settings | Write-only encrypted worker-global default; legacy overrides require local reconciliation. |
| `updateTelegramData` | Existing view / no settings | Write-only encrypted worker-global default; legacy overrides require local reconciliation. |
| `UpgradeUnits` | `jobs` | One owned workshop, bounded offensive/defensive upgrades; protected write and stop on unobserved queue; actual completion pending. |
| `vacationMode` | `city_id`, `expected` (derived) | Explicit review and existing stop/recovery safeguards; activation unavailable on protected cookie workers until intentional expiry can be distinguished from unknown outcome. |
| `viewArmy` | Existing view / no settings | Read-only troop/fleet inventory; physical owner comparison pending. |
| `webServer` | `port`, `local_network_ip` | Daedalus gateway instead of raw IkaBot service; arbitrary port/network listener excluded. |

## Protected cookie transport boundary

Verified cookie-only workers never fall into legacy password login or request
retry code for unknown POSTs. Read-only operations use bounded same-world
GET or exact audited AJAX POST. The source-derived additions preserve the
original town-hall, city navigation, construction reference, economic research,
and four world-map quadrant read forms. Action-bearing GETs are refused;
placeholder tokens in existing GET reads are refreshed from a verified account
page. This does not expose a generic proxy.

New safe submission coverage: `stationArmy` uses its original deployment
form (including zero-unit slots and paired upkeep fields) with exact reviewed
source city, fresh token, TLS and no retry. The upstream plan still checks
owned origin/destination, available units and shared transport capacity.
A submitted form is not proof of a completed movement. `sellResources`
supports only the existing reviewed **empty-market** listing branch: one
nonzero resource slot, all five original trade types/prices, fresh empty-market
and capacity checks and observed listing quantity. The ordinary interactive
CLI retains its existing behavior. Optional free construction speedup is
skipped for protected workers; the original normal construction wait is used.

| Unavailable protected task/option | Why not enable a speculative adapter? |
| --- | --- |
| buyResources; sellResources/sell_to_offers | Legacy quote loops decrement remaining cargo after unobserved submission; no uniquely attributable market transport receipt. |
| loginDaily | Daily/cinema/fountain/favor claims combine legacy forms, optional paid effects and broad retry after unknown outcome. |
| attackBarbarians, autoBarbarians, autoPirate | Mission/conversion paths need independently observed effects and no replay; human challenge remains mandatory. |
| vacationMode | Activation intentionally invalidates normal world session; response/expiry cannot establish a verified outcome yet. |
| donationBot | Legacy recurring inventory/wood fallback estimates donated amount without a verified debit and catches failures to continue. |
| research experiments (fixed or recurring) | A study selection is supported; experiment completion and resource debit are not sufficiently observed. |
| optional free construction speedup | The original zero-cost check is retained for ordinary upstream sessions, but protected activation lacks an observed result. Normal wait is supported. |

The seven wholly unsupported tasks return a typed readiness refusal before
dispatch reservation or process launch. Market and research variants are
rejected in original task preparation; their supported variants remain usable.
Read-only previews are not claims of executable support. All restrictions are
specific to protected cookie sessions; the original ordinary upstream CLI
paths remain unchanged. Future support requires actual authoritative response
fixtures and exact upstream request/receipt regression coverage. Do not
treat these limitations as live test passes or generic operation parity.
