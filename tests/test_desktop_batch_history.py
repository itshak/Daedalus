"""Durable local parent receipts are observation only, never replay intent."""
from uuid import uuid4

import pytest

from daedalus.desktop.batch_history import BatchHistory, BatchHistoryError
from daedalus.reviewed_batch import dispatch_reviewed_batch

ACCOUNTS = [{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
            for aid in ("alpha", "beta", "gamma")]
ENTRIES = [{"account_id": aid, "task": "donate", "preview_id": key * 43}
           for aid, key in (("alpha", "a"), ("beta", "b"), ("gamma", "c"))]
BACKEND = "https://example.invalid"


@pytest.fixture
def journal(tmp_path):
    return BatchHistory(BACKEND, ACCOUNTS, tmp_path / "private" / "batches.sqlite3")


def test_durable_dispatching_observation_and_account_boundary(journal):
    batch = journal.begin(ENTRIES)
    first, second = str(uuid4()), str(uuid4())
    journal.record(batch, "alpha", "dispatching", request_id=first)
    journal.record(batch, "alpha", "queued", request_id=first)
    journal.record(batch, "beta", "dispatching", request_id=second)
    # A process can disappear at this point; reading never reissues a start.
    again = BatchHistory(BACKEND, ACCOUNTS, journal.path)
    result = again.recent()[0]
    assert result["account_ids"] == ["alpha", "beta", "gamma"]
    assert result["submitted"] == [{"account_id": "alpha", "status": "queued", "request_id": first}]
    assert result["halted"] == {"account_id": "beta", "request_id": second, "status": "unconfirmed"}
    assert result["tasks"] == {aid: "donate" for aid in result["account_ids"]}
    assert result == again.recent()[0]
    assert BatchHistory("https://other.invalid", ACCOUNTS, journal.path).recent() == []
    assert BatchHistory(BACKEND, ACCOUNTS[:2], journal.path).recent() == []
    changed = [{**row, "player": "new player"} if row["id"] == "beta" else row for row in ACCOUNTS]
    assert BatchHistory(BACKEND, changed, journal.path).recent() == []
    raw = journal.path.read_bytes()
    assert b"https://example.invalid" not in raw
    assert all(row["preview_id"].encode() not in raw for row in ENTRIES)
    assert b"s1-en" not in raw
    import os
    if os.name != "nt":
        assert journal.path.stat().st_mode & 0o777 == 0o600


def test_receipts_are_written_before_network_and_stop_on_uncertainty(journal):
    class Client:
        def __init__(self):
            self.calls = []

        def reviewed_batch_check(self, rows):
            return {"account_ids": [r["account_id"] for r in rows], "blocked": []}

        def start_reviewed_task(self, aid, task, preview, rid):
            self.calls.append(aid)
            # Even during a network request, a new process knows this ID.
            assert journal.recent()[0]["halted"]["request_id"] == rid
            if aid == "beta":
                raise RuntimeError("private transport data")
            return {"account_id": aid, "task": task, "request_id": rid, "status": "started"}

    client = Client()
    result = dispatch_reviewed_batch(client, ENTRIES, history=journal)
    restored = journal.recent()[0]
    assert result["batch_id"] == restored["batch_id"]
    assert result["submitted"] == restored["submitted"]
    assert result["halted"] == restored["halted"]
    assert client.calls == ["alpha", "beta"]
    assert b"private transport data" not in journal.path.read_bytes()


def test_journal_failure_before_send_blocks_dispatch(journal, monkeypatch):
    class Client:
        def reviewed_batch_check(self, rows):
            return {"account_ids": [r["account_id"] for r in rows], "blocked": []}

        def start_reviewed_task(self, *args):
            pytest.fail("Must not send without a durable attempt record")

    def fail(*args, **kwargs):
        raise BatchHistoryError("Unable to save batch history")

    monkeypatch.setattr(journal, "record", fail)
    with pytest.raises(BatchHistoryError):
        dispatch_reviewed_batch(Client(), ENTRIES, history=journal)
    result = journal.recent()[0]
    assert not result["submitted"] and result["halted"] is None


def test_blocked_batch_is_visible_after_reopen(journal):
    class Client:
        def reviewed_batch_check(self, rows):
            return {"account_ids": [r["account_id"] for r in rows],
                    "blocked": [{"account_id": "beta", "reason": "review_unavailable"}]}

        def start_reviewed_task(self, *args):
            pytest.fail("Must not start any member of a blocked batch")

    result = dispatch_reviewed_batch(Client(), ENTRIES, history=journal)
    restored = journal.recent()[0]
    assert result["blocked"] == restored["blocked"]
    assert not restored["submitted"] and restored["halted"] is None


def test_invalid_precheck_scope_never_reaches_dispatch(journal):
    class Client:
        def reviewed_batch_check(self, rows):
            return {"account_ids": ["alpha"], "blocked": []}

        def start_reviewed_task(self, *args):
            pytest.fail("Must not start using an incomplete precheck")

    with pytest.raises(ValueError, match="Invalid batch precheck"):
        dispatch_reviewed_batch(Client(), ENTRIES, history=journal)
    assert journal.recent() == []


def test_receipt_write_failure_preserves_inflight_request_and_stops(journal, monkeypatch):
    calls = []

    class Client:
        def reviewed_batch_check(self, rows):
            return {"account_ids": [r["account_id"] for r in rows], "blocked": []}

        def start_reviewed_task(self, aid, task, preview, rid):
            calls.append((aid, rid))
            return {"account_id": aid, "task": task, "request_id": rid, "status": "started"}

    original = journal.record

    def fail_after_ack(batch, aid, state, **kwargs):
        if state == "started":
            raise BatchHistoryError("Unable to save batch history")
        original(batch, aid, state, **kwargs)

    monkeypatch.setattr(journal, "record", fail_after_ack)
    with pytest.raises(BatchHistoryError):
        dispatch_reviewed_batch(Client(), ENTRIES, history=journal)
    assert len(calls) == 1
    restored = journal.recent()[0]
    assert restored["halted"]["request_id"] == calls[0][1]
    assert not restored["submitted"]
