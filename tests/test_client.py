"""Read-only HTTP client tests using mock transport; no socket is opened."""

from __future__ import annotations

import json

import httpx
import pytest

from daedalus.client import APIConnectionError, DaedalusClient

TOKEN = "x" * 48


def mock_client(handler) -> DaedalusClient:
    return DaedalusClient(
        "http://127.0.0.1:8765",
        TOKEN,
        transport=httpx.MockTransport(handler),
    )


def test_client_uses_bearer_auth_and_returns_account_metadata():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("Authorization")))
        return httpx.Response(
            200,
            json={"accounts": [{"id": "alpha", "world": "s301-en", "session_status": "not_connected"}]},
        )

    with mock_client(handler) as client:
        accounts = client.accounts()
        assert accounts[0]["id"] == "alpha"
    assert seen == [("GET", "/api/v1/accounts", f"Bearer {TOKEN}")]


def test_client_supports_capability_and_warehouse_calls():
    def handler(request):
        if request.url.path == "/api/v1/capabilities":
            return httpx.Response(200, json={"operations": [], "structured_engine_dispatch": False})
        if request.url.path == "/api/v1/warehouses/alpha":
            return httpx.Response(200, json={"account_id": "alpha", "cities": []})
        if request.url.path == "/api/v1/accounts/alpha/session":
            return httpx.Response(200, json={"account_id": "alpha", "session_status": "paused"})
        return httpx.Response(404)

    client = mock_client(handler)
    assert client.capabilities()["structured_engine_dispatch"] is False
    with pytest.raises(APIConnectionError, match="invalid warehouse"):
        client.warehouses("alpha")
    assert client.account_session("alpha")["session_status"] == "paused"
    client.close()


def test_http_errors_hide_server_body_and_token():
    secret_text = "private-game-cookie-should-never-be-logged"

    def handler(_request):
        return httpx.Response(503, text=secret_text)

    client = mock_client(handler)
    with pytest.raises(APIConnectionError, match="not available") as error:
        client.warehouses("alpha")
    assert error.value.status_code == 503
    assert secret_text not in str(error.value)
    assert TOKEN not in repr(client)
    client.close()


def test_untrusted_insecure_http_endpoints_rejected():
    for server in (
        "http://myserver.example",
        "http://localhost.evil.example",
        "http://192.168.1.5:8765",
        "ftp://127.0.0.1",
        "http://token:secret@localhost:8765",
        "http://localhost:8765/?token=secret",
        "http://localhost:8765/api",
    ):
        with pytest.raises(ValueError):
            DaedalusClient(server, TOKEN)


def test_https_endpoint_and_ipv6_loopback_allowed():
    client = DaedalusClient(
        "https://example.org",
        TOKEN,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"service": "daedalus"})),
    )
    assert client.health()["service"] == "daedalus"
    client.close()
    client = DaedalusClient(
        "http://[::1]:8765",
        TOKEN,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"service": "daedalus"})),
    )
    assert client.health()["service"] == "daedalus"
    client.close()


def test_bad_json_and_shape_return_safe_errors():
    for payload in ("not json", json.dumps(["not-object"]), json.dumps({"accounts": "oops"})):
        client = mock_client(lambda _request, content=payload: httpx.Response(200, text=content))
        with pytest.raises(APIConnectionError):
            client.accounts()
        client.close()


def test_client_rejects_bad_account_id_before_network():
    client = mock_client(lambda request: (_ for _ in ()).throw(AssertionError("network called")))
    with pytest.raises(ValueError, match="Invalid account ID"):
        client.warehouses("../invalid")
    with pytest.raises(ValueError, match="Invalid account ID"):
        client.account_session("A")
    client.close()


def test_client_refuses_short_or_control_character_token():
    for token in ("short", "x" * 32 + "\n"):
        with pytest.raises(ValueError):
            DaedalusClient("http://localhost:8765", token)


def test_readonly_desktop_client_attached_engine_cities():
    def handler(request):
        if request.url.path == "/api/v1/engine/connected-accounts":
            return httpx.Response(200, json={"connected_account_ids": ["alpha"]})
        if request.url.path == "/api/v1/accounts/alpha/cities":
            return httpx.Response(200, json={"account_id": "alpha", "cities": [
                {"id": 42, "name": "Athens", "coords": "1:2", "tradegood": "wine"}
            ]})
        return httpx.Response(404)

    with mock_client(handler) as client:
        assert client.connected_accounts() == ["alpha"]
        assert client.cities("alpha")[0]["name"] == "Athens"
        with pytest.raises(ValueError):
            client.cities("../invalid")


def test_desktop_start_list_stop_use_bearer_and_scoped_json():
    task_id = "f" * 24
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("Authorization")))
        if request.url.path.endswith("/task-control"):
            return httpx.Response(200, json={"enabled": True, "requires_existing_session": True})
        if request.method == "POST" and request.url.path.endswith("/tasks"):
            payload = json.loads(request.content)
            assert payload == {
                "task": "alertAttacks", "config": {"minutes": 10},
                "request_id": "12345678-1234-4123-8123-123456789abc",
                "confirmed": True,
            }
            return httpx.Response(200, json={"task_id": task_id, "pid": 81001, "status": "started"})
        if request.method == "GET":
            return httpx.Response(200, json={
                "engine_tasks": [{"task_id": task_id, "task": "alertAttacks", "status": "running"}],
                "requests": [],
            })
        if request.method == "POST" and request.url.path.endswith("/stop"):
            return httpx.Response(200, json={"task_id": task_id, "status": "stopped"})
        return httpx.Response(404)

    with mock_client(handler) as client:
        assert client.task_control_status()["enabled"]
        started = client.start_task(
            "alpha", "alertAttacks", {"minutes": 10},
            "12345678-1234-4123-8123-123456789abc", confirmed=True,
        )
        assert started["task_id"] == task_id
        assert client.tasks("alpha")["engine_tasks"][0]["task_id"] == task_id
        assert client.stop_task("alpha", task_id)["status"] == "stopped"
    assert [entry[0] for entry in seen] == ["GET", "POST", "GET", "POST"]
    assert all(entry[2] == f"Bearer {TOKEN}" for entry in seen)
    assert seen[1][1] == "/api/v1/accounts/alpha/tasks"


def test_desktop_task_errors_redact_server_replies():
    body = "sensitive-cookie-do-not-display"
    with mock_client(lambda request: httpx.Response(503, text=body)) as client:
        with pytest.raises(APIConnectionError) as error:
            client.start_task("alpha", "alertAttacks", {},
                              request_id="12345678-1234-4123-8123-123456789abc", confirmed=True)
        assert body not in str(error.value)
        assert error.value.status_code == 503
        with pytest.raises(ValueError):
            client.stop_task("alpha", "-1")


def test_account_config_client_uses_authorized_revision_and_confirmation():
    import hashlib

    revision = hashlib.sha256(b"synthetic").hexdigest()
    rows = [{"id": "alpha", "world": "s301-en", "player": "Example",
             "label": "Example", "enabled": True}]
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("Authorization")))
        if request.method == "GET":
            return httpx.Response(200, json={
                "enabled": True, "revision": revision, "accounts": rows,
            })
        assert json.loads(request.content) == {
            "revision": revision, "accounts": rows, "confirmed": True,
        }
        return httpx.Response(200, json={
            "enabled": True, "revision": "a" * 64, "accounts": rows,
        })

    with mock_client(handler) as client:
        assert client.account_config()["revision"] == revision
        assert client.replace_account_config(revision, rows, confirmed=True)["revision"] == "a" * 64
        with pytest.raises(ValueError):
            client.replace_account_config(revision, rows, confirmed=False)
    assert [method for method, _, _ in seen] == ["GET", "PUT"]
    assert all(token == f"Bearer {TOKEN}" for _, _, token in seen)


def test_account_editing_client_recognizes_old_backend_and_redacts_rejection():
    secret = "cookie-private-should-not-appear"

    def handler(request):
        if request.method == "GET":
            return httpx.Response(404, text=secret)
        return httpx.Response(409, text=secret)

    with mock_client(handler) as client:
        assert client.account_config()["enabled"] is False
        with pytest.raises(APIConnectionError) as error:
            client.replace_account_config("a" * 64, [], confirmed=True)
        assert error.value.status_code == 409
        assert secret not in str(error.value)


def test_assistance_client_reads_nonsecret_status_and_confirms_only_manual_step():
    from uuid import uuid4

    ticket_id = str(uuid4())
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("Authorization")))
        if request.method == "GET":
            return httpx.Response(200, json={"enabled": True, "account_id": "alpha", "ticket": {
                "ticket_id": ticket_id, "reason": "manual_challenge",
                "state": "waiting_operator",
            }})
        assert json.loads(request.content) == {"confirmed": True}
        return httpx.Response(200, json={"enabled": True, "account_id": "alpha", "ticket": {
            "ticket_id": ticket_id, "reason": "manual_challenge",
            "state": "operator_ready",
        }})

    with mock_client(handler) as client:
        assert client.auth_assistance("alpha")["ticket"]["reason"] == "manual_challenge"
        assert client.approve_auth_assistance("alpha", ticket_id, confirmed=True)["ticket"][
            "state"
        ] == "operator_ready"
        with pytest.raises(ValueError):
            client.approve_auth_assistance("alpha", ticket_id, confirmed=False)
        with pytest.raises(ValueError):
            client.approve_auth_assistance("alpha", "invalid", confirmed=True)
        with pytest.raises(ValueError):
            client.auth_assistance("../bad")
    assert [item[0] for item in seen] == ["GET", "POST"]
    assert all(item[2] == f"Bearer {TOKEN}" for item in seen)


def test_assistance_client_handles_unsupported_and_redacted_errors():
    secret = "private-session-cookie"

    def handler(request):
        return httpx.Response(404 if request.method == "GET" else 409, text=secret)

    with mock_client(handler) as client:
        assert client.auth_assistance("alpha")["enabled"] is False
        with pytest.raises(APIConnectionError) as error:
            client.approve_auth_assistance(
                "alpha", "12345678-1234-4123-8123-123456789abc", confirmed=True,
            )
        assert error.value.status_code == 409
        assert secret not in str(error.value)


def test_monitoring_client_uses_bearer_and_separate_confirmation():
    import uuid

    ticket_id = str(uuid.uuid4())
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("Authorization")))
        if request.method == "GET":
            return httpx.Response(200, json={
                "enabled": True,
                "tickets": [{
                    "account_id": "alpha", "ticket_id": ticket_id,
                    "reason": "session_expired", "state": "waiting_operator",
                }],
            })
        assert json.loads(request.content) == {"confirmed": True}
        return httpx.Response(200, json={
            "account_id": "alpha", "status": "monitoring_existing_session",
        })

    with mock_client(handler) as client:
        assert client.pending_assistance()["tickets"][0]["ticket_id"] == ticket_id
        assert client.monitor_existing_account("alpha", confirmed=True)["status"] == (
            "monitoring_existing_session"
        )
        with pytest.raises(ValueError):
            client.monitor_existing_account("alpha", confirmed=False)
        with pytest.raises(ValueError):
            client.monitor_existing_account("../other", confirmed=True)
    assert [row[0] for row in seen] == ["GET", "POST"]
    assert all(row[2] == f"Bearer {TOKEN}" for row in seen)


def test_monitor_client_detects_cross_account_notifications_and_error_redacts():
    fake_secret = "private_game_cookie"

    def invalid(request):
        if request.method == "GET":
            return httpx.Response(200, json={
                "enabled": True, "tickets": [{
                    "account_id": "alpha", "ticket_id": fake_secret,
                    "reason": "session_expired", "state": "waiting_operator",
                }],
            })
        return httpx.Response(409, text=fake_secret)

    with mock_client(invalid) as client:
        with pytest.raises(APIConnectionError, match="invalid assistance notification"):
            client.pending_assistance()
        with pytest.raises(APIConnectionError) as err:
            client.monitor_existing_account("alpha", confirmed=True)
        assert err.value.status_code == 409
        assert fake_secret not in str(err.value)


def test_monitoring_client_graceful_fallback_on_older_backend():
    with mock_client(lambda _req: httpx.Response(404)) as client:
        assert client.pending_assistance() == {"enabled": False, "tickets": []}


def test_only_fixed_task_prerequisite_errors_are_shown_to_user():
    def respond(req):
        if req.method == "GET":
            return httpx.Response(200, json={"account_id": "alpha", "task": "alertAttacks",
                    "ready": False, "reason": "notifications_required", "checked": ["notifications"],
                    "unresolved_request": False})
        return httpx.Response(409, json={"detail":
            "Configure Telegram or Discord notifications before starting this alert"})
    with mock_client(respond) as client:
        assert client.task_preflight("alpha", "alertAttacks")["ready"] is False
        with pytest.raises(APIConnectionError, match="Configure Telegram or Discord"):
            client.start_task("alpha", "alertAttacks", {},
                "12345678-1234-4123-8123-123456789abc", confirmed=True)
    with mock_client(lambda _r: httpx.Response(409,json={"detail": "private-secret-cookie"})) as c:
        with pytest.raises(APIConnectionError) as err:
            c.start_task("alpha", "alertAttacks", {},
                "12345678-1234-4123-8123-123456789abc", confirmed=True)
        assert "private-secret" not in str(err.value)


def test_readonly_building_api_client_refuses_wrong_account_and_synthetic_data():
    seen = []
    def handler(request):
        seen.append(request.url.path)
        if request.url.path.endswith("/cities/42/buildings"):
            return httpx.Response(200, json={
                "account_id": "alpha", "city_id": 42, "available": True,
                "buildings": [{"position": 1, "name": "Town Hall", "level": 12,
                              "building": "townHall", "busy": False, "can_upgrade": True}]
            })
        return httpx.Response(404)
    with mock_client(handler) as client:
        assert client.buildings("alpha", 42)[0]["level"] == 12
        with pytest.raises(ValueError, match="Invalid building inventory"):
            client.buildings("../other", 42)
        with pytest.raises(ValueError, match="Invalid building inventory"):
            client.buildings("alpha", -1)
        assert seen == ["/api/v1/accounts/alpha/cities/42/buildings"]

    def fake(_request):
        return httpx.Response(200, json={"account_id": "alpha", "city_id": 42,
                                         "available": False, "buildings": []})
    with mock_client(fake) as client, pytest.raises(APIConnectionError, match="unavailable"):
        client.buildings("alpha", 42)


def test_construction_preview_client_is_account_scoped_and_post_only():
    sent = []
    def handler(request):
        sent.append((request.method, request.url.path, request.headers.get("Authorization")))
        if request.method != "POST":
            return httpx.Response(405)
        assert json.loads(request.content) == {
            "upgrades": [{"position": 4, "target_level": 12}]
        }
        return httpx.Response(200, json={
            "account_id": "alpha", "city_id": 42, "ready": True,
            "costs": [1000, 0, 0, 0, 0], "missing": [0, 0, 0, 0, 0],
            "available": [5000, 0, 0, 0, 0], "estimated_seconds": 120,
            "config": {"city_id": 42, "city_name": "Athens"},
        })
    with mock_client(handler) as client:
        result = client.construction_preview(
            "alpha", 42, [{"position": 4, "target_level": 12}],
        )
        assert result["ready"]
        for account, city, upgrades in (
            ("../other", 42, [{"position": 4, "target_level": 12}]),
            ("alpha", -1, [{"position": 4, "target_level": 12}]),
            ("alpha", 42, [{"position": "invalid", "target_level": 12}]),
        ):
            with pytest.raises(ValueError, match="Invalid construction preview"):
                client.construction_preview(account, city, upgrades)
    assert sent == [
        ("POST", "/api/v1/accounts/alpha/cities/42/construction-preview", f"Bearer {TOKEN}")
    ]


def test_construction_preview_rejects_wrong_account_or_fabricated_shape():
    for response in (
        {"account_id": "beta", "city_id": 42, "ready": True, "costs": [0] * 5,
         "missing": [0] * 5, "available": [0] * 5, "estimated_seconds": 0, "config": {}},
        {"account_id": "alpha", "city_id": 42, "ready": "yes", "costs": [0] * 5,
         "missing": [0] * 5, "available": [0] * 5, "estimated_seconds": 0, "config": {}},
        {"account_id": "alpha", "city_id": 42, "ready": True, "costs": [],
         "missing": [0] * 5, "available": [0] * 5, "estimated_seconds": 0, "config": {}},
    ):
        with mock_client(lambda _request, data=response: httpx.Response(
            200, json=data,
        )) as client, pytest.raises(APIConnectionError, match="invalid construction preview"):
            client.construction_preview(
                "alpha", 42, [{"position": 4, "target_level": 12}],
            )


def test_client_trainable_units_use_only_verified_account_and_mode():
    seen = []
    def handler(request):
        seen.append((request.method, str(request.url)))
        return httpx.Response(200, json={
            "account_id": "alpha", "city_id": 42, "train_troops": True,
            "city": {"id": "42", "cityName": "Athens", "pos": "3"},
            "units": [], "available": [0] * 5, "free_citizens": 0,
        })
    with mock_client(handler) as client:
        result = client.trainable_units("alpha", 42, train_troops=True)
        assert result["city"]["cityName"] == "Athens"
        with pytest.raises(ValueError, match="Invalid training unit scope"):
            client.trainable_units("alpha", 42, train_troops="troops")
        with pytest.raises(ValueError, match="Invalid training unit scope"):
            client.trainable_units("other/evil", 42, train_troops=False)
    assert len(seen) == 1
    assert seen[0][0] == "GET"
    assert seen[0][1].endswith(
        "/api/v1/accounts/alpha/cities/42/trainable-units?train_troops=true"
    )


def test_client_trainable_catalog_wrong_account_rejected():
    with mock_client(lambda _r: httpx.Response(200, json={
        "account_id": "beta", "city_id": 42, "train_troops": True,
        "city": {}, "units": [], "available": [0] * 5, "free_citizens": 0,
    })) as client, pytest.raises(APIConnectionError, match="invalid trainable"):
        client.trainable_units("alpha", 42, train_troops=True)


@pytest.mark.parametrize("path, status, detail", [
    ("accounts/alpha/cities/1/worker-plan", 503, "Protected production journal unavailable"),
    ("accounts/alpha/cities/1/worker-plan", 503, "Current worker allocations unavailable"),
    ("accounts/alpha/cities/1/construction-preview", 503, "Authenticated construction preview unavailable"),
    ("accounts/alpha/cities/1/worker-plan", 422, "Worker preview rejected"),
])
def test_planner_errors_are_audited(path, status, detail):
    with (
        mock_client(lambda _: httpx.Response(status, json={"detail": detail})) as client,
        pytest.raises(APIConnectionError, match=detail),
    ):
        client._write(path, {})


def test_planner_error_never_discloses_untrusted_detail():
    with mock_client(lambda _: httpx.Response(503, json={"detail": "private-session-data"})) as client:
        with pytest.raises(APIConnectionError, match="Backend task request was rejected") as error:
            client._write("accounts/alpha/cities/1/worker-plan", {})
        assert "private-session-data" not in str(error.value)


@pytest.mark.parametrize("preset", ["legacy", "normal", "extra"])
def test_worker_http_contract_preserves_typed_drafts_and_scope(preset):
    from ikabot.function.productionWorkforce import plan_city_production

    task = "modifyProduction"
    if preset == "legacy":
        draft = {"percentage": 100, "project": "resource", "overcharge": False}
        preview = {"task": task, "city_id": 7, "city_name": "Synthetic", "percentage": 100,
                   "project": "resource", "overcharge": False, "maximum": 700, "extra": 100,
                   "current": 400, "target": 700, "ready": True}
    else:
        policy = {"resource": "crystal", "mode": "maximum", "amount": None,
                  "overcharge": preset == "extra", "available_only": False, "allow_fallback": True}
        draft = {"priority": [{"city_id": 7, "draft": policy}]}
        observed = {"city_id": 7, "island_id": 2, "luxury": "crystal", "free_citizens": 200,
                    "sites": {"resource": {"available": True, "maximum": 700, "extra": 100, "current": 600},
                              "tradegood": {"available": True, "maximum": 750, "extra": 150, "current": 400}}}
        preview = {"task": task, "city_id": 7, "ready": True, "plans": [plan_city_production(observed, policy)]}
    wrong_scope = [False]
    calls = []

    def handler(request):
        calls.append(request.url.path)
        assert request.method == "POST"
        assert request.url.path == "/api/v1/accounts/alpha/cities/7/worker-plan"
        assert json.loads(request.content) == {"task": task, "draft": draft}
        return httpx.Response(200, json={**preview, "account_id": "beta" if wrong_scope[0] else "alpha",
                                         "preview_id": "x" * 43, "expires_in": 120})

    with mock_client(handler) as client:
        assert client.worker_preview("alpha", 7, task, draft)["account_id"] == "alpha"
        wrong_scope[0] = True
        with pytest.raises(APIConnectionError, match="invalid worker preview"):
            client.worker_preview("alpha", 7, task, draft)
        count = len(calls)
        with pytest.raises(ValueError):
            client.worker_preview("alpha", True, task, draft)
        with pytest.raises(ValueError):
            client.worker_preview("alpha", 7, task, {"percentage": "100", "project": "resource", "overcharge": False})
        assert len(calls) == count


def _review_route_cases():
    from daedalus.reviewed_batch import REVIEW_ENDPOINTS

    return sorted(REVIEW_ENDPOINTS.items())


@pytest.mark.parametrize("task,endpoint", _review_route_cases())
def test_each_reviewed_command_uses_its_scoped_route_and_receipts(task, endpoint):
    from uuid import UUID

    from daedalus.reviewed_batch import dispatch_reviewed_batch

    rows = [{"account_id": aid, "task": task, "preview_id": char * 43}
            for aid, char in (("alpha", "a"), ("beta", "b"))]
    calls = []
    sent = []

    def handler(request):
        assert request.method == "POST"
        data = json.loads(request.content)
        calls.append(request.url.path)
        if request.url.path == "/api/v1/tasks/reviewed-batch-check":
            assert data == {"entries": rows}
            return httpx.Response(200, json={"account_ids": ["alpha", "beta"], "blocked": []})
        row = rows[len(sent)]
        aid = row["account_id"]
        assert request.url.path == f"/api/v1/accounts/{aid}/tasks/{endpoint}"
        rid = data["request_id"]
        assert UUID(rid).version == 4
        expected = {"preview_id": row["preview_id"], "request_id": rid, "confirmed": True}
        if endpoint == "worker-start":
            expected["task"] = task
        assert data == expected
        sent.append(rid)
        return httpx.Response(200, json={"account_id": aid, "task": task, "request_id": rid,
                                         "status": "started" if aid == "alpha" else "queued"})

    with mock_client(handler) as client:
        result = dispatch_reviewed_batch(client, rows)
    assert len(calls) == 3 and len(set(sent)) == 2
    assert result["account_ids"] == ["alpha", "beta"]
    assert result["submitted"] == [{"account_id": aid, "request_id": rid, "status": status}
                                   for aid, rid, status in zip(("alpha", "beta"), sent, ("started", "queued"), strict=True)]
    assert result["halted"] is None and not result["blocked"]

@pytest.mark.parametrize("status,body,retainable", [
    (200, {"schema_version": 2, "account_ids": ["alpha"], "pages": [],
           "unavailable_account_ids": ["alpha"]}, ["alpha"]),
    (200, {"schema_version": 2, "account_ids": ["beta"], "pages": [],
           "unavailable_account_ids": ["beta"]}, []),
    (401, {}, []),
    (503, {}, []),
])
def test_logical_scope_retains_only_authorized_group_unavailability(status, body, retainable):
    with mock_client(lambda _: httpx.Response(status, json=body)) as client:
        result = client.logical_tasks_scope(["alpha"])
    assert result == {"pages": [], "unavailable": ["alpha"], "retainable": retainable}


def test_combined_receipt_scope_reads_only_requested_accounts_and_rejects_foreign_pages():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, dict(request.url.params)))
        aid = request.url.path.split("/")[-2]
        if aid == "gamma":
            return httpx.Response(503)
        return httpx.Response(200, json={"account_id": aid if aid == "alpha" else "foreign",
                                         "events": [], "next_before": None})

    with mock_client(handler) as client:
        result = client.activity_scope(["alpha", "beta", "gamma"], status="started")
        assert result == {"pages": [{"account_id": "alpha", "events": [], "next_before": None}],
                          "unavailable": ["beta", "gamma"]}
        with pytest.raises(ValueError):
            client.activity_scope(["alpha", "alpha"])
        with pytest.raises(ValueError):
            client.activity_scope(["../foreign"])
    assert seen == [("GET", f"/api/v1/accounts/{aid}/activity", {"limit": "10", "status": "started"})
                    for aid in ("alpha", "beta", "gamma")]


@pytest.mark.parametrize("failure", ["transport", "authorization"])
def test_combined_receipt_scope_stops_on_connection_wide_failure(failure):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if failure == "transport":
            raise httpx.ConnectError("synthetic unavailable", request=request)
        return httpx.Response(401)

    with mock_client(handler) as client:
        assert client.activity_scope(["alpha", "beta"]) == {
            "pages": [], "unavailable": ["alpha", "beta"],
        }
    assert seen == ["/api/v1/accounts/alpha/activity"]


def test_combined_receipt_scope_discards_prior_pages_on_revocation():
    def handler(request):
        if request.url.path.endswith("/alpha/activity"):
            return httpx.Response(200, json={"account_id": "alpha", "events": [], "next_before": None})
        return httpx.Response(401)

    with mock_client(handler) as client:
        assert client.activity_scope(["alpha", "beta", "gamma"]) == {
            "pages": [], "unavailable": ["alpha", "beta", "gamma"],
        }
        with pytest.raises(ValueError):
            client.activity_scope([f"account-{i}" for i in range(33)])
