/** Read-only, scoped telemetry DTOs. Never infer game effects from receipts. */
export const CATEGORIES=["all","active","waiting","attention","history"] as const;
export type Category=typeof CATEGORIES[number];
const RECEIPTS=["queued","dispatching","started","unconfirmed","rejected","canceled","operator_reconciled"];
const ENGINE=["running","stopping","stopped","finished","unavailable"];
const RUNS=[...ENGINE,"dispatching","started","unconfirmed","rejected","skipped"];
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const OP=/^[A-Za-z][A-Za-z0-9_]{0,79}$/;
const CURSOR=/^[A-Za-z0-9_-]{1,160}$/;
type Obj=Record<string,unknown>;
const obj=(v:unknown):v is Obj=>typeof v==="object"&&v!==null&&!Array.isArray(v);
const time=(v:unknown):v is number=>typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=253402300799;
const nat=(v:unknown):v is number=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0;
const named=(v:unknown,values:readonly string[]):v is string=>typeof v==="string"&&values.includes(v);
const id=(v:unknown):v is string=>typeof v==="string"&&UUID.test(v);
const op=(v:unknown):v is string=>typeof v==="string"&&OP.test(v);
const cursor=(v:unknown):v is string|null=>v===null||typeof v==="string"&&CURSOR.test(v);
export type Queue={lane:string;position:number};
export type TaskRow={logical_task_id:string;operation:string;receipt_status:string;execution_status:string|null;
  category:Exclude<Category,"all">;last_observed_at:number;created_at:number;observation_gap:boolean;
  queue:Queue|null;latest_run_metrics:Obj|null};
export type TaskPage={account_id:string;tasks:TaskRow[];summary:Record<Exclude<Category,"all">,number>;
  next_cursor:string|null;generated_at:number;observation_degraded:boolean};
export type TaskRun={run_id:string;status:string;recovery:boolean;created_at:number;updated_at:number;gap:boolean;timeline_truncated:boolean};
export type TaskDetail={account_id:string;logical_task_id:string;operation:string;receipt_status:string;
  execution_status:string|null;queue:Queue|null;configuration:Obj|null;runs:TaskRun[];
  domain_metrics:Obj|null;observation_gap:boolean;observation_degraded:boolean;timeline_truncated:boolean;
  last_observed_at:number;generated_at:number};
export type TaskEvent={source:"receipt"|"domain";observed_at:number;receipt_status?:string;kind?:string;data?:Obj;run_id?:string;correlation?:number;at?:number;seq?:number;mono_ms?:number};
export type EventPage={events:TaskEvent[];next_cursor:string|null};

function queue(v:unknown):Queue|null{
  if(v===null||v===undefined)return null;
  if(!obj(v)||!named(v.lane,["transport","production"])||!nat(v.position)||v.position<1||v.position>256)throw Error("Invalid queue");
  return {lane:v.lane,position:v.position};
}
// Explicit allowlist of typed keys. Strings are never arbitrary configuration,
// logs, player names or response text; the display layer receives no raw payload.
const SAFE_KEYS=new Set(["transport","fixed_transport","construction","recruitment","observed_wait_ms",
  "submitted","accepted","rejected","pending","delivered","verified_incoming","shipments","resources",
  "requested","remaining_approved_cap","uncertain","evidence","freighters","accepted_starts",
  "observed_completions","observed_cost","trained","fleet","construction","recruitment","cooldown",
  "destination_city","city_id","minutes","run_hours","waiting_time","target_level","position",
  "amount","countRepeat","useFreighters","trainTroops","expand_overall","wait_resources","resource",
  "reviewed_sources","buildings","source_city_id","destination_city_id","ships","level","troops","units",
  "reason","run_count","elapsed_seconds","observed_active_ms","observed_disconnected_ms","requested_units","routes","outcome","observed_run_ms","inter_run_gap_ms","accepted_resources_per_run_hour","throughput_run_ms","submitted_batches","accepted_batches","stage","wait_reason"]);
const SAFE_VALUES=["wood","wine","marble","crystal","sulfur","fixed_transfer_checkpoint","fleet","construction",
  "recruitment","resources","cooldown","returned","failed_or_uncertain","waiting","executing"];
function safeValue(v:unknown,depth=0):unknown{
  if(depth>7)throw Error("Invalid telemetry depth");
  if(v===null||typeof v==="boolean"||nat(v))return v;
  if(typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=Number.MAX_SAFE_INTEGER)return v;
  if(named(v,SAFE_VALUES))return v;
  if(Array.isArray(v)&&v.length<=256)return v.map(x=>safeValue(x,depth+1));
  if(obj(v)&&Object.keys(v).length<=256){
    const out:Obj=Object.create(null);
    for(const [key,value] of Object.entries(v)){
      if(!SAFE_KEYS.has(key)&&!/^[1-9][0-9]{0,7}$/.test(key))throw Error("Unknown telemetry field");
      out[key]=safeValue(value,depth+1);
    }
    return out;
  }
  throw Error("Invalid telemetry value");
}
function safeObject(v:unknown):Obj|null{
  if(v===null||v===undefined)return null;
  if(!obj(v))throw Error("Invalid observation");
  return safeValue(v) as Obj;
}
function taskRow(v:unknown):TaskRow{
  if(!obj(v)||!id(v.logical_task_id)||!op(v.operation)||!named(v.receipt_status,RECEIPTS)
    ||!(v.execution_status===null||named(v.execution_status,ENGINE))||!named(v.category,CATEGORIES.slice(1))
    ||!time(v.last_observed_at)||!time(v.created_at)||typeof v.observation_gap!=="boolean")throw Error("Invalid logical task");
  return {logical_task_id:v.logical_task_id,operation:v.operation,receipt_status:v.receipt_status,
    execution_status:v.execution_status,category:v.category as TaskRow["category"],last_observed_at:v.last_observed_at,
    created_at:v.created_at,observation_gap:v.observation_gap,queue:queue(v.queue),latest_run_metrics:safeObject(v.latest_run_metrics)};
}
export function scopedTaskPage(v:unknown,account:string):TaskPage{
  if(!obj(v)||v.schema_version!==2||v.account_id!==account||v.completeness!=="partial"
    ||!Array.isArray(v.tasks)||v.tasks.length>100||!cursor(v.next_cursor)||!time(v.generated_at)
    ||typeof v.observation_degraded!=="boolean"||!obj(v.summary))throw Error("Invalid telemetry page");
  const summary={} as TaskPage["summary"];
  for(const key of CATEGORIES.slice(1) as Exclude<Category,"all">[]){
    if(!nat(v.summary[key]))throw Error("Invalid task summary");summary[key]=v.summary[key];
  }
  const tasks=v.tasks.map(taskRow);
  if(new Set(tasks.map(x=>x.logical_task_id)).size!==tasks.length)throw Error("Duplicate task");
  return {account_id:account,tasks,summary,next_cursor:v.next_cursor,generated_at:v.generated_at,observation_degraded:v.observation_degraded};
}
export function scopedTaskGroup(v:unknown,accounts:string[]):{pages:TaskPage[];unavailable:string[]}{
  if(!obj(v)||v.schema_version!==2||!Array.isArray(v.account_ids)||v.account_ids.join(",")!==accounts.join(",")
    ||!Array.isArray(v.pages)||!Array.isArray(v.unavailable_account_ids)||v.pages.length>accounts.length)throw Error("Invalid task scope");
  const pages=v.pages.map(p=>{
    if(!obj(p)||typeof p.account_id!=="string"||!accounts.includes(p.account_id))throw Error("Wrong task scope");
    return scopedTaskPage(p,p.account_id);
  });
  const unavailable=v.unavailable_account_ids;
  if(unavailable.some(a=>typeof a!=="string"||!accounts.includes(a))
    ||new Set([...pages.map(p=>p.account_id),...unavailable]).size!==accounts.length
    ||pages.length+unavailable.length!==accounts.length)throw Error("Incomplete task scope");
  return {pages,unavailable};
}
export function scopedTaskDetail(v:unknown,account:string,logical:string):TaskDetail{
  if(!obj(v)||v.schema_version!==2||v.account_id!==account||v.logical_task_id!==logical||!id(logical)
    ||!op(v.operation)||!named(v.receipt_status,RECEIPTS)||!(v.execution_status===null||named(v.execution_status,ENGINE))
    ||!Array.isArray(v.runs)||v.runs.length>100||v.completeness!=="partial"||!time(v.last_observed_at)||!time(v.generated_at)
    ||typeof v.observation_gap!=="boolean"||typeof v.observation_degraded!=="boolean"||typeof v.timeline_truncated!=="boolean")throw Error("Invalid task detail");
  const runs:TaskRun[]=v.runs.map(r=>{
    if(!obj(r)||!id(r.run_id)||!named(r.status,RUNS)||typeof r.recovery!=="boolean"||!time(r.created_at)||!time(r.updated_at)
      ||typeof r.gap!=="boolean"||typeof r.timeline_truncated!=="boolean")throw Error("Invalid run");
    return {run_id:r.run_id,status:r.status,recovery:r.recovery,created_at:r.created_at,updated_at:r.updated_at,gap:r.gap,timeline_truncated:r.timeline_truncated};
  });
  return {account_id:account,logical_task_id:logical,operation:v.operation,receipt_status:v.receipt_status,
    execution_status:v.execution_status,queue:queue(v.queue),configuration:safeObject(v.configuration),runs,
    domain_metrics:safeObject(v.domain_metrics),observation_gap:v.observation_gap,observation_degraded:v.observation_degraded,
    timeline_truncated:v.timeline_truncated,last_observed_at:v.last_observed_at,generated_at:v.generated_at};
}
export function scopedEventPage(v:unknown,account:string,logical:string):EventPage{
  if(!obj(v)||v.schema_version!==2||v.account_id!==account||v.logical_task_id!==logical||v.completeness!=="partial"
    ||!Array.isArray(v.events)||v.events.length>100||!cursor(v.next_cursor))throw Error("Invalid event page");
  const events:TaskEvent[]=v.events.map(e=>{
    if(!obj(e)||!time(e.observed_at))throw Error("Invalid event");
    if(e.source==="receipt"&&named(e.receipt_status,RECEIPTS))return {source:"receipt",observed_at:e.observed_at,receipt_status:e.receipt_status};
    if(e.source!=="domain"||!id(e.run_id)||!time(e.at)||!nat(e.correlation)||e.correlation<1||!nat(e.seq)||e.seq<1||!nat(e.mono_ms)
      ||!named(e.kind,["run_begin","run_end","shipment_submitted","shipment_accepted","shipment_rejected","construction_accepted","construction_observed",
        "recruitment_submitted","recruitment_accepted","wait_enter","wait_exit"]))throw Error("Invalid domain event");
    const data=safeObject(e.data);if(!data)throw Error("Missing event data");
    return {source:"domain",observed_at:e.observed_at,kind:e.kind,data,run_id:e.run_id,correlation:e.correlation,at:e.at,seq:e.seq,mono_ms:e.mono_ms};
  });
  return {events,next_cursor:v.next_cursor};
}

export const RESOURCES=["wood","wine","marble","crystal","sulfur"] as const;
export function safeCsv(rows:{account:string;task:TaskRow}[]):string{
  const cell=(v:unknown)=>{
    const text=String(v??"");
    return '"'+(/^[\s\u0000-\u001f]*[=+\-@]/.test(text)?"'"+text:text).replaceAll('"','""')+'"';
  };
  return [["account","logical_task_id","operation","receipt_status","execution_status","last_observed_at"],
    ...rows.map(r=>[r.account,r.task.logical_task_id,r.task.operation,r.task.receipt_status,r.task.execution_status,
      new Date(r.task.last_observed_at*1000).toISOString()])].map(r=>r.map(cell).join(",")).join("\r\n");
}

/** Retain observations only after a validated, authorized group marks them unavailable. */
export function mergeTaskRefresh(previous:readonly TaskPage[],fresh:readonly TaskPage[],
  retainable:readonly string[],scope:readonly string[],category:Category):TaskPage[]{
  const old=new Map(previous.map(p=>[p.account_id,p]));
  const current=new Map(fresh.map(p=>[p.account_id,p]));
  const result:TaskPage[]=[];
  for(const id of scope){
    const page=current.get(id),prior=old.get(id);
    if(page){
      if(prior&&prior.tasks.length>20&&(category==="all"||category==="history")){
        const known=new Set(page.tasks.map(t=>t.logical_task_id));
        // Only completed history from earlier pages survives a refresh.
        // Do not retain potentially running or waiting rows as current data.
        const history=prior.tasks.slice(20).filter(t=>t.category==="history"&&!known.has(t.logical_task_id));
        const tasks=[...page.tasks,...history].slice(0,500);
        result.push({...page,tasks,next_cursor:history.length&&tasks.length<500?prior.next_cursor:page.next_cursor});
      }else result.push(page);
    }else if(prior&&retainable.includes(id)){
      result.push(prior);
    }
  }
  return result;
}
