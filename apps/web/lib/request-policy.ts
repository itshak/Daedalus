// Pure allowlist — safe to exercise outside the Next.js runtime.
import {proxyProfileRoute} from "./proxy-profiles.ts";
import {challengeRoute} from "./challenge-policy.ts";
import {extensionRoute} from "./extension-settings.ts";
import {notificationRoute} from "./notification-settings.ts";
import {REVIEW_START_ROUTES} from "./generated-operation-contract.ts";
const simpleRead = new Set(["health", "liveness", "readiness", "metrics", "accounts", "capabilities", "task-control", "account-config", "recovery"]);
const accountResources = new Set(["session", "lifecycle", "cities", "academies", "taverns", "miracles", "shrine-status", "pirate-fortresses", "military", "ship-movements", "tasks", "production-runs", "task-queue"]);
const cityResources = new Set(["production", "buildings", "build-options", "attack-options", "trainable-units", "workshop-upgrades", "market-quotes"]);
const safePart = /^[a-zA-Z0-9_-]{1,72}$/;
const safeNumber = /^[1-9][0-9]{0,11}$/;

function validTelemetryQuery(params:URLSearchParams,keys:string[],max:number):boolean{
  return [...params.keys()].every(k=>keys.includes(k)&&params.getAll(k).length===1)
    &&(!params.has("cursor")||/^[A-Za-z0-9_-]{1,160}$/.test(params.get("cursor")??""))
    &&(!params.has("limit")||(/^[1-9][0-9]{0,2}$/.test(params.get("limit")??"")&&Number(params.get("limit"))<=max))
    &&(!params.has("status")||["all","active","waiting","attention","history","queued","dispatching","started","unconfirmed","rejected","canceled","operator_reconciled"].includes(params.get("status")??""))
    &&(!params.has("operation")||/^[A-Za-z][A-Za-z0-9_]{0,79}$/.test(params.get("operation")??""))
    &&["since","until"].every(k=>!params.has(k)||(/^(?:0|[1-9][0-9]{0,11})$/.test(params.get(k)??"")&&Number(params.get(k))<=253402300799))
    &&(!params.has("since")||!params.has("until")||Number(params.get("since"))<=Number(params.get("until")));
}

export function allowedRequest(method: string, parts: string[], params: URLSearchParams): boolean {
  if (parts.some(part => !safePart.test(part))) return false;
  if (method !== "GET" && params.size !== 0) return false;
  if (method === "GET") {
    if (extensionRoute(parts)||challengeRoute(parts)||proxyProfileRoute(parts)) return params.size===0;
    if (parts.join("/") === "release-status") return params.size===0;
    if (parts.length===1 && parts[0]==="accounts") return params.size===0 || (params.size===1 && params.get("view")==="observed");
    if (parts.length === 1 && simpleRead.has(parts[0])) return params.size===0;
    if (parts.length === 2 && parts[0] === "warehouses") return params.size===0;
    if (parts.length === 3 && parts[0] === "accounts" && parts[2] === "world-reports") return params.size===0;
    if (parts.length === 4 && parts[0] === "accounts" && parts[2] === "world-reports" && /^[a-f0-9]{24}$/.test(parts[3])) return params.size===1 && /^(?:0|[1-9][0-9]{0,4})$/.test(params.get("offset")??"") && Number(params.get("offset"))<=10201;
    if (parts.length === 3 && parts[0] === "accounts" && parts[2] === "administrative-status") return params.size===0;
    if (parts.length===1 && parts[0]==="logical-tasks") {
      const accounts=(params.get("accounts")??"").split(",");
      return accounts.length>=1&&accounts.length<=32&&new Set(accounts).size===accounts.length
        &&accounts.every(a=>/^[a-z][a-z0-9_-]{0,47}$/.test(a))
        &&validTelemetryQuery(params,["accounts","status","operation","since","until","limit"],20);
    }
    if(parts[0]==="accounts"&&parts[2]==="logical-tasks"){
      if(!/^[a-z][a-z0-9_-]{0,47}$/.test(parts[1]??""))return false;
      if(parts.length===3)return validTelemetryQuery(params,["cursor","limit","status","operation","since","until"],100);
      if(!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(parts[3]??""))return false;
      if(parts.length===4)return params.size===0;
      if(parts.length===5&&parts[4]==="events")return validTelemetryQuery(params,["cursor","limit"],100);
      return false;
    }
    if (parts.length === 3 && parts[0] === "accounts" && parts[2] === "activity")
      return [...params.keys()].every(k=>["before","limit","status"].includes(k)&&params.getAll(k).length===1)
        && (!params.has("before")||(/^[1-9][0-9]{0,15}$/.test(params.get("before")??"")&&Number.isSafeInteger(Number(params.get("before")))))
        && (!params.has("limit")||/^(?:[1-9][0-9]?|100)$/.test(params.get("limit")??""))
        && (!params.has("status")||["all","dispatching","started","rejected","unconfirmed","operator_reconciled","queued","canceled"].includes(params.get("status")??""));
    if (parts.length === 3 && parts[0] === "accounts" && parts[2] === "island-destinations") return params.size===2 && ["x","y"].every(k=>/^(?:[1-9][0-9]?|100)$/.test(params.get(k)??""));
    if (parts.length === 3 && parts[0] === "accounts" && (accountResources.has(parts[2]) || parts[2] === "recovery")) return params.size===0;
    if (parts.length === 4 && parts[0] === "accounts" && parts[2] === "recovery" && parts[3] === "jobs") return params.size===0;
    if (parts.length === 4 && parts[0] === "accounts" && parts[2] === "tasks" && parts[3] === "preflight") return params.size===1 && /^[A-Za-z][A-Za-z0-9_]{0,95}$/.test(params.get("task")??"");
    if (parts.length === 5 && parts[0] === "accounts" && parts[2] === "cities" && safeNumber.test(parts[3]) && cityResources.has(parts[4])) {
      if (parts[4] === "market-quotes") return params.size===2 && ["buy", "sell_to_offers", "create_offer"].includes(params.get("side") ?? "") && /^[0-4]$/.test(params.get("resource_type") ?? "");
      return params.size === 0 || parts[4] === "trainable-units" && params.size===1 && ["true","false"].includes(params.get("train_troops")??"");
    }
    return false;
  }
  if (method === "PUT") {
    return parts.length === 4 && parts[0] === "accounts" && parts[2] === "recovery" && parts[3] === "policy";
  }
  if (method === "POST") {
    if (extensionRoute(parts)||challengeRoute(parts)||proxyProfileRoute(parts)) return params.size===0;
    if (notificationRoute(parts)) return params.size===0;
    if (parts.join("/") === "tasks/reviewed-batch-check") return params.size===0;
    if (parts.length === 3 && parts.join("/") === "recovery/policy/bulk") return true;
    if (parts.length === 4 && parts[0] === "accounts" && parts[2] === "recovery"
      && ["pause","unpause","resume-now","import-saved-token"].includes(parts[3])) return true;
    if(parts.length===5&&parts[0]==="accounts"&&parts[2]==="production-runs"&&/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(parts[3])&&["reconcile-plan","reconcile"].includes(parts[4]))return true;
    if (parts.length === 3 && parts[0] === "accounts" && ["shipment-plan","reward-distribution-plan"].includes(parts[2])) return params.size===0;
    if (parts.length === 3 && parts[0] === "accounts" && parts[2] === "tasks") return true;
    if (parts.length === 5 && parts[0] === "accounts" && parts[2] === "cities" && safeNumber.test(parts[3]) && ["training-plan","construction-plan","donation-plan","worker-plan","layout-plan","build-plan","station-plan","grind-plan","attack-plan","vacation-plan"].includes(parts[4]) && params.size === 0) return true;
    if (parts.length === 4 && parts[0] === "accounts" && parts[2] === "tasks" && REVIEW_START_ROUTES.includes(parts[3]) && params.size === 0) return true;
    if (parts.length === 5 && parts[0] === "accounts" && parts[2] === "tasks" && parts[4] === "stop") return true;
    if (parts.length === 6 && parts[0] === "accounts" && parts[2] === "tasks" && parts[3] === "requests" && ["acknowledge","cancel","move"].includes(parts[5])) return true;
  }
  return false;
}
export function validatedControllerOrigin(raw: string | undefined): string | null {
  if (!raw) return null;
  try {
    const url = new URL(raw);
    if (url.protocol !== "https:" || url.username || url.password || url.pathname !== "/" || url.search || url.hash) return null;
    return url.origin;
  } catch { return null; }
}

/** Forward only a query already accepted by the route allowlist. */
export function controllerQuery(method: string, parts: string[], params: URLSearchParams): string {
  if (!allowedRequest(method, parts, params)) throw new Error("Invalid controller route");
  return params.size ? "?" + params.toString() : "";
}
