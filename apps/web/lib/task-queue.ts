export type QueueEntry={request_id:string;task:string;lane:"transport"|"production"};
export function scopedQueue(value:unknown,account:string):QueueEntry[]{
  if(!value||typeof value!=="object"||!("account_id" in value)||value.account_id!==account||!("entries" in value)||!Array.isArray(value.entries)||value.entries.length>32)throw Error("Invalid queue");
  const seen=new Set<string>();
  const lanes:Record<string,QueueEntry["lane"]>={fillCityWarehouse:"transport",sendResources:"transport",distributeResources:"transport",consolidateResources:"transport",resourceTransportManager:"transport",modifyProduction:"production",modifyAcademyWorkers:"production",modifyTempleWorkers:"production"};
  for(const row of value.entries){
    if(!row||typeof row!=="object"||Object.keys(row).length!==3||typeof row.request_id!=="string"||!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(row.request_id)||seen.has(row.request_id)||typeof row.task!=="string"||!Object.hasOwn(lanes,row.task)||lanes[row.task]!==row.lane)throw Error("Invalid queue entry");
    seen.add(row.request_id);
  }
  return value.entries as QueueEntry[];
}

/** Entries are already ordered by the authoritative scheduler within each lane. */
export function queuePositions(entries:readonly QueueEntry[]):Map<string,{position:number,total:number}>{
  const totals=new Map<QueueEntry["lane"],number>(), seen=new Map<QueueEntry["lane"],number>();
  for(const entry of entries)totals.set(entry.lane,(totals.get(entry.lane)??0)+1);
  return new Map(entries.map(entry=>{
    const position=(seen.get(entry.lane)??0)+1;
    seen.set(entry.lane,position);
    return [entry.request_id,{position,total:totals.get(entry.lane)!}];
  }));
}
