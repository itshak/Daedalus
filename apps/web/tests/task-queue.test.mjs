import {test} from "node:test";
import assert from "node:assert/strict";
import {scopedQueue,queuePositions} from "../lib/task-queue.ts";
import {allowedRequest} from "../lib/request-policy.ts";
import {launchReceipt,activityReceipt} from "../lib/launch-receipt.ts";
const id="00000000-0000-4000-8000-000000000001",task="fillCityWarehouse";
const entry={request_id:id,task,lane:"transport"};
test("queue DTO rejects foreign identity, bad lane, duplicates and payloads",()=>{
  assert.deepEqual(scopedQueue({account_id:"alpha",entries:[entry]},"alpha"),[entry]);
  for(const body of [{account_id:"beta",entries:[entry]},{account_id:"alpha",entries:[entry,entry]},{account_id:"alpha",entries:[{...entry,lane:"production"}]},{account_id:"alpha",entries:[{...entry,config:{}}]}])assert.throws(()=>scopedQueue(body,"alpha"));
});
test("queue receipts are accepted but not classified as started",()=>{
  assert.equal(launchReceipt({account_id:"alpha",request_id:id,task,status:"queued",task_id:null,pid:null},"alpha",task,id),"queued");
  assert.equal(activityReceipt({account_id:"alpha",next_before:null,events:[{request_id:id,task,status:"queued",created_at:1,updated_at:1}]},"alpha",task,id),"queued");
  assert.equal(allowedRequest("GET",["accounts","alpha","task-queue"],new URLSearchParams()),true);
  assert.equal(allowedRequest("POST",["accounts","alpha","tasks","requests",id,"move"],new URLSearchParams()),true);
});

test("queue positions count each lane independently and follow scheduler order",()=>{
  const production={request_id:"00000000-0000-4000-8000-000000000002",task:"modifyProduction",lane:"production"};
  const next={request_id:"00000000-0000-4000-8000-000000000003",task:"sendResources",lane:"transport"};
  const positions=queuePositions([next,production,entry]);
  assert.deepEqual(positions.get(next.request_id),{position:1,total:2});
  assert.deepEqual(positions.get(production.request_id),{position:1,total:1});
  assert.deepEqual(positions.get(entry.request_id),{position:2,total:2});
});
