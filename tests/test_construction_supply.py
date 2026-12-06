"""Source-based synthetic reviewed construction supply tests."""
import copy
import uuid
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from ikabot.function import constructionList as engine
from ikabot.function import sendResources
from ikabot.helpers import taskConfig

from daedalus.account_sessions import AccountSessionCoordinator
from daedalus.accounts import load_accounts
from daedalus.api import create_app
from daedalus.engine_ipc import ControlledIPCClient
from daedalus.recovery_reconcile import restart_class_for
from daedalus.reviewed_operations import validate_construction_supply
from daedalus.task_control import TaskController, validated_configuration

UPGRADES = [{"position": 1, "target_level": 6}]
OPTIONS = {"source_ids": [2, 3], "round_up": True, "useFreighters": False, "supply_only": False}


@pytest.fixture
def game(monkeypatch):
    session = Mock()
    cities = {
        "1": {"id": "1", "name": "Target", "islandId": "40", "endUpgradeTime": 0,
              "availableResources": [250, 0, 30, 0, 0],
              "freeSpaceForResources": [1000]*5,
              "position": [{"position": 1, "name": "Town Hall", "building": "townHall",
                            "level": 5, "isBusy": False, "isMaxLevel": False}]},
        "2": {"id": "2", "name": "First", "availableResources": [400, 0, 150, 0, 0]},
        "3": {"id": "3", "name": "Second", "availableResources": [500, 0, 100, 0, 0]},
    }

    def own(_s, cid, _name):
        if str(cid) not in cities:
            raise ValueError("Foreign city")
        return str(cid)

    def costs(_s, _city, building, current, target, _reducers, **_kw):
        building["constructionTimes"] = [120]*(target-current)
        return [1000, 0, 200, 0, 0]

    monkeypatch.setattr(taskConfig, "requireOwnCity", own)
    monkeypatch.setattr(taskConfig, "getCityById", lambda _s,cid: cities[str(cid)])
    monkeypatch.setattr(engine, "getCity", lambda _html: cities["1"])
    monkeypatch.setattr(engine, "getCostsReducers", lambda _city: [0]*5)
    monkeypatch.setattr(engine, "getResourcesNeeded", costs)
    monkeypatch.setattr(sendResources, "getIdsOfCities", lambda _s: (list(cities), cities))
    monkeypatch.setattr(sendResources, "requireOwnCity", own)
    monkeypatch.setattr(sendResources, "getCityById", lambda _s,cid: cities[str(cid)])
    monkeypatch.setattr(sendResources, "getShipCapacity", lambda _s: (100, 1000))
    monkeypatch.setattr(sendResources, "getAvailableShips", lambda _s: 2)
    monkeypatch.setattr(sendResources, "getTotalShips", lambda _s: 3)
    return session, cities


def test_exact_reviewed_supply_allocation_and_staleness(game):
    session, cities = game
    plan = engine.preview_native_construction(session, 1, UPGRADES, OPTIONS)
    assert plan["ready"] and plan["missing"] == [750, 0, 170, 0, 0]
    assert plan["config"]["shipments"] == [
        {"from": 2, "to": 1, "resources": [400, 0, 150, 0, 0]},
        {"from": 3, "to": 1, "resources": [400, 0, 50, 0, 0]}]
    validate_construction_supply(1, OPTIONS, plan, plan, plan["config"])
    validated_configuration(plan["config"])
    assert restart_class_for("constructionList", plan["config"]) == "manual"
    assert engine.prepare_constructionList(session, **plan["config"]) == plan["config"]
    wrong = copy.deepcopy(plan)
    wrong["supply"]["remaining"][0] = 1
    with pytest.raises(ValueError):
        validate_construction_supply(1, OPTIONS, wrong, wrong, wrong["config"])
    cities["2"]["availableResources"][0] = 399
    with pytest.raises(ValueError, match="stale"):
        engine.prepare_constructionList(session, **plan["config"])
    cities["1"]["freeSpaceForResources"][0] = 500
    insufficient = engine.preview_native_construction(session, 1, UPGRADES, OPTIONS)
    assert not insufficient["ready"] and insufficient["supply"]["remaining"][0] == 250
    with pytest.raises(ValueError, match="Foreign"):
        engine.preview_native_construction(session, 1, UPGRADES, {**OPTIONS, "source_ids": [4]})
    session.post.assert_not_called()


def test_supply_waits_for_actual_stock_and_halts_if_dispatch_uncertain(game, monkeypatch):
    session, cities = game
    plan = engine.preview_native_construction(session, 1, UPGRADES, OPTIONS)
    dispatch = Mock(side_effect=RuntimeError("Unknown outcome"))
    upgrade = Mock()
    monkeypatch.setattr(engine, "executeRoutes", dispatch)
    monkeypatch.setattr(engine, "expandBuilding", upgrade)
    with pytest.raises(RuntimeError, match="Unknown"):
        engine._run_supplied_construction(session, plan["config"])
    upgrade.assert_not_called()

    def arrive(_s, routes, useFreighters, verify_recipient):
        for i, route in enumerate(routes):
            verify_recipient(i)
            for j, amount in enumerate(route[3:]):
                cities["1"]["availableResources"][j] += amount

    def build(_s, city, building, wait_for_resources, queue, *, reviewed):
        assert city == "1" and reviewed and not wait_for_resources
        cities["1"]["position"][0]["level"] = building["upgradeTo"]

    monkeypatch.setattr(engine, "executeRoutes", arrive)
    monkeypatch.setattr(engine, "expandBuilding", build)
    engine._run_supplied_construction(session, plan["config"])
    assert cities["1"]["position"][0]["level"] == 6


def test_supply_only_never_upgrades(game, monkeypatch):
    session, _ = game
    plan = engine.preview_native_construction(session, 1, UPGRADES, {**OPTIONS, "supply_only": True})
    dispatch, upgrade = Mock(), Mock()
    monkeypatch.setattr(engine, "executeRoutes", dispatch)
    monkeypatch.setattr(engine, "expandBuilding", upgrade)
    engine._run_supplied_construction(session, plan["config"])
    dispatch.assert_called_once()
    upgrade.assert_not_called()


def test_controller_supply_ticket_and_owned_source_validation(game, monkeypatch, tmp_path):
    session, _ = game
    file = tmp_path/"accounts.toml"
    file.write_text('schema = 1\n[[accounts]]\nid = "alpha"\nworld = "s1-en"\nplayer = "Example"\n')
    accounts = load_accounts(file)
    owner = AccountSessionCoordinator(accounts, state_dir=tmp_path/"locks")
    ipc = ControlledIPCClient()
    monkeypatch.setattr(ipc, "cities", lambda _a: [{"id": 1}, {"id": 2}, {"id": 3}])
    monkeypatch.setattr(ipc, "_exchange", lambda p, **_kw: {
        "world": p["world"], "username": p["player"], "city_id": p["city_id"],
        "plan": engine.preview_native_construction(session, p["city_id"], p["upgrades"], p.get("supply"))})
    monkeypatch.setattr(ipc, "has_account", lambda _a: True)
    monkeypatch.setattr(ipc, "list_managed_tasks", lambda _a: [])
    monkeypatch.setattr(ipc, "preflight_task", lambda _a, task: {
        "task": task, "ready": True, "reason": "none", "notifications_required": False, "checked": []})
    starts = Mock(return_value={"task_id": "a"*24, "pid": 1234, "task": "constructionList", "status": "running"})
    monkeypatch.setattr(ipc, "start_managed_task", starts)
    controller = TaskController(accounts, owner, ipc, ledger_path=tmp_path/"tasks.sqlite")
    token = "x"*48
    auth = {"Authorization": "Bearer "+token}
    client = TestClient(create_app(accounts_path=file, api_token=token, ipc_client=ipc,
                                   session_coordinator=owner, task_controller=controller))
    try:
        path = "/api/v1/accounts/alpha/cities/1/construction-plan"
        assert client.post(path, headers=auth, json={"upgrades": UPGRADES,
                           "supply": {**OPTIONS, "source_ids": [4]}}).status_code == 422
        reply = client.post(path, headers=auth, json={"upgrades": UPGRADES, "supply": OPTIONS})
        assert reply.status_code == 200, reply.text
        plan = reply.json()
        assert plan["ready"] and plan["preview_id"] and "config" not in plan
        starts.assert_not_called()
        assert client.post("/api/v1/accounts/alpha/tasks", headers=auth, json={
            "task": "constructionList", "config": {"supply_review": {}},
            "confirmed": True, "request_id": str(uuid.uuid4())}).status_code == 422
        launch = {"confirmed": True, "preview_id": plan["preview_id"], "request_id": str(uuid.uuid4())}
        path = "/api/v1/accounts/alpha/tasks/construction-start"
        assert client.post(path, headers=auth, json=launch).status_code == 200
        assert client.post(path, headers=auth, json=launch).status_code == 200
        starts.assert_called_once()
    finally:
        controller.close()


def test_supply_uses_upstream_arrival_wait_before_stock_recheck(game, monkeypatch):
    session, cities = game
    plan = engine.preview_native_construction(session, 1, UPGRADES, OPTIONS)
    monkeypatch.setattr(engine, "executeRoutes", Mock())
    estimate = Mock(return_value=120)
    monkeypatch.setattr(engine, "getMinimumWaitingTime", estimate)

    def arrive(seconds):
        assert seconds == 125
        cities["1"]["availableResources"] = [1050, 0, 230, 0, 0]

    def build(_s, city, building, wait_for_resources, queue, *, reviewed):
        assert reviewed and city == "1"
        cities["1"]["position"][0]["level"] = building["upgradeTo"]

    monkeypatch.setattr(engine, "wait", arrive)
    monkeypatch.setattr(engine, "expandBuilding", build)
    engine._run_supplied_construction(session, plan["config"])
    estimate.assert_called_once_with(session)
    assert cities["1"]["position"][0]["level"] == 6


def test_construction_supply_reuses_target_and_source_observations(game, monkeypatch):
    from collections import Counter

    from ikabot.config import city_url

    session, cities = game
    reads = Counter()
    def city_page(url):
        cid = url.removeprefix(city_url)
        reads[cid] += 1
        observed = copy.deepcopy(cities[cid])
        if cid == "1":
            observed["freeSpaceForResources"][0] -= reads[cid]
        else:
            observed["availableResources"][0] -= reads[cid]-1
        return observed
    session.get.side_effect = city_page
    monkeypatch.setattr(engine,"getCity",copy.deepcopy)
    monkeypatch.setattr(taskConfig,"getCity",copy.deepcopy)
    # Exercise the original city-reader in both allocation and shipment quote.
    def read_city(s,cid):
        return taskConfig.getCity(s.get(city_url+str(cid)))
    monkeypatch.setattr(taskConfig,"getCityById",read_city)
    monkeypatch.setattr(sendResources,"getCityById",read_city)
    plan = engine.preview_native_construction(session,1,UPGRADES,OPTIONS)
    assert plan["ready"]
    validate_construction_supply(1,OPTIONS,plan,plan,plan["config"])
    assert reads == Counter({"1":1,"2":1,"3":1})
    session.post.assert_not_called()


def test_reviewed_multilevel_construction_telemetry_uses_existing_observations(game, monkeypatch):
    from ikabot.helpers.taskTelemetry import EventRing

    session, cities = game
    city = cities["1"]
    city["cityName"] = "Synthetic"
    current = city["position"][0]
    current["canUpgrade"] = True
    ring = EventRing()
    ring.attach()
    session._daedalus_task_telemetry = ring
    monkeypatch.setattr(engine.time,"sleep",lambda *_: None)
    monkeypatch.setattr(engine,"sendToBotDebug",Mock())
    def observe_idle(*args):
        if current["isBusy"]:
            current["level"] += 1
            current["isBusy"] = False
        return city
    def submit(*args, **kwargs):
        assert kwargs == {"retry_on_failure":False}
        current["isBusy"] = True
        return "synthetic"
    monkeypatch.setattr(engine,"waitForConstruction",observe_idle)
    session.post.side_effect = submit
    engine.expandBuilding(session,"1",{**current,"upgradeTo":7},False,reviewed=True)
    events = ring.page(0,32)["events"]
    assert [(e["kind"],e["data"]["level"]) for e in events] == [
        ("construction_accepted",6),("construction_observed",6),
        ("construction_accepted",7),("construction_observed",7)]
    assert events[0]["correlation"] == events[1]["correlation"]
    assert events[2]["correlation"] == events[3]["correlation"]
    assert session.post.call_count == session.get.call_count == 2


@pytest.mark.parametrize("duration,expected", [
    ("1d 2h 3m 4s", 93784), ("1д. 2ч. 3мин. 4сек.", 93784),
    ("12 ч 5 м", 43500), ("2h неизвестно 3m", None),
    ("1h 2h", None), ("Unknown", None),
])
def test_construction_time_requires_complete_known_units(duration, expected):
    row = '<td class="level">6</td><td class="costs">100</td><td class="costs">' + duration + '</td>'
    assert engine._parseConstructionTime(row) == expected


def test_resource_icon_digest_is_complete_and_unknown_fails_closed(monkeypatch):
    import hashlib

    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.iter_content.return_value = [b"synthetic-", b"wood"]
    monkeypatch.setattr(engine.requests, "get", Mock(return_value=response))
    monkeypatch.setattr(engine.config, "material_img_hash", [hashlib.md5(b"synthetic-wood").hexdigest(), *["x"]*4])
    engine.checkhash.cache_clear()
    try:
        assert engine.checkhash("https://example.invalid/wood.png") == "wood"
        response.iter_content.return_value = [b"unknown"]
        with pytest.raises(ValueError, match="icon unavailable"):
            engine.checkhash("https://example.invalid/unknown.png")
    finally:
        engine.checkhash.cache_clear()


@pytest.mark.parametrize("separator", ["", "&"])
def test_construction_reference_reader_preserves_canonical_read_form(monkeypatch, separator):
    import json

    from ikabot.helpers.nativeReadForms import validate_url

    session = Mock()
    session.getSessionData.return_value = {"reduccion_inv_max": True}
    link = "view=buildingDetail&buildingId=1&helpId=1" + separator
    reference = ('<div class=" button_building townHall" '
                 'onmouseover="$(this).addClass(\'hover\');" onmouseout="$(this).removeClass(\'hover\');" '
                 'onclick="ajaxHandlerCall(\'?' + link + '\');">')
    costs = ('<th class="costs"><img src="//example.invalid/wood.png"/></th>'
             '<th class="costs"><img src="//example.invalid/time.png"/></th>'
             '<td class="level">6</td>\n'
             '<td class="costs"><div><div>1,000</div></div></td>\n'
             '<td class="costs">2ч. 3мин.</td>')
    replies = iter([reference, costs])

    def post(url):
        validate_url(url)
        return json.dumps([[], [None, [None, next(replies)]]])

    session.post.side_effect = post
    monkeypatch.setattr(engine, "checkhash", lambda url: "wood")
    target = {"building": "townHall"}
    assert engine.getResourcesNeeded(session, {"id": "1"}, target, 5, 6, [0]*5,
                                     noninteractive=True) == [1000, 0, 0, 0, 0]
    assert target["constructionTimes"] == [7380]
    session.setSessionData.assert_not_called()
    assert session.post.call_count == 2
