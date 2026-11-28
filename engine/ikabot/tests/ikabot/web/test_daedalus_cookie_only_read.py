"""Cookie-only IkaBot reads never spawn a new login or kill the IPC worker.

This test exercises the real Session.get path which was crashing the live
browser-cookie child on its first cities/warehouse read. No external traffic.
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from ikabot.web.session import Session


class FakeHTTP:
    def __init__(self, *, status=200, text="<html>city</html>", host="s301-en.ikariam.gameforge.com"):
        self.calls = []
        self.status = status
        self.text = text
        self.host = host

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return SimpleNamespace(
            url=f"https://{self.host}/index.php?view=city",
            status_code=self.status, text=self.text,
            content=self.text.encode(), history=[],
        )


def session_with_existing_cookie(http):
    session = Session.__new__(Session)
    session.urlBase = "https://s301-en.ikariam.gameforge.com/index.php?"
    session.host = "s301-en.ikariam.gameforge.com"
    session.s = http
    session._daedalus_cookies_only = True
    return session


def test_cookie_only_city_read_skips_legacy_relogin_and_keeps_worker_alive():
    http = FakeHTTP()
    session = session_with_existing_cookie(http)
    with patch.object(Session, "_Session__checkCookie",
                      side_effect=AssertionError("Never try a Gameforge login")):
        result = session.get("view=city&cityId=123")
    assert result == "<html>city</html>"
    assert http.calls == [(
        "https://s301-en.ikariam.gameforge.com/index.php?view=city&cityId=123",
        {"params": {}, "allow_redirects": False, "verify": True, "timeout": 12},
    )]


def test_cookie_only_warehouse_noindex_request_remains_same_world():
    http = FakeHTTP()
    session = session_with_existing_cookie(http)
    assert session.get("view=warehouse&cityId=123&position=10", noIndex=True)
    assert http.calls[0][0] == (
        "https://s301-en.ikariam.gameforge.com/?view=warehouse&cityId=123&position=10"
    )
    assert http.calls[0][1]["allow_redirects"] is False


@pytest.mark.parametrize("status,body,host", [
    (302, "<html>redirect</html>", "s301-en.ikariam.gameforge.com"),
    (200, "index.php?logout", "s301-en.ikariam.gameforge.com"),
    (200, "<html>not our world</html>", "lobby.ikariam.gameforge.com"),
])
def test_cookie_only_bad_or_rotated_page_fails_closed_not_sys_exit(status, body, host):
    http = FakeHTTP(status=status, text=body, host=host)
    session = session_with_existing_cookie(http)
    with pytest.raises(RuntimeError, match="no longer available"):
        session.get("view=city&cityId=123")


def test_cookie_only_request_rejects_cross_origin_override():
    http = FakeHTTP()
    session = session_with_existing_cookie(http)
    with pytest.raises(ValueError, match="Unsupported"):
        session.get("https://other-site.example/?view=city")
    assert http.calls == []


def test_reviewed_cookie_transport_attests_identity_and_posts_once():
    from ikabot.config import actionRequest
    from unittest.mock import Mock

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> currentCityId: 123, actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text="[]", content=b"[]", history=[]))
    params = {"action": "transportOperations", "function": "loadTransportersWithFreight",
              "actionRequest": actionRequest, "cargo_resource": 50, "currentCityId": "123"}
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("relogin")):
        assert session.post(params=params, retry_on_failure=False) == "[]"
    http.post.assert_called_once_with(session.urlBase, data={}, params=dict(params, actionRequest="abcdefgh1234"),
                                     allow_redirects=False, verify=True, timeout=12)
    assert params["actionRequest"] == actionRequest


def test_reviewed_cookie_transport_never_retries_timeout_or_wrong_identity():
    import requests
    from ikabot.config import actionRequest
    from unittest.mock import Mock

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(side_effect=requests.Timeout("private details"))
    params = {"action": "header", "function": "changeCurrentCity", "actionRequest": actionRequest}
    with pytest.raises(RuntimeError, match="uncertain"):
        session._daedalus_reviewed_transport_post(params)
    assert http.post.call_count == 1
    session.username = "DifferentPlayer"
    with pytest.raises(RuntimeError, match="verification failed"):
        session._daedalus_reviewed_transport_post(params)
    assert http.post.call_count == 1


def test_reviewed_cookie_transport_refuses_changed_source_before_post():
    from ikabot.config import actionRequest
    from unittest.mock import Mock
    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> currentCityId: 456, actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock()
    with pytest.raises(RuntimeError, match="source context changed"):
        session._daedalus_reviewed_transport_post({
            "action": "transportOperations", "function": "loadTransportersWithFreight",
            "actionRequest": actionRequest, "currentCityId": "123"})
    http.post.assert_not_called()


def test_cookie_transport_standard_post_refuses_implicit_retry():
    from ikabot.config import actionRequest
    from unittest.mock import Mock

    http = FakeHTTP()
    session = session_with_existing_cookie(http)
    http.post = Mock()
    with pytest.raises(ValueError, match="one bounded standard POST"):
        session.post(params={"action": "transportOperations",
                             "function": "loadTransportersWithFreight",
                             "actionRequest": actionRequest})
    http.post.assert_not_called()


def test_upstream_advisor_ajax_post_is_read_only_and_never_reauthenticates():
    from unittest.mock import Mock
    from ikabot.config import actionRequest
    from ikabot.helpers.fleetAdvisor import advisor_data

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text="[]", content=b"[]", history=[]))
    url = ("view=militaryAdvisor&oldView=city&oldBackgroundView=city&backgroundView=city"
           f"&currentCityId=123&actionRequest={actionRequest}&ajax=1")
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("relogin")):
        assert advisor_data(session, 123, ajax=True) == []
        http.post.assert_called_once_with(
            session.urlBase + url.replace(actionRequest, "abcdefgh1234"),
            data={}, params={}, verify=True, timeout=12, allow_redirects=False)
        with pytest.raises(ValueError, match="Unsupported cookie-only advisor request"):
            session.post(url + "&action=transportOperations")
        with pytest.raises(ValueError, match="Unsupported cookie-only advisor options"):
            session.post(url, params={"action": "transportOperations"})
    assert http.post.call_count == 1


@pytest.mark.parametrize("troops,view", [(True, "barracks"), (False, "shipyard")])
def test_actual_upstream_training_wait_through_cookie_session(troops, view):
    import json
    from unittest.mock import Mock
    from ikabot.function import trainArmy
    from ikabot.config import actionRequest

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    reply = json.dumps([["updateGlobalData", {"time": 1000}],
                        ["changeView", [None, "'buildProgress', 1120,"]]])
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text=reply, content=reply.encode(), history=[]))
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("relogin")), \
         patch.object(trainArmy, "wait") as wait:
        trainArmy.waitForTraining(session, {"id": "123", "pos": "4"}, troops)
    wait.assert_called_once_with(125)
    expected = {"view": view, "cityId": "123", "position": "4", "backgroundView": "city",
                "currentCityId": "123", "actionRequest": "abcdefgh1234", "ajax": "1"}
    http.post.assert_called_once_with(session.urlBase, data={}, params=expected,
                                     verify=True, timeout=12, allow_redirects=False)
    with pytest.raises(ValueError, match="Unsupported cookie-only queue view"):
        session.post(params={**expected, "action": "CityScreen", "actionRequest": actionRequest})
    assert http.post.call_count == 1


def test_actual_upstream_workshop_wait_through_cookie_session():
    import json
    from unittest.mock import Mock
    from ikabot.function import UpgradeUnits

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    session.setStatus = Mock()
    busy = json.dumps([["updateTemplateData", {"inProgress": {"endTime": 1120}, "currentdate": 1000}]])
    ready = json.dumps([["updateTemplateData", {"currentdate": 1120}]])
    http.post = Mock(side_effect=[SimpleNamespace(url=session.urlBase, status_code=200,
        text=x, content=x.encode(), history=[]) for x in (busy, ready)])
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("relogin")), \
         patch.object(UpgradeUnits.time, "sleep") as wait:
        UpgradeUnits.wait_for_upgrade_completion(session, "123", "4", "tabUnits")
    wait.assert_called_once_with(120)
    assert http.post.call_count == 2
    assert all(c.kwargs["params"]["view"] == "workshop" for c in http.post.call_args_list)


def test_actual_upstream_miracle_wait_through_cookie_session():
    import json
    from unittest.mock import Mock
    from ikabot.function import activateMiracle

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    session.setStatus = Mock()
    cooldown = json.dumps([[], [], ["updateTemplateData", {"timer": {
        "countdown": {"enddate": 1120, "currentdate": 1000}}}]])
    ready = json.dumps([[], [], ["updateTemplateData", {"js_WonderViewButton": {"buttonState": "enabled"}}]])
    http.post = Mock(side_effect=[SimpleNamespace(url=session.urlBase, status_code=200,
        text=x, content=x.encode(), history=[]) for x in (cooldown, ready)])
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("relogin")), \
         patch.object(activateMiracle, "wait") as wait, \
         patch.object(activateMiracle, "sendToBotDebug"):
        activateMiracle.wait_for_miracle(session, {"ciudad": {"id": "123", "pos": "4"}, "wonderName": "Example"})
    wait.assert_called_once_with(125)
    assert http.post.call_count == 2
    assert all(c.kwargs["params"]["view"] == "temple" for c in http.post.call_args_list)


@pytest.mark.parametrize("view,extra,no_index", [
    ("buildingGround", {"position": 4}, True),
    ("branchOffice", {"position": 4, "activeTab": "bargain", "type": 444,
                      "searchResource": "resource", "range": 3, "templateView": "branchOffice",
                      "currentTab": "bargain"}, False),
    ("branchOfficeOwnOffers", {"position": 4, "activeTab": "tab_branchOfficeOwnOffers",
                               "templateView": "branchOfficeOwnOffers",
                               "currentTab": "tab_branchOfficeOwnOffers"}, True),
])
def test_audited_upstream_inventory_forms_preserve_endpoint_and_parameters(view, extra, no_index):
    from unittest.mock import Mock
    from ikabot.config import actionRequest

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    base = session.urlBase.replace("index.php", "") if no_index else session.urlBase
    http.post = Mock(return_value=SimpleNamespace(
        url=base, status_code=200, text="[]", content=b"[]", history=[]))
    params = {"view": view, "cityId": "123", "currentCityId": "123",
              "backgroundView": "city", "actionRequest": actionRequest, "ajax": "1", **extra}
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
        assert session.post(params=params, noIndex=no_index) == "[]"
        with pytest.raises(ValueError, match="Unsupported"):
            session.post(params={**params, "action": "unexpected"}, noIndex=no_index)
        with pytest.raises(ValueError, match="Unsupported"):
            session.post(params={**params, "currentCityId": "456"}, noIndex=no_index)
    http.post.assert_called_once_with(base, data={}, params=dict(params, actionRequest="abcdefgh1234"),
                                     verify=True, timeout=12, allow_redirects=False)


@pytest.mark.parametrize("form,no_index", [
    ("view=saveCityBuildingsPositions&cityId=123&backgroundView=city&currentCityId=123", True),
    ("view=researchAdvisor&oldView=updateGlobalData&cityId=123&backgroundView=city&currentCityId=123&templateView=researchAdvisor", False),
    ("view=academy&cityId=123&position=4&backgroundView=city&currentCityId=123", False),
    ("view=temple&cityId=123&position=4&backgroundView=city&currentCityId=123", False),
    ("view=branchOffice&cityId=123&position=4&currentCityId=123&backgroundView=city", False),
    ("view=finances&backgroundView=city&currentCityId=123&templateView=finances", False),
    ("view=tradegood&type=1&islandId=5&cityId=123&backgroundView=island&currentIslandId=5", False),
    ("view=resource&type=resource&islandId=5&backgroundView=island&currentIslandId=5", False),
    ("view=takeOffer&destinationCityId=456&oldView=branchOffice&activeTab=bargain&cityId=123&position=4&type=444&resource=resource&backgroundView=city&currentCityId=123&templateView=branchOffice", False),
])
def test_audited_upstream_url_reads_retain_original_form(form, no_index):
    from unittest.mock import Mock
    from ikabot.config import actionRequest

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    base = session.urlBase.replace("index.php", "") if no_index else session.urlBase
    http.post = Mock(return_value=SimpleNamespace(
        url=base, status_code=200, text="[]", content=b"[]", history=[]))
    url = form + f"&actionRequest={actionRequest}&ajax=1"
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
        assert session.post(url, noIndex=no_index) == "[]"
        with pytest.raises(ValueError, match="Unsupported"):
            session.post(url + "&action=unexpected", noIndex=no_index)
        with pytest.raises(ValueError, match="Unsupported"):
            session.post(url + "&ajax=1", noIndex=no_index)
    http.post.assert_called_once_with(base + url.replace(actionRequest, "abcdefgh1234"),
                                     data={}, params={}, verify=True, timeout=12, allow_redirects=False)


def test_shared_deployment_inventory_uses_original_read_form():
    from unittest.mock import Mock
    from ikabot.config import actionRequest
    from ikabot.function import stationArmy

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text="[]", content=b"[]", history=[]))
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
        assert stationArmy._deployment_view(session, True, "456", "123") == "[]"
    http.post.assert_called_once_with(
        session.urlBase, data={}, params={"view": "deployment", "deploymentType": "army",
        "destinationCityId": "456", "backgroundView": "city", "currentCityId": "123",
        "actionRequest": "abcdefgh1234", "ajax": 1},
        verify=True, timeout=12, allow_redirects=False)
    with pytest.raises(ValueError):
        session.post(params={"view": "deployment", "deploymentType": "army",
                             "destinationCityId": "456", "backgroundView": "city",
                             "currentCityId": "123", "actionRequest": actionRequest, "ajax": 1,
                             "function": "unexpected"})
    assert http.post.call_count == 1


def test_actual_upstream_military_inventory_uses_protected_read_transport():
    import json
    from unittest.mock import Mock
    from ikabot.config import actionRequest
    from ikabot.function.viewArmy import getCityMilitaryData

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    reply = json.dumps([["updateGlobalData", {}], ["changeView", [None, "inventory"]]])
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text=reply, content=reply.encode(), history=[]))
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("relogin")):
        assert getCityMilitaryData(session, "123") == "inventory"
        expected = {"view": "cityMilitary", "activeTab": "tabUnits", "cityId": "123",
                    "currentTab": "tabUnits", "currentCityId": "123", "templateView": "cityMilitary",
                    "actionRequest": "abcdefgh1234", "ajax": "1"}
        http.post.assert_called_once_with(session.urlBase, data={}, params=expected,
                                         verify=True, timeout=12, allow_redirects=False)
        with pytest.raises(ValueError, match="Unsupported cookie-only military inventory view"):
            session.post(params={**expected, "actionRequest": actionRequest, "action": "CityScreen"})
        with pytest.raises(ValueError, match="Unsupported cookie-only military inventory view"):
            session.post(params={**expected, "actionRequest": actionRequest, "currentCityId": "456"})
    assert http.post.call_count == 1


@pytest.mark.parametrize("kind", ["build", "troops", "fleet", "layout", "resource", "tradegood", "academy", "temple", "donate", "wine", "study", "upgrade", "workshop", "miracle", "shrine"])
def test_reviewed_mutations_use_exact_upstream_forms_once(kind):
    from unittest.mock import Mock
    from ikabot.config import actionRequest
    from ikabot.function import constructBuilding, trainArmy, reorganizeCityBuildings, modifyProduction, donate, tavernManager, research, UpgradeUnits, activateMiracle, activateShrine

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> currentCityId: 123, actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    base = session.urlBase.replace("index.php", "") if kind in ("build", "layout") else session.urlBase
    http.post = Mock(return_value=SimpleNamespace(url=base, status_code=200, text="[]", content=b"[]", history=[]))
    reference = Mock()
    reference.post.return_value = "[]"
    city = {"id": "123", "pos": 4}
    def invoke(s):
        if kind == "build":
            return constructBuilding._submit_building(s, "123", 4, "7", actionRequest, reviewed=True)
        if kind in ("troops", "fleet"):
            return trainArmy.train(s, city, [{"unit_type_id": 301, "train": 7}], kind == "troops", reviewed=True)
        if kind == "layout":
            return reorganizeCityBuildings._submit_layout(s, "123", [(4, 7), (8, 9)], reviewed=True)
        if kind in ("resource", "tradegood", "academy", "temple"):
            return modifyProduction._submit_worker_assignment(s, "123", "5", kind, 4, 7, reviewed=True)
        if kind == "donate":
            return donate._submit_donation(s, "5", "resource", 10, city_id="123", reviewed=True)
        if kind == "wine":
            return tavernManager.TavernManager(s)._apply_level(city, {"position": 4}, 3, {"action_code": actionRequest}, reviewed=True)
        if kind == "workshop":
            return UpgradeUnits.send_upgrade_request(s, "123", 4, "303", "offensive", actionRequest, "tabUnits")
        if kind == "miracle":
            return activateMiracle.activateMiracleHttpCall(s, {"ciudad": city})
        if kind == "shrine":
            return activateShrine.donateShrine(s, 1, "123", 4, "Pan")
        if kind == "study":
            return research.study(s, {"js_researchAdvisorChangeResearchType1": {"ajaxrequest": "type=2"}}, 1, reviewed=True)
        return s.post("action=UpgradeExistingBuilding&actionRequest=REQUESTID&cityId=123&position=4&level=3&activeTab=tabSendTransporter&backgroundView=city&currentCityId=123&templateView=academy&ajax=1", retry_on_failure=False)

    session.setStatus = Mock()
    with patch.object(research, "getCity", return_value=city), patch.object(activateShrine, "getFavor", return_value=100):
        invoke(reference)
        with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
            invoke(session)
    args, kwargs = reference.post.call_args
    original = kwargs.get("params", {})
    expected = dict(original, actionRequest="abcdefgh1234") if original else {}
    url = args[0].replace(actionRequest, "abcdefgh1234") if args else ""
    http.post.assert_called_once_with(base + url, data={}, params=expected, verify=True, timeout=12, allow_redirects=False)
    assert any("cityId=123" in call[0] for call in http.calls)
    if original:
        with pytest.raises(ValueError):
            session.post(params={**original, "unexpected": "1"}, noIndex=kwargs.get("noIndex", False), retry_on_failure=False)
        with pytest.raises(ValueError, match="bounded"):
            session.post(params=original, noIndex=kwargs.get("noIndex", False))
        assert http.post.call_count == 1


def test_reviewed_mutation_rejects_wrong_city_wrong_player_and_timeout():
    import requests
    from unittest.mock import Mock
    from ikabot.function.trainArmy import train

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> currentCityId: 999, actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(side_effect=requests.exceptions.Timeout())
    args = (session, {"id": "123", "pos": 4}, [{"unit_type_id": 301, "train": 1}], True)
    with pytest.raises(RuntimeError, match="city context"):
        train(*args, reviewed=True)
    http.text = http.text.replace("999", "123").replace("ExamplePlayer", "OtherPlayer")
    with pytest.raises(RuntimeError, match="account verification"):
        train(*args, reviewed=True)
    http.post.assert_not_called()
    http.text = http.text.replace("OtherPlayer", "ExamplePlayer")
    with pytest.raises(RuntimeError, match="uncertain"):
        train(*args, reviewed=True)
    assert http.post.call_count == 1


def test_original_tavern_read_has_no_extra_token():
    from unittest.mock import Mock
    from ikabot.function.tavernManager import TavernManager

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(return_value=SimpleNamespace(url=session.urlBase, status_code=200, text="[]", content=b"[]", history=[]))
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
        TavernManager(session)._get_tavern_data({"id": "123"}, {"position": 4})
    http.post.assert_called_once_with(session.urlBase, data={}, params={"view": "tavern", "cityId": "123", "position": 4, "backgroundView": "city", "currentCityId": "123", "ajax": "1"}, verify=True, timeout=12, allow_redirects=False)


def test_reviewed_station_uses_original_upstream_form_including_empty_unit_slots():
    from unittest.mock import Mock
    from ikabot.config import actionRequest
    from ikabot.function.stationArmy import sendArmy

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> currentCityId: 123, actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text="[]", content=b"[]", history=[]))
    for ground in (True, False):
        mode = "army" if ground else "fleet"
        cargo = {f"cargo_{mode}_301": 5, f"cargo_{mode}_301_upkeep": 3,
                 f"cargo_{mode}_302": 0, f"cargo_{mode}_302_upkeep": 0}
        reference = Mock()
        args = ({"id": "123"}, {"id": "456", "islandId": "4"}, ground, cargo)
        sendArmy(reference, *args)
        original = reference.post.call_args.kwargs["params"]
        with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
            sendArmy(session, *args, reviewed=True)
            expected = dict(original, actionRequest="abcdefgh1234")
            http.post.assert_called_with(session.urlBase, data={}, params=expected,
                                         verify=True, timeout=12, allow_redirects=False)
            before = http.post.call_count
            for forged in (dict(original, destinationCityId="123"),
                           dict(original, cargo_forged=1), dict(original, deploymentType="other"),
                           dict(original, **{f"cargo_{mode}_301": -1})):
                with pytest.raises(ValueError):
                    session.post(params=forged, retry_on_failure=False)
            assert http.post.call_count == before
            assert original["actionRequest"] == actionRequest
    assert http.post.call_count == 2


def test_reviewed_empty_market_listing_reuses_upstream_form_and_readback():
    from unittest.mock import Mock
    from ikabot.function import sellResources, nativeMarket
    from ikabot.config import actionRequest

    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> currentCityId: 123, actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    session.setStatus = Mock()
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text="[]", content=b"[]", history=[]))
    city = {"id": "123", "pos": 4, "availableResources": [1000]*5}
    original = {"cityId":"123", "position":4, "action":"CityScreen", "function":"updateOffers",
                "resourceTradeType":"444", "resource":"0", "resourcePrice":"10",
                "tradegood1TradeType":"444", "tradegood1":"0", "tradegood1Price":"11",
                "tradegood2TradeType":"444", "tradegood2":300, "tradegood2Price":9,
                "tradegood3TradeType":"444", "tradegood3":"0", "tradegood3Price":"17",
                "tradegood4TradeType":"444", "tradegood4":"0", "tradegood4Price":"5",
                "backgroundView":"city", "currentCityId":"123", "templateView":"branchOfficeOwnOffers",
                "currentTab":"tab_branchOfficeOwnOffers", "actionRequest":actionRequest, "ajax":"1"}
    with (patch.object(nativeMarket, "market_snapshot", return_value={
              "currently_on_sale":0, "sell_market_capacity":1000, "city":city, "price_min":3, "price_max":20}),
          patch.object(sellResources, "getMarketInfo", return_value="fixture"),
          patch("ikabot.helpers.market.onSellInMarket", return_value=[0]*5),
          patch.object(sellResources, "onSellInMarket", side_effect=[[0]*5]*4+[[0,0,300,0,0]]),
          patch.object(sellResources, "storageCapacityOfMarket", return_value=1000),
          patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login"))):
        sellResources.do_it2(session, 300, 9, 2, 1000, city, reviewed=True)
    http.post.assert_called_once_with(session.urlBase, data={}, params=dict(original, actionRequest="abcdefgh1234"),
                                     verify=True, timeout=12, allow_redirects=False)
    session.setStatus.assert_called_with("Reviewed market listing observed")
    for forged in (dict(original, resource=5), dict(original, tradegood2TradeType="333"),
                   dict(original, tradegood2Price=0)):
        with pytest.raises(ValueError):
            session.post(params=forged, retry_on_failure=False)
    assert http.post.call_count == 1


@pytest.mark.parametrize("url", [
    "view=buildingDetail&buildingId=0&helpId=1&backgroundView=city&currentCityId=123&templateView=ikipedia&actionRequest=REQUESTID&ajax=1",
    "view=buildingDetail&buildingId=7&helpId=1&backgroundView=city&currentCityId=123&templateView=buildingDetail&actionRequest=REQUESTID&ajax=1",
    "view=noViewChange&researchType=economy&backgroundView=city&currentCityId=123&templateView=researchAdvisor&actionRequest=REQUESTID&ajax=1",
    "action=WorldMap&function=getJSONArea&x_min=0&x_max=50&y_min=50&y_max=100",
    "view=city&cityId=123",
])
def test_supported_reference_reads_never_enter_legacy_transport(url):
    from unittest.mock import Mock
    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    http.post = Mock(return_value=SimpleNamespace(
        url=session.urlBase, status_code=200, text="[]", content=b"[]", history=[]))
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
        assert session.post(url) == "[]"
        with pytest.raises((ValueError, RuntimeError)):
            session.post(url+"&action=unexpected")
    http.post.assert_called_once_with(session.urlBase + url.replace("REQUESTID", "abcdefgh1234"),
                                     data={}, params={}, verify=True, timeout=12, allow_redirects=False)


def test_unreviewed_post_cannot_reach_legacy_login_or_network():
    from unittest.mock import Mock
    http = FakeHTTP()
    session = session_with_existing_cookie(http)
    http.post = Mock()
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
        for kwargs in ({"params":{"action":"Options","function":"activateVacationMode"}},
                       {"url":"action=CollectDailyTasksFavor&taskId=28"},
                       {"params":{"action":"Premium","function":"buildingSpeedup"}},
                       {"url":"view=unknown"}, {"payloadPost":{"action":"unexpected"}}):
            with pytest.raises(RuntimeError, match="no request submitted"):
                session.post(**kwargs)
    assert not http.calls
    http.post.assert_not_called()


def test_cookie_get_rejects_mutation_and_refreshes_only_read_token():
    from ikabot.config import actionRequest
    http = FakeHTTP(text='<span id="avatarName">ExamplePlayer</span> actionRequest: "abcdefgh1234"')
    session = session_with_existing_cookie(http)
    session.username = "ExamplePlayer"
    with patch.object(Session, "_Session__checkCookie", side_effect=AssertionError("legacy login")):
        for kwargs in ({"url":"action=CityScreen&function=updateOffers"},
                       {"params":{"view":"city","action":"Options"}},
                       {"url":"%61ction=Options"}):
            with pytest.raises(ValueError, match="audited"):
                session.get(**kwargs)
        assert http.calls == []
        session.get("view=shrineOfOlympus&actionRequest=" + actionRequest + "&ajax=1")
        assert len(http.calls) == 2
        assert "actionRequest=abcdefgh1234" in http.calls[-1][0]
        source = {"view":"academy","actionRequest":actionRequest}
        session.get(params=source)
        assert http.calls[-1][1]["params"]["actionRequest"] == "abcdefgh1234"
        assert source["actionRequest"] == actionRequest
        with pytest.raises(ValueError, match="Duplicate"):
            session.get("view=city&actionRequest="+actionRequest,params=source)
