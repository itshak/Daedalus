"use client";
import {useEffect,useRef,useState} from "react";
import {scopedQueue,queuePositions,type QueueEntry} from "../lib/task-queue";
import {useLanguage} from "./language-provider";

export function TaskQueuePanel({account,role,revision}:{account:string;role:string;revision:number}){
  const {t}=useLanguage();
  const [rows,setRows]=useState<QueueEntry[]|null>(null);
  const [stale,setStale]=useState(false);
  const [pending,setPending]=useState(false),[message,setMessage]=useState("");
  const [refresh,setRefresh]=useState(0);
  const generation=useRef(0);
  useEffect(()=>{
    let alive=true;
    let timer:ReturnType<typeof setTimeout>|undefined;
    let controller:AbortController|undefined;
    const read=async()=>{const observed=generation.current;controller=new AbortController();try{
      const res=await fetch("/api/controller/accounts/"+encodeURIComponent(account)+"/task-queue",{cache:"no-store",signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
      if(res.status===503){
        if(alive&&generation.current===observed)setStale(true);
        return;
      }
      if(!res.ok)throw Error("Unavailable");
      const entries=scopedQueue(await res.json(),account);
      if(alive&&generation.current===observed){setRows(entries);setStale(false);}
    }catch{if(alive&&generation.current===observed){setRows(null);setStale(true);}}
    finally{if(alive)timer=setTimeout(read,10000);}};
    if(account&&!pending)void read();
    return()=>{alive=false;controller?.abort();if(timer)clearTimeout(timer);};
  },[account,revision,refresh,pending]);
  async function change(row:QueueEntry,action:"cancel"|"up"|"down"){
    if(pending||stale||role==="viewer"||(action==="cancel"&&!window.confirm(t("Cancel this queued task?"))))return;
    generation.current++;setPending(true);setMessage("");
    try{
      const res=await fetch("/api/controller/accounts/"+encodeURIComponent(account)+"/tasks/requests/"+encodeURIComponent(row.request_id)+"/"+(action==="cancel"?"cancel":"move"),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(action==="cancel"?{confirmed:true}:{confirmed:true,direction:action})});
      if(!res.ok)throw Error("Unavailable");
      if(action==="cancel"){const receipt=await res.json();if(receipt.account_id!==account||receipt.request_id!==row.request_id||receipt.status!=="canceled")throw Error("Unavailable");generation.current++;setRows(old=>old?.filter(r=>r.request_id!==row.request_id)??null);}
      else {const updated=scopedQueue(await res.json(),account);generation.current++;setRows(updated);}
      setMessage(action==="cancel"?"Queued task canceled.":"Queue order updated.");
    }catch{generation.current++;setRows(null);setStale(true);setMessage("Queue changed or cancellation was not confirmed. Refresh Activity.");}
    finally{setPending(false);setRefresh(n=>n+1);}
  }
  const positions=queuePositions(rows??[]);
  return <section className="panel"><div className="panel-heading"><div><h3>{t("Task queue")}</h3><p>{t("Approved tasks wait for conflicts to clear and fresh server validation.")}</p></div><button className="secondary-button" onClick={()=>setRefresh(n=>n+1)} disabled={pending}>{t("Refresh")}</button></div>
    {message&&<p role="status">{t(message)}</p>}
    {stale&&rows!==null&&<p role="status">{t("Queue data is stale. Refresh before changing it.")}</p>}
    {rows===null?<p>{t("Task queue unavailable.")}</p>:!rows.length?<p>{t("No waiting tasks.")}</p>:<div className="activity-items">{rows.map(row=><div className="activity-item" key={row.request_id}><div><strong>{t(row.task)} · {t("queued")}</strong><small>{t(row.lane)} · {t("Queue position")}: {positions.get(row.request_id)?.position}/{positions.get(row.request_id)?.total}</small></div>{role!=="viewer"&&<div className="category-tabs"><button disabled={pending||stale||positions.get(row.request_id)?.position===1} className="secondary-button" onClick={()=>void change(row,"up")}>{t("Move up")}</button><button disabled={pending||stale||positions.get(row.request_id)?.position===positions.get(row.request_id)?.total} className="secondary-button" onClick={()=>void change(row,"down")}>{t("Move down")}</button><button disabled={pending||stale} className="secondary-button" onClick={()=>void change(row,"cancel")}>{t("Cancel queued task")}</button></div>}</div>)}</div>}
  </section>;
}
