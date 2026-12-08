import {test} from "node:test";
import assert from "node:assert/strict";
import {lifecycleDisplay,sessionDisplay,sessionIndicator} from "../lib/lifecycle-display.ts";
import {allowedRequest} from "../lib/request-policy.ts";

const ready={version:1,revision:2,observed_at:1000,freshness:"fresh",process:"running",
 desired:"running",authentication:"verified",policy:"enabled",credentials:"unknown",readiness:"ready",reason:"none"};
const account={session_status:"authenticated",lifecycle:ready};
test("fresh, stale, missing and legacy status are distinct",()=>{
 assert.equal(sessionDisplay(account),"authenticated");
 assert.equal(lifecycleDisplay(account).worker,"running");
 assert.equal(sessionDisplay({session_status:"authenticated"}),"authenticated");
 for(const change of [{version:2},{freshness:"stale"},{process:"conflict"},{reason:"identity_mismatch"},{policy:"paused"}]){
   const row={...account,lifecycle:{...ready,...change}};
   assert.equal(sessionDisplay(row),"unknown");
   assert.equal(sessionIndicator(row),null);
 }
 assert.equal(sessionIndicator({...account,lifecycle:null}),null);
});
test("lifecycle routes are read only",()=>{
 const route=["accounts","alpha","lifecycle"];
 assert.equal(allowedRequest("GET",route,new URLSearchParams()),true);
 assert.equal(allowedRequest("POST",route,new URLSearchParams()),false);
 assert.equal(allowedRequest("GET",route,new URLSearchParams("secret=x")),false);
});
