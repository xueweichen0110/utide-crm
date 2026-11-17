import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {runResearch} from './runner.mjs';
import {compactResults} from './search.mjs';
import {fetchPage} from './fetch.mjs';
import {budgetedFetch,budgetedRender,qualityLimits} from './budget.mjs';

test('quality pages and render attempts have durable independent caps',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'utide-quality-'));
 try{
  const base={directory,scope:{actor:'a',task:'quality:limits',company:'1:Olympia'},limits:qualityLimits()};
  for(let i=0;i<12;i++)assert.equal((await budgetedFetch({...base,url:'https://olympia.example/'+i,run:async()=>({success:true})})).used,i+1);
  assert.equal((await budgetedFetch({...base,url:'https://olympia.example/extra',run:async()=>assert.fail('over budget')})).error,'fetch_budget_exhausted');
  for(let i=0;i<4;i++)assert.equal((await budgetedRender({...base,url:'https://olympia.example/'+i,run:async()=>({html:'team'})})).used,i+1);
  assert.equal((await budgetedRender({...base,url:'https://olympia.example/extra',run:async()=>assert.fail('over budget')})).error,'render_budget_exhausted');
  assert.equal((await budgetedRender({...base,url:'https://olympia.example/0',run:async()=>assert.fail('duplicate')})).reused,true);
 }finally{await fs.rm(directory,{recursive:true});}
});

test('quality search keeps bounded prose for model extraction and has its own trusted higher cap',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'utide-quality-'));
 try{
  let calls=0;
  const input={directory,scope:{actor:'a',task:'company:q',company:'1:Olympia'},company_name:'Olympia',operation:'quality_search'};
  const options={searchFn:async()=>{calls++;return {success:true,engineType:'GlobalBasic',data:{web:[{url:'https://olympia.example/team',research_text:'Jane Smith leads procurement.',title:'Olympia'}]}};}};
  for(let i=0;i<6;i++)assert.equal((await runResearch({...input,query:'Olympia '+i},options)).success,true);
  assert.equal((await runResearch({...input,query:'Olympia extra'},options)).error,'search_budget_exhausted');
  assert.equal((await runResearch({...input,query:'Olympia 0'},options)).reused,true);
  assert.equal(calls,6);
 }finally{await fs.rm(directory,{recursive:true});}
 const result=compactResults({pageItems:[{link:'https://olympia.example',title:'Olympia',mainText:'Olympia medicines. Jane Smith leads procurement.'}]},'Olympia',{researchText:true});
 assert.match(result.data.web[0].research_text,/Jane Smith/);
});

test('quality fetch follows discovered links but refuses invented same-host paths',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'utide-quality-'));
 try{
  const input={directory,scope:{actor:'a',task:'company:q',company:'1:Olympia'},company_name:'Olympia'};
  const options={searchFn:async()=>({success:true,engineType:'GlobalBasic',data:{web:[{url:'https://olympia.example/',research_text:'Olympia medicines',title:'Olympia'}]}}),
   fetchFn:async url=>({success:true,url,kind:'page_fetch',research_text:'Olympia Jane Smith',links:[{url:'https://olympia.example/team',text:'Team'}],contacts:[],facts:[]})};
  await runResearch({...input,operation:'quality_search',query:'Olympia'},options);
  assert.equal((await runResearch({...input,operation:'quality_fetch',url:'https://olympia.example/invented'},options)).error,'url_not_from_current_research');
  assert.equal((await runResearch({...input,operation:'quality_fetch',url:'https://olympia.example/'},options)).success,true);
  assert.equal((await runResearch({...input,operation:'quality_fetch',url:'https://olympia.example/team'},options)).success,true);
 }finally{await fs.rm(directory,{recursive:true});}
});

test('team page generic phone must not suppress rendering in quality mode',async()=>{
 let renders=0;
 const result=await fetchPage('https://olympia.example/team',{researchMode:true,browserlessEnabled:true,
  staticFetch:async()=>new Response('<html>Olympia Pharmacy medicines. Call +1 407 673 2222. <a href="/people/jane">Team profile</a></html>',{headers:{'content-type':'text/html'}}),
  render:async url=>{renders++;return {finalUrl:url,html:'<html>Jane Smith is Director of Procurement at Olympia Pharmacy.</html>'};}});
 assert.equal(renders,1);
 assert.match(result.research_text,/Jane Smith/);
 assert(result.links.some(x=>x.url==='https://olympia.example/people/jane'));
});
