"""Synthetic owner-wide suspension tests; no external requests."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from daedalus.account_sessions import AccountSessionCoordinator
from daedalus.accounts import Account
from daedalus.browser_cookie_workers import BrowserCookieWorkers
from daedalus.upstream_availability import UpstreamAvailability


def test_eleven_accounts_share_one_failed_check(monkeypatch, tmp_path):
    from daedalus import browser_cookie_workers as module
    from daedalus import saved_session_recovery as saved

    accounts = [Account(f"a{i}", "s301-en", f"Player{i}", f"Player{i}", True)
                for i in range(11)]
    directory = tmp_path / "owner"
    owner = AccountSessionCoordinator(accounts, state_dir=directory)
    workers = BrowserCookieWorkers(owner, SimpleNamespace())
    probes = []
    launches = []

    def offline(*args, **kwargs):
        probes.append("probe")
        raise TimeoutError("private synthetic response")

    monkeypatch.setattr(module.socket, "create_connection", offline)
    monkeypatch.setattr(saved, "_email_binding", lambda *_: "synthetic@example.invalid")
    monkeypatch.setattr(saved, "_world_cookie_binding", lambda *_: "X" * 48)
    monkeypatch.setattr(workers, "start", lambda row: launches.append(row.id))
    assert workers.restore_saved(accounts, confirmed=True)["unavailable"] == 11
    assert probes == ["probe"]
    assert launches == []
    reopened = AccountSessionCoordinator(accounts, state_dir=directory)
    other = BrowserCookieWorkers(reopened, SimpleNamespace())
    assert not other.world_reachable("s301-en", refresh=True)
    assert probes == ["probe"]
    assert reopened.upstream.status("s301-en")["reason"] == "transport_unavailable"
    assert reopened.upstream.status("s302-en")["suspended"] is False


def test_simultaneous_clients_cannot_retry_failed_transport(tmp_path):
    directory = tmp_path / "owner"
    probes = []

    def check():
        probes.append("probe")
        return False

    def request(_):
        return UpstreamAvailability(directory).preflight("s301-en", check, refresh=True)

    with ThreadPoolExecutor(max_workers=11) as pool:
        assert list(pool.map(request, range(11))) == [False] * 11
    assert probes == ["probe"]


def test_restriction_overrides_prior_observation_across_restart(tmp_path):
    directory = tmp_path / "owner"
    gate = UpstreamAvailability(directory)
    assert gate.preflight("s302-en", lambda: True)
    gate.suspend("s301-en", "provider_restricted")
    reopened = UpstreamAvailability(directory)
    for world in ("s301-en", "s302-en"):
        assert reopened.status(world)["availability"] == "restricted"
        assert not reopened.preflight(world, lambda: (_ for _ in ()).throw(
            AssertionError("No provider calls")), refresh=True)


def test_corrupt_persistence_fails_closed(tmp_path):
    gate = UpstreamAvailability(tmp_path)
    gate.path.write_text("not a database")
    assert gate.status("s301-en")["suspended"] is True
    probes = []
    assert not gate.preflight("s301-en", lambda: probes.append(True))
    assert probes == []


def test_sanitized_child_stop_signals():
    from requests import Response
    from requests.exceptions import HTTPError

    from daedalus.verification_diagnostics import upstream_exit_reason, upstream_failure_exit_code

    for status in (403, 429):
        response = Response()
        response.status_code = status
        assert upstream_exit_reason(upstream_failure_exit_code(
            HTTPError("private fixture", response=response))) == "provider_restricted"
    assert upstream_exit_reason(upstream_failure_exit_code(TimeoutError())) == "transport_unavailable"
    assert upstream_exit_reason(upstream_failure_exit_code(RuntimeError())) == "inconclusive"
    assert upstream_exit_reason(0) is None
    assert upstream_exit_reason(1) is None


def test_missing_initialized_state_cannot_clear_stop(tmp_path):
    gate = UpstreamAvailability(tmp_path)
    gate.suspend("s301-en", "provider_restricted")
    gate.path.unlink()
    reopened = UpstreamAvailability(tmp_path)
    assert reopened.status("s302-en")["reason"] == "state_unavailable"
    calls = []
    assert not reopened.preflight("s302-en", lambda: calls.append("unexpected"))
    assert calls == []
    assert not reopened.path.exists()


def test_missing_schema_cannot_be_recreated(tmp_path):
    import sqlite3

    gate = UpstreamAvailability(tmp_path)
    gate.suspend("s301-en", "provider_restricted")
    with sqlite3.connect(gate.path) as conn:
        conn.execute("DROP TABLE upstream_status")
    reopened = UpstreamAvailability(tmp_path)
    assert reopened.status("s301-en")["reason"] == "state_unavailable"
    with sqlite3.connect(gate.path) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='upstream_status'").fetchone() is None


def test_adopts_legacy_register_without_clearing_suspension(tmp_path):
    import sqlite3

    gate = UpstreamAvailability(tmp_path)
    with sqlite3.connect(gate.path) as conn:
        conn.execute("""CREATE TABLE upstream_status(
            scope TEXT PRIMARY KEY, reason TEXT, revision INTEGER NOT NULL,
            observed_at REAL NOT NULL)""")
        conn.execute("INSERT INTO upstream_status VALUES ('*','provider_restricted',7,100)")
    assert gate.status("s302-en")["revision"] == 7
    assert gate.status("s302-en")["reason"] == "provider_restricted"
    assert UpstreamAvailability(tmp_path).status("s301-en")["suspended"] is True


def test_failed_stop_write_is_durable_across_register_instances(tmp_path, monkeypatch):
    import sqlite3

    gate = UpstreamAvailability(tmp_path)
    assert gate.preflight("s301-en", lambda: True)
    other = UpstreamAvailability(tmp_path)

    def failed_write(*args):
        raise sqlite3.OperationalError("Synthetic disk write failure")

    monkeypatch.setattr(gate, "_record", failed_write)
    gate.suspend("s301-en", "provider_restricted")
    for register in (gate, other, UpstreamAvailability(tmp_path)):
        assert register.status("s302-en")["reason"] == "state_unavailable"
        calls = []
        assert not register.preflight("s301-en", lambda calls=calls: calls.append(True))
        assert calls == []


def test_failed_preflight_commit_stops_other_owner_instances(tmp_path, monkeypatch):
    import sqlite3

    gate = UpstreamAvailability(tmp_path)
    assert gate.status("s301-en")["suspended"] is False

    def failed_write(*args):
        raise sqlite3.OperationalError("Synthetic persistence failure")

    monkeypatch.setattr(gate, "_record", failed_write)
    assert not gate.preflight("s301-en", lambda: False)
    assert UpstreamAvailability(tmp_path).status("s302-en")["reason"] == "state_unavailable"


def test_stale_positive_evidence_never_clears_existing_stop(tmp_path):
    now = [100.0]
    gate = UpstreamAvailability(tmp_path, clock=lambda: now[0])
    assert gate.preflight("s301-en", lambda: True)
    now[0] += 31
    assert gate.status("s301-en")["availability"] == "unknown"
    gate.suspend("s301-en", "transport_unavailable")
    now[0] += 3600
    reopened = UpstreamAvailability(tmp_path, clock=lambda: now[0])
    assert reopened.status("s301-en")["suspended"] is True
    calls = []
    assert not reopened.preflight("s301-en", lambda: calls.append(True), refresh=True)
    assert calls == []


def test_verification_diagnostics_without_optional_engine_http_library(monkeypatch):
    import builtins

    from daedalus.verification_diagnostics import (
        VerificationFailureReason,
        classify_session_failure,
    )

    original = builtins.__import__

    def no_requests(name, *args, **kwargs):
        if name == "requests.exceptions":
            raise ImportError("Optional HTTP dependency absent")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_requests)
    assert classify_session_failure(TimeoutError()) is VerificationFailureReason.SESSION_NETWORK_FAILURE
    assert classify_session_failure(RuntimeError()) is VerificationFailureReason.SESSION_OPEN
