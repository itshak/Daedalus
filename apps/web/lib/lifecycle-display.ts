/** Display-only lifecycle contract; no operation authorization. */
type Account = { lifecycle?: unknown; session_status?: string; upstream?: unknown };
export type LifecycleDisplay = {
  session: string; worker: string; policy: string; readiness: string;
  freshness: string; observed_at: number | null; reason: string;
};
export type FreshnessOptions = { now?: number; receivedAge?: number; maxAge?: number };
const choices = (v:unknown, options:string[]): v is string => typeof v==="string"&&options.includes(v);
export function lifecycleDisplay(account:Account, opts:FreshnessOptions={}):LifecycleDisplay|null {
  if (!Object.hasOwn(account,"lifecycle")) return null;
  const result:LifecycleDisplay={session:"unknown",worker:"unknown",policy:"unknown",readiness:"unknown",freshness:"missing",observed_at:null,reason:"missing_observation"};
  const raw=account.lifecycle;
  if(!raw||typeof raw!=="object")return result;
  const v=raw as Record<string,unknown>;
  if(v.version!==1||!choices(v.freshness,["missing","stale","fresh"]))return result;
  result.freshness=v.freshness;
  if(v.freshness==="stale")result.reason="stale_observation";
  if(typeof v.observed_at==="number"&&Number.isFinite(v.observed_at)&&v.observed_at>=0&&v.observed_at<=253402300799)result.observed_at=v.observed_at;
  if(v.freshness!=="fresh"||result.observed_at===null)return result;
  const maxAge=opts.maxAge??30;
  let effectiveMax=maxAge;
  if(Object.hasOwn(v,"remaining_ttl")){
    if(typeof v.remaining_ttl!=="number"||!Number.isFinite(v.remaining_ttl)||v.remaining_ttl<0){
      result.freshness="stale";result.reason="stale_observation";return result;
    }
    effectiveMax=Math.min(maxAge,v.remaining_ttl);
  }
  if((opts.receivedAge!==undefined&&(!Number.isFinite(opts.receivedAge)||opts.receivedAge<0||opts.receivedAge>effectiveMax))||
     (opts.now!==undefined&&(!Number.isFinite(opts.now)||opts.now-result.observed_at<0||opts.now-result.observed_at>maxAge))){
    result.freshness="stale";result.reason="stale_observation";return result;
  }
  if(!choices(v.process,["running","stopped","conflict","unknown"])||
     !choices(v.authentication,["verified","rejected","unknown"])||
     !choices(v.policy,["enabled","paused","disabled","unknown"])||
     !choices(v.readiness,["ready","unavailable","unknown"])||
     !choices(v.reason,["none","missing_observation","stale_observation","owner_conflict","process_stopped","verification_unavailable","verification_rejected","policy_blocked","policy_unknown","identity_mismatch","provider_failure","missing_binding"]))return result;
  result.worker=v.process;result.policy=v.policy;result.reason=v.reason;
  if(v.process==="running"&&v.authentication==="verified"&&["none","policy_blocked","policy_unknown"].includes(v.reason))result.session="authenticated";
  else if(v.process==="running"&&v.authentication==="rejected")result.session="needs_assistance";
  if(v.readiness==="ready"&&(result.session!=="authenticated"||v.policy!=="enabled"||v.reason!=="none"||v.desired!=="running"))return {...result,session:"unknown"};
  result.readiness=v.readiness;
  if(result.session==="authenticated"&&account.session_status!=null&&account.session_status!=="authenticated"){
    result.session="unknown";result.readiness="unknown";result.reason="conflicting_session_status";
  }
  return result;
}
export function upstreamSuspended(account:Account):boolean {
  const raw=account.upstream;
  return !!raw&&typeof raw==="object"&&(raw as Record<string,unknown>).suspended===true;
}
export function upstreamReason(account:Account):string {
  if(!upstreamSuspended(account))return "";
  const reason=(account.upstream as Record<string,unknown>).reason;
  return choices(reason,["transport_unavailable","inconclusive","provider_restricted","state_unavailable"])?reason:"unknown";
}
export function sessionDisplay(account:Account, opts:FreshnessOptions={}):string {
  if(upstreamSuspended(account))return "unknown";
  return lifecycleDisplay(account, opts)?.session??account.session_status??"unknown";
}
export function sessionIndicator(account:Account, opts:FreshnessOptions={}):boolean|null {
  const status=sessionDisplay(account, opts);
  if(status==="authenticated")return true;
  if(["unknown","verification_unavailable","validating_session","validating_handoff","assisted_login"].includes(status))return null;
  return false;
}
