/** Display-only lifecycle contract; no operation authorization. */
type Account = { lifecycle?: unknown; session_status?: string };
export type LifecycleDisplay = {
  session: string; worker: string; policy: string; readiness: string;
  freshness: string; observed_at: number | null; reason: string;
};
const choices = (v:unknown, options:string[]): v is string => typeof v==="string"&&options.includes(v);
export function lifecycleDisplay(account:Account):LifecycleDisplay|null {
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
  return result;
}
export function sessionDisplay(account:Account):string {
  return lifecycleDisplay(account)?.session??account.session_status??"unknown";
}
export function sessionIndicator(account:Account):boolean|null {
  const status=sessionDisplay(account);
  if(status==="authenticated")return true;
  if(["unknown","verification_unavailable","validating_session","validating_handoff","assisted_login"].includes(status))return null;
  return false;
}
