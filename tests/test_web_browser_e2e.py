"""Real Next.js/browser gateway E2E; all identity and game observations synthetic.

Run after npm run build with DAEDALUS_RUN_WEB_E2E=1. Both mock services bind
loopback; the controller uses a temporary trusted test TLS certificate.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import socket
import ssl
import subprocess
import threading
import time
import urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("DAEDALUS_RUN_WEB_E2E") != "1", reason="opt-in synthetic web build E2E")
ROOT = Path(__file__).resolve().parents[1]
USER = {"id": "12345678-1234-4234-8234-123456789abc", "aud": "authenticated", "role": "authenticated", "email": "synthetic@example.invalid", "app_metadata": {}, "user_metadata": {}, "created_at": "2026-01-01T00:00:00Z"}


def jwt():
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
    return part({"alg":"HS256","typ":"JWT"})+"."+part({"sub":USER["id"],"aud":"authenticated","exp":int(time.time())+3600,"role":"authenticated"})+".c3ludGhldGlj"


@pytest.fixture
def web_stack(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    assert (ROOT/"apps/web/.next/BUILD_ID").is_file(), "Build the actual Next.js app first"
    token = secrets.token_urlsafe(40)
    access = jwt()
    counts = Counter()
    state = {"anonymous": False, "disabled": False, "running": False, "request_id":None, "ambiguous":False,
             "hidden_accounts": set(), "hold_alpha": False,
             "alpha_started": threading.Event(), "alpha_release": threading.Event(),
             "alpha_finished": threading.Event()}
    state.update(role="owner", telemetry=False, wrong_telemetry_scope=False, production_reviews={}, invalid_production=False, production_blocked=False, distribution_mode=False, distribution_reviews={}, distribution_blocked=False, queue_distribution=False, task_queue={}, queue_unavailable=False, telemetry_unavailable=set())
    accounts = [{"id":name,"email":name+"@example.invalid","player":"Same player","world":world,"enabled":True,"session_status":"authenticated"} for name,world in [("alpha","s1-en"),("beta","s2-en")]]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def reply(self,value,status=200):
            raw=json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            path=urlsplit(self.path).path
            body=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))) or b"{}")
            if path=="/auth/v1/token":
                if body.get("email")!=USER["email"] or body.get("password")!="fixture-only-password":
                    return self.reply({"message":"Invalid login","code":"invalid_credentials"},400)
                return self.reply({"access_token":access,"refresh_token":"fixture-refresh","expires_in":3600,"token_type":"bearer","user":{**USER,"is_anonymous":state["anonymous"]}})
            if path=="/auth/v1/logout":
                return self.reply({})
            if self.headers.get("Authorization")!="Bearer "+token:
                return self.reply({},401)
            counts["POST "+path]+=1
            if path.endswith("/worker-plan") and body.get("task") == "modifyProduction":
                aid = path.split("/")[4]
                city = int(path.split("/")[-2])
                rows = body["draft"]["priority"]
                ticket = ("a" if aid == "alpha" else "b") * 43
                plans = []
                for row in rows:
                    d = row["draft"]
                    assert d["resource"] == "crystal" and d["mode"] == "maximum"
                    plans.append({"city_id":row["city_id"],"island_id":8,"resource":"crystal","luxury":"crystal",
                        "target_kind":"tradegood","donor_kind":"resource","target_before":10,"donor_before":80,
                        "desired":100,"target_after":100,"donor_release":70,"donor_after":10,"shortfall":0,
                        "fallback":False,"free_citizens":20,"target_capacity":[100,20],"donor_capacity":[100,20],"draft":d})
                state["production_reviews"][aid] = ticket
                return self.reply({"account_id": "wrong" if state["invalid_production"] else aid,
                    "city_id":city,"task":"modifyProduction","ready":True,"plans":plans,"preview_id":ticket,"expires_in":120})
            if path.endswith("/reward-distribution-plan") and state["distribution_mode"]:
                aid=path.split("/")[4]
                ids=[1,3] if aid=="alpha" else [2,4]
                draft=body["draft"]
                assert body["task"]=="distributeResources"
                assert draft=={"resource":"wine","mode":"producers","cities_ids":ids,"useFreighters":False}
                ticket=("a" if aid=="alpha" else "b")*43
                state["distribution_reviews"][aid]=ticket
                observation={"routes":[{"from":ids[0],"to":ids[1],"resources":[0,100,0,0,0],
                    "origin_name":"Producer "+aid,"destination_name":"Target "+aid,"stock":[0,200,0,0,0],
                    "destination_space":[1000]*5,"first_load_limit":100,"minimum_loads":1}],
                    "capacity":100,"available_ships":1,"total_ships":2,"ready":True,"useFreighters":False}
                return self.reply({"account_id":aid,"task":body["task"],"draft":draft,
                    "observation":observation,"preview_id":ticket,"expires_in":120})
            if path.endswith("/tasks/distribution-start") and state["distribution_mode"]:
                aid=path.split("/")[4]
                assert body["confirmed"] is True and body["preview_id"]==state["distribution_reviews"][aid]
                if state["queue_distribution"]:
                    row={"request_id":body["request_id"],"task":"distributeResources","lane":"transport"}
                    state["task_queue"].setdefault(aid,[]).append(row)
                    return self.reply({"account_id":aid,"task":row["task"],"request_id":row["request_id"],
                                       "status":"queued","task_id":None,"pid":None})
                return self.reply({"account_id":aid,"task":"distributeResources","request_id":body["request_id"],"status":"started"})
            if "/tasks/requests/" in path and path.endswith(("/cancel","/move")):
                aid=path.split("/")[4]
                rid=path.split("/")[-2]
                rows=state["task_queue"].get(aid,[])
                row=next((r for r in rows if r["request_id"]==rid),None)
                assert body["confirmed"] is True
                if row is None:return self.reply({},409)
                if path.endswith("/cancel"):
                    rows.remove(row)
                    return self.reply({"account_id":aid,"request_id":rid,"status":"canceled"})
                offset=-1 if body["direction"]=="up" else 1
                i=rows.index(row)
                if 0<=i+offset<len(rows):rows[i],rows[i+offset]=rows[i+offset],rows[i]
                return self.reply({"account_id":aid,"entries":rows})
            if path=="/api/v1/tasks/reviewed-batch-check":
                entries=body["entries"]
                reviews=state["distribution_reviews"] if state["distribution_mode"] else state["production_reviews"]
                assert all(reviews[r["account_id"]]==r["preview_id"] for r in entries)
                return self.reply({"account_ids":[r["account_id"] for r in entries],
                    "blocked":[{"account_id":entries[0]["account_id"],"reason":"review_unavailable"}] if state["production_blocked"] else []})
            if path.endswith("/tasks/worker-start"):
                aid=path.split("/")[4]
                assert body["confirmed"] is True and body["preview_id"]==state["production_reviews"][aid]
                return self.reply({"account_id":aid,"task":"modifyProduction","request_id":body["request_id"],"status":"started"})
            if path=="/api/v1/accounts/alpha/tasks":
                state["request_id"]=body.get("request_id")
                if state["ambiguous"]:return self.reply({"detail":"Fixture response lost"},503)
                state["running"]=True
                return self.reply({"account_id":"alpha","task":body.get("task"),"request_id":state["request_id"],"task_id":"a"*24,"pid":123,"status":"started"})
            if path=="/api/v1/accounts/alpha/tasks/"+"a"*24+"/stop":
                state["running"]=False
                return self.reply({"status":"stopped"})
            return self.reply({},404)

        def do_GET(self):
            path=urlsplit(self.path).path
            if path=="/auth/v1/user":
                return self.reply({**USER,"is_anonymous":state["anonymous"]} if self.headers.get("Authorization")=="Bearer "+access else {},200 if self.headers.get("Authorization")=="Bearer "+access else 401)
            if path=="/rest/v1/web_operators":
                return self.reply(None if state["disabled"] else {"role":state["role"]})
            if self.headers.get("Authorization")!="Bearer "+token:
                return self.reply({},401)
            counts[path]+=1
            if path=="/api/v1/accounts":
                observed=state.get("observed_inventory",False) and parse_qs(urlsplit(self.path).query).get("view")==["observed"]
                if state.get("account_inventory_delay") and not observed:
                    time.sleep(state["account_inventory_delay"])
                inventory=state.get("account_inventory_rows",accounts)
                rows=[dict(a) for a in inventory if a["id"] not in state["hidden_accounts"]]
                for row in rows:
                    if row["id"] in state.get("lifecycle", {}):
                        row["lifecycle"]=state["lifecycle"][row["id"]]
                return self.reply({"accounts": rows, **({"observed_inventory":True} if observed else {})})
            if path=="/api/v1/health":return self.reply({"mode":"task_control_opt_in","version":"0.1.0"})
            if path=="/api/v1/capabilities":
                names=["alertAttacks","fillCityWarehouse"]
                if state["distribution_mode"]:
                    names.extend(["distributeResources","sendResources"])
                return self.reply({"operations":[{"name":name,"workflow":{"web":"native"}} for name in names],
                                   "task_telemetry_version":2 if state["telemetry"] else None})
            if state["telemetry"] and "/logical-tasks" in path:
                query=parse_qs(urlsplit(self.path).query)
                def telemetry_page(aid):
                    logical=("a" if aid=="alpha" else "b")+"1234567-1234-4234-8234-123456789abc"
                    return {"schema_version":2,"account_id":aid,"completeness":"partial",
                        "tasks":[{"logical_task_id":logical,"operation":"fillCityWarehouse" if aid=="alpha" else "trainArmy",
                        "receipt_status":"started","execution_status":"running","category":"waiting",
                        "last_observed_at":1700000000,"created_at":1700000000,"observation_gap":False,
                        "queue":None,"latest_run_metrics":{"stage":"waiting","wait_reason":"fleet",
                        "transport":{"accepted":{"shipments":3,"resources":[300,0,0,0,0]},"delivered":None}}}],
                        "summary":{"active":0,"waiting":1,"attention":0,"history":0},
                        "next_cursor":None,"generated_at":1700000001,"observation_degraded":False}
                if path=="/api/v1/logical-tasks":
                    ids=query["accounts"][0].split(",")
                    return self.reply({"schema_version":2,"account_ids":ids,
                                       "pages":[telemetry_page(a) for a in ids if a not in state["telemetry_unavailable"]],
                                       "unavailable_account_ids":[a for a in ids if a in state["telemetry_unavailable"]]})
                aid=path.split("/")[4]
                data=telemetry_page(aid)
                logical=data["tasks"][0]["logical_task_id"]
                if state["wrong_telemetry_scope"]:
                    data["account_id"]="wrong"
                if path.endswith("/logical-tasks"):
                    return self.reply(data)
                base={"schema_version":2,"account_id":data["account_id"],"logical_task_id":logical,
                      "completeness":"partial","generated_at":1700000001}
                if path.endswith("/events"):
                    return self.reply({**base,"events":[{"source":"domain","observed_at":1700000000,
                        "run_id":logical,"seq":1,"mono_ms":100,"at":1700000000,"kind":"shipment_accepted",
                        "correlation":1,"data":{"source_city_id":1,"destination_city_id":2,
                            "resources":[100,0,0,0,0],"ships":1,"freighters":False}}],
                        "next_cursor":None,"raw_cookie":"synthetic-must-not-leak"})
                return self.reply({**base,**data["tasks"][0],"configuration":{"resource":"wood","amount":500},
                    "runs":[{"run_id":logical,"status":"running","recovery":False,"created_at":1700000000,
                        "updated_at":1700000001,"gap":False,"timeline_truncated":False}],
                    "domain_metrics":{"fixed_transport":{"requested":[500,0,0,0,0],
                        "accepted":{"shipments":3,"resources":[300,0,0,0,0]},"delivered":None,"uncertain":False}},
                    "timeline_truncated":False,"observation_degraded":False,
                    "raw_cookie":"synthetic-must-not-leak"})
            if path.startswith("/api/v1/warehouses/"):
                aid=path.split("/")[-1];is_a=aid=="alpha"
                if is_a and state.get("warehouse_delay"):
                    time.sleep(state["warehouse_delay"])
                if is_a and state["hold_alpha"]:
                    state["alpha_started"].set()
                    state["alpha_release"].wait(5)
                    state["alpha_finished"].set()
                return self.reply({"account_id":aid,"cities":[{"account_id":aid,"city_id":1 if is_a else 2,"city_name":"Athens" if is_a else "Sparta","island":"12:34","resources":{"unsecured":{"wood":300000 if is_a else 10,"wine":0,"marble":0,"glass":0,"sulfur":0},"capacity":500000}}]})
            if path.endswith("/production"):
                aid=path.split("/")[4]
                city=int(path.split("/")[-2])
                return self.reply({"account_id":aid,"city_id":city,"city_name":"Athens" if aid=="alpha" else "Sparta",
                    "island_id":8,"luxury":"crystal","free_citizens":20,"sites":{
                        "resource":{"available":True,"current":80,"maximum":100,"extra":20},
                        "tradegood":{"available":True,"current":10,"maximum":100,"extra":20},
                        "academy":{"available":False,"reason":"building_absent"},
                        "temple":{"available":False,"reason":"building_absent"}}})
            if path.endswith("/production-runs"):
                return self.reply({"account_id":path.split("/")[4],"runs":[]})
            if path.endswith("/military"):
                aid=path.split("/")[-2]
                return self.reply({"account_id":aid,"observed_at":int(time.time()),"cities":[{"city_id":1,"city_name":"Athens" if aid=="alpha" else "Sparta","troops":[{"unit":"Synthetic Swordsman","amount":17}],"fleet":[{"unit":"Synthetic Ship","amount":3}]}]})
            if path.endswith("/cities"):
                aid=path.split("/")[-2]
                if state["distribution_mode"]:
                    return self.reply({"account_id":aid,"cities":[{"id":i,"name":"City "+str(i)} for i in ([1,3] if aid=="alpha" else [2,4])]})
                return self.reply({"account_id":aid,"cities":[{"id":1 if aid=="alpha" else 2,"name":"Athens" if aid=="alpha" else "Sparta"}]})
            if path.endswith("/preflight"):
                if state["distribution_mode"] and state["distribution_blocked"] and path.split("/")[-3]=="beta":
                    return self.reply({"account_id":"beta","task":"distributeResources","ready":False,"reason":"blocked","unresolved_request":False})
                return self.reply({"account_id":path.split("/")[-3],"task":parse_qs(urlsplit(self.path).query).get("task",[""])[0],"ready":True,"reason":"Fixture ready","unresolved_request":False})
            if path.endswith("/task-queue"):
                aid=path.split("/")[-2]
                if state["queue_unavailable"]:
                    return self.reply({},503)
                return self.reply({"account_id":aid,"entries":state["task_queue"].get(aid,[])})
            if path.endswith("/activity"):
                aid=path.split("/")[-2]
                events=[{"task":"alertAttacks","request_id":state["request_id"],"status":"unconfirmed" if state["ambiguous"] else "started","created_at":1000,"updated_at":1001}] if aid=="alpha" and state["request_id"] else []
                return self.reply({"account_id":aid,"events":events,"next_before":None})
            if path.endswith("/tasks"):
                aid=path.split("/")[-2];running=state["running"] and aid=="alpha"
                return self.reply({"account_id":aid,"engine_tasks":[{"task":"alertAttacks","task_id":"a"*24,"status":"running"}] if running else [],"requests":[]})
            return self.reply({},404)

    auth=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    backend=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    cert,key=tmp_path/"cert.pem",tmp_path/"key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-addext","subjectAltName=IP:127.0.0.1,DNS:localhost","-keyout",str(key),"-out",str(cert)],check=True,capture_output=True)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key)
    backend.socket=tls.wrap_socket(backend.socket,server_side=True)
    for server in (auth,backend):threading.Thread(target=server.serve_forever,daemon=True).start()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    origin=f"http://localhost:{port}"
    env={"PATH":os.environ["PATH"],"HOME":str(tmp_path),"NODE_EXTRA_CA_CERTS":str(cert),"SUPABASE_URL":f"http://127.0.0.1:{auth.server_port}","SUPABASE_PUBLISHABLE_KEY":"fixture-public-key","DAEDALUS_API_BASE_URL":f"https://127.0.0.1:{backend.server_port}","DAEDALUS_API_TOKEN":token,"NEXT_TELEMETRY_DISABLED":"1"}
    # No inherited production environment, no external endpoints.
    log=tmp_path/"next.log"
    with log.open("wb") as out:
        process=subprocess.Popen(["node","node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p",str(port)],cwd=ROOT/"apps/web",env=env,stdout=out,stderr=out)
        try:
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                try:
                    with urllib.request.urlopen(origin+"/login",timeout=1):break
                except OSError:time.sleep(.2)
            else:pytest.fail("Synthetic Next.js server failed to start")
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True, **(
                    {"executable_path":os.environ["DAEDALUS_TEST_CHROMIUM"]}
                    if os.environ.get("DAEDALUS_TEST_CHROMIUM") else {}))
                context=browser.new_context(locale="en-US",viewport={"width":1280,"height":800},accept_downloads=True)
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                yield context,origin,counts,state
                browser.close()
        finally:
            process.terminate();process.wait(timeout=10)
            for server in (auth,backend):server.shutdown();server.server_close()


def test_authenticated_dashboard_browser(web_stack):
    context,origin,counts,state=web_stack
    assert context.request.get(origin+"/api/controller/accounts").status==401
    # A valid provider login is insufficient without a non-disabled allowlist row.
    state["disabled"]=True
    login={"email":USER["email"],"password":"fixture-only-password"}
    denied=context.request.post(origin+"/api/login",headers={"Origin":origin},data=login)
    assert denied.status==401 and denied.json()=={"error":"Unable to sign in"}
    assert not any(c["name"].startswith("sb-") for c in context.cookies())
    assert context.request.get(origin+"/api/controller/accounts").status==401
    assert context.request.post(origin+"/api/login",headers={"Origin":"https://foreign.invalid"},data=login).status==403
    state["disabled"]=False
    state["anonymous"]=True
    assert context.request.post(origin+"/api/login",headers={"Origin":origin},data=login).status==401
    assert not any(c["name"].startswith("sb-") for c in context.cookies())
    state["anonymous"]=False
    page=context.new_page();page.set_default_timeout(10_000);page.goto(origin+"/login")
    page.get_by_label("Email address").fill(USER["email"])
    page.get_by_label("Password",exact=True).fill("fixture-only-password")
    page.get_by_role("button",name="Sign in securely").click()
    page.get_by_role("heading",name="Overview",exact=True).wait_for()
    session=[cookie for cookie in context.cookies() if cookie["name"].startswith("sb-")]
    assert session and all(cookie["httpOnly"] and cookie["sameSite"]=="Lax" for cookie in session)
    nav=page.get_by_role("navigation",name="Main navigation")
    nav.get_by_role("button",name="Warehouses").click()
    page.get_by_role("cell",name="Athens").wait_for()
    page.get_by_role("cell",name="Sparta").wait_for()
    # Both identities have distinct login emails and the same player name.
    # Warehouse display uses disambiguated players; login emails stay out.
    page.get_by_role("cell",name="Same player · s1-en (alpha)",exact=True).wait_for()
    page.get_by_role("cell",name="Same player · s2-en (beta)",exact=True).wait_for()
    assert page.locator(".warehouse-data-table").get_by_text("alpha@example.invalid",exact=True).count()==0
    wood=page.get_by_role("columnheader",name="Wood",exact=True)
    sort=wood.get_by_role("button")
    sort.focus();page.keyboard.press("Enter")
    assert wood.get_attribute("aria-sort")=="descending"
    assert page.locator(".warehouse-data-table tbody tr").first.get_by_role("cell",name="Athens").count()==1
    page.keyboard.press("Enter")
    assert wood.get_attribute("aria-sort")=="ascending"
    assert page.locator(".warehouse-data-table tbody tr").first.get_by_role("cell",name="Sparta").count()==1
    assert page.evaluate("document.activeElement.matches(':focus-visible')")
    baseline=sum(n for path,n in counts.items() if "/warehouses/" in path)
    page.get_by_label("Search warehouses").fill("Athens")
    page.get_by_role("cell",name="Sparta").wait_for(state="detached")
    page.get_by_role("button",name="Reset filters").click()
    page.get_by_role("cell",name="Sparta").wait_for()
    page.get_by_label("Resource",exact=True).select_option("wood")
    page.get_by_label("Minimum unsecured stock").fill("1000")
    page.get_by_role("cell",name="Sparta").wait_for(state="detached")
    with page.expect_download() as download:
        page.get_by_label("Export report").select_option("csv")
    content=Path(download.value.path()).read_text();assert "Athens" in content and "Sparta" not in content
    assert "Same player · s1-en (alpha)" in content and "@example.invalid" not in content
    nav.get_by_role("button",name="Military").click()
    page.get_by_role("cell",name="Synthetic Swordsman").first.wait_for()
    page.get_by_role("cell",name="Synthetic Ship").last.wait_for()
    assert page.get_by_role("cell",name="Synthetic Ship").count()==2
    assert page.get_by_text("See controller details").count()==0
    nav.get_by_role("button",name="Warehouses").click()
    page.get_by_role("cell",name="Athens").wait_for()
    assert sum(n for path,n in counts.items() if "/warehouses/" in path)==baseline
    page.reload();page.get_by_role("heading",name="Warehouses",exact=True).wait_for()
    page.get_by_role("cell",name="Athens").wait_for()
    # Verify selected-account scope is keyed by IDs even with duplicate display names.
    page.locator(".scope-trigger").click()
    page.locator(".scope-popover").get_by_role("button",name="Clear",exact=True).click()
    page.get_by_role("checkbox",name="Same player · s2-en (beta)",exact=True).check()
    page.get_by_role("button",name="Apply account selection").click()
    page.get_by_role("cell",name="Sparta").wait_for()
    page.get_by_role("cell",name="Athens").wait_for(state="detached")
    page.reload()
    page.get_by_role("cell",name="Sparta").wait_for()
    assert page.get_by_role("cell",name="Athens").count()==0
    nav.get_by_role("button",name="Automations").click()
    page.get_by_role("button",name="Fill City Warehouse",exact=False).click()
    assert page.get_by_label("Account",exact=True).count()==0
    page.locator(".editor-body select").filter(has=page.get_by_role("option",name="Sparta",exact=True)).wait_for()
    assert page.get_by_role("option",name="Athens",exact=True).count()==0
    nav.get_by_role("button",name="Warehouses").click()
    page.locator(".scope-trigger").click()
    picker=page.locator(".scope-popover").get_by_role("checkbox")
    assert picker.count()==2
    assert page.locator(".scope-popover").get_by_text("beta@example.invalid",exact=True).count()==0
    page.get_by_role("checkbox",name="Same player · s1-en (alpha)",exact=True).check()
    page.get_by_role("button",name="Apply account selection").click()
    page.get_by_role("cell",name="Athens").wait_for()
    page.get_by_role("cell",name="Sparta").wait_for()
    page.locator(".scope-trigger").click()
    page.locator(".scope-popover").get_by_role("button",name="Clear",exact=True).click()
    page.get_by_role("button",name="Apply account selection").click()
    page.get_by_role("cell",name="Athens").wait_for(state="detached")
    page.reload()
    page.locator(".scope-trigger").get_by_text("0 accounts selected").wait_for()
    assert page.get_by_role("cell",name="Sparta").count()==0
    page.locator(".scope-trigger").click()
    page.locator(".scope-popover").get_by_role("button",name="All accounts",exact=True).click()
    page.get_by_role("cell",name="Athens").wait_for()
    # Basic responsive navigation and language/appearance behavior.
    page.get_by_role("button",name="Switch appearance").click()
    assert page.locator(".app-shell.theme-dark").count()==1
    page.get_by_label("Language").select_option("ru")
    assert page.locator("html").get_attribute("lang")=="ru"
    page.get_by_label("Язык").select_option("en")
    page.emulate_media(reduced_motion="reduce",contrast="more")
    assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
    assert page.evaluate("getComputedStyle(document.querySelector('.scope-trigger')).transitionDuration") in ("0s", "0s, 0s")
    assert page.evaluate("getComputedStyle(document.querySelector('.scope-trigger')).borderTopWidth")=="2px"
    page.set_viewport_size({"width":390,"height":844})
    page.get_by_role("button",name="Open navigation").click()
    nav.get_by_role("button",name="Overview").click()
    page.get_by_role("heading",name="Overview",exact=True).wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.set_viewport_size({"width":1280,"height":800})
    nav.get_by_role("button",name="Automations").click()
    page.get_by_role("button",name="Alert Attacks",exact=False).click()
    page.get_by_label("Account",exact=True).select_option("alpha")
    page.get_by_role("button",name="Review settings").click()
    page.get_by_label("I approve starting this automation").check()
    # Scope changes invalidate approval and cannot start the old account.
    page.locator(".scope-trigger").click()
    page.locator(".scope-popover").get_by_role("button",name="Clear",exact=True).click()
    page.get_by_role("checkbox",name="Same player · s2-en (beta)",exact=True).check()
    page.get_by_role("button",name="Apply account selection").click()
    page.get_by_role("button",name="Alert Attacks",exact=False).click()
    assert page.get_by_role("button",name="Start automation").count()==0
    assert counts["POST /api/v1/accounts/alpha/tasks"]==0
    page.locator(".scope-trigger").click()
    page.locator(".scope-popover").get_by_role("button",name="All accounts",exact=True).click()
    page.get_by_role("button",name="Alert Attacks",exact=False).click()
    page.get_by_label("Account",exact=True).select_option("alpha")
    page.get_by_role("button",name="Review settings").click()
    page.get_by_label("I approve starting this automation").check()
    page.get_by_role("button",name="Start automation").click()
    page.get_by_text("Task launch confirmed. See Activity for execution status.").wait_for()
    assert counts["POST /api/v1/accounts/alpha/tasks"]==1 and state["running"]
    nav.get_by_role("button",name="Tasks").click()
    stop=page.get_by_role("button",name="Stop",exact=True)
    stop.wait_for();page.once("dialog",lambda dialog:dialog.accept());stop.click()
    stop.wait_for(state="detached");assert not state["running"]
    assert counts["POST /api/v1/accounts/alpha/tasks/"+"a"*24+"/stop"]==1
    # Lost reply may not be retried or rendered as success.
    state["ambiguous"]=True
    nav.get_by_role("button",name="Automations").click()
    page.get_by_role("button",name="Alert Attacks",exact=False).click()
    page.get_by_label("Account",exact=True).select_option("alpha")
    page.get_by_role("button",name="Review settings").click()
    page.get_by_label("I approve starting this automation").check()
    page.get_by_role("button",name="Start automation").click()
    page.get_by_text("Launch not confirmed. Check Activity and existing tasks before retrying.").wait_for()
    assert page.get_by_role("button",name="Start automation").is_disabled()
    assert counts["POST /api/v1/accounts/alpha/tasks"]==2
    state["anonymous"]=True
    assert context.request.get(origin+"/api/controller/accounts").status==401
    state["anonymous"]=False
    state["disabled"]=True
    assert context.request.get(origin+"/api/controller/accounts").status==401



def test_slow_eleven_account_inventory_in_authenticated_browser(web_stack):
    context,origin,counts,state=web_stack
    state["account_inventory_delay"]=13.0
    state["account_inventory_rows"]=[
        {"id":f"fixture-{i}","email":f"fixture-{i}@example.invalid",
         "player":f"Fixture {i}","world":"s1-en","enabled":True,
         "session_status":"authenticated"}
        for i in range(11)
    ]
    page=context.new_page()
    page.set_default_timeout(30_000)
    page.goto(origin+"/login")
    page.get_by_label("Email address").fill(USER["email"])
    page.get_by_label("Password",exact=True).fill("fixture-only-password")
    before=time.monotonic()
    page.get_by_role("button",name="Sign in securely").click()
    page.get_by_role("heading",name="Overview",exact=True).wait_for()
    page.locator(".scope-trigger").get_by_text("All accounts (11)",exact=True).wait_for()
    assert time.monotonic()-before>=13
    assert not page.get_by_text("Controller connection unavailable",exact=True).count()
    assert counts["/api/v1/accounts"]>=1
    assert sum(value for key,value in counts.items() if key.startswith("POST /api/v1/"))==0


def test_observed_inventory_refresh_and_slow_warehouse_in_browser(web_stack):
    context,origin,counts,state=web_stack
    state["observed_inventory"]=True
    state["account_inventory_delay"]=13
    state["warehouse_delay"]=13
    fresh={"version":1,"revision":1,"observed_at":time.time(),
           "freshness":"fresh","process":"running","desired":"running",
           "authentication":"verified","policy":"enabled","credentials":"unknown",
           "readiness":"ready","reason":"none","remaining_ttl":30}
    state["lifecycle"]={"alpha":fresh,"beta":fresh}
    page=context.new_page();page.set_default_timeout(35_000);page.goto(origin+"/login")
    page.get_by_label("Email address").fill(USER["email"])
    page.get_by_label("Password",exact=True).fill("fixture-only-password")
    page.get_by_role("button",name="Sign in securely").click()
    page.get_by_role("heading",name="Overview",exact=True).wait_for()
    page.locator(".scope-trigger").get_by_text("All accounts (2)",exact=True).wait_for()
    nav=page.get_by_role("navigation",name="Main navigation")
    nav.get_by_role("button",name="Warehouses").click()
    page.get_by_role("cell",name="Sparta").wait_for()
    assert page.get_by_label("Export report").is_disabled()
    page.get_by_role("cell",name="Athens").wait_for()
    assert page.get_by_label("Export report").is_enabled()
    assert counts["/api/v1/accounts"]>=2
    assert not page.get_by_text("Some accounts could not be retrieved:",exact=False).count()
    # Background inventory refresh uses fresh observation, not the slow legacy path.
    state["lifecycle"]["alpha"]={**fresh,"freshness":"stale"}
    nav.get_by_role("button",name="Accounts").click()
    alpha=page.locator("tr").filter(has_text="alpha@example.invalid")
    alpha.locator(".status-neutral").get_by_text("Unknown",exact=True).wait_for()
    state["lifecycle"]["alpha"]={**fresh,"revision":2,"observed_at":time.time()}
    alpha.locator(".status-ok").get_by_text("Authenticated",exact=True).wait_for()


def test_working_scope_isolation_and_review_cohort(web_stack):
    context,origin,counts,state=web_stack
    page=context.new_page();page.set_default_timeout(10_000);page.goto(origin+"/login")
    page.get_by_label("Email address").fill(USER["email"])
    page.get_by_label("Password",exact=True).fill("fixture-only-password")
    page.get_by_role("button",name="Sign in securely").click()
    page.get_by_role("heading",name="Overview",exact=True).wait_for()
    nav=page.get_by_role("navigation",name="Main navigation")
    trigger=page.locator(".scope-trigger")
    trigger.get_by_text("All accounts (2)",exact=True).wait_for()

    def select_beta():
        trigger.click()
        popup=page.locator(".scope-popover")
        popup.get_by_role("button",name="Clear",exact=True).click()
        popup.get_by_role("checkbox",name="Same player · s2-en (beta)",exact=True).check()
        popup.get_by_role("button",name="Apply account selection").click()

    def select_all():
        trigger.click()
        page.locator(".scope-popover").get_by_role("button",name="All accounts",exact=True).click()
        trigger.get_by_text("All accounts (2)",exact=True).wait_for()

    # A request that belonged to the previous cohort must not restore its rows.
    state["hold_alpha"]=True
    nav.get_by_role("button",name="Warehouses").click()
    assert state["alpha_started"].wait(5)
    select_beta()
    page.get_by_role("cell",name="Sparta").wait_for()
    state["alpha_release"].set()
    assert state["alpha_finished"].wait(5)
    page.wait_for_load_state("networkidle")
    assert page.get_by_role("cell",name="Athens").count()==0
    with page.expect_download() as download:
        page.get_by_label("Export report").select_option("csv")
    report=Path(download.value.path()).read_text()
    assert "Sparta" in report and "Athens" not in report

    nav.get_by_role("button",name="Accounts").click()
    page.get_by_text("beta@example.invalid",exact=True).wait_for()
    assert page.get_by_text("alpha@example.invalid",exact=True).count()==0
    page.get_by_role("button",name="Manage all accounts",exact=True).click()
    page.get_by_text("alpha@example.invalid",exact=True).wait_for()

    nav.get_by_role("button",name="Military").click()
    page.get_by_role("cell",name="Synthetic Ship").wait_for()
    assert page.get_by_role("cell",name="Synthetic Ship").count()==1
    assert counts["/api/v1/accounts/alpha/military"]==0
    state["running"]=True
    nav.get_by_role("button",name="Tasks").click()
    page.get_by_text("No currently reported managed tasks.").wait_for()
    assert page.get_by_role("button",name="Stop",exact=True).count()==0
    assert state["running"]
    assert counts["/api/v1/accounts/alpha/tasks"]==0

    # Removing the only explicitly selected account leaves an empty scope,
    # including after that account subsequently becomes visible again.
    state["hidden_accounts"].add("beta")
    page.get_by_role("button",name="Refresh all observed data").click()
    trigger.get_by_text("0 accounts selected",exact=True).wait_for()
    state["hidden_accounts"].clear()
    page.reload()
    trigger.get_by_text("0 accounts selected",exact=True).wait_for()
    select_all()

    # The chosen cohort is frozen at review time; changing the subset
    # invalidates consent instead of silently widening the pending operation.
    nav.get_by_role("button",name="Automations").click()
    page.get_by_role("button",name="Alert Attacks",exact=False).click()
    page.get_by_label("Launch scope",exact=True).select_option("selected")
    editor=page.locator(".editor-body")
    alpha=editor.get_by_role("checkbox",name="Same player · s1-en (alpha)",exact=True)
    beta=editor.get_by_role("checkbox",name="Same player · s2-en (beta)",exact=True)
    alpha.check()
    page.get_by_role("button",name="Review settings").click()
    page.get_by_label("I approve starting this automation").check()
    preview=page.locator(".preview-panel")
    assert preview.get_by_text("Same player · s1-en (alpha)",exact=True).count()==1
    assert preview.get_by_text("Same player · s2-en (beta)",exact=True).count()==0
    beta.check()
    assert page.get_by_role("button",name="Start automation").count()==0
    assert counts["POST /api/v1/accounts/alpha/tasks"]==0
    assert counts["POST /api/v1/accounts/beta/tasks"]==0
    assert state["running"], "scope changes must not cancel a running task"

def test_production_priority_review_browser(web_stack):
    context, origin, counts, state = web_stack
    login=context.request.post(origin+"/api/login",headers={"Origin":origin},
        data={"email":USER["email"],"password":"fixture-only-password"})
    assert login.ok
    page=context.new_page()
    page.set_default_timeout(15_000)
    page.goto(origin)
    page.get_by_role("navigation",name="Main navigation").get_by_role("button",name="Production").click()
    page.get_by_label("Resource",exact=True).select_option("crystal")
    page.get_by_role("checkbox",name="Athens",exact=True).wait_for()
    page.get_by_role("checkbox",name="Sparta",exact=True).wait_for()
    assert not page.get_by_role("checkbox",name="Use only available population").is_checked()
    assert page.get_by_role("checkbox",name="Allow reviewed temporary full donor release",exact=False).is_checked()
    preview=page.get_by_role("button",name="Preview · 2",exact=True)
    confirm=page.get_by_role("button",name="Confirm and start",exact=False)
    state["invalid_production"]=True
    preview.click()
    page.get_by_text("Production preview unavailable. No assignments were started.",exact=True).wait_for()
    assert confirm.count()==0
    state["invalid_production"]=False
    preview.click()
    confirm.wait_for()
    page.get_by_role("cell",name="crystal: 10 → 100").first.wait_for()
    assert counts["POST /api/v1/accounts/alpha/tasks/worker-start"]==0
    state["production_blocked"]=True
    page.on("dialog",lambda dialog:dialog.accept())
    confirm.click()
    page.get_by_text("Inspect Activity before retrying any operation.",exact=True).wait_for()
    assert counts["POST /api/v1/accounts/alpha/tasks/worker-start"]==0
    state["production_blocked"]=False
    # A scope change must discard the previously reviewed cohort.
    preview.click()
    confirm.wait_for()
    page.locator(".scope-trigger").click()
    page.locator(".scope-popover").get_by_role("button",name="Clear",exact=True).click()
    page.get_by_role("checkbox",name="Same player · s2-en (beta)",exact=True).check()
    page.get_by_role("button",name="Apply account selection").click()
    confirm.wait_for(state="detached")
    page.get_by_label("Resource",exact=True).select_option("crystal")
    page.get_by_role("button",name="Preview · 1",exact=True).click()
    confirm.wait_for()
    confirm.click()
    page.get_by_text("Reviewed production tasks started. Check execution history for completion.",exact=True).wait_for()
    assert counts["POST /api/v1/accounts/alpha/tasks/worker-start"]==0
    assert counts["POST /api/v1/accounts/beta/tasks/worker-start"]==1


def test_all_selected_accounts_distribution_browser(web_stack):
    context, origin, counts, state = web_stack
    state["distribution_mode"]=True
    login=context.request.post(origin+"/api/login",headers={"Origin":origin},
        data={"email":USER["email"],"password":"fixture-only-password"})
    assert login.ok
    page=context.new_page()
    page.set_default_timeout(15_000)
    page.goto(origin)
    page.get_by_role("navigation",name="Main navigation").get_by_role("button",name="Automations").click()
    page.get_by_role("button",name="Distribute Resources",exact=False).click()
    account=page.get_by_label("Account",exact=True)
    account.select_option(label="All selected accounts")
    page.get_by_text("All owned cities in each account",exact=True).wait_for()
    state["distribution_blocked"]=True
    page.get_by_role("button",name="Preview all selected accounts").click()
    page.get_by_text("Every selected account must have a valid preview before any launch.",exact=True).wait_for()
    assert not state["distribution_reviews"]
    state["distribution_blocked"]=False
    page.get_by_role("button",name="Preview all selected accounts").click()
    page.get_by_text("Producer alpha → Target alpha: 100",exact=False).wait_for()
    page.get_by_text("Producer beta → Target beta: 100",exact=False).wait_for()
    page.get_by_label("I approve starting this automation for all selected accounts").check()
    # Changing account target must discard the group consent.
    account.select_option("alpha")
    assert page.get_by_role("button",name="Start all selected accounts").count()==0
    account.select_option(label="All selected accounts")
    page.get_by_role("button",name="Preview all selected accounts").click()
    page.get_by_label("I approve starting this automation for all selected accounts").check()
    page.get_by_role("button",name="Start all selected accounts").click()
    page.get_by_role("heading",name="Batch receipts").wait_for()
    assert counts["POST /api/v1/accounts/alpha/tasks/distribution-start"]==1
    assert counts["POST /api/v1/accounts/beta/tasks/distribution-start"]==1
    page.get_by_role("button",name="Send Resources",exact=False).click()
    assert page.get_by_label("Account",exact=True).locator('option[value="@selected"]').count()==0


def test_persistent_queue_receipt_and_management_browser(web_stack):
    context, origin, counts, state = web_stack
    state["distribution_mode"]=True
    state["queue_distribution"]=True
    assert context.request.post(origin+"/api/login",headers={"Origin":origin},
        data={"email":USER["email"],"password":"fixture-only-password"}).ok
    page=context.new_page()
    page.set_default_timeout(15000)
    page.goto(origin)
    page.get_by_role("navigation",name="Main navigation").get_by_role("button",name="Automations").click()
    page.get_by_role("button",name="Distribute Resources",exact=False).click()
    page.get_by_label("Account",exact=True).select_option(label="All selected accounts")
    page.get_by_role("button",name="Preview all selected accounts").click()
    page.get_by_label("I approve starting this automation for all selected accounts").check()
    page.get_by_role("button",name="Start all selected accounts").click()
    page.get_by_role("heading",name="Batch receipts").wait_for()
    assert page.get_by_text("queued",exact=False).count()>=2
    assert counts["POST /api/v1/accounts/alpha/tasks/distribution-start"]==1
    first=state["task_queue"]["alpha"][0]["request_id"]
    second="00000000-0000-4000-8000-000000000002"
    state["task_queue"]["alpha"].append({"request_id":second,"task":"fillCityWarehouse","lane":"transport"})
    page.get_by_role("navigation",name="Main navigation").get_by_role("button",name="Tasks").click()
    panel=page.locator("section").filter(has=page.get_by_role("heading",name="Task queue",exact=True))
    panel.get_by_text("Queue position: 2/2",exact=False).wait_for()
    assert panel.get_by_role("button",name="Move up").first.is_disabled()
    assert panel.get_by_role("button",name="Move down").last.is_disabled()
    state["queue_unavailable"]=True
    panel.get_by_role("button",name="Refresh",exact=True).click()
    panel.get_by_text("Queue data is stale. Refresh before changing it.").wait_for()
    assert panel.get_by_role("button",name="Cancel queued task").first.is_disabled()
    state["queue_unavailable"]=False
    panel.get_by_role("button",name="Refresh",exact=True).click()
    panel.get_by_role("button",name="Move up").last.click()
    page.get_by_text("Queue order updated.",exact=True).wait_for()
    assert [row["request_id"] for row in state["task_queue"]["alpha"]]==[second,first]
    page.on("dialog",lambda dialog:dialog.accept())
    panel.get_by_role("button",name="Cancel queued task").first.click()
    page.get_by_text("Queued task canceled.",exact=True).wait_for()
    assert [row["request_id"] for row in state["task_queue"]["alpha"]]==[first]
    assert len(state["task_queue"]["beta"])==1


def test_logical_tasks_viewer_revocation_and_responsive_details(web_stack,tmp_path):
    context,origin,counts,state=web_stack
    state["telemetry"]=True
    state["role"]="viewer"
    page=context.new_page()
    page.set_default_timeout(10_000)
    page.goto(origin+"/login")
    page.get_by_label("Email address").fill(USER["email"])
    page.get_by_label("Password",exact=True).fill("fixture-only-password")
    page.get_by_role("button",name="Sign in securely").click()
    page.get_by_role("heading",name="Overview",exact=True).wait_for()
    page.get_by_role("navigation",name="Main navigation").get_by_role("button",name="Tasks").click()
    monitor=page.locator(".logical-task-monitor")
    card=monitor.locator(".task-card").filter(has_text="Fill City Warehouse").first
    card.wait_for()
    card.focus()
    page.keyboard.press("Enter")
    detail=monitor.get_by_role("region",name="Task details")
    detail.get_by_text("Shipment accepted",exact=True).wait_for()
    detail.get_by_text("Shipment accepted",exact=True).click()
    detail.get_by_text("Source city ID",exact=True).wait_for()
    detail.get_by_role("button",name="Statistics",exact=True).click()
    detail.get_by_text("Accepted cargo / approved target",exact=True).wait_for()
    assert detail.get_by_role("progressbar").get_attribute("value")=="300"
    assert detail.get_by_text("Accepted dispatch, not delivery.").count()==1
    assert detail.get_by_text("Unknown",exact=True).count()>0
    assert page.get_by_role("button",name="Stop",exact=True).count()==0
    page.screenshot(path=str(tmp_path/"tasks-light.png"),full_page=True)
    state["telemetry_unavailable"].add("alpha")
    monitor.get_by_role("button",name="Refresh",exact=True).click()
    monitor.get_by_text("Retained observations are stale",exact=False).wait_for()
    assert card.is_disabled()
    assert detail.count()==0
    assert monitor.get_by_role("button",name="Export CSV",exact=True).is_disabled()
    state["telemetry_unavailable"].clear()
    monitor.get_by_role("button",name="Refresh",exact=True).click()
    card.click()
    detail.get_by_text("Shipment accepted",exact=True).wait_for()
    page.get_by_role("button",name="Switch appearance").click()
    page.get_by_label("Language").select_option("ru")
    assert monitor.get_by_role("heading",name="Монитор задач").count()==1
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=str(tmp_path/"tasks-dark-ru-mobile.png"),full_page=True)
    assert "synthetic-must-not-leak" not in page.locator("body").inner_text()
    assert not page.evaluate("Object.values(localStorage).some(v=>v.includes('fillCityWarehouse')||v.includes('synthetic-must-not-leak'))")
    path=origin+"/api/controller/accounts/alpha/logical-tasks"
    assert context.request.get(path).status==200
    rid="a1234567-1234-4234-8234-123456789abc"
    assert "synthetic-must-not-leak" not in context.request.get(path+"/"+rid).text()
    assert context.request.post(origin+"/api/controller/accounts/alpha/tasks/"+("a"*24)+"/stop",
                                headers={"Origin":origin},data={}).status==403
    assert context.request.post(path,headers={"Origin":origin},data={}).status==404
    state["wrong_telemetry_scope"]=True
    assert context.request.get(path+"/"+rid).status==502
    state["disabled"]=True
    count=counts["/api/v1/accounts/alpha/logical-tasks"]
    assert context.request.get(path).status==401
    assert counts["/api/v1/accounts/alpha/logical-tasks"]==count


def test_lifecycle_observation_changes_in_real_accounts_view(web_stack):
    context, origin, _, state = web_stack
    fresh = {"version": 1, "revision": 1, "observed_at": time.time(),
             "freshness": "fresh", "process": "running", "desired": "running",
             "authentication": "verified", "policy": "enabled", "credentials": "unknown",
             "readiness": "ready", "reason": "none"}
    state["lifecycle"] = {"alpha": fresh, "beta": None}
    page = context.new_page()
    page.set_default_timeout(10_000)
    page.clock.install()
    page.goto(origin+"/login")
    page.get_by_label("Email address").fill(USER["email"])
    page.get_by_label("Password", exact=True).fill("fixture-only-password")
    page.get_by_role("button", name="Sign in securely").click()
    page.get_by_role("heading", name="Overview", exact=True).wait_for()
    page.get_by_role("navigation", name="Main navigation").get_by_role("button", name="Accounts").click()
    alpha = page.locator("tr").filter(has_text="alpha@example.invalid")
    beta = page.locator("tr").filter(has_text="beta@example.invalid")
    alpha.locator(".status-ok").get_by_text("Authenticated", exact=True).wait_for()
    beta.locator(".status-neutral").get_by_text("Unknown", exact=True).wait_for()
    # Expire the observation in the rendered browser without another response.
    page.clock.fast_forward(40_000)
    alpha.locator(".status-neutral").get_by_text("Unknown", exact=True).wait_for()
    # Explicitly stale data must not fall back to the positive legacy field.
    state["lifecycle"]["alpha"] = {**fresh, "freshness": "stale"}
    page.get_by_role("button", name="Refresh all observed data").click()
    alpha.get_by_text("Stale", exact=False).wait_for()
    alpha.locator(".status-neutral").get_by_text("Unknown", exact=True).wait_for()
    # Only absence of the field is the supported older API compatibility path.
    state["lifecycle"].clear()
    page.get_by_role("button", name="Refresh all observed data").click()
    alpha.locator(".status-ok").get_by_text("Authenticated", exact=True).wait_for()
    beta.locator(".status-ok").get_by_text("Authenticated", exact=True).wait_for()
