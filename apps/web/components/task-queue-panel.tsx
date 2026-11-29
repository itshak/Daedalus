"use client";
import {useEffect,useState} from "react";
import {scopedQueue,type QueueEntry} from "../lib/task-queue";
import {useLanguage} from "./language-provider";

export function TaskQueuePanel({account,role,revision}:{account:string;role:string;revision:number}){
  const {t}=useLanguage();
  const [rows,setRows]=useState<QueueEntry[]|null>(null);
  const [pending,setPending]=useState(false),[message,setMessage]=useState("");
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    let alive=true;
    const read=async()=>{try{
      const res=await fetch("/api/controller/accounts/"+encodeURIComponent(account)+"/task-queue",{cache:"no-store",signal:AbortSignal.timeout(10000)});
      if(!res.ok)throw Error("Unavailable");
      const entries=scopedQueue(await res.json(),account);
      if(alive)setRows(entries);
    }catch{if(alive)setRows(null);}};
    if(account){void read();const timer=setInterval(()=>void read(),10000);return()=>{alive=false;clearInterval(timer);};}
    return()=>{alive=false;};
  },[account,revision,refresh]);
  async function change(row:QueueEntry,action:"cancel"|"up"|"down"){
    if(pending||role==="viewer"||(action==="cancel"&&!window.confirm(t("Cancel this queued task?"))))return;
    setPending(true);setMessage("");
    try{
      const res=await fetch("/api/controller/accounts/"+encodeURIComponent(account)+"/tasks/requests/"+encodeURIComponent(row.request_id)+"/"+(action==="cancel"?"cancel":"move"),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(action==="cancel"?{confirmed:true}:{confirmed:true,direction:action})});
      if(!res.ok)throw Error("Unavailable");
      if(action==="cancel"){const receipt=await res.json();if(receipt.account_id!==account||receipt.request_id!==row.request_id||receipt.status!=="canceled")throw Error("Unavailable");}
      else scopedQueue(await res.json(),account);
      setMessage(action==="cancel"?"Queued task canceled.":"Queue order updated.");
    }catch{setMessage("Queue changed or cancellation was not confirmed. Refresh Activity.");}
    finally{setPending(false);setRefresh(n=>n+1);}
  }
  return <section className="panel"><div className="panel-heading"><div><h3>{t("Task queue")}</h3><p>{t("Approved tasks wait for conflicts to clear and fresh server validation.")}</p></div><button className="secondary-button" onClick={()=>setRefresh(n=>n+1)} disabled={pending}>{t("Refresh")}</button></div>
    {message&&<p role="status">{t(message)}</p>}
    {rows===null?<p>{t("Task queue unavailable.")}</p>:!rows.length?<p>{t("No waiting tasks.")}</p>:<div className="activity-items">{rows.map((row,i)=><div className="activity-item" key={row.request_id}><div><strong>{t(row.task)} · {t("queued")}</strong><small>{t(row.lane)} · {row.request_id}</small></div>{role!=="viewer"&&<div className="category-tabs"><button disabled={pending||rows[i-1]?.lane!==row.lane} className="secondary-button" onClick={()=>void change(row,"up")}>{t("Move up")}</button><button disabled={pending||rows[i+1]?.lane!==row.lane} className="secondary-button" onClick={()=>void change(row,"down")}>{t("Move down")}</button><button disabled={pending} className="secondary-button" onClick={()=>void change(row,"cancel")}>{t("Cancel queued task")}</button></div>}</div>)}</div>}
  </section>;
}
