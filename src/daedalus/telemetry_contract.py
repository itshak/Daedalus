"""Strict, bounded, nonsecret task observation contract shared by journal and clients.

Receipt acceptance is distinct from engine state and observed game effects.
Unknown metrics stay null; no observation is used as execution authority.
"""
from __future__ import annotations

import math
import re
from uuid import UUID

MAX_QUANTITY = 10**14
MAX_EVENT_BYTES = 2048
ENGINE_ID = re.compile(r"[a-f0-9]{24}\Z")
OPERATION = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}\Z")
ENGINE_STATES = frozenset({"running", "stopping", "stopped", "finished", "unavailable"})
RUN_STATES = ENGINE_STATES | {"dispatching", "started", "unconfirmed", "rejected", "skipped"}
WAIT_KINDS = frozenset({"fleet", "construction", "recruitment", "resources", "cooldown"})
RESOURCE_NAMES = ("wood", "wine", "marble", "crystal", "sulfur")
DOMAIN_EVENTS = frozenset({"run_begin", "run_end", "shipment_submitted", "shipment_accepted", "shipment_rejected",
                           "construction_accepted", "construction_observed",
                           "recruitment_submitted", "recruitment_accepted",
                           "wait_enter", "wait_exit"})


def uuid4_id(value: object) -> bool:
    try:
        return isinstance(value, str) and str(UUID(value)) == value and UUID(value).version == 4
    except (ValueError, TypeError, AttributeError):
        return False


def integer(value: object, low=0, high=MAX_QUANTITY) -> bool:
    return type(value) is int and low <= value <= high


def utc_seconds(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 253402300799


def _vector(value: object) -> bool:
    return isinstance(value, list) and len(value) == 5 and all(integer(v) for v in value)


def validate_event(event: object) -> dict:
    if (not isinstance(event, dict)
            or set(event) != {"seq", "at", "mono_ms", "kind", "correlation", "data"}
            or not integer(event["seq"], 1, 2**53-1)
            or not utc_seconds(event["at"])
            or not integer(event["mono_ms"], 0, 2**53-1)
            or not isinstance(event["kind"], str) or event["kind"] not in DOMAIN_EVENTS
            or not integer(event["correlation"], 1, 2**53-1)
            or not isinstance(event["data"], dict)):
        raise ValueError("Invalid typed observation")
    kind, data = event["kind"], event["data"]
    if kind == "run_begin":
        valid = data == {}
    elif kind == "run_end":
        valid = set(data) == {"outcome"} and data["outcome"] in ("returned", "failed_or_uncertain")
    elif kind.startswith("shipment_"):
        valid = (set(data) == {"source_city_id", "destination_city_id", "resources", "ships", "freighters"}
                 and integer(data["source_city_id"], 1, 999_999_999_999)
                 and (data["destination_city_id"] is None
                      or integer(data["destination_city_id"], 1, 999_999_999_999))
                 and _vector(data["resources"]) and any(data["resources"])
                 and integer(data["ships"], 1, 10**9)
                 and type(data["freighters"]) is bool)
    elif kind.startswith("construction_"):
        valid = (set(data) == {"city_id", "position", "level"}
                 and integer(data["city_id"], 1, 999_999_999_999)
                 and integer(data["position"], 0, 100)
                 and integer(data["level"], 0, 150))
    elif kind.startswith("recruitment_"):
        valid = (set(data) == {"city_id", "troops", "units"}
                 and integer(data["city_id"], 1, 999_999_999_999)
                 and type(data["troops"]) is bool and isinstance(data["units"], list)
                 and 1 <= len(data["units"]) <= 32
                 and all(isinstance(v, list) and len(v) == 2
                         and integer(v[0], 1, 10**7) and integer(v[1], 1, 10**9)
                         for v in data["units"]))
        if valid:
            valid = len({v[0] for v in data["units"]}) == len(data["units"])
    else:
        valid = set(data) == {"reason"} and data["reason"] in tuple(WAIT_KINDS)
    if not valid:
        raise ValueError("Invalid observation payload")
    return event


def safe_configuration(operation: str, config: dict) -> dict:
    """Explicit allowlist; do not persist generic user strings or full config."""
    result = {}
    for key in ("destination_city", "city_id", "minutes", "run_hours", "waiting_time",
                "target_level", "position", "amount", "countRepeat"):
        value = config.get(key)
        if integer(value):
            result[key] = value
    for key in ("useFreighters", "trainTroops", "expand_overall", "wait_resources"):
        if type(config.get(key)) is bool:
            result[key] = config[key]
    if config.get("resource") in RESOURCE_NAMES:
        result["resource"] = config["resource"]
    if operation in {"fillCityWarehouse", "sendResources"}:
        sources = config.get("reviewed_sources")
        if isinstance(sources, list) and len(sources) <= 256 and all(
            isinstance(row, dict) and integer(row.get("city_id"), 1)
            and integer(row.get("amount")) for row in sources
        ):
            result["reviewed_sources"] = [{"city_id": row["city_id"], "amount": row["amount"]}
                                          for row in sources]
    if operation == "sendResources":
        from daedalus.recovery_reconcile import canonical_fixed_transfer

        intent = canonical_fixed_transfer(config)
        if intent is not None:
            result["routes"] = [{"source_city_id": row["from"], "destination_city_id": row["to"],
                                 "resources": row["resources"]} for row in intent["routes"]]
    if operation == "trainArmy":
        reviewed = config.get("reviewed_jobs")
        if isinstance(reviewed, dict):
            cycles, jobs = reviewed.get("cycles"), reviewed.get("jobs")
            if integer(cycles, 1, 10) and isinstance(jobs, list) and len(jobs) <= 32:
                totals = {}
                try:
                    for job in jobs:
                        if len(job["rounds"]) > 32:
                            raise ValueError
                        for batch in job["rounds"]:
                            if len(batch) > 32:
                                raise ValueError
                            for unit in batch:
                                uid, qty = unit["unit_type_id"], unit["cantidad"]
                                if not integer(uid, 1, 10**7) or not integer(qty, 1, 10**9):
                                    raise ValueError
                                totals[str(uid)] = totals.get(str(uid), 0)+qty*cycles
                    if len(totals) <= 128:
                        result["requested_units"] = totals
                except (KeyError, TypeError, ValueError):
                    pass
    if operation == "constructionList":
        buildings = config.get("buildings")
        if isinstance(buildings, list) and len(buildings) <= 80 and all(
            isinstance(row, dict) and integer(row.get("position"), 0, 100)
            and integer(row.get("upgradeTo"), 1, 150) for row in buildings
        ):
            result["buildings"] = [{"position": row["position"], "target_level": row["upgradeTo"]}
                                   for row in buildings]
    return result
