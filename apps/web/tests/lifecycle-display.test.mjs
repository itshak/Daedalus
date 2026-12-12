import {test} from "node:test";
import assert from "node:assert/strict";
import {lifecycleDisplay,sessionDisplay,sessionIndicator,upstreamSuspended,upstreamReason} from "../lib/lifecycle-display.ts";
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
 assert.equal(allowedRequest("GET",["metrics"],new URLSearchParams()),true);
 assert.equal(allowedRequest("POST",["metrics"],new URLSearchParams()),false);
});
test("stale observations decay on client clock and accounts remain isolated",()=>{
 assert.equal(sessionDisplay(account,{now:1025}),"authenticated");
 assert.equal(sessionIndicator(account,{now:1025}),true);
 assert.equal(sessionDisplay(account,{now:1031}),"unknown");
 assert.equal(sessionIndicator(account,{now:1031}),null);
 assert.equal(lifecycleDisplay(account,{receivedAge:31}).freshness,"stale");
 assert.equal(sessionDisplay(account,{receivedAge:31}),"unknown");
 const nearlyExpired={...account,lifecycle:{...ready,remaining_ttl:4}};
 assert.equal(sessionDisplay(nearlyExpired,{receivedAge:3}),"authenticated");
 assert.equal(sessionDisplay(nearlyExpired,{receivedAge:5}),"unknown");
 assert.equal(lifecycleDisplay(nearlyExpired,{receivedAge:5}).freshness,"stale");
 const unavailable={session_status:"authenticated",lifecycle:{...ready,process:"stopped",authentication:"unknown",readiness:"unavailable",reason:"process_stopped"}};
 assert.equal(sessionIndicator(account,{receivedAge:5}),true);
 assert.equal(sessionIndicator(unavailable,{receivedAge:5}),null);
});

test("conflicting current session prevents stale positive readiness",()=>{
 for(const current of ["needs_assistance","verification_unavailable","not_connected","paused"]){
   const row={...account,session_status:current};
   assert.equal(sessionDisplay(row),"unknown");
   assert.equal(sessionIndicator(row),null);
   assert.equal(lifecycleDisplay(row).readiness,"unknown");
   assert.equal(lifecycleDisplay(row).reason,"conflicting_session_status");
 }
});

test("persistent suspension overrides fresh authentication without inventing a process failure",()=>{
 const suspended={...account,upstream:{version:1,suspended:true,reason:"provider_restricted"}};
 assert.equal(upstreamSuspended(suspended),true);
 assert.equal(upstreamReason(suspended),"provider_restricted");
 assert.equal(sessionDisplay(suspended),"unknown");
 assert.equal(sessionIndicator(suspended),null);
 assert.equal(lifecycleDisplay(suspended).worker,"running");
 assert.equal(sessionDisplay(account),"authenticated");
 assert.equal(upstreamReason({...account,upstream:{suspended:true,reason:"private details"}}),"unknown");
});
