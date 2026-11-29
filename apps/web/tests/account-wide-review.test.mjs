import {test} from "node:test";
import assert from "node:assert/strict";
import {supportsAllSelected,prepareAccountWide} from "../lib/account-wide-review.ts";
import {launchReviewedBatch} from "../lib/reviewed-batch.ts";
const targets=[{id:"alpha",name:"A",enabled:true},{id:"beta",name:"B",enabled:true}];
const settings={resource:"wine",mode:"producers",useFreighters:false};
function observation(ids){
  return {routes:[{from:ids[0],to:ids[1],resources:[0,100,0,0,0],origin_name:"Producer",destination_name:"Target",
    stock:[0,200,0,0,0],destination_space:[1000,1000,1000,1000,1000],first_load_limit:100,minimum_loads:1}],
    capacity:100,available_ships:1,total_ships:2,ready:true,useFreighters:false};
}
function mockCall(calls,{blocked=false,foreign=false}={}){
  return async(path,body)=>{
    calls.push({path,body});
    const id=path.split("/")[1],ids=id==="alpha"?[1,3]:[2,4];
    if(path.endsWith("/cities"))return {account_id:id,cities:ids.map(id=>({id,name:"City "+id}))};
    if(path.includes("/preflight?"))return {account_id:id,task:"distributeResources",ready:!(blocked&&id==="beta"),unresolved_request:false};
    if(path.endsWith("/reward-distribution-plan")){
      assert.deepEqual(body.draft,{...settings,cities_ids:ids});
      return {account_id:foreign&&id==="beta"?"alpha":id,task:body.task,draft:body.draft,observation:observation(ids),
        preview_id:(id==="alpha"?"a":"b").repeat(43),expires_in:120};
    }
    throw Error("Unexpected call");
  };
}
test("only account-wide tasks expose all selected accounts",()=>{
  for(const task of ["distributeResources","tavernManager","activateShrine","activateMiracle","searchForIslandSpaces","dumpWorld","alertAttacks","alertLowWine"])assert.equal(supportsAllSelected(task),true);
  for(const task of ["sendResources","fillCityWarehouse","constructionList","stationArmy","trainArmy","consolidateResources","research","donationBot","loginDaily"])assert.equal(supportsAllSelected(task),false);
});
test("all-account producer wine previews resolve owned cities independently and reuse reviewed launch",async()=>{
  const calls=[];
  const rows=await prepareAccountWide("distributeResources",settings,targets,mockCall(calls));
  assert.equal(rows.length,2);assert.ok(rows.every(r=>r.review));
  assert.equal(calls.length,6);
  const entries=rows.map(r=>({account_id:r.account.id,task:r.review.task,preview_id:r.review.preview_id}));
  const launches=[];
  const results=await launchReviewedBatch(entries,async(path,body)=>{
    launches.push({path,body});
    if(path==="tasks/reviewed-batch-check")return {account_ids:["alpha","beta"],blocked:[]};
    return {account_id:path.split("/")[1],task:"distributeResources",request_id:body.request_id,status:"started"};
  },()=>crypto.randomUUID(),()=>true);
  assert.deepEqual(results.map(r=>r.status),["started","started"]);
  assert.equal(launches[1].path,"accounts/alpha/tasks/distribution-start");
  assert.equal(launches[2].path,"accounts/beta/tasks/distribution-start");
  assert.notEqual(launches[1].body.request_id,launches[2].body.request_id);
});
test("blocked account prevents issuing tickets, foreign account review rejected",async()=>{
  const calls=[];
  const blocked=await prepareAccountWide("distributeResources",settings,targets,mockCall(calls,{blocked:true}));
  assert.ok(blocked.every(r=>!r.review));
  assert.ok(calls.every(r=>!r.path.endsWith("/reward-distribution-plan")));
  const rows=await prepareAccountWide("distributeResources",settings,targets,mockCall([],{foreign:true}));
  assert.ok(rows[0].review);assert.equal(rows[1].review,undefined);
  await assert.rejects(prepareAccountWide("distributeResources",settings,[targets[0],targets[0]],mockCall([])));
});
