"""Durable observation ordering, scope, startup and policy fences."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from daedalus.accounts import Account
from daedalus.lifecycle_observation import (
    Authentication,
    CredentialAvailability,
    Desired,
    Policy,
    Process,
    Reason,
)
from daedalus.recovery_state import RecoveryStore


def publish(store, account, timestamp, *, process=Process.RUNNING):
    return store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=timestamp, desired=Desired.RUNNING, process=process,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.UNKNOWN,
        reason=Reason.NONE,
    )


def test_revision_survives_restart_and_identity_change(tmp_path):
    a = Account("alpha", "s1-en", "Synthetic", "Synthetic", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100)
    assert publish(store, a, 100)
    assert not publish(store, a, 99)
    assert not publish(store, a, 100)
    assert store.lifecycle_observation(a).revision == 1
    assert store.lifecycle_observation(replace(a, player="Different")) is None
    reopened = RecoveryStore(store.path, clock=lambda: 101)
    reopened.invalidate_lifecycle_observations([a])
    assert reopened.lifecycle_observation(a) is None
    assert publish(reopened, a, 101)
    assert reopened.lifecycle_observation(a).revision == 2


def test_pause_revocation_invalidate_and_fence_observations(tmp_path):
    a = Account("alpha", "s1-en", "Synthetic", "Synthetic", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100)
    assert publish(store, a, 100)
    store.pause(a, seconds=None)
    assert store.lifecycle_observation(a) is None
    assert publish(store, a, 101)
    assert store.lifecycle_observation(a).policy is Policy.PAUSED
    store.set_policy(a, enabled=False, auto_resume=False)
    assert store.lifecycle_observation(a) is None
    assert publish(store, a, 102)
    assert store.lifecycle_observation(a).policy is Policy.DISABLED


def test_concurrent_publication_never_rewinds(tmp_path):
    a = Account("alpha", "s1-en", "Synthetic", "Synthetic", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100)
    other = RecoveryStore(store.path, clock=lambda: 100)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda n: publish(store if n % 2 else other, a, n), range(30, 0, -1)))
    assert store.lifecycle_observation(a).observed_at == 30


def test_inflight_observation_cannot_cross_policy_or_restart_generation(tmp_path):
    a = Account("alpha", "s1-en", "Synthetic", "Synthetic", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100)
    other = RecoveryStore(store.path, clock=lambda: 100)
    assert publish(store, a, 100)

    def observed(generation, timestamp):
        return store.publish_lifecycle_observation(
            a, generation=generation, observed_at=timestamp, desired=Desired.RUNNING,
            process=Process.RUNNING, authentication=Authentication.VERIFIED,
            credentials=CredentialAvailability.UNKNOWN, reason=Reason.NONE,
        )

    generation = store.lifecycle_generation(a)
    other.pause(a, seconds=None)
    other.unpause(a)
    # A newer timestamp cannot resurrect evidence from a previous generation.
    assert not observed(generation, 101)
    assert store.lifecycle_observation(a) is None
    generation = store.lifecycle_generation(a)
    other.invalidate_lifecycle_observations([a])
    assert not observed(generation, 102)
    assert store.lifecycle_observation(a) is None
    assert observed(store.lifecycle_generation(a), 103)
    assert store.lifecycle_observation(a).revision == 2


def test_generation_fences_first_observation_and_is_identity_scoped(tmp_path):
    a = Account("alpha", "s1-en", "Synthetic", "Synthetic", True)
    b = replace(a, player="Different")
    store = RecoveryStore(tmp_path / "recovery.sqlite")
    generation = store.lifecycle_generation(a)
    store.invalidate_lifecycle_observations([a])
    assert store.lifecycle_generation(b) == 0
    assert not store.publish_lifecycle_observation(
        a, generation=generation, observed_at=100, desired=Desired.RUNNING,
        process=Process.RUNNING, authentication=Authentication.VERIFIED,
        credentials=CredentialAvailability.UNKNOWN, reason=Reason.NONE,
    )
    assert store.lifecycle_observation(a) is None
