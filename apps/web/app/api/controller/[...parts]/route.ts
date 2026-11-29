import {TRANSPORT_CONFLICT_MESSAGE} from "@/lib/preview-request";
import {controllerTimeout,isReviewPreview,fillPreviewMessage} from "@/lib/preview-request";
import {validRewardDistributionRequest} from "@/lib/reward-distribution-review";
import {proxyProfileRoute,validProxyDraft} from "@/lib/proxy-profiles";
import {challengeRoute,validChallengeDraft} from "@/lib/challenge-policy";
import {extensionRoute,validExtensionDraft} from "@/lib/extension-settings";
import {notificationRoute,notificationOwnerAllowed,validNotificationEnvelope} from "@/lib/notification-settings";
import {validSupply} from "@/lib/construction-contract";
import {validTrainingDraft} from "@/lib/training-contract";
import {REVIEW_START_ROUTES} from "@/lib/generated-operation-contract";
import { NextRequest, NextResponse } from "next/server";
import { z } from "zod";
import { authorizedOperator } from "@/lib/supabase";
import { allowedRequest, controllerOrigin } from "@/lib/controller";
import { telemetryResponse } from "@/lib/telemetry-gateway";
import { controllerQuery } from "@/lib/request-policy";
import { readBoundedBody, BodyLimitExceeded } from "@/lib/bounded-body";
import { gatewayAuditRecord } from "@/lib/gateway-audit";
import { gatewayTraffic } from "@/lib/traffic-guard";
import { validReviewBatch } from "@/lib/reviewed-batch";
import { validNativeConfig, validNativeLaunch, validWorkerDraft, validWorkerLaunch } from "@/lib/native-task-contract";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";
export const maxDuration = 120;
const responseHeaders = { "Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff" };
const buildingTargets = z.object({ upgrades: z.array(z.object({
  position: z.number().int().min(0).max(80),
  target_level: z.number().int().min(1).max(150)
}).strict()).min(1).max(12), supply: z.unknown().optional() }).strict();

const donationDraft = z.object({project:z.enum(["resource","tradegood"]),amount:z.number().int().min(1).max(1_000_000_000)}).strict();
const constructionStart = z.object({ preview_id: z.string().regex(/^[A-Za-z0-9_-]{43}$/), request_id: z.uuid(), confirmed: z.literal(true) }).strict();
const confirmedOnly = z.object({ confirmed: z.literal(true) }).strict();
const recoveryPolicy = z.object({
  confirmed: z.literal(true), enabled: z.boolean(), auto_resume: z.boolean(),
  grace_seconds: z.number().int().min(60).max(3600),
  expected_revision: z.number().int().min(0).optional(),
}).strict();
const recoveryPause = z.object({
  confirmed: z.literal(true),
  seconds: z.union([z.literal(900),z.literal(1800),z.literal(3600),z.null()]),
}).strict();
const recoveryBulk = z.object({
  confirmed: z.literal(true), account_ids: z.array(z.string().regex(/^[a-zA-Z0-9_-]{1,72}$/)).min(1).max(256),
  enabled: z.boolean(), auto_resume: z.boolean(), grace_seconds: z.number().int().min(60).max(3600),
}).strict();

type RouteContext = { params: Promise<{ parts: string[] }> };
async function proxy(request: NextRequest, context: RouteContext) {
  const operator = await authorizedOperator();
  if (operator.state !== "authorized") return NextResponse.json({ error: "Access denied" }, { status: 401, headers: responseHeaders });
  const { parts } = await context.params;
  const url = new URL(request.url);
  if (!allowedRequest(request.method, parts, url.searchParams)) return NextResponse.json({ error: "Operation unavailable in web control center" }, { status: 404, headers: responseHeaders });
  if (((extensionRoute(parts)||challengeRoute(parts)||proxyProfileRoute(parts))&&request.method==="POST"&&operator.role!=="owner")||!notificationOwnerAllowed(operator.role,parts)) return NextResponse.json({error:"Owner authorization required"},{status:403,headers:responseHeaders});
  if (request.method !== "GET" && operator.role === "viewer") return NextResponse.json({ error: "Read-only administrator" }, { status: 403, headers: responseHeaders });
  if (request.method !== "GET" && request.headers.get("origin") !== url.origin)
    return NextResponse.json({ error: "Invalid request origin" }, { status: 403, headers: responseHeaders });
  const read=request.method==="GET";
  if(!gatewayTraffic.allow(operator.user.id+(read?":read":":write"),read?360:90,60_000))
    return NextResponse.json({error:"Too many requests. Try again later."},{status:429,headers:{...responseHeaders,"Retry-After":"60"}});
  const origin = controllerOrigin();
  const token = process.env.DAEDALUS_API_TOKEN;
  if (!origin || !token || token.length < 32) return NextResponse.json({ error: "Backend connection is not provisioned" }, { status: 503, headers: responseHeaders });
  let body: string | undefined;
  if (request.method !== "GET") {
    if (Number(request.headers.get("content-length") ?? 0) > 16000) return NextResponse.json({ error: "Request too large" }, { status: 413, headers: responseHeaders });
    let raw:string;
    try{raw=await readBoundedBody(request.body,16000);}catch(error){return NextResponse.json({error:error instanceof BodyLimitExceeded?"Request too large":"Invalid request"},{status:error instanceof BodyLimitExceeded?413:400,headers:responseHeaders});}
    let value: unknown;
    try { value = JSON.parse(raw); } catch { return NextResponse.json({ error: "Invalid request" }, { status: 400, headers: responseHeaders }); }
    if (proxyProfileRoute(parts)&&!validProxyDraft(value))return NextResponse.json({error:"Invalid network profile review"},{status:422,headers:responseHeaders});
    if (challengeRoute(parts)&&!validChallengeDraft(value))return NextResponse.json({error:"Invalid human challenge policy"},{status:422,headers:responseHeaders});
    if (extensionRoute(parts)&&!validExtensionDraft(value))return NextResponse.json({error:"Invalid extension registration"},{status:422,headers:responseHeaders});
    if (notificationRoute(parts) && (parts[4]==="begin"?JSON.stringify(value)!=='{"confirmed_global":true}':!validNotificationEnvelope(value)))
      return NextResponse.json({error:"Invalid encrypted provider configuration"},{status:422,headers:responseHeaders});
    if (parts.join("/") === "tasks/reviewed-batch-check" && !validReviewBatch(value))
      return NextResponse.json({error:"Invalid independent reviews"},{status:422,headers:responseHeaders});
    if (request.method === "POST" && parts.length === 3 && parts[2] === "tasks" && !validNativeLaunch(value))
      return NextResponse.json({ error: "Invalid task confirmation" }, { status: 422, headers: responseHeaders });
    if (parts.at(-1) === "construction-plan") {
      const parsed=buildingTargets.safeParse(value);
      if(!parsed.success||(parsed.data.supply!==undefined&&!validSupply(parsed.data.supply,Number(parts[3]))))
        return NextResponse.json({ error: "Invalid construction targets or suppliers" }, { status: 422, headers: responseHeaders });
    }
    if (parts.at(-1) === "training-plan" && !validTrainingDraft(value,Number(parts[3])))
      return NextResponse.json({error:"Invalid recruitment draft"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "worker-plan") {
      const item=value as {task?:unknown;draft?:unknown}|null;
      if(!item || typeof item!=="object" || Object.keys(item).length!==2 || !validWorkerDraft(item.task,item.draft))
        return NextResponse.json({error:"Invalid worker draft"},{status:422,headers:responseHeaders});
    }
    if (parts[2]==="production-runs"&&!(parts[4]==="reconcile-plan"?z.object({}).strict().safeParse(value).success:constructionStart.safeParse(value).success))
      return NextResponse.json({error:"Explicit production reconciliation required"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "worker-start" && !validWorkerLaunch(value))
      return NextResponse.json({error:"Explicit worker review required"},{status:422,headers:responseHeaders});
    if(parts.at(-1)==="reward-distribution-plan"&&!validRewardDistributionRequest(value))return NextResponse.json({error:"Invalid operation preview"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "shipment-plan" && !validNativeConfig("sendResources",value))
      return NextResponse.json({error:"Invalid shipment draft"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "vacation-plan" && !z.object({}).strict().safeParse(value).success)
      return NextResponse.json({error:"Invalid vacation review"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "attack-plan") {
      const wave=z.object({round:z.number().int().min(1).max(100),loot:z.boolean(),ships:z.number().int().min(0).max(1e9),units:z.record(z.string().regex(/^[0-9]{1,6}$/),z.number().int().positive().max(1e9))}).strict();
      const draft=z.object({target_city_id:z.number().int().positive().max(999_999_999_999),waves:z.array(wave).min(1).max(8)}).strict().safeParse(value);
      if(!draft.success||draft.data.waves.some((w,i,a)=>!Object.keys(w.units).length||Object.keys(w.units).length>100||(i===0?w.round!==1:w.round<=a[i-1].round)||(w.loot&&(i===0||i!==a.length-1||w.ships!==0))))
        return NextResponse.json({error:"Invalid manual attack draft"},{status:422,headers:responseHeaders});
    }
    if (parts.at(-1) === "grind-plan" && !z.object({target_city_id:z.number().int().positive().max(999_999_999_999),send_notifications:z.boolean()}).strict().safeParse(value).success)
      return NextResponse.json({error:"Invalid automatic attack draft"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "station-plan" && !z.object({destination_city_id:z.number().int().positive().max(999_999_999_999),ground:z.boolean(),all_origins:z.literal(true).optional(),both:z.literal(true).optional()}).strict().refine(v=>!v.both||v.ground).safeParse(value).success)
      return NextResponse.json({error:"Invalid deployment choice"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "build-plan" && !z.object({position:z.number().int().min(0).max(80),building_id:z.number().int().positive().max(999999)}).strict().safeParse(value).success)
      return NextResponse.json({error:"Invalid new building choice"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "layout-plan" && !z.object({template_city_id:z.number().int().positive().max(999_999_999_999)}).strict().safeParse(value).success)
      return NextResponse.json({error:"Invalid layout draft"},{status:422,headers:responseHeaders});
    if (parts.at(-1) === "donation-plan" && !donationDraft.safeParse(value).success)
      return NextResponse.json({ error: "Invalid donation draft" }, { status: 422, headers: responseHeaders });
    if (parts.at(-1) !== "worker-start" && REVIEW_START_ROUTES.includes(parts.at(-1)??"") && !constructionStart.safeParse(value).success)
      return NextResponse.json({ error: "Explicit operation review required" }, { status: 422, headers: responseHeaders });
    if(parts.at(-1)==="move"&&!z.object({confirmed:z.literal(true),direction:z.enum(["up","down"])}).strict().safeParse(value).success)
      return NextResponse.json({error:"Explicit queue ordering required"},{status:422,headers:responseHeaders});
    if (["acknowledge","cancel"].includes(parts.at(-1)??"") && JSON.stringify(value) !== '{"confirmed":true}')
      return NextResponse.json({ error: "Explicit confirmation required" }, { status: 422, headers: responseHeaders });
    if (parts[0] === "recovery" && parts[1] === "policy" && parts[2] === "bulk" && !recoveryBulk.safeParse(value).success)
      return NextResponse.json({ error: "Invalid bulk recovery policy" }, { status: 422, headers: responseHeaders });
    if (parts[0] === "accounts" && parts[2] === "recovery") {
      const action = parts[3];
      const valid = action === "policy" && request.method === "PUT" ? recoveryPolicy.safeParse(value).success
        : action === "pause" ? recoveryPause.safeParse(value).success
        : ["unpause","resume-now","import-saved-token"].includes(action || "") ? confirmedOnly.safeParse(value).success
        : false;
      if (!valid) return NextResponse.json({ error: "Invalid recovery confirmation" }, { status: 422, headers: responseHeaders });
    }
    body = JSON.stringify(value);
  }
  const query = controllerQuery(request.method,parts,url.searchParams);
  const audit=(status:number)=>{const event=gatewayAuditRecord(request.method,parts,operator.role,status,operator.user.id);if(event)console.info(JSON.stringify(event));};
  try {
    const upstream = await fetch(origin + "/api/v1/" + parts.map(encodeURIComponent).join("/") + query, {
      method: request.method, body,
      headers: { "Authorization": "Bearer " + token, ...(body ? { "Content-Type": "application/json" } : {}) },
      redirect: "error", cache: "no-store", signal: AbortSignal.timeout(controllerTimeout(parts,request.method))
    });
    const text = await readBoundedBody(upstream.body,2_000_000);
    let result: unknown;
    try { result = JSON.parse(text); } catch { audit(502); return NextResponse.json({error: request.method === "GET" ? "Invalid backend response" : "Request outcome uncertain — check Activity before retrying"},{status:502,headers:responseHeaders}); }
    if (!upstream.ok) {
      audit(upstream.status);
      const detail=parts.at(-1)==="reward-distribution-plan"&&upstream.status===503&&result&&typeof result==="object"&&"detail" in result?fillPreviewMessage(result.detail):null;
      const transportConflict=upstream.status===409&&result&&typeof result==="object"&&"detail" in result&&result.detail===TRANSPORT_CONFLICT_MESSAGE?TRANSPORT_CONFLICT_MESSAGE:null;
      const militaryError=upstream.status===503&&parts.length===3&&parts[0]==="accounts"?(parts[2]==="military"?"Military inventory unavailable. Check account connection and refresh.":parts[2]==="ship-movements"?"Military movements unavailable. Check account connection and refresh.":null):null;
      return NextResponse.json({error:transportConflict??detail??militaryError??"Backend request could not complete",status:upstream.status},{status:upstream.status>=400&&upstream.status<=599?upstream.status:502,headers:responseHeaders});
    }
    try { result=telemetryResponse(parts,url.searchParams,result); }
    catch { audit(502); return NextResponse.json({error:"Invalid backend response"},{status:502,headers:responseHeaders}); }
    audit(upstream.status);
    return NextResponse.json(result, { status: upstream.status, headers: responseHeaders });
  } catch {
    audit(503);
    return NextResponse.json({ error: isReviewPreview(parts,request.method) ? "Preview timed out. No automation was started." : request.method === "GET" ? "Backend temporarily unreachable" : "Request outcome uncertain — check Activity before retrying" }, { status: 503, headers: responseHeaders });
  }
}
export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
