"""Display-only compatibility adapter for optional versioned lifecycle status."""

from __future__ import annotations

import math

from daedalus.lifecycle_observation import Authentication, Policy, Process, Readiness, Reason


def lifecycle_display(
    account: dict[str, object], *, now: float | None = None,
    received_age: float | None = None, max_age: float = 30.0,
) -> dict[str, object] | None:
    """Missing field means old API; malformed/new-version/stale evidence means unknown."""
    if "lifecycle" not in account:
        return None
    result: dict[str, object] = {
        "session": "unknown", "worker": "unknown", "policy": "unknown",
        "readiness": "unknown", "freshness": "missing", "observed_at": None,
        "reason": "missing_observation",
    }
    raw = account["lifecycle"]
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        return result
    freshness = raw.get("freshness")
    if freshness not in ("missing", "stale", "fresh"):
        return result
    result["freshness"] = freshness
    if freshness == "stale":
        result["reason"] = "stale_observation"
    observed_at = raw.get("observed_at")
    if type(observed_at) in (float, int) and math.isfinite(observed_at) and 0 <= observed_at <= 253402300799:
        result["observed_at"] = observed_at
    if freshness != "fresh" or result["observed_at"] is None:
        return result
    effective_max = max_age
    if "remaining_ttl" in raw:
        ttl = raw["remaining_ttl"]
        if type(ttl) not in (int, float) or not math.isfinite(ttl) or ttl < 0:
            result["freshness"] = "stale"
            result["reason"] = "stale_observation"
            return result
        effective_max = min(max_age, float(ttl))
    if (received_age is not None and (not math.isfinite(received_age) or received_age < 0 or received_age > effective_max)) or (
        now is not None and (not math.isfinite(now) or now - result["observed_at"] < 0 or now - result["observed_at"] > max_age)
    ):
        result["freshness"] = "stale"
        result["reason"] = "stale_observation"
        return result
    try:
        process = Process(raw.get("process"))
        auth = Authentication(raw.get("authentication"))
        policy = Policy(raw.get("policy"))
        readiness = Readiness(raw.get("readiness"))
        reason = Reason(raw.get("reason"))
    except (ValueError, TypeError):
        return result
    result.update(worker=process.value, policy=policy.value, reason=reason.value)
    if (process is Process.RUNNING and auth is Authentication.VERIFIED
            and reason in (Reason.NONE, Reason.POLICY_BLOCKED, Reason.POLICY_UNKNOWN)):
        result["session"] = "authenticated"
    elif process is Process.RUNNING and auth is Authentication.REJECTED:
        result["session"] = "needs_assistance"
    # Contradictory input cannot claim ready or verified.
    if readiness is Readiness.READY and (
        result["session"] != "authenticated" or policy is not Policy.ENABLED
        or reason is not Reason.NONE or raw.get("desired") != "running"
    ):
        return {**result, "session": "unknown", "readiness": "unknown"}
    result["readiness"] = readiness.value
    # A cached positive observation cannot overrule a contradictory current
    # account status. Keep process evidence separate from authentication.
    current = account.get("session_status")
    if result["session"] == "authenticated" and current is not None and current != "authenticated":
        result["session"] = "unknown"
        result["readiness"] = "unknown"
        result["reason"] = "conflicting_session_status"
    return result


def local_worker_display(account: dict[str, object], *, received_age: float | None,
                         max_age: float = 30.0) -> str | None:
    """Independent process-only evidence. Never grants session or task readiness."""
    if "worker_process" not in account:
        return None
    if received_age is None or not math.isfinite(received_age) or not 0 <= received_age <= max_age:
        return "unknown"
    value = account["worker_process"]
    return value if isinstance(value, str) and value in {
        "running", "stopped", "conflict", "unknown",
    } else "unknown"


def display_session(
    account: dict[str, object], *, now: float | None = None,
    received_age: float | None = None, max_age: float = 30.0,
) -> str:
    view = lifecycle_display(account, now=now, received_age=received_age, max_age=max_age)
    return str(view["session"] if view is not None else account.get("session_status") or "unknown")
