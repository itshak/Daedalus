"""Display-only compatibility adapter for optional versioned lifecycle status."""

from __future__ import annotations

import math

from daedalus.lifecycle_observation import Authentication, Policy, Process, Readiness, Reason


def lifecycle_display(account: dict[str, object]) -> dict[str, object] | None:
    """Missing field means old API; malformed/new-version evidence means unknown."""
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
    return result


def display_session(account: dict[str, object]) -> str:
    view = lifecycle_display(account)
    return str(view["session"] if view is not None else account.get("session_status") or "unknown")
