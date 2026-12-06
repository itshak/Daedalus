import {test} from "node:test";
import assert from "node:assert/strict";
import {mergeTaskRefresh,scopedTaskPage,scopedTaskGroup,scopedTaskDetail,scopedEventPage,safeCsv} from "../lib/task-telemetry.ts";
import {allowedRequest} from "../lib/request-policy.ts";
const logical="12345678-1234-4234-8234-123456789abc";
const row={logical_task_id:logical,operation:"fillCityWarehouse",receipt_status:"started",execution_status:null,category:"attention",last_observed_at:1700000000,created_at:1700000000,observation_gap:true,queue:null,latest_run_metrics:null};
const page={schema_version:2,account_id:"test",completeness:"partial",tasks:[row],summary:{active:0,waiting:0,attention:1,history:0},next_cursor:null,generated_at:1700000001,observation_degraded:false};
test("telemetry scope, evidence and CSV export",()=>{
  const parsed=scopedTaskPage(page,"test");
  assert.equal(parsed.tasks[0].execution_status,null);
  assert.throws(()=>scopedTaskPage(page,"other"));
  assert.throws(()=>scopedTaskPage({...page,tasks:[row,row]},"test"));
  assert.throws(()=>scopedTaskPage({...page,tasks:[{...row,latest_run_metrics:{password:"secret"}}]},"test"));
  assert.match(safeCsv([{account:"=1+1",task:row}]),/"'=1\+1"/);
  assert.equal(scopedTaskGroup({schema_version:2,account_ids:["test","other"],pages:[page],unavailable_account_ids:["other"]},["test","other"]).unavailable[0],"other");
  assert.throws(()=>scopedTaskGroup({schema_version:2,account_ids:["test","other"],pages:[page],unavailable_account_ids:["test"]},["test","other"]));
});
test("details and events never turn a receipt into a completion",()=>{
  const detail={...row,schema_version:2,account_id:"test",completeness:"partial",generated_at:1700000001,configuration:null,runs:[],domain_metrics:{transport:{delivered:null}},observation_degraded:false,timeline_truncated:false};
  assert.equal(scopedTaskDetail(detail,"test",logical).domain_metrics.transport.delivered,null);
  const events={schema_version:2,account_id:"test",logical_task_id:logical,completeness:"partial",events:[{source:"receipt",observed_at:1700000000,receipt_status:"started"}],next_cursor:null};
  assert.equal(scopedEventPage(events,"test",logical).events[0].source,"receipt");
  assert.throws(()=>scopedEventPage(events,"other",logical));
});
test("BFF telemetry allowlist is read only and bounded",()=>{
  const p=(method,path,query="")=>allowedRequest(method,path.split("/"),new URLSearchParams(query));
  assert.equal(p("GET","logical-tasks","accounts=test,other&limit=20"),true);
  assert.equal(p("GET","logical-tasks","accounts=test,test"),false);
  assert.equal(p("GET","logical-tasks","accounts=test&limit=21"),false);
  assert.equal(p("GET","accounts/test/logical-tasks","cursor=a&cursor=b"),false);
  assert.equal(p("GET","accounts/test/logical-tasks/"+logical+"/events","limit=100"),true);
  assert.equal(p("POST","accounts/test/logical-tasks/"+logical),false);
  assert.equal(p("GET","accounts/test/logical-tasks/"+logical,"raw=true"),false);
});

test("gateway strips unreviewed response fields and enforces scope",async()=>{
  const {telemetryResponse}=await import("../lib/telemetry-gateway.ts");
  const p=telemetryResponse(["accounts","test","logical-tasks"],new URLSearchParams(),{...page,raw_cookie:"secret",tasks:[{...row,password:"secret"}]});
  assert.doesNotMatch(JSON.stringify(p),/secret|raw_cookie|password/);
  assert.equal(scopedTaskPage(p,"test").tasks[0].logical_task_id,logical);
  assert.throws(()=>telemetryResponse(["accounts","other","logical-tasks"],new URLSearchParams(),page));
  assert.throws(()=>telemetryResponse(["accounts","test","logical-tasks"],new URLSearchParams(),{...page,tasks:[{...row,latest_run_metrics:{password:"secret"}}]}));
});

test("task refresh retains only authorized temporary failures in the same scope",()=>{
  const prior=scopedTaskPage(page,"test");
  const fresh={...prior,generated_at:1700000002,tasks:[]};
  assert.deepEqual(mergeTaskRefresh([prior],[],["test"],["test"],"all"),[prior]);
  assert.deepEqual(mergeTaskRefresh([prior],[],[],["test"],"all"),[]);
  assert.deepEqual(mergeTaskRefresh([prior],[],["test"],["other"],"all"),[]);
  assert.deepEqual(mergeTaskRefresh([prior],[fresh],[],["test"],"all"),[fresh]);
});
