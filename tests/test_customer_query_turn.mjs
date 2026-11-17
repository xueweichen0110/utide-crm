import test from 'node:test';
import assert from 'node:assert/strict';
import {customerListScope,runCustomerList} from '../modules/wecom_entry/runtime/customer-query.mjs';
test('narrow supported intents distinguish personal and accessible',()=>{
 assert.equal(customerListScope('查询我的客户'),'own');
 assert.equal(customerListScope('查询全部可见客户'),'accessible');
 for(const text of ['把我的客户录入CRM','查询我的客户并发送邮件','查询李四的客户'])assert.equal(customerListScope(text),null);
});
test('every turn performs a fresh read; failure never becomes zero',async()=>{
 let calls=0;
 const read=async()=>{calls++;return {ok:true,data:{results:[],count:0,actual_scope:'own',has_more:false,request_id:'request-'+calls}};};
 assert.match(await runCustomerList('own',read),/本轮查询/);
 await runCustomerList('own',read);assert.equal(calls,2);
 const failed=await runCustomerList('own',async()=>({ok:false}));
 assert.doesNotMatch(failed,/0条/);assert.match(failed,/失败/);
});
test('explicit page requests never inherit another session scope',async()=>{
 const {customerListRequest}=await import('../modules/wecom_entry/runtime/customer-query.mjs');
 assert.deepEqual(customerListRequest('查询我的客户第2页'),{scope:'own',offset:50});
 assert.deepEqual(customerListRequest('查询全部可见客户第3页'),{scope:'accessible',offset:100});
 assert.equal(customerListRequest('下一页'),null);
 assert.equal(customerListRequest('查询我的客户第0页'),null);
});
test('channel reads explicit second page through trusted signed route',async()=>{
 const {mkdtemp,writeFile,rm}=await import('node:fs/promises');
 const {tmpdir}=await import('node:os');const {join}=await import('node:path');
 const {createHmac,createHash}=await import('node:crypto');
 const {handleCustomerList}=await import('../modules/wecom_entry/runtime/customer-query.mjs');
 const dir=await mkdtemp(join(tmpdir(),'crm-query-'));const keyPath=join(dir,'bridge.key');
 try {
  await writeFile(keyPath,'synthetic-key');let sent='';let calls=0;
  const entry={text:'查询我的客户第2页',mediaList:[],frame:{body:{chattype:'single',from:{userid:'SalesA'}}},account:{accountId:'default'},config:{plugins:{entries:{'utide-crm-tools':{config:{apiOrigin:'http://synthetic-api:8000',bridgeKeyPath:keyPath}}}}}};
  const route={agentId:'wecom-crm',sessionKey:'agent:wecom-crm:wecom:direct:salesa'};
  const handled=await handleCustomerList({entry,route,chatType:'direct',send:async text=>{sent=text;}},async(url,options)=>{
   calls++;assert.match(url,/scope=own&limit=50&offset=50$/);
   const h=options.headers;
   const canonical=[h['x-utide-timestamp'],h['x-utide-nonce'],'GET',new URL(url).pathname+new URL(url).search,'SalesA','single',createHash('sha256').update('').digest('hex')].join('\n');
   assert.equal(h['x-utide-signature'],createHmac('sha256','synthetic-key').update(canonical).digest('hex'));
   return {ok:false,json:async()=>({detail:'denied'})};
  });
  assert.equal(handled,true);assert.equal(calls,1);assert.match(sent,/失败/);assert.doesNotMatch(sent,/0条/);
 } finally {await rm(dir,{recursive:true,force:true});}
});
