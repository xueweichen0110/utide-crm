import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

// Execute the actual private routing function, with transport/storage dependencies
// supplied as spies. No gateway, credentials or network are needed.
const source=fs.readFileSync(new URL('../runtime/conversation-channel.mjs',import.meta.url),'utf8');
const start=source.indexOf('async function confirmCRMReview(');
const end=source.indexOf('export async function conversationInput',start);
assert(start>=0 && end>start);
function fixture(){
 let bridgeCalls=0,reviewCalls=0;
 const confirm=new Function('resolveBridge','readFile','readCRMReview',
   'crmReviewAllows','grantDirFromEnv',
   `${source.slice(start,end)}; return confirmCRMReview;`)(
   ()=>{bridgeCalls++;return {keyPath:'synthetic'};},async()=> 'test-key',
   ()=>{reviewCalls++;return null;},()=>false,()=>'/synthetic');
 return {confirm,counts:()=>({bridgeCalls,reviewCalls})};
}

test('roster confirmation is never submitted to CRM or rejected for missing CRM credential',async()=>{
 const f=fixture();
 const result=await f.confirm({}, {automatic:false,question:{
   crmReview:true,rosterBatch:'MI-20261118-000001',state:'answered',answer:'确认导入'
 }}, {});
 assert.equal(result,null);
 assert.deepEqual(f.counts(),{bridgeCalls:0,reviewCalls:0});
});

test('CRM confirmation still requires its own stored review',async()=>{
 const f=fixture();
 const result=await f.confirm({}, {question:{crmReview:true,state:'answered'}}, {});
 assert.match(result,/CRM 确认无法核验/);
 assert.deepEqual(f.counts(),{bridgeCalls:1,reviewCalls:1});
});

test('automatic and unanswered confirmations cannot submit CRM',async()=>{
 for(const active of [{automatic:true,question:{crmReview:true,state:'answered'}},
                      {question:{crmReview:true,state:'waiting'}}]){
   const f=fixture();
   assert.equal(await f.confirm({},active,{}),null);
   assert.deepEqual(f.counts(),{bridgeCalls:0,reviewCalls:0});
 }
});
