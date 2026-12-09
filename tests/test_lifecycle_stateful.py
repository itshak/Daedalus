"""Generated sequences of duplicate, stale, conflicting and isolated observations."""
import pytest

pytest.importorskip("hypothesis")
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from daedalus.lifecycle_observation import (
    Authentication,
    CredentialAvailability,
    Desired,
    Observation,
    ObservationRegister,
    Policy,
    Process,
    Readiness,
    Reason,
)


class LifecycleMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.register = ObservationRegister(frozenset({"a", "b"}))
        self.expected = {}
        self.now = 0

    @rule(account=st.sampled_from(["a", "b"]), revision=st.integers(1, 30),
          observed_at=st.integers(0, 60), desired=st.sampled_from(Desired),
          process=st.sampled_from(Process), auth=st.sampled_from(Authentication),
          policy=st.sampled_from(Policy), reason=st.sampled_from(Reason))
    def publish(self, account, revision, observed_at, desired, process, auth, policy, reason):
        observation = Observation(revision, observed_at, desired, process, auth, policy,
                                  CredentialAvailability.UNKNOWN, reason)
        before = self.expected.get(account)
        if before is not None and revision == before.revision and observation != before:
            with pytest.raises(ValueError, match="Conflicting"):
                self.register.publish(account, observation)
        elif before is not None and (revision <= before.revision or observed_at < before.observed_at):
            assert not self.register.publish(account, observation)
        else:
            assert self.register.publish(account, observation)
            self.expected[account] = observation

    @rule(now=st.integers(0, 120))
    def change_clock(self, now):
        self.now = now

    @invariant()
    def readiness_requires_current_verified_evidence(self):
        for account in ("a", "b"):
            view = self.register.status(account, now=self.now, max_age=30)
            expected = self.expected.get(account)
            if expected is None:
                assert view["revision"] is None
                assert view["readiness"] is Readiness.UNKNOWN
                continue
            assert view["revision"] == expected.revision
            if not 0 <= self.now - expected.observed_at <= 30:
                assert view["readiness"] is Readiness.UNKNOWN
            if view["readiness"] is Readiness.READY:
                assert expected.process is Process.RUNNING
                assert expected.authentication is Authentication.VERIFIED
                assert expected.policy is Policy.ENABLED
                assert expected.desired is Desired.RUNNING
                assert expected.reason is Reason.NONE


TestLifecycleMachine = LifecycleMachine.TestCase
