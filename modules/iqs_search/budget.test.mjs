import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {budgetedSearch,budgetedFetch,BUDGET_LIMITS} from './budget.mjs';
import {issueTaskScope,verifyTaskScope,resolveTaskScope,actorDirectory} from './task-scope.mjs';

const SCOPE_A={actor:'u1',task:'task-a',company:'company-a'};

async function tmpdir(){
  return fs.mkdtemp(path.join(os.tmpdir(),'utide-iqs-budget-'));
}
async function cleanup(dir){
  if(path.dirname(dir)!==os.tmpdir()||!path.basename(dir).startsWith('utide-iqs-budget-'))throw Error('unsafe cleanup');
  await fs.rm(dir,{recursive:true});
}

test('two searches per company, duplicates reuse, failures are charged',async()=>{
  const dir=await tmpdir();
  try{
    let calls=0;
    const run=async()=>{calls++;return {success:true,data:{web:[]}};};
    const base={directory:dir,scope:SCOPE_A,run};
    assert.equal((await budgetedSearch({...base,query:'Contact A'})).used,1);
    assert.equal((await budgetedSearch({...base,query:' contact   a '})).reused,true);
    assert.equal(calls,1);
    await budgetedSearch({...base,query:'B',run:async()=>{calls++;throw Error('private');}});
    const exhausted=await budgetedSearch({...base,query:'C'});
    assert.equal(exhausted.error,'search_budget_exhausted');
    assert.equal(exhausted.limit,BUDGET_LIMITS.search);
    assert.equal(calls,2);
    assert.equal((await budgetedSearch({...base,query:'B'})).reused,true);
    // Another company in the same task has its own budget.
    assert.equal((await budgetedSearch({...base,scope:{...SCOPE_A,company:'company-b'},query:'C'})).used,1);
  } finally {await cleanup(dir);}
});

test('search budget provides a stable attempt number and old Generic cache does not bypass existing usage',async()=>{
  const dir=await tmpdir();
  try{
    const {createHash}=await import('node:crypto');
    const file=path.join(dir,createHash('sha256').update('search\n'+JSON.stringify(['u1','task-a','company-a'])).digest('hex')+'.json');
    await fs.writeFile(file,JSON.stringify({used:1,entries:{'contact a':{success:true,engineType:'Generic',data:{web:[]}}}}));
    let attempt;
    const result=await budgetedSearch({directory:dir,scope:SCOPE_A,query:'Contact A',run:async(_q,n)=>{attempt=n;return {success:true,engineType:'GlobalAdvanced'};}});
    assert.equal(attempt,2);
    assert.equal(result.engineType,'GlobalAdvanced');
    assert.equal(result.used,2);
  }finally{await cleanup(dir);}
});

test('page fetches are capped at four distinct pages and deduplicated',async()=>{
  const dir=await tmpdir();
  try{
    let calls=0;
    const run=async url=>{calls++;return {success:true,url};};
    const base={directory:dir,scope:SCOPE_A,run};
    for(const n of [1,2,3,4]) assert.equal((await budgetedFetch({...base,url:`https://x.example/${n}`})).used,n);
    await budgetedFetch({...base,url:'https://x.example/2?utm=1#frag'});
    assert.equal(calls,4);
    assert.equal((await budgetedFetch({...base,url:'https://x.example/5'})).error,'fetch_budget_exhausted');
    assert.equal((await budgetedFetch({...base,url:'ftp://x.example/6'})).error,'invalid_url');
    assert.equal((await budgetedFetch({...base,url:'https://x.example/1'})).reused,true);
  } finally {await cleanup(dir);}
});

test('fetch cache version invalidates old page results without resetting the budget',async()=>{
  const dir=await tmpdir();
  try{
    const {createHash}=await import('node:crypto');
    const file=path.join(dir,createHash('sha256').update('fetch\n'+JSON.stringify(['u1','task-a','company-a'])).digest('hex')+'.json');
    await fs.writeFile(file,JSON.stringify({used:1,entries:{'https://x.example/contact':{success:true,old:true}}}));
    let calls=0;
    const result=await budgetedFetch({directory:dir,scope:SCOPE_A,url:'https://x.example/contact',cacheVersion:'browserless-v1',
      run:async()=>{calls++;return {success:true,new:true};}});
    assert.equal(calls,1);
    assert.equal(result.used,2);
    assert.equal(result.new,true);
    assert.equal((await budgetedFetch({directory:dir,scope:SCOPE_A,url:'https://x.example/contact',cacheVersion:'browserless-v1',
      run:async()=>{calls++;return {success:true};}})).reused,true);
    assert.equal(calls,1);
  }finally{await cleanup(dir);}
});

test('budget requires a trusted scope; model scopes cannot reset it',async()=>{
  const dir=await tmpdir();
  try{
    const invalid=await budgetedSearch({directory:dir,scope:{actor:'',task:'t',company:'c'},query:'a',run:async()=>({success:true})});
    assert.equal(invalid.error,'trusted_task_scope_required');
    assert.equal((await budgetedSearch({directory:dir,scope:null,query:'a',run:async()=>({success:true})})).error,'trusted_task_scope_required');
  } finally {await cleanup(dir);}
});

test('task scope tokens verify, expire and reject tampering without echoing secrets',async()=>{
  const key='k'.repeat(32);
  const token=issueTaskScope({key,...SCOPE_A,now:1000,ttlMs:60000});
  assert.equal(verifyTaskScope(token,{key,now:2000}).ok,true);
  assert.equal(verifyTaskScope(token,{key,now:99999}).error,'trusted_task_scope_expired');
  assert.equal(verifyTaskScope(token,{key:'other',now:2000}).error,'trusted_task_scope_invalid');
  const [v,payload,sig]=token.split('.');
  assert.equal(verifyTaskScope(`${v}.${payload}.${sig.slice(0,-2)}zz`,{key,now:2000}).error,'trusted_task_scope_invalid');
  assert.equal(verifyTaskScope('',{key}).error,'trusted_task_scope_required');
  assert.ok(!JSON.stringify(verifyTaskScope(token,{key:'other'})).includes(payload));
});

test('trusted scope comes from the runner environment and isolates budget directories per actor',async()=>{
  assert.equal(resolveTaskScope({}).error,'trusted_task_scope_required');
  assert.equal(resolveTaskScope({UTIDE_IQS_TASK_TOKEN:'v1.x.y'}).error,'missing_task_key');
  const key='k'.repeat(32);
  const token=issueTaskScope({key,...SCOPE_A});
  const ok=resolveTaskScope({UTIDE_IQS_TASK_TOKEN:token,UTIDE_IQS_TASK_KEY:key});
  assert.equal(ok.ok,true);
  assert.equal(ok.scope.company,'company-a');
  assert.notEqual(actorDirectory('/tmp/budget',{actor:'u1'}),actorDirectory('/tmp/budget',{actor:'u2'}));
});
