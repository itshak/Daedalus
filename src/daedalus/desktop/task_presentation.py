"""Reviewed UI presentation metadata for public IkaBot background tasks.

This is a display-only adapter. Actual task names, availability, allowed
parameter keys, and execution remain defined by the backend/engine. In
particular, adapters never generate game city identifiers or send requests.
Only explicitly source-documented primitive fields may refine an AST "json"
type into a native control; unknown required structures block desktop launch.
The reference engine source retains upstream MIT attribution in engine/.
"""

from __future__ import annotations

from typing import Any

TASK_DESCRIPTIONS: dict[str, str] = {
    "activateMiracle": "Activate a configured miracle; requires a reviewed island and wonder.",
    "activateShrine": "Run the configured shrine schedule with explicit approval.",
    "alertAttacks": "Get notified about incoming attacks at a chosen polling interval.",
    "alertLowWine": "Alert before city wine supplies run out, with optional transfers.",
    "vacationMode": "Activate vacation mode after stopping jobs and disabling recovery.",
    "attackBarbarians": "Execute an independently prepared barbarian attack plan.",
    "autoBarbarians": "Run the upstream automatic attack preset on a selected island.",
    "autoPirate": "Run a configured piracy schedule or mission; stop for human attention at a game challenge.",
    "buyResources": "Make market purchases using a reviewed offer and amount.",
    "consolidateResources": "Consolidate known resources to a target city.",
    "stationArmy": "Move all available ground units, fleet, or both, from one or all owned source cities.",
    "constructBuilding": "Build a new building in an eligible empty slot.",
    "constructionList": "Run a prepared city construction plan; building queues require engine data.",
    "distributeResources": "Distribute resources using a selected supported policy.",
    "reorganizeCityBuildings": "Copy the layout of an owned template city to another owned city.",
    "modifyProduction": "Set workers for forest, luxury-resource projects or both in selected owned cities.",
    "modifyAcademyWorkers": "Set scientists in selected owned cities with verified academies.",
    "modifyTempleWorkers": "Set priests in selected owned cities with verified temples.",
    "donate": "Make one reviewed wood donation to an owned city’s island project.",
    "donationBot": "Coordinate supported island donations across configured cities.",
    "dumpWorld": "Scan a reviewed map area. Completed aggregate CSV reports are available in Settings.",
    "loginDaily": "Perform the supported daily collection routine.",
    "research": "Choose an available study or run verified academy experiments.",
    "testTelegramBot": "Send one fixed test message to the configured Telegram bot and chat. Credentials are shared by the login; no credentials are shown.",
    "testDiscordBot": "Send one fixed test message to the configured Discord webhook. Credentials are shared by the login; no credentials are shown.",
    "resourceTransportManager": "Manage validated resource transport routes and intervals.",
    "searchForIslandSpaces": "Monitor island availability using a reviewed search configuration.",
    "sellResources": "Offer resources for sale using validated market criteria.",
    "fillCityWarehouse": "Fill a chosen owned city with one resource from all other or explicitly selected source cities, up to available storage.",
    "sendResources": "Send resources along prepared, approved routes.",
    "tavernManager": "Balance tavern wine consumption in all cities, or a selected subset.",
    "trainArmy": "Review recruitment rounds and repetitions across selected owned cities.",
    "UpgradeUnits": "Upgrade military units using a prepared plan.",
    "webServer": "Run the engine web service only with an explicitly reviewed configuration.",
}

# Explicitly documented by public IkaBot's @task function signatures:
# do_tavernManager(session, run_hours, ...) doc: integer hours, 0 runs once.
# alertLowWine.do_it(session, hours, ...) doc: integer positive wine threshold.
# The engine AST cannot infer these because upstream parameters lack type
# annotations/defaults. Nothing else is presumed to be a primitive value.
REVIEWED_FIELD_CONTROLS: dict[tuple[str, str], dict[str, Any]] = {
    ("fillCityWarehouse", "destination_city"): {"type": "city_picker", "label": "Destination city"},
    ("fillCityWarehouse", "resource"): {"type": "text", "label": "Resource",
        "choices": ["wood", "wine", "marble", "crystal", "sulfur"],
        "choice_labels": ["Wood", "Wine", "Marble", "Crystal", "Sulfur"]},
    ("fillCityWarehouse", "reviewed_sources"): {"type": "hidden_derived"},
    ("fillCityWarehouse", "transfer_id"): {"type": "hidden_derived"},
    ("fillCityWarehouse", "useFreighters"): {"type": "boolean", "label": "Use freighters"},

    ("buyResources", "city"): {
        "type": "market_buy", "label": "Buy at this trading post",
        "help": "Choose live seller offers from this account's trading-post city.",
    },
    ("buyResources", "offers"): {"type": "hidden_derived"},
    ("buyResources", "amount_to_buy"): {"type": "hidden_derived"},
    ("sellResources", "mode"): {
        "type": "market_sell", "label": "Sell resources",
        "help": "Select real buyers or create an offer within current trading-post price bounds.",
    },
    ("sellResources", "amount_to_sell"): {"type": "hidden_derived"},
    ("sellResources", "offers"): {"type": "hidden_derived"},
    ("sellResources", "resource_type"): {"type": "hidden_derived"},
    ("sellResources", "city_to_buy_from"): {"type": "hidden_derived"},
    ("sellResources", "price"): {"type": "hidden_derived"},
    ("sellResources", "sell_market_capacity"): {"type": "hidden_derived"},
    ("sellResources", "city"): {"type": "hidden_derived"},
    ("trainArmy", "city"): {
        "type": "train_units", "label": "Recruit from barracks or shipyard",
        "help": "Choose a real city and actual unit types. Available resources and unit costs come from IkaBot.",
    },
    ("trainArmy", "tranings"): {"type": "hidden_derived"},
    ("trainArmy", "trainTroops"): {"type": "hidden_derived"},
    ("trainArmy", "replicate"): {"type": "hidden_derived"},
    ("trainArmy", "countRepeat"): {"type": "hidden_derived"},
    ("trainArmy", "cityTrainings"): {"type": "hidden_derived"},
    ("trainArmy", "units"): {"type": "hidden_derived"},
    ("trainArmy", "reviewed_jobs"): {"type": "hidden_derived"},
    ("UpgradeUnits", "jobs"): {
        "type": "workshop_jobs", "label": "Workshop upgrade plan",
        "help": "Choose a real city, then available unit and ship upgrades from its IkaBot workshop.",
    },
    # Source-verified compound editors. These field maps follow the actual
    # upstream prepare_* contract; options and amounts remain subject to
    # independent engine-side validation.
    ("sendResources", "routes"): {
        "type": "shipment_routes", "label": "Shipments",
        "help": "Add origin, destination and resource quantities. Find external cities by island coordinates.",
    },
    ("consolidateResources", "limits"): {
        "type": "resource_limits", "label": "Retain in source cities",
        "help": "Choose how many resources to keep in each source city; keep all means do not ship.",
    },
    ("consolidateResources", "sourceCityIds"): {
        "type": "city_list", "label": "Source cities",
        "help": "Choose the owned cities whose excess resources should be consolidated.",
    },
    ("consolidateResources", "destinationCityId"): {
        "type": "city_picker", "label": "Destination city",
        "help": "Receive excess resources in this account's city.",
    },
    ("consolidateResources", "intervalInHours"): {
        "type": "integer", "label": "Repeat every",
        "minimum": 1, "maximum": 336, "suffix": " h",
        "explicit_input": True, "help": "Full hours between consolidation checks.",
    },
    ("consolidateResources", "shipType"): {
        "type": "integer", "choices": [1, 2, 3],
        "choice_labels": ["Trade ships", "Freighters", "Both fleets"],
        "label": "Fleet type",
    },
    **{
        (task_name, "city_id"): {"type": "city_picker", "label": "City"}
        for task_name in ("modifyProduction", "modifyAcademyWorkers", "modifyTempleWorkers")
    },
    **{
        (task_name, "percentage"): {"type": "integer", "label": "Capacity percentage",
                                    "minimum": 0, "maximum": 100, "default": 100}
        for task_name in ("modifyProduction", "modifyAcademyWorkers", "modifyTempleWorkers")
    },
    **{
        (task_name, "expected"): {"type": "hidden_derived"}
        for task_name in ("modifyProduction", "modifyAcademyWorkers", "modifyTempleWorkers")
    },
    ("vacationMode", "city_id"): {"type": "city_picker", "label": "City (account identity)"},
    ("vacationMode", "expected"): {"type": "hidden_derived"},
    ("attackBarbarians", "city_id"): {"type": "city_picker", "label": "Origin city", "required": True},
    ("attackBarbarians", "target_city_id"): {"type": "city_picker", "label": "City on target island", "required": True},
    ("attackBarbarians", "waves"): {"type": "attack_waves", "label": "Attack waves", "required": True},
    ("attackBarbarians", "expected"): {"type": "hidden_derived"},
    ("autoBarbarians", "city_id"): {"type": "city_picker", "label": "Origin city", "required": True},
    ("autoBarbarians", "target_city_id"): {"type": "city_picker", "label": "City on target island", "required": True},
    ("autoBarbarians", "send_notifications"): {"type": "boolean", "label": "Send notifications", "default": False},
    ("autoBarbarians", "expected"): {"type": "hidden_derived"},
    ("stationArmy", "city_id"): {"type": "city_picker", "label": "Origin city"},
    ("stationArmy", "destination_city_id"): {"type": "city_picker", "label": "Destination city"},
    ("stationArmy", "ground"): {"type": "boolean", "label": "Move ground troops (unchecked: fleet)", "default": True},
    ("stationArmy", "all_origins"): {"type": "boolean", "label": "Include all other owned cities", "default": False},
    ("stationArmy", "both"): {"type": "boolean", "label": "Move both ground troops and fleet", "default": False},
    ("stationArmy", "expected"): {"type": "hidden_derived"},
    ("constructBuilding", "city_id"): {"type": "city_picker", "label": "Construction city"},
    ("constructBuilding", "position"): {"type": "build_choice", "label": "Available building"},
    ("constructBuilding", "building_id"): {"type": "hidden_derived"},
    ("constructBuilding", "expected"): {"type": "hidden_derived"},
    ("reorganizeCityBuildings", "city_id"): {"type": "city_picker", "label": "Target city"},
    ("reorganizeCityBuildings", "template_city_id"): {"type": "city_picker", "label": "Template city"},
    ("reorganizeCityBuildings", "expected"): {"type": "hidden_derived"},
    **{(task_name, "additional_city_ids"): {"type": "city_list", "label": "Additional owned cities (optional)", "required": False}
       for task_name in ("modifyProduction", "modifyAcademyWorkers", "modifyTempleWorkers")},
    ("modifyProduction", "project"): {
        "type": "text", "choices": ["resource", "tradegood", "both"],
        "choice_labels": ["Forest", "Luxury resource", "Both resource projects"], "label": "Resource production",
    },
    ("modifyProduction", "overcharge"): {
        "type": "boolean", "default": False, "label": "Use overcharge (only at 100%)",
    },
    ("donate", "city_id"): {"type": "city_picker", "label": "Donation city"},
    ("donate", "project"): {
        "type": "text", "choices": ["resource", "tradegood"],
        "choice_labels": ["Forest", "Luxury resource"], "label": "Island project",
    },
    ("donate", "amount"): {
        "type": "integer", "label": "Wood to donate", "minimum": 1,
        "maximum": 1000000000, "explicit_input": True,
    },
    ("donate", "expected_island"): {"type": "hidden_derived"},
    ("donate", "expected_level"): {"type": "hidden_derived"},
    ("donate", "expected_donated"): {"type": "hidden_derived"},
    ("donate", "expected_required"): {"type": "hidden_derived"},
    ("donationBot", "cities_dict"): {
        "type": "donation_policies", "label": "Donation by city",
        "help": "Choose each city's island project and share or amount.",
    },
    ("donationBot", "donate_method"): {
        "type": "integer", "choices": [1, 2, 3],
        "choice_labels": ["Keep storage below a percentage",
                          "Donate a percentage of production",
                          "Donate a fixed resource amount"],
        "label": "Donation policy",
    },
    ("donationBot", "waiting_time"): {
        "type": "integer", "label": "Repeat donations every",
        "minimum": 1, "maximum": 10080, "suffix": " min",
        "help": "Actual IkaBot donation polling interval.",
    },
    ("donationBot", "cities_ids"): {
        "type": "hidden_derived",
        "help": "City IDs are derived from the reviewed donation table.",
    },
    ("resourceTransportManager", "mode"): {
        "type": "text", "choices": ["consolidate", "distribute"],
        "choice_labels": ["Many source cities → One destination",
                          "One source city → Many destinations"],
        "label": "Transport strategy",
    },
    ("resourceTransportManager", "origin_cities"): {
        "type": "city_list", "label": "Sending cities",
        "help": "Select one or more of your own source cities.",
    },
    ("resourceTransportManager", "destination_city"): {
        "type": "external_destination", "label": "Receiving city",
    },
    ("resourceTransportManager", "origin_city"): {
        "type": "city_picker", "label": "Sending city",
    },
    ("resourceTransportManager", "destination_cities"): {
        "type": "city_list", "label": "Receiving cities",
        "help": "Choose the receiving cities in this account.",
    },
    ("resourceTransportManager", "resource_config"): {
        "type": "resource_config", "label": "Five resource policies",
        "help": "Use Ignore to exclude a resource, 0 for send-all in Keep mode, or a positive amount.",
    },
    ("resourceTransportManager", "send_mode"): {
        "type": "text", "choices": ["keep", "send"],
        "choice_labels": ["Keep a reserve; send any surplus", "Send these amounts"],
        "label": "Resource amount interpretation",
    },
    ("resourceTransportManager", "island"): {
        "type": "hidden_derived",
        "help": "Derived from the verified external recipient.",
    },
    ("resourceTransportManager", "interval_hours"): {
        "type": "integer", "minimum": 0, "maximum": 720,
        "label": "Repeat every", "suffix": " hours",
        "help": "0 sends only once; a positive value runs periodically.",
    },
    ("resourceTransportManager", "notify"): {
        "type": "text", "choices": ["none", "start", "all"],
        "choice_labels": ["No extra notifications", "At the start of each cycle",
                          "For every shipment"],
        "label": "Notifications",
    },
    ("resourceTransportManager", "recipient"): {"type": "hidden_derived"},
    ("resourceTransportManager", "info"): {"type": "hidden_derived"},
    ("resourceTransportManager", "telegram_enabled"): {"type": "hidden_derived"},
    ("resourceTransportManager", "notify_on_start"): {"type": "hidden_derived"},
    ("research", "study_choice"): {"type": "hidden_derived"},
    ("research", "qty"): {"type": "hidden_derived"},
    ("research", "mode"): {"type": "hidden_derived"},
    ("research", "experiments"): {"type": "hidden_derived"},
    ("research", "automatic"): {"type": "hidden_derived"},
    ("research", "cities"): {"type": "hidden_derived"},
    ("research", "info"): {"type": "hidden_derived"},
    ("tavernManager", "fixed_servings"): {"type": "hidden_derived"},
    ("tavernManager", "cities"): {"type": "hidden_derived"},
    ("activateMiracle", "wonder"): {
        "type": "miracle_temple", "label": "Actual owned wonder temple",
        "help": "Choose an actual wonder and inspect cooldowns from authenticated game data.",
    },
    ("activateMiracle", "iterations"): {"type": "hidden_derived"},
    ("activateMiracle", "island"): {
        "type": "hidden_derived",
        "help": "IkaBot finds an eligible owned temple for the chosen wonder.",
    },
    ("activateShrine", "godids"): {
        "type": "olympus_shrine", "label": "Olympus blessings",
        "help": "Real shrine, current favour balance, gods and schedule.",
    },
    ("activateShrine", "mode"): {"type": "hidden_derived"},
    ("activateShrine", "times"): {"type": "hidden_derived"},
    ("activateShrine", "selected_gods"): {"type": "hidden_derived"},
    ("activateShrine", "wait_time"): {"type": "hidden_derived"},
    ("searchForIslandSpaces", "islandList"): {
        "type": "island_list", "label": "Islands to monitor",
        "help": "Choose verified owned or external islands, or explicitly monitor all owned islands.",
    },
    ("searchForIslandSpaces", "time"): {
        "type": "integer", "minimum": 3, "maximum": 1440,
        "label": "Check every", "suffix": " min", "explicit_input": True,
    },
    ("searchForIslandSpaces", "fights"): {
        "type": "boolean", "label": "Also monitor fighting on these islands",
    },
    ("dumpWorld", "coords"): {
        "type": "map_center", "label": "Map area",
        "help": "Optionally select an area; leave disabled to scan the whole world.",
    },
    ("dumpWorld", "radius"): {
        "type": "hidden_derived", "help": "Radius is entered beside the optional map center.",
    },
    ("dumpWorld", "waiting_time"): {
        "type": "number", "label": "Delay between island requests",
        "minimum": 1.0, "maximum": 10.0, "suffix": " s",
        "help": "Avoid aggressive world requests. Default is 1.5 seconds.",
    },
    ("dumpWorld", "managed_report_id"): {"type": "hidden_derived"},
    ("dumpWorld", "show_progress"): {"type": "hidden_derived"},
    ("autoPirate", "pirateCount"): {
        "type": "piracy_missions", "label": "Piracy mission planner",
        "help": "Choose a real owned fortress, missions and schedule using verified game levels.",
    },
    ("autoPirate", "manual_challenge"): {"type": "hidden_derived"},
    ("autoPirate", "pirateSchedule"): {"type": "hidden_derived"},
    ("autoPirate", "pirateMissionChoice"): {"type": "hidden_derived"},
    ("autoPirate", "pirateMissionDayChoice"): {"type": "hidden_derived"},
    ("autoPirate", "pirateMissionNightChoice"): {"type": "hidden_derived"},
    ("autoPirate", "dayStart"): {"type": "hidden_derived"},
    ("autoPirate", "dayEnd"): {"type": "hidden_derived"},
    ("autoPirate", "nightStart"): {"type": "hidden_derived"},
    ("autoPirate", "nightEnd"): {"type": "hidden_derived"},
    ("autoPirate", "autoConvert"): {"type": "hidden_derived"},
    ("autoPirate", "convertPerMission"): {"type": "hidden_derived"},
    ("autoPirate", "maxRandomWaitingTime"): {"type": "hidden_derived"},
    ("autoPirate", "piracyCities"): {"type": "hidden_derived"},
    # Daily collection city destinations and favour keys are taken verbatim
    # from loginDaily.prepare_loginDaily and TASK_FUNCTIONS.
    ("loginDaily", "wine_city"): {
        "type": "city_picker", "label": "Daily wine reward city",
        "help": "Choose which of your actual cities receives the daily wine reward.",
    },
    ("loginDaily", "wood_city"): {
        "type": "city_picker", "label": "Cinetheatre wood reward city",
        "help": "Optional: leave skipped if you do not want the wood cinetheatre reward.",
    },
    ("loginDaily", "luxury_city"): {
        "type": "city_picker", "label": "Cinetheatre luxury reward city",
        "help": "Optional: leave skipped if you do not want the luxury cinetheatre reward.",
    },
    ("loginDaily", "favour_tasks"): {
        "type": "choices_list", "choices": ["resource", "look", "online", "complete"],
        "label": "Daily favour tasks",
        "help": "Optional tasks: collect resource favour, visit information pages, stay online or collect completed tasks.",
    },
    # These are literal upstream enums in distributeResources.py, not guesses.
    ("buyResources", "reviewed_market"): {"type": "hidden_derived"},
    ("sellResources", "reviewed_market"): {"type": "hidden_derived"},
    ("distributeResources", "reviewed_routes"): {"type": "hidden_derived"},
    ("distributeResources", "resource"): {
        "type": "text",
        "choices": ["wood", "wine", "marble", "crystal", "sulfur"],
        "label": "Resource to distribute",
        "help": "The IkaBot engine calculates actual shipment amounts at the time of dispatch.",
    },
    ("distributeResources", "mode"): {
        "type": "text",
        "choices": ["even", "producers"],
        "label": "Distribution policy",
        "help": "Even: balance amounts; Producers: ship from producers to non-producers.",
    },
    ("distributeResources", "cities_ids"): {
        "type": "city_list",
        "label": "Participating cities",
        "help": "Leave all unchecked to use every city. Choose at least two for a custom subset.",
    },
    ("tavernManager", "cities_ids"): {
        "type": "tavern_cities", "label": "Tavern management",
        "help": "Use actual wine, population and tavern statuses to choose managed cities.",
    },
    ("tavernManager", "run_hours"): {"type": "hidden_derived"},
    ("tavernManager", "notification_mode"): {"type": "hidden_derived"},
    ("research", "cities_ids"): {
        "type": "academy_research", "label": "Research and academy experiments",
        "help": "Choose actual academies; see current crystal and cooldown.",
    },
    ("alertLowWine", "hours"): {
        "type": "integer",
        "label": "Warn when wine has less than",
        "minimum": 1,
        "maximum": 720,
        "suffix": " hours",
        "explicit_input": True,
        "help": "Alert threshold in hours. Notifications must already be configured in IkaBot.",
    },
    ("alertLowWine", "auto_transfer"): {
        "label": "Transfer wine automatically if needed",
        "help": "Turn on only if this account is allowed to send wine automatically.",
    },
    ("alertLowWine", "transfer_amount"): {
        "label": "Wine to transfer",
        "minimum": 0,
        "maximum": 1_000_000,
        "help": "The amount of wine to send if automatic transfer is enabled; 0 disables transfers.",
    },
    ("tavernManager", "check_now"): {"type": "hidden_derived"},
}


# Labels and guidance are presentation-only. They never substitute values,
# allowed IDs, resource quantities, route definitions or building queues.
FIELD_GUIDANCE: dict[tuple[str, str], tuple[str, str]] = {
    ("constructionList", "city_id"): (
        "City identifier", "Choose an existing city from your reviewed construction plan; do not guess an ID."
    ),
    ("constructionList", "city_name"): (
        "City name", "Use the name paired with the city in the reviewed plan."
    ),
    ("constructionList", "buildings"): (
        "Building upgrades", "Prepared ordered building upgrades from IkaBot; supply structured plan data."
    ),
    ("constructionList", "construction_queue"): (
        "Construction queue", "Use the queue from an existing validated plan; the Mac app cannot invent steps."
    ),
    ("research", "cities_ids"): (
        "Research cities", "Optional array of existing city identifiers, from your engine configuration."
    ),
    ("research", "experiments"): (
        "Academy experiments", "Review experiment quantities and academy prerequisites in the engine plan."
    ),
    ("resourceTransportManager", "origin_cities"): (
        "Source cities", "Use only authorized source city identifiers from your existing route plan."
    ),
    ("resourceTransportManager", "destination_city"): (
        "Destination city", "Use the exact destination city in your reviewed route plan."
    ),
    ("resourceTransportManager", "interval_hours"): (
        "Transport interval", "Hours between transport checks; 0 is the engine default."
    ),
    ("sendResources", "routes"): (
        "Transport routes", "Required structured routes: source, destination, resource and quantity."
    ),
    ("alertAttacks", "minutes"): (
        "Check for attacks every", "Polling interval in minutes. Notifications must be configured in IkaBot."
    ),
    ("tavernManager", "cities_ids"): (
        "Tavern cities", "Optional array of known city identifiers; omit for engine defaults."
    ),
    ("autoPirate", "dayStart"): (
        "Day schedule begins", "Hour on the game's configured schedule; check the upstream time convention."
    ),
    ("autoPirate", "dayEnd"): (
        "Day schedule ends", "Hour on the game's configured schedule; check the upstream time convention."
    ),
    ("autoPirate", "nightStart"): (
        "Night schedule begins", "Hour on the game's configured schedule; check the upstream time convention."
    ),
    ("autoPirate", "nightEnd"): (
        "Night schedule ends", "Hour on the game's configured schedule; check the upstream time convention."
    ),
    ("consolidateResources", "intervalInHours"): (
        "Consolidation interval", "Hours between resource consolidation checks."
    ),
    ("distributeResources", "useFreighters"): (
        "Use freighters", "Use freighters only if this route and account support them."
    ),
    ("dumpWorld", "waiting_time"): (
        "Wait between queries", "Engine-provided interval; avoid aggressive map requests."
    ),
}


def present_fields(task_name: str, fields: list[dict[str, object]]) -> list[dict[str, object]]:
    """Return an enriched, side-effect-free copy of validated backend fields."""
    rendered: list[dict[str, object]] = []
    for original in fields:
        field = dict(original)
        metadata = REVIEWED_FIELD_CONTROLS.get((task_name, str(field.get("name"))), {})
        if metadata:
            field.update(metadata)
        guidance = FIELD_GUIDANCE.get((task_name, str(field.get("name"))))
        if guidance:
            field.setdefault("label", guidance[0])
            field.setdefault("help", guidance[1])
        rendered.append(field)
    if task_name == "fillCityWarehouse" and any(f.get("name") == "destination_city" for f in rendered):
        # These controls are preview-only; they are deliberately not engine
        # execution parameters. The reviewed ticket freezes exact cargo.
        rendered.extend([
            {"name": "selected_sources_only", "type": "boolean", "label": "Use selected source cities only",
             "required": False, "default": False, "help": "Off: all other owned cities. On: choose every source below."},
            {"name": "source_city_ids", "type": "city_list", "label": "Source cities", "required": False,
             "help": "Choose actual owned source cities, excluding the destination."},
        ])
        # New workers advertise these execution fields; older controllers
        # must not receive a limit they cannot enforce.
        for field in rendered:
            if field["name"] == "source_reserve":
                field.update(type="integer", label="Keep at least in each source", minimum=0,
                             maximum=2_000_000_000, default=0, omit_zero=True)
            elif field["name"] == "target_stock":
                field.update(type="integer", label="Destination stock target (optional)",
                             default=None, help="Leave blank to fill available capacity. Includes incoming cargo.")
    return rendered


def task_explanation(task_name: str) -> str:
    return TASK_DESCRIPTIONS.get(
        task_name,
        "Review the registered engine parameters. Complex tasks may require an "
        "dedicated native editor before starting.",
    )


def expert_configuration_needed(fields: list[dict[str, object]]) -> bool:
    """Flag required nested fields that cannot safely be guessed as Mac widgets."""
    return any(
        field.get("required") is True and field.get("type") == "json"
        for field in fields
    )


# Intentionally allow-listed primitive display values. Internal structured values
# may contain private game data; do not echo them into dialogs or logs.
_SUMMARY_SAFE_SCALARS = frozenset({
    "minutes", "hours", "run_hours", "auto_transfer", "transfer_amount",
    "check_now", "notification_mode", "intervalInHours", "interval_hours",
    "useFreighters", "shallow", "non_empty_islands", "show_progress",
})


def configuration_summary(config: dict[str, object]) -> str:
    """Human-readable, secret-free summary; never print arbitrary game data."""
    if set(config) == {"study_choice"}:
        from daedalus.research_choices import validate_study_choice

        try:
            choice = validate_study_choice(config["study_choice"])
            return f"Study: {choice['name']} (one-time submission; verify advisor afterward)"
        except ValueError:
            return "Invalid research advisor choice"
    if not config:
        return "Use registered defaults"
    items = []
    for key, value in list(config.items())[:32]:
        if not isinstance(key, str):
            continue
        title = key.replace("_", " ")
        if key in _SUMMARY_SAFE_SCALARS and type(value) in (bool, int, float):
            items.append(f"{title}: {value}")
        else:
            items.append(f"{title}: configured")
    return ", ".join(items)[:600]


# Only account-independent settings may be reused across account boundaries.
BATCH_TASKS = frozenset({"alertAttacks", "alertLowWine"})
