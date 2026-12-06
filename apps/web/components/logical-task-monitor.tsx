"use client";
import {useEffect,useMemo,useState} from "react";
import {useLanguage} from "./language-provider";
import {CATEGORIES,RESOURCES,safeCsv,mergeTaskRefresh,scopedEventPage,scopedTaskDetail,scopedTaskGroup,scopedTaskPage,type Category,
  type EventPage,type TaskDetail,type TaskPage,type TaskRow} from "@/lib/task-telemetry";

type Account={id:string;name:string;world:string};
type Result={key:string;pages:TaskPage[];unavailable:string[];loading:boolean};
const CATEGORY_NAMES={all:"All",active:"Active",waiting:"Waiting",attention:"Needs attention",history:"History"};
const LABELS:Record<string,string>={receipt_status:"Receipt status",execution_status:"Execution status",fixed_transport:"Fixed transport checkpoint",
  transport:"Transport observations",construction:"Construction",recruitment:"Recruitment",observed_wait_ms:"Observed waiting (ms)",
  submitted:"Submission attempts",accepted:"Accepted dispatch",rejected:"Rejected",pending:"Pending / uncertain",
  delivered:"Delivered",verified_incoming:"Verified incoming cargo",shipments:"Shipments",resources:"Resources",
  requested:"Approved resource target",remaining_approved_cap:"Remaining approved cap",uncertain:"Uncertain",evidence:"Evidence",
  freighters:"Freighters",accepted_starts:"Accepted upgrades",observed_completions:"Observed completed upgrades",
  observed_cost:"Observed cost",trained:"Trained units",source_city_id:"Source city ID",destination_city_id:"Destination city ID",
  city_id:"City ID",destination_city:"Destination city ID",position:"Building slot",level:"Level",target_level:"Target level",
  units:"Units by ID",troops:"Land troops",reason:"Reason",ships:"Ships",run_hours:"Run hours",minutes:"Minutes",
  resource:"Resource",reviewed_sources:"Reviewed sources",amount:"Amount",buildings:"Buildings",useFreighters:"Freighters",
  trainTroops:"Land troops",expand_overall:"Expand buildings",wait_resources:"Wait for resources",countRepeat:"Repeat count",
  waiting_time:"Waiting time",fleet:"Fleet",cooldown:"Cooldown",fixed_transfer_checkpoint:"Fixed transfer checkpoint",
  requested_units:"Requested units",run_count:"Execution runs",elapsed_seconds:"Elapsed seconds",observed_active_ms:"Observed active (ms)",
  observed_disconnected_ms:"Observed disconnected (ms)",stage:"Execution stage",wait_reason:"Wait reason",observed_run_ms:"Observed run duration (ms)",inter_run_gap_ms:"Inter-run gap (ms)",outcome:"Run outcome",accepted_resources_per_run_hour:"Accepted resources per observed run hour",throughput_run_ms:"Throughput denominator (run ms)",submitted_batches:"Submitted batches",accepted_batches:"Accepted batches"};
const EVENT_LABELS:Record<string,string>={run_begin:"Engine execution began",run_end:"Engine execution ended",shipment_submitted:"Shipment submission attempted",shipment_accepted:"Shipment accepted",
  shipment_rejected:"Shipment rejected",construction_accepted:"Upgrade accepted",construction_observed:"Upgrade completion observed",
  recruitment_submitted:"Recruitment submission attempted",recruitment_accepted:"Recruitment queue observed",
  wait_enter:"Wait started",wait_exit:"Wait ended"};
function operationTitle(value:string){return value.replace(/([a-z0-9])([A-Z])/g,"$1 $2").replace(/^./,c=>c.toUpperCase()).replace(/\b\w/g,c=>c.toUpperCase());}
function label(key:string){return LABELS[key]??key.replaceAll("_"," ");}
async function read(path:string,signal:AbortSignal){
  const response=await fetch("/api/controller/"+path,{cache:"no-store",signal:AbortSignal.any([signal,AbortSignal.timeout(15000)])});
  if(!response.ok)throw Error("Unavailable");return response.json();
}
function MetricTree({value,name}:{value:unknown;name?:string}){
  const {t,locale}=useLanguage();
  const fmt=(n:number)=>n.toLocaleString(locale==="ru"?"ru-RU":"en-US");
  if(value===null||value===undefined)return <span className="task-unknown">{t("Unknown")}</span>;
  if(typeof value==="number")return <strong>{fmt(value)}</strong>;
  if(typeof value==="boolean")return <strong>{t(value?"Yes":"No")}</strong>;
  if(typeof value==="string")return <strong>{t(label(value))}</strong>;
  if(Array.isArray(value)){
    if(value.length===5&&value.every(x=>typeof x==="number")&&["resources","requested","remaining_approved_cap","accepted_resources_per_run_hour"].includes(name??"")){
      return <div className="task-resource-grid">{RESOURCES.map((r,i)=><div key={r}><small>{t(r)}</small><strong>{fmt(value[i] as number)}</strong></div>)}</div>;
    }
    return <div className="task-nested">{value.map((v,i)=><div key={i} className="task-nested-item"><small>{i+1}</small><MetricTree value={v}/></div>)}</div>;
  }
  if(typeof value==="object")return <dl className="task-metric-tree">{Object.entries(value).map(([k,v])=><div key={k}>
    <dt>{t(label(k))}</dt><dd><MetricTree value={v} name={k}/></dd></div>)}</dl>;
  return <span>{t("Unknown")}</span>;
}
function MetricCards({metrics}:{metrics:Record<string,unknown>|null}){
  const {t,locale}=useLanguage();
  if(!metrics)return null;
  const record=(value:unknown)=>value!==null&&typeof value==="object"&&!Array.isArray(value)?value as Record<string,unknown>:null;
  const transport=record(metrics.fixed_transport??metrics.transport), accepted=record(transport?.accepted);
  const construction=record(metrics.construction),recruitment=record(metrics.recruitment),units=record(recruitment?.accepted);
  const items:[string,unknown][]=[];
  if(accepted)items.push(["Accepted shipments",accepted.shipments]);
  if(construction)items.push(["Accepted upgrades",construction.accepted_starts],["Observed completed upgrades",construction.observed_completions]);
  if(units)items.push(["Accepted units",Object.values(units).every(v=>typeof v==="number")?Object.values(units).reduce<number>((a,v)=>a+Number(v),0):null]);
  if(typeof metrics.observed_run_ms==="number")items.push(["Observed run seconds",Math.floor(metrics.observed_run_ms/1000)]);
  if(!items.length)return null;
  return <div className="task-metric-cards">{items.slice(0,4).map(([name,value])=><div key={name}><small>{t(name)}</small><strong>{typeof value==="number"?value.toLocaleString(locale==="ru"?"ru-RU":"en-US"):t("Unknown")}</strong></div>)}</div>;
}
function FixedCargoChart({metrics}:{metrics:Record<string,unknown>|null}){
  const {t}=useLanguage();
  const fixed=metrics?.fixed_transport as {requested?:unknown;accepted?:{resources?:unknown};uncertain?:boolean}|undefined;
  if(!fixed||fixed.uncertain||!Array.isArray(fixed.requested)||!Array.isArray(fixed.accepted?.resources))return null;
  const target=fixed.requested as number[],accepted=fixed.accepted.resources as number[];
  if(target.length!==5||accepted.length!==5||!target.every((v,i)=>typeof v==="number"&&typeof accepted[i]==="number"&&accepted[i]>=0&&accepted[i]<=v))return null;
  return <div className="task-cargo-chart"><h4>{t("Accepted cargo / approved target")}</h4>{RESOURCES.map((name,i)=>target[i]>0&&<div key={name}><label>{t(name)} · {accepted[i].toLocaleString()} / {target[i].toLocaleString()}</label><progress value={accepted[i]} max={target[i]} aria-label={t(name)+" "+t("Accepted cargo / approved target")}/></div>)}<small>{t("Accepted dispatch, not delivery.")}</small></div>;
}
function TaskDetailPane({account,task,revision,onClose}:{account:Account;task:TaskRow;revision:number;onClose:()=>void}){
  const {t}=useLanguage();const [tab,setTab]=useState("Activities");
  const [detail,setDetail]=useState<TaskDetail|null>(null);const [events,setEvents]=useState<EventPage|null>(null);
  const [error,setError]=useState(false);const [eventError,setEventError]=useState(false);const [eventCursor,setEventCursor]=useState<string|null>(null);
  const path="accounts/"+encodeURIComponent(account.id)+"/logical-tasks/"+encodeURIComponent(task.logical_task_id);
  useEffect(()=>{
    const controller=new AbortController();let live=true;
    read(path,controller.signal).then(v=>scopedTaskDetail(v,account.id,task.logical_task_id))
      .then(v=>{if(live){setDetail(v);setError(false);}}).catch(()=>{if(live)setError(true);});
    return()=>{live=false;controller.abort();};
  },[path,account.id,task.logical_task_id,revision]);
  useEffect(()=>{
    const controller=new AbortController();let live=true;
    const params=new URLSearchParams({limit:"50"});if(eventCursor)params.set("cursor",eventCursor);
    read(path+"/events?"+params,controller.signal).then(v=>scopedEventPage(v,account.id,task.logical_task_id))
      .then(v=>{if(live){setEvents(v);setEventError(false);}}).catch(()=>{if(live)setEventError(true);});
    return()=>{live=false;controller.abort();};
  },[path,account.id,task.logical_task_id,eventCursor,revision]);
  const when=(v:number)=>new Date(v*1000).toLocaleString();
  return <section className="panel task-detail" aria-label={t("Task details")}>
    <div className="panel-heading"><div><h3>{t(operationTitle(task.operation))}</h3><p>{account.name} · {account.world}</p></div>
      <button className="secondary-button" onClick={onClose}>{t("Close")}</button></div>
    <div className="task-detail-status"><span>{t(task.execution_status??"Unknown")}</span><small>{t("Receipt status")}: {t(task.receipt_status.replaceAll("_"," "))}</small></div>
    {error?<p role="alert">{t("Task details unavailable.")}</p>:!detail?<p role="status">{t("Loading task details…")}</p>:<>
      <p className="subtle-message">{t("Partial observed history; acceptance is not completion.")}</p>
      {(detail.observation_gap||detail.observation_degraded||detail.timeline_truncated)&&<p role="status" className="task-warning">{t("Some observations are missing or retained history is truncated.")}</p>}
      <div className="category-tabs" aria-label={t("Task detail sections")}>{["Activities","Statistics","Configuration","Runs & recovery","Technical receipts"].map(name=><button className={tab===name?"tab-selected":"secondary-button"} aria-pressed={tab===name} key={name} onClick={()=>setTab(name)}>{t(name)}</button>)}</div>
      {tab==="Activities"&&<>{eventError?<p role="alert">{t("Activity timeline unavailable.")}</p>:!events?<p role="status">{t("Loading task details…")}</p>:<>
        <div className="task-timeline">{events.events.map((e,i)=><div key={i}>{(i===0||new Date((events.events[i-1].at??events.events[i-1].observed_at)*1000).toLocaleDateString()!==new Date((e.at??e.observed_at)*1000).toLocaleDateString()||events.events[i-1].run_id!==e.run_id)&&<h4>{new Date((e.at??e.observed_at)*1000).toLocaleDateString()} · {e.run_id?t("Run")+" "+e.run_id.slice(0,8):t("Technical receipts")}</h4>}<details><summary><strong>{t(e.kind?EVENT_LABELS[e.kind]??e.kind:e.receipt_status?.replaceAll("_"," ")??"Unknown")}</strong><small>{when(e.at??e.observed_at)}</small></summary>
          <div className="task-event-detail">{e.source==="domain"?<><small>{t("Observed engine event")}</small><MetricTree value={e.data}/><small>{t("Run")}: {e.run_id} · {t("Correlation")}: {e.correlation}</small></>:<p>{t("Controller receipt; not proof of game effects.")}</p>}</div>
        </details></div>)}</div>{!events.events.length&&<p>{t("No recorded observations.")}</p>}
        <div className="category-tabs"><button className="secondary-button" disabled={!eventCursor} onClick={()=>setEventCursor(null)}>{t("Newest")}</button><button className="secondary-button" disabled={!events.next_cursor} onClick={()=>setEventCursor(events.next_cursor)}>{t("Older")}</button></div>
      </>}</>}
      {tab==="Statistics"&&<div><p className="subtle-message">{t("Only measured values are shown. Delivery and unverified costs remain unknown.")}</p><MetricCards metrics={detail.domain_metrics}/><FixedCargoChart metrics={detail.domain_metrics}/><MetricTree value={detail.domain_metrics}/></div>}
      {tab==="Configuration"&&<><p className="subtle-message">{t("Approved configuration (safe fields only)")}</p><MetricTree value={detail.configuration}/></>}
      {tab==="Runs & recovery"&&<div className="activity-items">{detail.runs.map(run=><div key={run.run_id} className="activity-item"><div><strong>{t(run.recovery?"Recovery run":"Initial run")} · {t(run.status)}</strong><small>{when(run.created_at)} — {when(run.updated_at)}</small><small>{run.run_id}</small>{(run.gap||run.timeline_truncated)&&<small>{t("Partial history")}</small>}</div></div>)}{!detail.runs.length&&<p>{t("No execution run observed.")}</p>}</div>}
      {tab==="Technical receipts"&&<><p>{t("Original request ID")}: <code>{detail.logical_task_id}</code></p><p>{t("Receipt status")}: {t(detail.receipt_status.replaceAll("_"," "))}</p><p>{t("Existing technical receipt history and reconciliation controls are available below.")}</p></>}
    </>}
  </section>;
}
export function LogicalTaskMonitor({accounts,enabled,revision}:{accounts:Account[];enabled:boolean;revision:number}){
  const {t}=useLanguage();const [category,setCategory]=useState<Category>("all");const [query,setQuery]=useState("");
  const [accountFilter,setAccountFilter]=useState("");const [world,setWorld]=useState("");const [since,setSince]=useState("");const [until,setUntil]=useState("");
  const [refresh,setRefresh]=useState(0);const [selected,setSelected]=useState<{account:string;logical:string}|null>(null);
  const [result,setResult]=useState<Result|null>(null);const [loadingOlder,setLoadingOlder]=useState(false);
  const filteredAccounts=useMemo(()=>accounts.filter(a=>(!accountFilter||a.id===accountFilter)&&(!world||a.world===world)),[accounts,accountFilter,world]);
  const ids=filteredAccounts.map(a=>a.id);
  const key=JSON.stringify([ids,category,since,until,revision]);
  const params=useMemo(()=>{
    const p=new URLSearchParams({status:category,limit:"20"});
    if(since)p.set("since",String(Math.floor(new Date(since+"T00:00:00").getTime()/1000)));
    if(until)p.set("until",String(Math.floor(new Date(until+"T23:59:59").getTime()/1000)));
    return p;
  },[category,since,until]);
  useEffect(()=>{
    if(!enabled||!ids.length)return;
    let live=true;let timer:ReturnType<typeof setTimeout>|undefined;let current:AbortController|undefined;
    const load=async()=>{
      if(document.visibilityState==="hidden"){timer=setTimeout(load,30000);return;}
      current=new AbortController();const pages:TaskPage[]=[];const unavailable:string[]=[];const retainable:string[]=[];
      for(let i=0;i<ids.length;i+=32){
        if(!live)return;const chunk=ids.slice(i,i+32);const p=new URLSearchParams(params);p.set("accounts",chunk.join(","));
        try{const group=scopedTaskGroup(await read("logical-tasks?"+p,current.signal),chunk);pages.push(...group.pages);unavailable.push(...group.unavailable);retainable.push(...group.unavailable);}
        catch{unavailable.push(...chunk);}
      }
      if(live){
        setResult(old=>({key,pages:mergeTaskRefresh(old?.key===key?old.pages:[],
          pages,retainable,ids,category),unavailable,loading:false}));
        timer=setTimeout(load,unavailable.length?30000:15000);
      }
    };
    void load();return()=>{live=false;current?.abort();if(timer)clearTimeout(timer);};
    // key contains all selected IDs and filters, not private response data.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[enabled,key,params,revision,refresh]);
  const current=enabled&&result?.key===key?result:null;
  const rows=(current?.pages??[]).flatMap(page=>page.tasks.map(task=>({account:filteredAccounts.find(a=>a.id===page.account_id)!,task})))
    .filter(r=>r.account&&(!query.trim()||(r.account.name+" "+r.account.world+" "+r.task.operation).toLowerCase().includes(query.trim().toLowerCase())))
    .sort((a,b)=>b.task.last_observed_at-a.task.last_observed_at);
  const selectedRow=rows.find(r=>r.account.id===selected?.account&&r.task.logical_task_id===selected.logical
    &&!current?.unavailable.includes(r.account.id));
  const summary=Object.fromEntries(CATEGORIES.slice(1).map(k=>[k,(current?.pages??[]).filter(p=>!current?.unavailable.includes(p.account_id)).reduce((n,p)=>n+p.summary[k as keyof TaskPage["summary"]],0)]));
  const download=()=>{const url=URL.createObjectURL(new Blob([safeCsv(rows.map(r=>({account:r.account.name,task:r.task})))],{type:"text/csv;charset=utf-8"}));
    const a=document.createElement("a");a.href=url;a.download="daedalus-tasks.csv";a.click();URL.revokeObjectURL(url);};
  async function older(page:TaskPage){
    if(!page.next_cursor||loadingOlder||current?.unavailable.includes(page.account_id))return;setLoadingOlder(true);
    const captured=key;
    try{
      const p=new URLSearchParams(params);p.set("cursor",page.next_cursor);
      const next=scopedTaskPage(await read("accounts/"+encodeURIComponent(page.account_id)+"/logical-tasks?"+p,AbortSignal.timeout(15000)),page.account_id);
      setResult(old=>old?.key===captured&&!old.unavailable.includes(page.account_id)?{...old,pages:old.pages.map(x=>x.account_id===page.account_id?{...next,tasks:[...x.tasks,...next.tasks.filter(t=>!x.tasks.some(o=>o.logical_task_id===t.logical_task_id))].slice(0,500)}:x)}:old);
    }catch{setResult(old=>old?.key===captured?{...old,pages:old.pages.filter(p=>p.account_id!==page.account_id),unavailable:[...new Set([...old.unavailable,page.account_id])]}:old);}
    finally{setLoadingOlder(false);}
  }
  return <section className="panel logical-task-monitor"><div className="panel-heading"><div><h3>{t("Task monitor")}</h3><p>{t("Observed tasks across your working account scope")}</p></div><button className="secondary-button" onClick={()=>setRefresh(n=>n+1)}>{t("Refresh")}</button></div>
    {!enabled?<p role="status">{t("This backend does not advertise task telemetry. Existing task controls and receipts remain available below.")}</p>:<>
      <div className="task-summary">{CATEGORIES.slice(1).map(k=><button key={k} aria-pressed={category===k} onClick={()=>setCategory(k)}><span>{t(CATEGORY_NAMES[k])}</span><strong>{current&&current.pages.some(p=>!current.unavailable.includes(p.account_id))?summary[k]:"—"}</strong></button>)}</div>
      <div className="category-tabs">{CATEGORIES.map(k=><button key={k} className={category===k?"tab-selected":"secondary-button"} aria-pressed={category===k} onClick={()=>setCategory(k)}>{t(CATEGORY_NAMES[k])}</button>)}</div>
      <div className="task-filters"><label className="field"><span>{t("Search")}</span><input value={query} maxLength={100} onChange={e=>setQuery(e.target.value)} placeholder={t("Account or operation")}/></label>
        <label className="field"><span>{t("Account")}</span><select value={accountFilter} onChange={e=>setAccountFilter(e.target.value)}><option value="">{t("All selected accounts")}</option>{accounts.map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
        <label className="field"><span>{t("World")}</span><select value={world} onChange={e=>setWorld(e.target.value)}><option value="">{t("All")}</option>{[...new Set(accounts.map(a=>a.world))].map(w=><option key={w}>{w}</option>)}</select></label>
        <label className="field"><span>{t("From date")}</span><input type="date" value={since} onChange={e=>setSince(e.target.value)}/></label>
        <label className="field"><span>{t("To date")}</span><input type="date" min={since||undefined} value={until} onChange={e=>setUntil(e.target.value)}/></label>
      </div>
      <div className="category-tabs"><button className="secondary-button" disabled={!rows.length||!!current?.unavailable.length} onClick={download}>{t("Export CSV")}</button></div>
      {!current&&ids.length>0&&<p role="status">{t("Loading task details…")}</p>}
      {current?.unavailable.length? <p className="task-warning" role="status">{t("Unavailable accounts")}: {current.unavailable.map(a=>accounts.find(x=>x.id===a)?.name??a).join(", ")}. {t("Retained observations are stale; counts exclude unavailable accounts.")}</p>:null}
      {current?.pages.some(p=>p.observation_degraded)&&<p className="task-warning">{t("Some observations are missing or retained history is truncated.")}</p>}
      <div className={selectedRow?"task-monitor-split":"task-monitor-single"}>
        <div className="task-card-list">{rows.map(({account,task})=><button key={account.id+":"+task.logical_task_id}
          className="task-card" aria-pressed={selectedRow?.task.logical_task_id===task.logical_task_id&&selectedRow.account.id===account.id}
          disabled={current?.unavailable.includes(account.id)}
          onClick={()=>setSelected({account:account.id,logical:task.logical_task_id})}>
          <div><strong>{t(operationTitle(task.operation))}</strong><span className="status-neutral-label">{t(CATEGORY_NAMES[task.category])}</span></div>
          <small>{account.name} · {account.world}{current?.unavailable.includes(account.id)?" · "+t("Stale"):""}</small><small>{t("Receipt status")}: {t(task.receipt_status.replaceAll("_"," "))} · {t("Execution status")}: {t(task.execution_status??"Unknown")}</small>
          {task.queue&&<small>{t("Queue position")}: {task.queue.position} · {t(task.queue.lane)}</small>}
          {typeof task.latest_run_metrics?.stage==="string"&&<small>{t("Execution stage")}: {t(String(task.latest_run_metrics.stage))}{task.latest_run_metrics.wait_reason?" · "+t(String(task.latest_run_metrics.wait_reason)):""}</small>}
          <MetricCards metrics={task.latest_run_metrics}/><small>{new Date(task.last_observed_at*1000).toLocaleString()}{task.observation_gap?" · "+t("Partial history"):""}</small>
        </button>)}
        {current&&!rows.length&&<p>{t("No matching tasks.")}</p>}
        {current?.pages.filter(p=>p.next_cursor&&!current.unavailable.includes(p.account_id)).map(page=><button key={page.account_id} className="secondary-button" disabled={loadingOlder} onClick={()=>void older(page)}>{t("Older")} · {accounts.find(a=>a.id===page.account_id)?.name??page.account_id}</button>)}
        </div>
        {selectedRow&&<TaskDetailPane key={selectedRow.account.id+":"+selectedRow.task.logical_task_id} account={selectedRow.account} task={selectedRow.task} revision={selectedRow.task.last_observed_at+revision+refresh} onClose={()=>setSelected(null)}/>}
      </div>
    </>}
  </section>;
}
