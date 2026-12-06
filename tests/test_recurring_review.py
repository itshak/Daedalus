"""Synthetic independent recurring-policy review; no game or provider network."""
from unittest.mock import Mock

import pytest

from daedalus.accounts import Account
from daedalus.engine_ipc import ControlledIPCClient, EngineIPCUnavailable
from daedalus.native_policy_review import observe_policy, policy_draft, policy_summary
from daedalus.recurring_review import transport_snapshot, validate_recurring
from daedalus.reviewed_batch import BATCH_REVIEW_TASKS

ACCOUNT = Account("alpha", "s1-en", "Mine", "Mine", True)
DRAFT = {"limits": [0, -1, 100, -1, -1], "sourceCityIds": [101],
         "destinationCityId": 102, "intervalInHours": 2, "shipType": 1}
ROWS = [{"id": i, "name": name, "coords": "10:20", "stock": [1000]*5, "space": [2000]*5}
        for i, name in ((101, "Athens"), (102, "Sparta"))]
OBS = {"cities": ROWS, "fleets": {"trade": {"capacity": 100, "free": 2, "total": 3}}, "external": None}


def test_consolidation_scope_and_stock():
    d = policy_draft("consolidateResources", {**DRAFT, "sourceCityIds": ["101"]})
    assert d == DRAFT
    ipc = Mock()
    ipc.recurring_preview.return_value = OBS
    assert observe_policy(ipc, ACCOUNT, "consolidateResources", d) == OBS
    assert "Athens → Sparta" in policy_summary("consolidateResources", d, OBS)
    for bad in ({**OBS, "cities": [ROWS[0], {**ROWS[1], "id": 999}]},
                {**OBS, "fleets": {"freighter": OBS["fleets"]["trade"]}},
                {**OBS, "cities": [{**ROWS[0], "stock": [True]*5}, ROWS[1]]}):
        with pytest.raises(ValueError):
            validate_recurring("consolidateResources", d, bad)
    assert "consolidateResources" in BATCH_REVIEW_TASKS


def test_engine_identity_and_foreign_origin_rejected(monkeypatch):
    ipc = ControlledIPCClient()
    monkeypatch.setattr(ipc, "cities", lambda _a: [{"id": 101}, {"id": 102}])
    exchange = Mock(return_value={"world": "s1-en", "username": "Other", "result": OBS})
    monkeypatch.setattr(ipc, "_exchange", exchange)
    with pytest.raises(EngineIPCUnavailable):
        ipc.recurring_preview(ACCOUNT, "consolidateResources", DRAFT)
    exchange.reset_mock()
    with pytest.raises(ValueError):
        ipc.recurring_preview(ACCOUNT, "consolidateResources", {**DRAFT, "sourceCityIds": [999]})
    exchange.assert_not_called()


def test_worker_previews_existing_engine_inventory(monkeypatch):
    from ikabot.function import consolidateResources
    from ikabot.helpers import nativePolicyReview as worker
    from ikabot.helpers import naval

    session = Mock()
    cities = {str(r["id"]): {"name": r["name"], "coords": "[10:20]"} for r in ROWS}
    monkeypatch.setattr(worker.pedirInfo, "getIdsOfCities", lambda _s: (list(cities), cities))
    monkeypatch.setattr(consolidateResources, "requireOwnCity", lambda _s, c, _k: str(c))
    monkeypatch.setattr(worker, "getCityById", lambda _s, c: {"id": c, "availableResources": [1000]*5, "freeSpaceForResources": [2000]*5})
    monkeypatch.setattr(worker.pedirInfo, "getShipCapacity", lambda _s: (100, 1000))
    monkeypatch.setattr(naval, "getAvailableShips", lambda _s: 2)
    monkeypatch.setattr(naval, "getTotalShips", lambda _s: 3)
    assert worker.preview_recurring(session, "consolidateResources", DRAFT) == OBS
    session.post.assert_not_called()


def test_external_recipient_scope_and_scan_drafts():
    d = policy_draft("resourceTransportManager", {"mode": "consolidate", "origin_cities": [101],
        "destination_city": 999, "island": 20, "recipient": 30, "interval_hours": 0,
        "resource_config": [5, None, None, None, None], "useFreighters": False, "notify": "none", "send_mode": "send"})
    o = {**OBS, "cities": [ROWS[0]], "external": {"id": 999, "island": 20, "recipient": 30, "name": "Town", "owner": "Other"}}
    assert validate_recurring("resourceTransportManager", d, o) == o
    with pytest.raises(ValueError):
        validate_recurring("resourceTransportManager", d, {**o, "external": {**o["external"], "recipient": 31}})
    for task, draft in [
        ("searchForIslandSpaces", {"time": 5, "fights": False, "islandList": ["10:20"]}),
        ("dumpWorld", {"waiting_time": 2, "shallow": False, "non_empty_islands": True}),
        ("donationBot", {"cities_dict": {"101": {"donation_type": "both", "percentage": 10}}, "waiting_time": 60, "donate_method": 2}),
    ]:
        assert policy_draft(task, draft)
        assert task in BATCH_REVIEW_TASKS
    with pytest.raises(ValueError):
        policy_draft("searchForIslandSpaces", {"time": 5, "fights": False, "islandList": ["123"]})


def test_piracy_review_requires_existing_human_stop():
    d = policy_draft("autoPirate", {"pirateCount": 1, "pirateSchedule": False, "pirateMissionChoice": 1,
        "pirateMissionDayChoice": None, "pirateMissionNightChoice": None, "dayStart": None, "dayEnd": None,
        "nightStart": None, "nightEnd": None, "autoConvert": "n", "convertPerMission": 0,
        "maxRandomWaitingTime": 0, "piracyCities": [{"id": 101}]})
    r = {"city_id": 101, "city_name": "Athens", "fortress_level": 1, "missions": [{"number": 1, "duration_seconds": 150}]}
    ipc = Mock()
    ipc.pirate_fortresses.return_value = {"fortresses": [r]}
    assert observe_policy(ipc, ACCOUNT, "autoPirate", d) == {"fortress": r, "human_challenge": "stop"}
    with pytest.raises(ValueError):
        policy_draft("autoPirate", {**d, "manual_challenge": False})

def test_transport_snapshot_consolidation_reserves_and_shared_storage():
    draft = {**DRAFT, "sourceCityIds": [101, 103], "limits": [200, -1, 100, -1, -1]}
    obs = {**OBS, "cities": [
        {**ROWS[0], "stock": [1000, 1000, 150, 1000, 1000]},
        {**ROWS[1], "space": [900, 2000, 60, 2000, 2000]},
        {**ROWS[0], "id": 103, "name": "Thebes"},
    ], "fleets": {"trade": {"capacity": 100, "free": 0, "total": 3}}}
    result = transport_snapshot("consolidateResources", draft, obs)
    assert [r["cargo"] for r in result["routes"]] == [[800, 0, 50, 0, 0], [100, 0, 10, 0, 0]]
    assert [r["after"] for r in result["balances"]] == [
        [200, 1000, 100, 1000, 1000], [1900, 1000, 1060, 1000, 1000],
        [900, 1000, 990, 1000, 1000]]
    assert result["free_capacity"] == 0
    assert obs["cities"][1]["space"][0] == 900
    summary = policy_summary("consolidateResources", draft, obs)
    assert "Athens → Sparta: 800 / 0 / 50 / 0 / 0" in summary
    assert "fleet busy" in summary and "not fixed cargo" in summary


def test_transport_snapshot_distribution_shared_stock_and_external_unknown():
    draft = policy_draft("resourceTransportManager", {"mode": "distribute", "origin_city": 101,
        "destination_cities": [102, 103], "interval_hours": 0, "resource_config": [700, 0, 0, 0, 0],
        "useFreighters": False, "notify": "none"})
    obs = {**OBS, "cities": [ROWS[0], ROWS[1], {**ROWS[1], "id": 103, "name": "Thebes"}]}
    result = transport_snapshot("resourceTransportManager", draft, obs)
    assert [r["cargo"][0] for r in result["routes"]] == [700, 300]
    assert [r["after"][0] for r in result["balances"]] == [0, 1700, 1300]
    assert result["free_capacity"] == 200
    external = policy_draft("resourceTransportManager", {"mode": "consolidate", "origin_cities": [101],
        "destination_city": 999, "island": 20, "recipient": 30, "interval_hours": 0,
        "resource_config": [500, None, 0, None, None], "useFreighters": False,
        "notify": "none", "send_mode": "send"})
    external_obs = {**OBS, "cities": [ROWS[0]], "external": {
        "id": 999, "island": 20, "recipient": 30, "name": "Town", "owner": "Other"}}
    result = transport_snapshot("resourceTransportManager", external, external_obs)
    assert result["routes"][0]["cargo"] == [500, 0, 0, 0, 0]
    assert result["routes"][0]["storage_known"] is False
    assert len(result["balances"]) == 1
    assert "before unknown external storage limits" in policy_summary(
        "resourceTransportManager", external, external_obs)
    with pytest.raises(ValueError):
        transport_snapshot("resourceTransportManager", draft, {**obs, "cities": ROWS})

@pytest.mark.parametrize("method,amount,disabled", [(1, 80, 100), (2, 50, 0), (3, 101, 0)])
def test_donation_review_explains_policy_and_unobserved_inputs(method, amount, disabled):
    d = policy_draft("donationBot", {"cities_dict": {
        "101": {"donation_type": "both", "percentage": amount},
        "102": {"donation_type": "resource", "percentage": disabled}},
        "waiting_time": 60, "donate_method": method})
    summary = policy_summary("donationBot", d, {"cities": ROWS})
    assert "donation disabled by this rule" in summary
    assert "project remaining need" in summary
    assert "Recurring until stopped" in summary
    if method == 3:
        assert "forest 51; luxury 50" in summary
        assert "Total fixed requested wood per pass: 101" in summary
    else:
        assert "No fixed donation amount" in summary


def test_monitor_and_report_review_distinguish_recurrence_and_observed_scope():
    d = policy_draft("searchForIslandSpaces", {"time": 5, "fights": False, "islandList": ["10:20"]})
    summary = policy_summary("searchForIslandSpaces", d, {"islands": ["10:20"]})
    assert "Repeat every 5 minutes" in summary
    assert "free-space alerts only" in summary and "Verified islands (1)" in summary
    d = policy_draft("dumpWorld", {"waiting_time": 2, "shallow": False, "non_empty_islands": True})
    summary = policy_summary("dumpWorld", d, {"scope": "world", "aggregate_only": True})
    assert "One-time private aggregate report" in summary and "completion time" in summary
