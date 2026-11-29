"""Scope-checked, allowlisted task monitor display DTOs."""
from __future__ import annotations

import re

from daedalus.task_telemetry import STATUSES
from daedalus.telemetry_contract import (
    ENGINE_STATES,
    OPERATION,
    RUN_STATES,
    integer,
    utc_seconds,
    uuid4_id,
    validate_event,
)

CATEGORIES = ("all", "active", "waiting", "attention", "history")
SAFE_KEYS = frozenset(["transport", "fixed_transport", "construction", "recruitment", "observed_wait_ms", "submitted", "accepted", "rejected", "pending", "delivered", "verified_incoming", "shipments", "resources", "requested", "remaining_approved_cap", "uncertain", "evidence", "freighters", "accepted_starts", "observed_completions", "observed_cost", "trained", "fleet", "cooldown", "destination_city", "city_id", "minutes", "run_hours", "waiting_time", "target_level", "position", "amount", "countRepeat", "useFreighters", "trainTroops", "expand_overall", "wait_resources", "resource", "reviewed_sources", "buildings", "source_city_id", "destination_city_id", "ships", "level", "troops", "units", "reason", "run_count", "elapsed_seconds", "observed_active_ms", "observed_disconnected_ms", "requested_units", "routes", "outcome", "observed_run_ms", "inter_run_gap_ms", "accepted_resources_per_run_hour", "throughput_run_ms", "submitted_batches", "accepted_batches", "stage", "wait_reason"])
SAFE_VALUES = frozenset(["wood", "wine", "marble", "crystal", "sulfur", "fixed_transfer_checkpoint", "fleet", "construction", "recruitment", "resources", "cooldown", "returned", "failed_or_uncertain", "waiting", "executing"])


def _require(condition):
    if not condition:
        raise ValueError("Invalid task telemetry response")


def _safe(value, depth=0):
    _require(depth <= 7)
    if value is None or type(value) is bool or integer(value, 0, 2**53-1):
        return value
    if type(value) is str and value in SAFE_VALUES:
        return value
    if isinstance(value, list) and len(value) <= 256:
        return [_safe(v, depth+1) for v in value]
    if isinstance(value, dict) and len(value) <= 256:
        _require(all(isinstance(k, str) and (k in SAFE_KEYS or re.fullmatch(r"[1-9][0-9]{0,7}", k))
                     for k in value))
        return {k: _safe(v, depth+1) for k, v in value.items()}
    raise ValueError("Invalid telemetry display value")


def _base(data, account):
    _require(isinstance(data, dict) and data.get("schema_version") == 2
             and data.get("account_id") == account and data.get("completeness") == "partial")


def _cursor(value):
    _require(value is None or isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", value))
    return value


def _row(row):
    _require(isinstance(row, dict) and uuid4_id(row.get("logical_task_id"))
             and isinstance(row.get("operation"), str) and OPERATION.fullmatch(row["operation"])
             and row.get("receipt_status") in tuple(STATUSES) and row.get("execution_status") in (*ENGINE_STATES, None)
             and utc_seconds(row.get("last_observed_at")) and type(row.get("observation_gap")) is bool)
    queue = row.get("queue")
    _require(queue is None or isinstance(queue, dict) and queue.get("lane") in ("transport", "production")
             and integer(queue.get("position"), 1, 256))
    return {**{k: row[k] for k in ("logical_task_id", "operation", "receipt_status",
            "execution_status", "last_observed_at", "observation_gap")},
            "queue": {"lane": queue["lane"], "position": queue["position"]} if queue else None}


def page(data, account):
    _base(data, account)
    _require(isinstance(data.get("tasks"), list) and len(data["tasks"]) <= 100
             and isinstance(data.get("summary"), dict) and utc_seconds(data.get("generated_at"))
             and type(data.get("observation_degraded")) is bool)
    summary = {k: data["summary"].get(k) for k in CATEGORIES[1:]}
    _require(all(integer(v, 0, 2**53-1) for v in summary.values()))
    tasks = []
    for row in data["tasks"]:
        item = _row(row)
        _require(row.get("category") in CATEGORIES[1:] and utc_seconds(row.get("created_at")))
        tasks.append({**item, "category": row["category"], "created_at": row["created_at"],
                      "latest_run_metrics": _safe(row.get("latest_run_metrics"))})
    _require(len({r["logical_task_id"] for r in tasks}) == len(tasks))
    return {"account_id": account, "tasks": tasks, "summary": summary,
            "next_cursor": _cursor(data.get("next_cursor")),
            "observation_degraded": data["observation_degraded"]}


def group(data, accounts):
    _require(isinstance(data, dict) and data.get("schema_version") == 2
             and data.get("account_ids") == accounts and isinstance(data.get("pages"), list)
             and isinstance(data.get("unavailable_account_ids"), list))
    pages = []
    for raw in data["pages"]:
        _require(isinstance(raw, dict) and raw.get("account_id") in accounts)
        pages.append(page(raw, raw["account_id"]))
    unavailable = data["unavailable_account_ids"]
    combined = [p["account_id"] for p in pages]+unavailable
    _require(all(isinstance(v, str) and v in accounts for v in combined)
             and len(combined) == len(accounts) == len(set(combined)))
    return {"pages": pages, "unavailable": unavailable}


def detail(data, account, logical_id):
    _base(data, account)
    item = _row(data)
    _require(item["logical_task_id"] == logical_id and isinstance(data.get("runs"), list)
             and len(data["runs"]) <= 100 and type(data.get("timeline_truncated")) is bool
             and type(data.get("observation_degraded")) is bool)
    runs = []
    for run in data["runs"]:
        _require(isinstance(run, dict) and uuid4_id(run.get("run_id")) and run.get("status") in tuple(RUN_STATES)
                 and utc_seconds(run.get("created_at")) and utc_seconds(run.get("updated_at"))
                 and all(type(run.get(k)) is bool for k in ("recovery", "gap", "timeline_truncated")))
        runs.append({k: run[k] for k in ("run_id", "status", "created_at", "updated_at",
                                         "recovery", "gap", "timeline_truncated")})
    return {**item, "account_id": account, "runs": runs, "configuration": _safe(data.get("configuration")),
            "domain_metrics": _safe(data.get("domain_metrics")),
            "timeline_truncated": data["timeline_truncated"], "observation_degraded": data["observation_degraded"]}


def events(data, account, logical_id):
    _base(data, account)
    _require(data.get("logical_task_id") == logical_id and isinstance(data.get("events"), list)
             and len(data["events"]) <= 100)
    rows = []
    for event in data["events"]:
        _require(isinstance(event, dict) and utc_seconds(event.get("observed_at")))
        if event.get("source") == "receipt":
            _require(event.get("receipt_status") in tuple(STATUSES))
            rows.append({k: event[k] for k in ("source", "observed_at", "receipt_status")})
        else:
            _require(event.get("source") == "domain" and uuid4_id(event.get("run_id")))
            typed = validate_event({k: event.get(k) for k in ("seq", "at", "mono_ms", "kind", "correlation", "data")})
            rows.append({**typed, "source": "domain", "observed_at": event["observed_at"], "run_id": event["run_id"]})
    return {"events": rows, "next_cursor": _cursor(data.get("next_cursor"))}
