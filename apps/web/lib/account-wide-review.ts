import {type BatchTarget,scopedCities,readyPreflight,validNativeConfig,fixedTavernReview} from "./native-task-contract.ts";
import {parseRewardDistributionReview} from "./reward-distribution-review.ts";
import {type QueuedReview} from "./reviewed-batch.ts";

export const ALL_SELECTED_ACCOUNTS="@selected";
export const ACCOUNT_WIDE_REVIEW_TASKS=["distributeResources","tavernManager","activateMiracle","activateShrine","searchForIslandSpaces","dumpWorld"] as const;
export type AccountWideTask=typeof ACCOUNT_WIDE_REVIEW_TASKS[number];
export function isAccountWideReviewTask(task:string):task is AccountWideTask{
  return (ACCOUNT_WIDE_REVIEW_TASKS as readonly string[]).includes(task);
}
export function supportsAllSelected(task:string){
  return isAccountWideReviewTask(task)||task==="alertAttacks"||task==="alertLowWine";
}
type Draft=Record<string,unknown>;
type Call=(path:string,body?:unknown)=>Promise<unknown>;
export type AccountWidePreview={account:BatchTarget;review?:QueuedReview;error?:string};
type Prepared={account:BatchTarget;draft?:Draft;prefix:string;error?:string};
export async function prepareAccountWide(task:AccountWideTask,settings:Draft,targets:BatchTarget[],call:Call):Promise<AccountWidePreview[]>{
  if(!isAccountWideReviewTask(task)||targets.length<2||targets.length>32||targets.some(a=>!a.enabled||!a.id)||new Set(targets.map(a=>a.id)).size!==targets.length)
    throw new Error("Invalid account scope");
  const prepared:Prepared[]=await Promise.all(targets.map(async account=>{
    const prefix="accounts/"+encodeURIComponent(account.id);
    try{
      if(!readyPreflight(await call(prefix+"/tasks/preflight?task="+task),account.id,task))
        return {account,prefix,error:"Task prerequisites are not ready."};
      let draft={...settings};
      if(task==="distributeResources"){
        const cities=scopedCities(await call(prefix+"/cities"),account.id);
        if(cities.length<2)return {account,prefix,error:"At least two authenticated cities are required."};
        draft={...settings,cities_ids:cities.map(c=>c.id)};
      }else if(task==="tavernManager"&&Object.hasOwn(settings,"percentage")){
        const data=await call(prefix+"/taverns") as {account_id?:string;synthetic_demo?:boolean;taverns?:Record<string,unknown>[]};
        if(!data||data.account_id!==account.id||data.synthetic_demo===true||!Array.isArray(data.taverns))throw new Error("Invalid inventory");
        const fixed=fixedTavernReview(data.taverns.filter(r=>r.has_tavern===true),Number(settings.percentage));
        if(!fixed)throw new Error("Invalid taverns");
        draft={run_hours:0,fixed_servings:fixed};
      }
      if(!validNativeConfig(task,draft))throw new Error("Invalid settings");
      return {account,draft,prefix};
    }catch{return {account,prefix,error:"Account data unavailable. No automation was started."};}
  }));
  if(prepared.some(r=>r.error))return prepared.map(r=>({account:r.account,error:r.error??"not attempted"}));
  const reviews:AccountWidePreview[]=await Promise.all(prepared.map(async ({account,draft,prefix})=>{
    try{
      const requestedAt=Date.now();
      const data=parseRewardDistributionReview(await call(prefix+"/reward-distribution-plan",{task,draft}),account.id,task,draft!);
      const summary=data.shipment?data.shipment.routes.map(r=>r.origin_name+" → "+r.destination_name+": "+r.resources.reduce((a,b)=>a+b,0).toLocaleString()).join("\n")
        +"\n"+data.shipment.available_ships+"/"+data.shipment.total_ships+" vessels; "+data.shipment.capacity+" per vessel":data.policySummary??"";
      return {account,review:{account_id:account.id,accountName:account.name,task,preview_id:data.preview_id,summary,expiresAt:requestedAt+data.expires_in*1000}};
    }catch{return {account,error:"Operation preview unavailable; refresh before retrying."};}
  }));
  const tickets=reviews.flatMap(r=>r.review?[r.review.preview_id]:[]);
  if(new Set(tickets).size!==tickets.length)
    return reviews.map(r=>({account:r.account,error:"Operation preview unavailable; refresh before retrying."}));
  return reviews;
}
