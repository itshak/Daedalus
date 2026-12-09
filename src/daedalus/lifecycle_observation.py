"""Pure, observational lifecycle model. Never grants dispatch or login authority."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from threading import RLock


class Desired(StrEnum):
    RUNNING = "running"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


class Process(StrEnum):
    RUNNING = "running"
    STOPPED = "stopped"
    CONFLICT = "conflict"
    UNKNOWN = "unknown"


class Authentication(StrEnum):
    VERIFIED = "verified"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


class Policy(StrEnum):
    ENABLED = "enabled"
    DISABLED = "disabled"
    PAUSED = "paused"
    UNKNOWN = "unknown"


class CredentialAvailability(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class Reason(StrEnum):
    NONE = "none"
    MISSING = "missing_observation"
    STALE = "stale_observation"
    CONFLICT = "owner_conflict"
    PROCESS_STOPPED = "process_stopped"
    VERIFICATION_UNAVAILABLE = "verification_unavailable"
    VERIFICATION_REJECTED = "verification_rejected"
    POLICY_BLOCKED = "policy_blocked"
    POLICY_UNKNOWN = "policy_unknown"
    IDENTITY_MISMATCH = "identity_mismatch"
    PROVIDER_FAILURE = "provider_failure"
    MISSING_BINDING = "missing_binding"


class Readiness(StrEnum):
    READY = "ready"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Observation:
    revision: int
    observed_at: float
    desired: Desired
    process: Process
    authentication: Authentication
    policy: Policy
    credentials: CredentialAvailability
    reason: Reason = Reason.NONE

    def __post_init__(self) -> None:
        if type(self.revision) is not int or self.revision < 1:
            raise ValueError("Invalid observation revision")
        if not _valid_time(self.observed_at):
            raise ValueError("Invalid observation timestamp")
        for value, kind in (
            (self.desired, Desired), (self.process, Process),
            (self.authentication, Authentication), (self.policy, Policy),
            (self.credentials, CredentialAvailability), (self.reason, Reason),
        ):
            if not isinstance(value, kind):
                raise TypeError("Invalid observation field")


def _valid_time(value: float) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


@dataclass(frozen=True, slots=True)
class HistoricalAttempt:
    """Sanitized historical outcome; never an input to current readiness."""

    observed_at: float
    success: bool
    reason: Reason

    def __post_init__(self) -> None:
        if (not _valid_time(self.observed_at) or type(self.success) is not bool
                or not isinstance(self.reason, Reason)):
            raise ValueError("Invalid historical attempt")


def project(observation: Observation | None, *, now: float, max_age: float) -> dict:
    """Return a bounded versioned read model, failing closed on stale evidence."""
    if not _valid_time(now) or not _valid_time(max_age) or max_age == 0:
        raise ValueError("Invalid observation freshness parameters")
    result = {
        "version": 1, "revision": None, "observed_at": None,
        "freshness": "missing", "desired": Desired.UNKNOWN,
        "process": Process.UNKNOWN, "authentication": Authentication.UNKNOWN,
        "policy": Policy.UNKNOWN, "credentials": CredentialAvailability.UNKNOWN,
        "readiness": Readiness.UNKNOWN, "reason": Reason.MISSING,
    }
    if observation is None:
        return result
    result.update(revision=observation.revision, observed_at=observation.observed_at)
    age = now - observation.observed_at
    if age < 0 or age > max_age:
        result.update(freshness="stale", reason=Reason.STALE)
        return result
    result.update(
        freshness="fresh", remaining_ttl=round(max(0.0, max_age - age), 3),
        desired=observation.desired, process=observation.process,
        policy=observation.policy, credentials=observation.credentials,
        reason=observation.reason,
    )
    if observation.process is Process.CONFLICT:
        result.update(readiness=Readiness.UNAVAILABLE, reason=Reason.CONFLICT)
        return result
    if observation.process is Process.STOPPED:
        result.update(readiness=Readiness.UNAVAILABLE, reason=Reason.PROCESS_STOPPED)
        return result
    if observation.process is not Process.RUNNING:
        result.update(reason=Reason.VERIFICATION_UNAVAILABLE)
        return result
    result["authentication"] = observation.authentication
    if (observation.authentication is Authentication.VERIFIED
            and observation.reason is not Reason.NONE):
        result["authentication"] = Authentication.UNKNOWN
        return result
    if observation.authentication is Authentication.REJECTED:
        reason = observation.reason
        if reason not in (Reason.IDENTITY_MISMATCH, Reason.VERIFICATION_REJECTED):
            reason = Reason.VERIFICATION_REJECTED
        result.update(readiness=Readiness.UNAVAILABLE, reason=reason)
    elif observation.policy in (Policy.DISABLED, Policy.PAUSED):
        result.update(readiness=Readiness.UNAVAILABLE, reason=Reason.POLICY_BLOCKED)
    elif observation.authentication is not Authentication.VERIFIED:
        if observation.reason is Reason.NONE:
            result["reason"] = Reason.VERIFICATION_UNAVAILABLE
    elif observation.policy is Policy.UNKNOWN:
        result["reason"] = Reason.POLICY_UNKNOWN
    elif observation.desired is Desired.STOPPED:
        result.update(readiness=Readiness.UNAVAILABLE, reason=Reason.POLICY_BLOCKED)
    elif observation.desired is Desired.RUNNING:
        result.update(readiness=Readiness.READY)
    return result


class ObservationRegister:
    """In-process shadow writer; rejects stale ordering and conflicting revisions.

    This is not the durable, cross-process lifecycle authority. The integration
    must scope keys to the configured identity and supply authoritative revisions.
    """

    def __init__(self, account_ids: frozenset[str]) -> None:
        self._scope = frozenset(account_ids)
        self._observations: dict[str, Observation] = {}
        self._lock = RLock()

    def publish(self, account_id: str, observation: Observation) -> bool:
        with self._lock:
            if account_id not in self._scope:
                raise KeyError("Unknown account")
            previous = self._observations.get(account_id)
            if previous is not None:
                if observation.revision == previous.revision:
                    if observation != previous:
                        raise ValueError("Conflicting observation revision")
                    return False
                if (observation.revision < previous.revision
                        or observation.observed_at < previous.observed_at):
                    return False
            self._observations[account_id] = observation
            return True

    def status(self, account_id: str, *, now: float, max_age: float) -> dict:
        with self._lock:
            if account_id not in self._scope:
                raise KeyError("Unknown account")
            return project(self._observations.get(account_id), now=now, max_age=max_age)
