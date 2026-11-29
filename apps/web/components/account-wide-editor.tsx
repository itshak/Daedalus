"use client";
import {useEffect,useRef,useState} from "react";
import {useLanguage} from "./language-provider";
import {prepareAccountWide,type AccountWideTask,type AccountWidePreview} from "../lib/account-wide-review";
import {MATERIALS,type BatchTarget,validNativeConfig} from "../lib/native-task-contract";
import {launchReviewedBatch,type BatchResult} from "../lib/reviewed-batch";

async function call(path:string,body?:unknown){
  const preview=body===undefined||path.endsWith("/reward-distribution-plan");
  const response=await fetch("/api/controller/"+path,{cache:"no-store",...(preview?{signal:AbortSignal.timeout(120000)}:{}),...(body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
  if(!response.ok)throw new Error("Request unavailable");return response.json();
}
const gods=["Pan","Dionysus","Tyche","Plutus","Theia","Hephaestus"];
const wonders=["Hephaestus","Hades","Demeter","Athena","Hermes","Ares","Poseidon","Colossus"];
export function AccountWideEditor({task,targets,role}:{task:AccountWideTask;targets:BatchTarget[];role:string}){
  const {t}=useLanguage();
  const [resource,setResource]=useState("wine"),[distribution,setDistribution]=useState("producers"),[freighters,setFreighters]=useState(false);
  const [fixed,setFixed]=useState(false),[percentage,setPercentage]=useState(100),[hours,setHours]=useState(0),[notify,setNotify]=useState(2);
  const [wonder,setWonder]=useState("1"),[count,setCount]=useState(1),[godsSelected,setGods]=useState<number[]>([]),[schedule,setSchedule]=useState(1);
  const [minutes,setMinutes]=useState(20),[fights,setFights]=useState(false),[extent,setExtent]=useState("full"),[x,setX]=useState(50),[y,setY]=useState(50),[radius,setRadius]=useState(15),[delay,setDelay]=useState(1.5),[occupied,setOccupied]=useState(false);
  const [rows,setRows]=useState<AccountWidePreview[]>([]),[results,setResults]=useState<BatchResult[]>([]);
  const [approved,setApproved]=useState(false),[busy,setBusy]=useState(false),[locked,setLocked]=useState(false),[message,setMessage]=useState("");
  const flight=useRef(false),mounted=useRef(false);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  const edit=()=>{setRows([]);setApproved(false);setMessage("");};
  let settings:Record<string,unknown>={};
  switch(task){
    case "distributeResources":settings={resource,mode:distribution,useFreighters:freighters};break;
    case "tavernManager":settings=fixed?{percentage}:{cities_ids:null,run_hours:hours,notification_mode:notify};break;
    case "activateMiracle":settings={wonder,iterations:count};break;
    case "activateShrine":settings={godids:godsSelected,mode:schedule,times:schedule===2?0:count};break;
    case "searchForIslandSpaces":settings={time:minutes,islandList:[],fights:fights?"y":"n"};break;
    case "dumpWorld":settings={waiting_time:delay,coords:extent==="region"?[x,y]:null,radius:extent==="region"?radius:null,shallow:extent==="shallow",non_empty_islands:extent==="shallow"?false:occupied};break;
  }
  const valid=task==="distributeResources"?validNativeConfig(task,{...settings,cities_ids:[1,2]}):task==="tavernManager"&&fixed?Number.isInteger(percentage)&&percentage>=0&&percentage<=100:validNativeConfig(task,settings);
  const disabled=busy||locked||role==="viewer"||targets.length<2||targets.length>32||targets.some(a=>!a.enabled);
  const complete=rows.length===targets.length&&rows.every(r=>!!r.review);
  const expiresAt=complete?Math.min(...rows.map(r=>r.review!.expiresAt)):0;
  useEffect(()=>{
    if(!expiresAt||locked)return;
    const timer=window.setTimeout(()=>{setApproved(false);setRows([]);setMessage("Review expired; prepare a new preview.");},Math.max(0,expiresAt-Date.now()));
    return()=>window.clearTimeout(timer);
  },[expiresAt,locked]);
  async function prepare(){
    if(disabled||!valid||flight.current)return;
    flight.current=true;edit();setBusy(true);
    try{const result=await prepareAccountWide(task,settings,targets,call);if(mounted.current)setRows(result);}
    catch{if(mounted.current)setMessage("Operation preview unavailable; refresh before retrying.");}
    finally{flight.current=false;if(mounted.current)setBusy(false);}
  }
  async function launch(){
    if(disabled||!complete||!approved||flight.current||Date.now()>=expiresAt)return;
    flight.current=true;setBusy(true);setLocked(true);setApproved(false);
    try{
      const entries=rows.map(r=>({account_id:r.account.id,task,preview_id:r.review!.preview_id}));
      const result=await launchReviewedBatch(entries,call,()=>crypto.randomUUID(),()=>mounted.current,async account=>{
      const response=await fetch("/api/controller/accounts/"+encodeURIComponent(account)+"/activity",{cache:"no-store",signal:AbortSignal.timeout(10000)});
      if(!response.ok)throw new Error("Activity unavailable");return response.json();
    });
      if(mounted.current)setResults(result);
    }catch{if(mounted.current)setMessage("Batch check unavailable. Inspect Activity before preparing new reviews.");}
    finally{flight.current=false;if(mounted.current)setBusy(false);}
  }
  const select=(label:string,value:string|number,options:[string|number,string][],change:(v:string)=>void)=><label className="field"><span>{t(label)}</span><select value={value} onChange={e=>{edit();change(e.target.value);}}>{options.map(([v,l])=><option key={v} value={v}>{t(l)}</option>)}</select></label>;
  const number=(label:string,value:number,change:(v:number)=>void,min:number,max:number,step=1)=><label className="field"><span>{t(label)}</span><input type="number" value={Number.isNaN(value)?"":value} min={min} max={max} step={step} onChange={e=>{edit();change(e.target.value===""?NaN:Number(e.target.value));}}/></label>;
  const toggle=(label:string,value:boolean,change:(v:boolean)=>void)=><label className="check-label"><input type="checkbox" checked={value} onChange={e=>{edit();change(e.target.checked);}}/>{t(label)}</label>;
  return <section className="native-automation-editor">
    <p>{t("Apply the same settings independently to every selected account.")}</p>
    <ul>{targets.map(a=><li key={a.id}>{a.name}</li>)}</ul>
    <fieldset disabled={disabled}><legend>{t("Settings")}</legend>
      {task==="distributeResources"&&<>{select("Resource",resource,MATERIALS.map(r=>[r,r==="crystal"?"Glass":r[0].toUpperCase()+r.slice(1)]),v=>{setResource(v);if(v==="wood")setDistribution("even");})}{select("Distribution",distribution,[["even","Balance evenly"],...(resource==="wood"?[]:[["producers","From producers"] as [string,string]])],setDistribution)}<p>{t("All owned cities in each account")}</p>{select("Fleet",freighters?"freighters":"trade",[["trade","Trade ships"],["freighters","Freighters"]],v=>setFreighters(v==="freighters"))}</>}
      {task==="tavernManager"&&<>{select("Tavern operation",fixed?"fixed":"equilibrium",[["equilibrium","Equilibrium (optimize consumption)"],["fixed","Set fixed serving percentage once"]],v=>setFixed(v==="fixed"))}<p>{t("All cities with taverns")}</p>{fixed?number("Serving percentage",percentage,setPercentage,0,100):<>{number("Repeat every (hours; 0 once)",hours,setHours,0,24)}{select("Notifications",notify,[[1,"Every change"],[2,"Only errors"],[3,"None"]],v=>setNotify(Number(v)))}</>}</>}
      {task==="activateMiracle"&&<>{select("Wonder",wonder,wonders.map((w,i)=>[String(i+1),w]),setWonder)}{number("Activations",count,setCount,1,100)}</>}
      {task==="activateShrine"&&<>{gods.map((g,i)=><div key={g}>{toggle(g,godsSelected.includes(i+1),v=>setGods(old=>v?[...old,i+1]:old.filter(n=>n!==i+1)))}</div>)}{select("Activation schedule",schedule,[[1,"Fixed activations"],[2,"Automatic repetition"],[3,"Fixed then automatic"]],v=>setSchedule(Number(v)))}{schedule!==2&&number("Activations",count,setCount,1,10)}</>}
      {task==="searchForIslandSpaces"&&<><p>{t("All owned islands")}</p>{number("Check every (minutes)",minutes,setMinutes,3,1440)}{toggle("Monitor fight activity",fights,setFights)}</>}
      {task==="dumpWorld"&&<>{select("Map extent",extent,[["region","Map region"],["full","Full world"],["shallow","Shallow map"]],setExtent)}{extent==="region"&&<>{number("Map X",x,setX,0,100)}{number("Map Y",y,setY,0,100)}{number("Radius",radius,setRadius,0,200)}</>}{number("Request interval (seconds)",delay,setDelay,1,10,.5)}{extent!=="shallow"&&toggle("Only occupied islands",occupied,setOccupied)}</>}
    </fieldset>
    <button type="button" className="secondary-button" disabled={disabled||!valid} onClick={()=>void prepare()}>{t(busy&&!locked?"Checking current game data…":"Preview all selected accounts")}</button>
    {rows.length>0&&<section className="preview-panel"><h4>{t("Review automation")} · {t("All selected accounts")}</h4>
      {rows.map(r=><div key={r.account.id}><strong>{r.account.name}</strong>{r.error?<p role="alert">{t(r.error)}</p>:<p style={{whiteSpace:"pre-line"}}>{r.review?.summary}</p>}</div>)}
      {!complete&&<p role="alert">{t("Every selected account must have a valid preview before any launch.")}</p>}
      {complete&&<><label className="check-label"><input type="checkbox" checked={approved} disabled={disabled} onChange={e=>setApproved(e.target.checked)}/>{t("I approve starting this automation for all selected accounts")}</label><button type="button" className="primary-button" disabled={disabled||!approved} onClick={()=>void launch()}>{t("Start all selected accounts")}</button></>}
    </section>}
    {results.length>0&&<section><h4>{t("Batch receipts")}</h4><ul>{results.map(r=><li key={r.account_id}>{targets.find(a=>a.id===r.account_id)?.name??r.account_id} · {t(r.status)}{r.reason?" · "+r.reason:""}</li>)}</ul><p>{t(results.every(r=>r.status==="started"||r.status==="queued")?"Reviewed tasks accepted. Check Activity for queued work and execution status.":"Check Activity before starting any further task.")}</p></section>}
    {message&&<p role="status">{t(message)}</p>}
  </section>;
}
