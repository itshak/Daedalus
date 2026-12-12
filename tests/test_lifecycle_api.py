"""Read-only shadow status API tested against synthetic accounts."""

import time

import pytest
from fastapi.testclient import TestClient

from daedalus.api import create_app
from daedalus.lifecycle_observation import (
    Authentication,
    CredentialAvailability,
    Desired,
    Observation,
    Policy,
    Process,
)

TOKEN = "x" * 48
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
ENDPOINT = "/api/v1/accounts/alpha/lifecycle"


@pytest.fixture
def account_file(tmp_path):
    path = tmp_path / "accounts.toml"
    path.write_text(
        'schema = 1\n[[accounts]]\nid = "alpha"\nworld = "s301-en"\nplayer = "Example"\n',
        encoding="utf-8",
    )
    return path


def test_absent_source_explicitly_unknown_and_legacy_unchanged(account_file):
    client = TestClient(create_app(accounts_path=account_file, api_token=TOKEN))
    payload = client.get(ENDPOINT, headers=HEADERS).json()
    assert payload["freshness"] == "missing"
    assert payload["authentication"] == "unknown"
    assert payload["readiness"] == "unknown"
    assert client.get("/api/v1/accounts/alpha/session", headers=HEADERS).json() == {
        "account_id": "alpha", "session_status": "not_connected",
    }


def test_authorized_scoped_projection_and_stale_data(account_file):
    seen = []
    observed_at = time.time()

    def source(account):
        seen.append(account.id)
        return Observation(
            1, observed_at, Desired.RUNNING, Process.RUNNING,
            Authentication.VERIFIED, Policy.ENABLED, CredentialAvailability.UNKNOWN,
        )

    client = TestClient(create_app(
        accounts_path=account_file, api_token=TOKEN, lifecycle_source=source,
    ))
    assert client.get(ENDPOINT).status_code == 401
    assert client.get("/api/v1/accounts/unknown/lifecycle", headers=HEADERS).status_code == 404
    assert client.post(ENDPOINT, headers=HEADERS).status_code == 405
    assert seen == []
    response = client.get(ENDPOINT, headers=HEADERS)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["readiness"] == "ready"
    assert response.json()["version"] == 1
    assert seen == ["alpha"]
    observed_at -= 60
    assert client.get(ENDPOINT, headers=HEADERS).json()["freshness"] == "stale"
    assert client.get(ENDPOINT, headers=HEADERS).json()["readiness"] == "unknown"


def test_source_failure_redacted(account_file):
    def source(_account):
        raise RuntimeError("synthetic private failure")

    client = TestClient(create_app(
        accounts_path=account_file, api_token=TOKEN, lifecycle_source=source,
    ))
    response = client.get(ENDPOINT, headers=HEADERS)
    assert response.status_code == 503
    assert response.json() == {"detail": "Lifecycle observation unavailable"}
    assert "synthetic private failure" not in response.text


def test_scope_must_be_fixed_and_demo_isolated(account_file):
    def source(_account):
        return None

    with pytest.raises(ValueError, match="fixed account"):
        create_app(accounts_path=account_file, api_token=TOKEN,
                   enable_account_editing=True, lifecycle_source=source)
    with pytest.raises(ValueError, match="Synthetic demo"):
        create_app(demo_mode=True, api_token=TOKEN, lifecycle_source=source)


def test_readiness_distinguishes_responsive_owner_from_account_availability(account_file):
    account_file.write_text(account_file.read_text() +
                            '\n[[accounts]]\nid = "beta"\nworld = "s302-en"\nplayer = "Other"\n')
    seen = []

    def source(account):
        seen.append(account.id)
        if account.id == "beta":
            raise OSError("synthetic unavailable database")
        return Observation(
            1, time.time(), Desired.RUNNING, Process.RUNNING,
            Authentication.VERIFIED, Policy.ENABLED, CredentialAvailability.UNKNOWN,
        )

    with TestClient(create_app(
        accounts_path=account_file, api_token=TOKEN, lifecycle_source=source,
    )) as client:
        assert client.get("/api/v1/liveness").json() == {
            "service": "daedalus-owner", "live": True,
        }
        assert client.get("/api/v1/readiness").status_code == 401
        assert seen == []
        result = client.get("/api/v1/readiness", headers=HEADERS)
        assert result.status_code == 200
        assert result.json() == {
            "version": 1, "controller": "responsive",
            "accounts": {"ready": 1, "unavailable": 0, "unknown": 1},
            "observation_enabled": True,
        }
        rows = client.get("/api/v1/accounts", headers=HEADERS).json()["accounts"]
        assert {row["id"]: row["lifecycle"]["readiness"] for row in rows} == {
            "alpha": "ready", "beta": "unknown",
        }
        assert all(row["session_status"] == "not_connected" for row in rows)
        assert "synthetic unavailable database" not in result.text


def test_suspended_owner_keeps_authenticated_status_local_and_blocks_game_reads(account_file, tmp_path):
    from daedalus.account_sessions import AccountSessionCoordinator, SessionPhase
    from daedalus.accounts import load_accounts

    rows = load_accounts(account_file)
    owner = AccountSessionCoordinator(rows, state_dir=tmp_path / "owner")
    calls = []

    class IPC:
        def validate_account(self, account):
            calls.append(account.id)
            raise AssertionError("No external verification while suspended")

    def source(account):
        return Observation(
            1, time.time(), Desired.RUNNING, Process.RUNNING,
            Authentication.VERIFIED, Policy.ENABLED, CredentialAvailability.UNKNOWN,
        )

    app = create_app(accounts_path=account_file, api_token=TOKEN, session_coordinator=owner,
                     ipc_client=IPC(), lifecycle_source=source)
    with owner.acquire("alpha") as lease:
        lease.transition(SessionPhase.AUTHENTICATED)
        owner.upstream.suspend(rows[0].world, "provider_restricted")
        client = TestClient(app)
        path = "/api/v1/accounts/alpha/upstream"
        assert client.get(path).status_code == 401
        for _ in range(3):
            status = client.get(path, headers=HEADERS).json()
            assert status["suspended"] is True
            assert status["availability"] == "restricted"
            row = client.get("/api/v1/accounts", headers=HEADERS).json()["accounts"][0]
            assert row["session_status"] == "verification_unavailable"
            assert row["lifecycle"]["authentication"] == "unknown"
        assert client.get("/api/v1/accounts/alpha/cities", headers=HEADERS).status_code == 409
        assert client.get("/api/v1/warehouses/alpha", headers=HEADERS).status_code == 409
        assert client.get("/api/v1/liveness").json()["live"] is True
        assert calls == []


@pytest.mark.parametrize(("age", "authentication", "expected"), [
    (0, Authentication.VERIFIED, "authenticated"),
    (0, Authentication.REJECTED, "needs_assistance"),
    (0, Authentication.UNKNOWN, "verification_unavailable"),
    (60, Authentication.VERIFIED, "verification_unavailable"),
])
def test_lifecycle_backed_status_refreshes_do_not_probe_engine(
    account_file, tmp_path, age, authentication, expected,
):
    from daedalus.account_sessions import AccountSessionCoordinator, SessionPhase
    from daedalus.accounts import load_accounts

    accounts = load_accounts(account_file)
    owner = AccountSessionCoordinator(accounts, state_dir=tmp_path / "leases")

    class IPC:
        def validate_account(self, account):
            pytest.fail("Status refresh must not validate against the game")

        def list_sessions(self):
            pytest.fail("Status refresh must not query engine sessions")

    observation = Observation(
        1, time.time() - age, Desired.RUNNING, Process.RUNNING,
        authentication, Policy.ENABLED, CredentialAvailability.UNKNOWN,
    )
    client = TestClient(create_app(
        accounts_path=account_file, api_token=TOKEN, session_coordinator=owner,
        ipc_client=IPC(), lifecycle_source=lambda _: observation,
    ))
    with owner.acquire("alpha") as lease:
        lease.transition(SessionPhase.AUTHENTICATED)
        for _ in range(11):
            assert client.get("/api/v1/accounts", headers=HEADERS).json()["accounts"][0][
                "session_status"] == expected
            assert client.get("/api/v1/accounts/alpha/session", headers=HEADERS).json()[
                "session_status"] == expected
            assert client.get("/api/v1/engine/connected-accounts", headers=HEADERS).json()[
                "connected_account_ids"] == (["alpha"] if expected == "authenticated" else [])
        owner.upstream.suspend("s301-en", "provider_restricted")
        assert client.get("/api/v1/engine/connected-accounts", headers=HEADERS).json()[
            "connected_account_ids"] == []
