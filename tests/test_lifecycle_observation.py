"""Synthetic incident reproductions; no workers, credentials or network."""

from dataclasses import FrozenInstanceError, replace

import pytest

from daedalus.lifecycle_observation import (
    Authentication,
    CredentialAvailability,
    Desired,
    HistoricalAttempt,
    Observation,
    ObservationRegister,
    Policy,
    Process,
    Readiness,
    Reason,
    project,
)


def verified():
    return Observation(
        revision=1, observed_at=100, desired=Desired.RUNNING,
        process=Process.RUNNING, authentication=Authentication.VERIFIED,
        policy=Policy.ENABLED, credentials=CredentialAvailability.UNKNOWN,
    )


def status(observation, now=105):
    return project(observation, now=now, max_age=10)


def test_historical_failure_does_not_override_current_verified_owner():
    failure = HistoricalAttempt(90, False, Reason.IDENTITY_MISMATCH)
    assert status(verified())["readiness"] is Readiness.READY
    assert failure.reason is Reason.IDENTITY_MISMATCH
    with pytest.raises(FrozenInstanceError):
        failure.success = True


@pytest.mark.parametrize("process, expected", [
    (Process.CONFLICT, Reason.CONFLICT),
    (Process.STOPPED, Reason.PROCESS_STOPPED),
    (Process.UNKNOWN, Reason.VERIFICATION_UNAVAILABLE),
])
def test_no_positive_authentication_without_unambiguous_running_owner(process, expected):
    result = status(replace(verified(), process=process))
    assert result["authentication"] is Authentication.UNKNOWN
    assert result["readiness"] is not Readiness.READY
    assert result["reason"] is expected


@pytest.mark.parametrize("now", [89, 111])
def test_stale_and_future_observations_are_unknown(now):
    result = status(verified(), now=now)
    assert result["freshness"] == "stale"
    assert result["process"] is Process.UNKNOWN
    assert result["authentication"] is Authentication.UNKNOWN
    assert result["readiness"] is Readiness.UNKNOWN
    assert result["revision"] == 1
    assert result["observed_at"] == 100


def test_missing_observation_is_not_disconnection_or_success():
    result = status(None)
    assert result["freshness"] == "missing"
    assert result["readiness"] is Readiness.UNKNOWN
    assert result["authentication"] is Authentication.UNKNOWN


@pytest.mark.parametrize("policy", [Policy.PAUSED, Policy.DISABLED, Policy.UNKNOWN])
def test_policy_independent_of_verified_authentication(policy):
    result = status(replace(verified(), policy=policy))
    assert result["authentication"] is Authentication.VERIFIED
    assert result["readiness"] is not Readiness.READY


def test_rejected_identity_is_not_ready_despite_live_process():
    result = status(replace(
        verified(), authentication=Authentication.REJECTED, reason=Reason.IDENTITY_MISMATCH,
    ))
    assert result["authentication"] is Authentication.REJECTED
    assert result["readiness"] is Readiness.UNAVAILABLE
    assert result["reason"] is Reason.IDENTITY_MISMATCH


@pytest.mark.parametrize("reason", [
    Reason.IDENTITY_MISMATCH, Reason.VERIFICATION_UNAVAILABLE, Reason.PROVIDER_FAILURE,
])
def test_contradictory_evidence_cannot_be_ready(reason):
    result = status(replace(verified(), reason=reason))
    assert result["readiness"] is not Readiness.READY
    assert result["authentication"] is Authentication.UNKNOWN


def test_revision_ordering_idempotency_and_scope():
    register = ObservationRegister(frozenset({"synthetic-a", "synthetic-b"}))
    newer = replace(verified(), revision=2, observed_at=104)
    assert register.publish("synthetic-a", newer)
    assert not register.publish("synthetic-a", newer)
    assert not register.publish("synthetic-a", verified())
    assert not register.publish("synthetic-a", replace(verified(), revision=3))
    with pytest.raises(ValueError, match="Conflicting"):
        register.publish("synthetic-a", replace(newer, process=Process.STOPPED))
    assert register.status("synthetic-a", now=105, max_age=10)["revision"] == 2
    assert register.status("synthetic-b", now=105, max_age=10)["freshness"] == "missing"
    with pytest.raises(KeyError):
        register.publish("not-configured", newer)
    with pytest.raises(KeyError):
        register.status("not-configured", now=105, max_age=10)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, True])
def test_reject_invalid_timestamps(bad):
    with pytest.raises(ValueError):
        replace(verified(), observed_at=bad)


def test_credential_availability_cannot_substitute_for_authentication():
    result = status(replace(
        verified(), authentication=Authentication.UNKNOWN,
        credentials=CredentialAvailability.AVAILABLE,
    ))
    assert result["readiness"] is Readiness.UNKNOWN


def test_desired_stop_does_not_claim_process_already_stopped():
    result = status(replace(verified(), desired=Desired.STOPPED))
    assert result["process"] is Process.RUNNING
    assert result["readiness"] is Readiness.UNAVAILABLE
