import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {runResearch} from './runner.mjs';
import {publicAddress,publicFetch} from './public-fetch.mjs';
import https from 'node:https';
import {EventEmitter} from 'node:events';
import {extractEvidence} from './evidence.mjs';

test('real runner caches company searches, limits fetches and hands off evidence only',async()=>{
  const directory=await fs.mkdtemp(path.join(os.tmpdir(),'utide-runner-'));
  try {
    let calls=0;
    const options={searchFn:async(_q,_company,engineType)=>{calls++;return {success:true,engineType,data:{web:[{url:'https://example.com/contact',
      description:'RAW_BODY_NOT_FOR_WRITING',contacts:[{kind:'email',value:'sales@example.com',snippet:'Contact sales@example.com',source:'https://example.com/contact'}],facts:[]}]}};},
      fetchFn:async url=>({success:true,kind:'page_fetch',url,contacts:[],facts:[{snippet:'Peptide manufacturing',source:url}]})};
    const input={directory,scope:{actor:'user-a',task:'batch-a',company:'7:Example'},operation:'search',query:'one'};
    await runResearch(input,options);await runResearch(input,options);
    await runResearch({...input,query:'two'},options);
    assert.equal((await runResearch({...input,query:'three'},options)).error,'search_budget_exhausted');
    assert.equal(calls,2);
    assert.equal((await runResearch({...input,operation:'fetch',url:'http://localhost/'},options)).error,'url_not_from_current_research');
    for(let i=0;i<4;i++)assert.equal((await runResearch({...input,operation:'fetch',url:`https://example.com/page${i}`},options)).success,true);
    assert.equal((await runResearch({...input,operation:'fetch',url:'https://example.com/extra'},options)).error,'fetch_budget_exhausted');
    const summary=await runResearch({...input,operation:'summary'},options);
    assert(!JSON.stringify(summary).includes('RAW_BODY_NOT_FOR_WRITING'));
    assert(summary.evidence.verified.emails.includes('sales@example.com'));
    assert(summary.evidence.facts.length>0);
  } finally {
    if(path.dirname(directory)!==os.tmpdir() || !path.basename(directory).startsWith('utide-runner-'))throw Error('unsafe cleanup');
    await fs.rm(directory,{recursive:true});
  }
});

test('private, loopback and mapped IP destinations are rejected',async()=>{
  for(const ip of ['127.0.0.1','10.0.0.1','169.254.169.254','172.16.0.1','192.168.1.1','::1','::ffff:127.0.0.1','fc00::1'])assert.equal(publicAddress(ip),false);
  assert(publicAddress('8.8.8.8'));
  await assert.rejects(publicFetch('http://127.0.0.1/'));
});

test('automated company research uses GlobalBasic then conditional GlobalAdvanced and shares 2/4 budget',async()=>{
  const directory=await fs.mkdtemp(path.join(os.tmpdir(),'utide-runner-'));
  try{
    const engines=[],fetched=[];
    const result=await runResearch({directory,scope:{actor:'a',task:'batch-x',company:'7:EcoPharmPlus'},
      operation:'batch_research',company_name:'EcoPharmPlus'},
      {searchFn:async(q,name,engine)=>{
        engines.push(engine);
        if(engine==='GlobalBasic')return {success:true,engineType:engine,data:{web:[{url:'https://ekofarmplus.ru/',title:'EcoPharmPlus',contacts:[],facts:[]}]}};
        return {success:true,engineType:engine,data:{web:[{url:'https://ekofarmplus.ru/contact',title:'EcoPharmPlus contact',contacts:[],facts:[]}]}};
      },fetchFn:async url=>{fetched.push(url);return {success:true,kind:'page_fetch',url,contacts:[],facts:[{snippet:'Pharmaceutical company EcoPharmPlus',source:url}]};}});
    assert.deepEqual(engines,['GlobalBasic','GlobalAdvanced']);
    assert.equal(fetched.length,2);
    assert.equal(result.success,true);
    assert.equal(result.engine_types.join(','),'GlobalBasic,GlobalAdvanced');
  }finally{await fs.rm(directory,{recursive:true});}
});

test('batch second round builds on an existing first-round result without changing its engine order',async()=>{
  const directory=await fs.mkdtemp(path.join(os.tmpdir(),'utide-runner-'));
  try{
    const engines=[];
    const input={directory,scope:{actor:'a',task:'batch-reuse',company:'9:Overseas Pharma'},
      company_name:'Overseas Pharma',operation:'batch_research'};
    const searchFn=async(q,_name,engine)=>{
      engines.push(engine);
      if(engine==='GlobalBasic')return {success:true,engineType:engine,data:{web:[{
        url:'https://overseas.example/',title:'Overseas Pharma official site',contacts:[],facts:[]}]}};
      assert.match(q,/overseas\.example/);
      assert.match(q,/Overseas Pharma official site/);
      return {success:true,engineType:engine,data:{web:[{
        url:'https://overseas.example/contact',title:'Overseas Pharma Contact',contacts:[],facts:[]}]}};
    };
    await runResearch({...input,operation:'search',query:'Overseas Pharma official website company background'},
      {searchFn,fetchFn:async url=>({success:true,kind:'page_fetch',url,contacts:[],facts:[]})});
    const result=await runResearch(input,{searchFn,fetchFn:async url=>({success:true,kind:'page_fetch',url,contacts:[],facts:[]})});
    assert.deepEqual(engines,['GlobalBasic','GlobalAdvanced']);
    assert.equal(result.searches[0].used,1);
    assert.equal(result.searches[1].used,2);
  }finally{await fs.rm(directory,{recursive:true});}
});

test('an explicit website with sufficient evidence avoids search and is retained in summaries',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'utide-runner-'));
 try{
  const input={directory,scope:{actor:'a',task:'company:one',company:'1:Example'},company_name:'Example',website:'https://example.com/contact',operation:'batch_research'};
  let searches=0,fetches=0;
  const result=await runResearch(input,{searchFn:async()=>{searches++;throw Error('unexpected_search');},fetchFn:async url=>{
   fetches++;return {success:true,kind:'page_fetch',url,contacts:[{kind:'email',value:'sales@example.com',snippet:'Email sales@example.com',source:url}],facts:[{snippet:'Example supplies ingredients',source:url}]};
  }});
  assert.equal(result.success,true);assert.equal(searches,0);assert.equal(fetches,1);
  const summary=await runResearch({...input,operation:'summary'});
  assert.ok(summary.evidence.verified.emails.includes('sales@example.com'));
 }finally{await fs.rm(directory,{recursive:true});}
});

test('public hostname resolving to private DNS cannot establish a connection',async()=>{
  const previous=https.get;
  https.get=(_url,options)=>{
    const request=new EventEmitter();
    queueMicrotask(()=>options.lookup('example.com',{all:true},error=>request.emit('error',error)));
    return request;
  };
  try {
    await assert.rejects(publicFetch('https://example.com/contact',{
      lookup:(_host,_options,callback)=>callback(null,[{address:'10.0.0.2',family:4}]),
    }),/non_public_address/);
  } finally {https.get=previous;}
});

test('late email with sentence punctuation survives bounded scanning',()=>{
  const result=extractEvidence({url:'https://company.test',mainText:'x'.repeat(100000)+' Contact late@company.test.'});
  assert(result.contacts.some(x=>x.value==='late@company.test'));
});
