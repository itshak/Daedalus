"""Independent account reviews for rewards and exact distribution routes."""
from unittest.mock import Mock

import pytest
from ikabot.function import distributeResources, loginDaily
from test_recurring_review import DRAFT as CONSOLIDATION_DRAFT
from test_recurring_review import OBS as CONSOLIDATION_OBS

from daedalus.daily_distribution_review import (
    daily_draft,
    distribution_balances,
    distribution_draft,
    validate_daily,
    validate_distribution,
)
from daedalus.reviewed_batch import validated_batch_entries

DRAFT = {"resource":"wood","mode":"even","cities_ids":[101,102],"useFreighters":False}
ROUTES = [{"from":101,"to":102,"resources":[200,0,0,0,0]}]
PLAN = {"routes":[{**ROUTES[0],"origin_name":"Athens","destination_name":"Sparta",
                  "stock":[400,0,0,0,0],"destination_space":[500,0,0,0,0],
                  "first_load_limit":100,"minimum_loads":2}],
        "capacity":100,"available_ships":1,"total_ships":1,"ready":True,"useFreighters":False}


def test_distribution_projection_rejects_foreign_wrong_resource_and_overflow():
    assert validate_distribution(distribution_draft(DRAFT), PLAN) == ROUTES
    for row in ({**PLAN["routes"][0],"to":103},
                {**PLAN["routes"][0],"resources":[0,200,0,0,0]},
                {**PLAN["routes"][0],"destination_space":[150,0,0,0,0]}):
        with pytest.raises(ValueError):
            validate_distribution(DRAFT,{**PLAN,"routes":[row]})
    with pytest.raises(ValueError):
        distribution_draft({**DRAFT,"cities_ids":[101,101]})
    assert validated_batch_entries([
        {"account_id":"alpha","task":"distributeResources","preview_id":"a"*43},
        {"account_id":"beta","task":"loginDaily","preview_id":"b"*43}])


def test_distribution_worker_keeps_exact_reviewed_cargo_when_stock_changes(monkeypatch):
    from copy import deepcopy

    from ikabot.config import city_url
    from ikabot.function import sendResources
    from ikabot.helpers import taskConfig

    session=Mock(username="Synthetic",padre=False)
    cities={
        "101":{"id":"101","name":"Athens","tradegood":1,"islandId":"77",
               "availableResources":[401,601,0,0,0],"freeSpaceForResources":[500]*5,
               "wineConsumptionPerHour":20},
        "102":{"id":"102","name":"Sparta","tradegood":2,"islandId":"78",
               "availableResources":[100]*5,"freeSpaceForResources":[500]*5,
               "wineConsumptionPerHour":10},
        "103":{"id":"103","name":"Thebes","tradegood":1,"islandId":"79",
               "availableResources":[1000]*5,"freeSpaceForResources":[500]*5,
               "wineConsumptionPerHour":20},
    }
    for module in (distributeResources,sendResources,taskConfig):
        monkeypatch.setattr(module,"getIdsOfCities",lambda *_:(list(cities),cities))
    monkeypatch.setattr(taskConfig,"getCity",deepcopy)
    session.get.side_effect=lambda url="":deepcopy(cities[url.removeprefix(city_url)])
    allocator=Mock(side_effect=AssertionError("approved routes must not be recalculated"))
    monkeypatch.setattr(distributeResources,"plan_routes",allocator)
    execute=Mock()
    monkeypatch.setattr(distributeResources,"executeRoutes",execute)
    monkeypatch.setattr(distributeResources,"setInfoSignal",Mock())
    draft={"resource":"wine","mode":"producers","cities_ids":[101,102,103],"useFreighters":False}
    routes=[{"from":101,"to":102,"resources":[0,200,0,0,0]},
            {"from":103,"to":102,"resources":[0,250,0,0,0]}]
    clean=distributeResources.prepare_distributeResources(session,**draft,reviewed_routes=routes)
    assert clean["reviewed_routes"]==routes
    cities["101"]["availableResources"][1]+=5
    distributeResources.do_it.__wrapped__(session,**clean)
    assert distributeResources.reviewed_distribution_routes(execute.call_args.args[1])==routes
    allocator.assert_not_called()
    session.post.assert_not_called()
    execute.reset_mock()
    cities["102"]["freeSpaceForResources"][1]=449
    with pytest.raises(ValueError,match="destination space insufficient"):
        distributeResources.prepare_distributeResources(session,**draft,reviewed_routes=routes)
    with pytest.raises(ValueError,match="destination space insufficient"):
        distributeResources.do_it.__wrapped__(session,**clean)
    cities["102"]["freeSpaceForResources"][1]=500
    cities["101"]["availableResources"][1]=220
    with pytest.raises(ValueError,match="source stock insufficient"):
        distributeResources.prepare_distributeResources(session,**draft,reviewed_routes=routes)
    cities["101"]["availableResources"][1]=601
    for bad in ([{**routes[0],"to":999}],[{**routes[0],"resources":[200,0,0,0,0]}],
                [routes[0],routes[0]],[{**routes[0],"from":102,"to":101}]):
        with pytest.raises(ValueError):
            distributeResources.prepare_distributeResources(session,**draft,reviewed_routes=bad)
    execute.assert_not_called()
    session.post.assert_not_called()


def test_daily_preview_reads_only_advisor(monkeypatch):
    session=Mock()
    monkeypatch.setattr(loginDaily,"requireOwnCity",lambda _s,c,_n:str(c))
    monkeypatch.setattr(loginDaily,"getIdsOfCities",lambda *_:(["101"],{"101":{"name":"Athens"}}))
    session.post.return_value='{"currentFavor":20,"favorLimit":100,"dailyTasksCountdown":{"countdown":{"enddate":1000,"currentdate":500}}}'
    draft=daily_draft({"wine_city":101})
    result=loginDaily.preview_daily_rewards(session,draft)
    assert result=={"cities":{"wine_city":"Athens"},"favour":20,"limit":100,"reset_seconds":500,"collectable":0}
    assert validate_daily(draft,result)==result
    session.post.assert_called_once()
    assert "view=dailyTasks" in session.post.call_args.args[0]
    assert session.post.call_args.kwargs=={"retry_on_failure":False}
    with pytest.raises(ValueError):
        validate_daily(draft,{**result,"favour":101})
    with pytest.raises(ValueError):
        daily_draft({"wine_city":101,"favour_tasks":[{}]})

@pytest.mark.parametrize(("task","endpoint","draft","observation"),[
    ("fillCityWarehouse","fill-warehouse-start",
     {"destination_city":102,"resource":"wood","useFreighters":False},
     {"destination_city":102,"destination_name":"Sparta","stock":50,"free_space":100,"incoming":20,
      "budget":80,"amount":80,"sources":[{"city_id":101,"city_name":"Athens","stock":100,"amount":80}],
      "capacity":100,"total_ships":1,"available_ships":1}),
    ("consolidateResources","consolidate-start",CONSOLIDATION_DRAFT,CONSOLIDATION_OBS),
    ("distributeResources","distribution-start",DRAFT,PLAN),
    ("loginDaily","daily-start",daily_draft({"wine_city":101}),
     {"cities":{"wine_city":"Athens"},"favour":20,"limit":100,"reset_seconds":500,"collectable":0}),
])
def test_review_ticket_scope_and_replay(monkeypatch,tmp_path,task,endpoint,draft,observation):
    import uuid

    from fastapi.testclient import TestClient

    from daedalus.account_sessions import AccountSessionCoordinator
    from daedalus.accounts import load_accounts
    from daedalus.api import create_app
    from daedalus.engine_ipc import ControlledIPCClient
    from daedalus.task_control import TaskController

    file=tmp_path/"accounts.toml"
    file.write_text('schema = 1\n[[accounts]]\nid = "alpha"\nworld = "s1-en"\nplayer = "Mine"\n'
                    '[[accounts]]\nid = "beta"\nworld = "s1-en"\nplayer = "Other"\n')
    accounts=load_accounts(file)
    owner=AccountSessionCoordinator(accounts,state_dir=tmp_path/"locks")
    ipc=ControlledIPCClient()
    monkeypatch.setattr(ipc,"preflight_task",lambda _a,t:{
        "task":t,"ready":True,"reason":"none","notifications_required":False,"checked":[]})
    monkeypatch.setattr(ipc,"has_account",lambda _a:True)
    monkeypatch.setattr(ipc,"list_managed_tasks",lambda _a:[])
    monkeypatch.setattr(ipc,"native_reward_distribution_preview",lambda _a,_t,_d:observation)
    monkeypatch.setattr(ipc,"recurring_preview",lambda _a,_t,_d:observation)
    monkeypatch.setattr(ipc,"fill_preview",lambda _a,_d:observation)
    starts=[]
    def start(account,t,config,rid):
        starts.append((account.id,t,config,rid))
        return {"task_id":"a"*24,"pid":1234,"task":t,"status":"running"}
    monkeypatch.setattr(ipc,"start_managed_task",start)
    controller=TaskController(accounts,owner,ipc,ledger_path=tmp_path/"tasks.sqlite")
    token="x"*48
    auth={"Authorization":"Bearer "+token}
    client=TestClient(create_app(accounts_path=file,api_token=token,session_coordinator=owner,
                                 task_controller=controller,ipc_client=ipc))
    try:
        path="/api/v1/accounts/alpha"
        response=client.post(path+"/reward-distribution-plan",headers=auth,json={"task":task,"draft":draft})
        assert response.status_code==200,response.text
        rid=str(uuid.uuid4())
        payload={"preview_id":response.json()["preview_id"],"request_id":rid,"confirmed":True}
        assert client.post(path.replace("alpha","beta")+"/tasks/"+endpoint,headers=auth,json=payload).status_code==409
        assert client.post(path+"/tasks",headers=auth,json={
            "task":task,"config":draft,"request_id":rid,"confirmed":True}).status_code==422
        assert not starts
        assert client.post(path+"/tasks/"+endpoint,headers=auth,json=payload).status_code==200
        assert starts[0][:2]==("alpha",task)
        assert starts[0][2]==({**draft,"reviewed_routes":ROUTES} if task=="distributeResources" else {**draft,"reviewed_sources":[{"city_id":101,"amount":80}]} if task=="fillCityWarehouse" else draft)
        assert client.post(path+"/tasks/"+endpoint,headers=auth,json=payload).status_code==200
        assert len(starts)==1
    finally:
        controller.close()


def test_producer_preview_uses_one_stock_observation_per_city(monkeypatch):
    from collections import Counter
    from copy import deepcopy

    from ikabot.config import city_url
    from ikabot.function import sendResources as shipments
    from ikabot.helpers import pedirInfo, taskConfig

    ids = [str(i) for i in range(101, 107)]
    inventory = {i: {"name": "City " + i, "tradegood": 1 if i == "101" else 2} for i in ids}
    counts = Counter()
    session = Mock(username="ExamplePlayer", padre=False)

    def read(url="", **kwargs):
        assert not kwargs
        counts[url] += 1
        if url == "":
            return 'root'
        cid = url.removeprefix(city_url)
        return {"id": cid, "name": "City " + cid, "islandId": "42", "position": [],
                "availableResources": [100, 6000 + counts[url] if cid == "101" else 100, 100, 100, 100],
                "freeSpaceForResources": [10000, 10000 - counts[url], 10000, 10000, 10000],
                "wineConsumptionPerHour": 10, "storageCapacity": 20000}

    session.get.side_effect = read

    def owned(s, *_args):
        assert s.get() == 'root'
        return ids, inventory

    for module in (distributeResources, shipments, taskConfig):
        monkeypatch.setattr(module, "getIdsOfCities", owned)
    monkeypatch.setattr(distributeResources, "getCity", deepcopy)
    monkeypatch.setattr(taskConfig, "getCity", deepcopy)
    monkeypatch.setattr(shipments, "getShipCapacity", lambda s: (100, 1000))
    monkeypatch.setattr(shipments, "getAvailableShips", lambda s: 10)
    monkeypatch.setattr(shipments, "getTotalShips", lambda s: 10)

    draft = {"resource": "wine", "mode": "producers", "cities_ids": list(map(int, ids)), "useFreighters": False}
    first = distributeResources.preview_distribution(session, draft)
    assert len(validate_distribution(draft, first)) == 5
    balances = distribution_balances(draft, first)
    assert len(balances) == len(ids)
    assert sum(r["stock"] for r in balances) == sum(r["after"] for r in balances)
    assert sum(r["sent"] for r in balances) == sum(r["received"] for r in balances)
    assert counts == Counter({"": 1, **{city_url+i: 1 for i in ids}})
    assert len({tuple(r["stock"]) for r in first["routes"]}) == 1
    second = distributeResources.preview_distribution(session, draft)
    assert len(validate_distribution(draft, second)) == 5
    assert counts == Counter({"": 2, **{city_url+i: 2 for i in ids}})
    assert first["routes"][0]["stock"] != second["routes"][0]["stock"]
    assert pedirInfo.ids_cache is None
    session.post.assert_not_called()


def test_distribution_preview_read_budget_stops_further_requests(monkeypatch):
    session = Mock(username="ExamplePlayer", padre=False)
    times = iter([0, 0, 81])
    from ikabot.helpers import previewReads

    monkeypatch.setattr(previewReads.time, "monotonic", lambda: next(times))
    reads = previewReads.PreviewReads(session)
    with pytest.raises(TimeoutError, match="read budget"):
        reads.get()
    session.get.assert_called_once_with()
    session.post.assert_not_called()


def test_shared_preview_scope_does_not_forward_mutations_and_is_discarded():
    from ikabot.config import city_url
    from ikabot.helpers.previewReads import preview_reads

    session = Mock(username="Mine",padre=False)
    session.get.side_effect = ["first","second","third"]
    @preview_reads
    def nested(s):
        return s.get(city_url+"101")
    @preview_reads
    def review(s):
        first = nested(s)
        assert nested(s) == first
        with pytest.raises(ValueError):
            s.post(params={"action":"CityScreen","function":"updateOffers"})
        with pytest.raises(ValueError):
            s.get("action=CityScreen&function=updateOffers")
        return first
    assert review(session) == "first"
    assert review(session) == "second"
    assert session.get(city_url+"101") == "third"
    assert session.get.call_count == 3
    session.post.assert_not_called()


def test_reviewed_fill_api_durably_queues_until_transport_finishes(monkeypatch, tmp_path):
    import uuid

    from fastapi.testclient import TestClient

    from daedalus.account_sessions import AccountSessionCoordinator
    from daedalus.accounts import load_accounts
    from daedalus.api import create_app
    from daedalus.engine_ipc import ControlledIPCClient
    from daedalus.task_control import TaskController

    file = tmp_path / "accounts.toml"
    file.write_text('schema = 1\n[[accounts]]\nid = "alpha"\nworld = "s1-en"\nplayer = "Mine"\n'
                    '[[accounts]]\nid = "beta"\nworld = "s1-en"\nplayer = "Other"\n')
    accounts = load_accounts(file)
    owner = AccountSessionCoordinator(accounts, state_dir=tmp_path / "locks")
    ipc = ControlledIPCClient()
    active = [{"task": "distributeResources", "status": "running"}]
    monkeypatch.setattr(ipc, "preflight_task", lambda _a,t: {
        "task": t, "ready": True, "reason": "none", "notifications_required": False, "checked": []})
    monkeypatch.setattr(ipc, "has_account", lambda _a: True)
    monkeypatch.setattr(ipc, "list_managed_tasks", lambda _a: list(active))
    draft = {"destination_city": 102, "resource": "wood", "useFreighters": False}
    observation = {"destination_city": 102, "destination_name": "Sparta", "stock": 50,
                   "free_space": 100, "incoming": 20, "budget": 80, "amount": 80,
                   "sources": [{"city_id": 101, "city_name": "Athens", "stock": 100, "amount": 80}],
                   "capacity": 100, "total_ships": 1, "available_ships": 0}
    monkeypatch.setattr(ipc, "fill_preview", lambda _a,_d: observation)
    starts = []
    def start(account, task, config, rid):
        starts.append((account.id, task, config, rid))
        return {"task_id": "a"*24, "pid": 1234, "task": task, "status": "running"}
    monkeypatch.setattr(ipc, "start_managed_task", start)
    controller = TaskController(accounts, owner, ipc, ledger_path=tmp_path / "tasks.sqlite")
    token = "x"*48
    auth = {"Authorization": "Bearer "+token}
    client = TestClient(create_app(accounts_path=file, api_token=token, session_coordinator=owner,
                                   task_controller=controller, ipc_client=ipc))
    path = "/api/v1/accounts/alpha"
    try:
        ids = []
        for _ in range(2):
            preview = client.post(path+"/reward-distribution-plan", headers=auth,
                                  json={"task": "fillCityWarehouse", "draft": draft})
            assert preview.status_code == 200
            rid = str(uuid.uuid4())
            ids.append(rid)
            result = client.post(path+"/tasks/fill-warehouse-start", headers=auth,
                                 json={"preview_id": preview.json()["preview_id"],
                                       "request_id": rid, "confirmed": True})
            assert result.status_code == 200 and result.json()["status"] == "queued"
        assert not starts
        assert client.get(path+"/task-queue").status_code in (401,403)
        queue = client.get(path+"/task-queue", headers=auth).json()
        assert [r["request_id"] for r in queue["entries"]] == ids
        assert client.post(path.replace("alpha","beta")+"/tasks/requests/"+ids[0]+"/cancel",
                           headers=auth, json={"confirmed": True}).status_code == 409
        assert client.post(path+"/tasks/requests/"+ids[0]+"/cancel", headers=auth,
                           json={"confirmed": True}).json()["status"] == "canceled"
        active.clear()
        controller.queue_tick()
        controller.queue_tick()
        assert starts == [("alpha", "fillCityWarehouse",
                           {**draft, "reviewed_sources": [{"city_id": 101, "amount": 80}]}, ids[1])]
        assert client.get(path+"/task-queue", headers=auth).json()["entries"] == []
        events = client.get(path+"/activity", headers=auth).json()["events"]
        assert {r["request_id"]:r["status"] for r in events} == {ids[0]:"canceled",ids[1]:"started"}
    finally:
        controller.close()

def test_distribution_balances_complete_scope_and_exact_cargo():
    from copy import deepcopy

    draft = {**DRAFT, "cities_ids": [101, 102, 103]}
    plan = {**PLAN, "city_balances": [
        {"city_id": 101, "name": "Athens", "stock": 400, "space": 100},
        {"city_id": 102, "name": "Sparta", "stock": 25, "space": 500},
        {"city_id": 103, "name": "Thebes", "stock": 70, "space": 100},
    ]}
    rows = distribution_balances(draft, plan)
    assert [(r["stock"], r["sent"], r["received"], r["after"]) for r in rows] == [
        (400, 200, 0, 200), (25, 0, 200, 225), (70, 0, 0, 70)]
    assert distribution_balances(DRAFT, PLAN) == []
    for key, value in (("city_id", 999), ("stock", 399), ("name", "Other")):
        bad = deepcopy(plan)
        bad["city_balances"][0][key] = value
        with pytest.raises(ValueError):
            validate_distribution(draft, bad)
    bad = deepcopy(plan)
    bad["city_balances"].pop()
    with pytest.raises(ValueError):
        validate_distribution(draft, bad)
    bad = deepcopy(plan)
    bad["city_balances"][1]["space"] = 499
    with pytest.raises(ValueError):
        validate_distribution(draft, bad)
