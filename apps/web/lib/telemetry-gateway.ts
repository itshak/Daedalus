import {scopedTaskGroup,scopedTaskPage,scopedTaskDetail,scopedEventPage} from "./task-telemetry.ts";

export function telemetryResponse(parts:string[],params:URLSearchParams,value:unknown):unknown {
  if(parts.length===1&&parts[0]==="logical-tasks"){
    const accounts=(params.get("accounts")??"").split(",");
    const parsed=scopedTaskGroup(value,accounts);
    return {schema_version:2,account_ids:accounts,pages:parsed.pages.map(page=>({...page,schema_version:2,completeness:"partial"})),unavailable_account_ids:parsed.unavailable};
  }
  if(parts[0]!=="accounts"||parts[2]!=="logical-tasks")return value;
  const account=parts[1];
  const base={schema_version:2,account_id:account,completeness:"partial"};
  if(parts.length===3)return {...scopedTaskPage(value,account),...base};
  const logical=parts[3];
  if(parts.length===4)return {...scopedTaskDetail(value,account,logical),...base};
  if(parts.length===5&&parts[4]==="events")return {...scopedEventPage(value,account,logical),...base,logical_task_id:logical};
  throw Error("Invalid telemetry response route");
}
