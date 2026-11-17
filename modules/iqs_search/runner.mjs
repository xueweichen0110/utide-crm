// Trusted backend entry. Actor/task/company arrive on stdin from an authorized DB lookup,
// never from model-supplied CLI flags. This file is not exposed as a model tool.
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import {search} from './search.mjs';
import {fetchPage} from './fetch.mjs';
import {budgetedSearch,budgetedFetch,budgetedRender,qualityLimits} from './budget.mjs';
import {renderWithBrowserless} from './browserless.mjs';
import {actorDirectory,scopeKey} from './task-scope.mjs';
import {mergeEvidence} from './evidence.mjs';

const FETCH_CACHE_VERSION='page-fetch-browserless-v1';

function officialUrl(value){
  if(!value)return '';
  try{const url=new URL(/^https?:\/\//i.test(value)?value:`https://${value}`);
    return /^https?:$/.test(url.protocol)&&!url.username&&!url.password?url.href:'';
  }catch{return '';}
}

export async function storedEvidence(directory,scope,company=scope.company,website='') {
  const items=[];const eligibleHosts=new Set();
  const provided=officialUrl(website);if(provided)eligibleHosts.add(new URL(provided).hostname);
  for(const kind of ['search','fetch']) {
    const digest=createHash('sha256').update(kind+'\n'+scopeKey(scope)).digest('hex');
    let state;
    try {state=JSON.parse(await fs.readFile(path.join(directory,digest+'.json'),'utf8'));}
    catch(e){if(e.code==='ENOENT')continue;throw e;}
    for(const result of Object.values(state.entries||{})) {
      if(result.success && Array.isArray(result.data?.web)
          && ['GlobalBasic','GlobalAdvanced'].includes(result.engineType)) {
        for(const item of result.data.web) {items.push(item);if(item.url)eligibleHosts.add(new URL(item.url).hostname);}
      }
      else if(result.success && (result.evidence || result.kind==='page_fetch')) {
        const ev=result.evidence || result;
        let host='';try{host=new URL(ev.url).hostname;}catch{}
        if(host&&eligibleHosts.has(host))items.push({url:ev.url,contacts:ev.contacts||[],facts:ev.facts||[]});
      }
    }
  }
  return mergeEvidence(items,company);
}

export async function runResearch(input,{searchFn=search,fetchFn=fetchPage}={}) {
  const {scope,operation,query,url}=input;
  if(!scope || !['actor','task','company'].every(k=>typeof scope[k]==='string' && scope[k] && scope[k].length<=1000))
    return {success:false,error:'invalid_scope'};
  const directory=actorDirectory(input.directory,scope);
  const companyName=String(input.company_name||scope.company).trim().slice(0,255);
  if(operation==='quality_search'){
    const result=await budgetedSearch({directory,scope,query,cacheVersion:'quality-v1',limits:qualityLimits(),
      run:(q,attempt)=>searchFn(q,companyName,attempt===1?'GlobalBasic':'GlobalAdvanced',input.website||'',true)});
    const documents=(result.data?.web||[]).map(x=>({url:x.url,title:x.title||'',text:x.research_text||x.description||'',links:[]}));
    return {success:Boolean(result.success),error:result.error,used:result.used,limit:result.limit,reused:result.reused,documents};
  }
  if(operation==='quality_fetch'){
    const allowed=new Set();const provided=officialUrl(input.website);if(provided)allowed.add(provided);
    for(const kind of ['search','fetch']){
      const digest=createHash('sha256').update(kind+'\n'+scopeKey(scope)).digest('hex');
      let state;try{state=JSON.parse(await fs.readFile(path.join(directory,digest+'.json'),'utf8'));}
      catch(e){if(e.code==='ENOENT')continue;throw e;}
      for(const [key,value] of Object.entries(state.entries||{})){
        if(!key.startsWith('quality-v1\n')||!value.success)continue;
        for(const item of value.data?.web||[])if(item.url)allowed.add(item.url);
        if(value.url)allowed.add(value.url);
        for(const link of value.links||[])if(link.url)allowed.add(link.url);
      }
    }
    if(!allowed.has(url))return {success:false,error:'url_not_from_current_research',documents:[]};
    const limits=qualityLimits();
    const result=await budgetedFetch({directory,scope,url,cacheVersion:'quality-v1',limits,
      run:target=>fetchFn(target,{researchMode:true,render:async page=>{
        const rendered=await budgetedRender({directory,scope,url:page,limits,run:renderWithBrowserless});
        if(!rendered.success)throw Error('render_unavailable');
        return rendered;
      }})});
    return {success:Boolean(result.success),error:result.error,used:result.used,limit:result.limit,reused:result.reused,
      render_status:result.render_status,
      documents:result.success?[{url:result.url||url,title:result.title||'',text:result.research_text||'',links:result.links||[]}]:[]};
  }
  if(operation==='summary')return {success:true,evidence:await storedEvidence(directory,scope,companyName,input.website)};
  if(operation==='search')return budgetedSearch({directory,scope,query,
    run:(q,attempt)=>searchFn(q,companyName,attempt===1?'GlobalBasic':'GlobalAdvanced',input.website||'')});
  if(operation==='fetch') {
    const evidence=await storedEvidence(directory,scope);
    // Only URLs actually returned by this company's search can be fetched.
    const hosts=new Set(evidence.sources.map(s=>new URL(s).hostname));
    let parsed;try{parsed=new URL(url);}catch{return {success:false,error:'invalid_url'};}
    if(!hosts.has(parsed.hostname) || parsed.username || parsed.password)
      return {success:false,error:'url_not_from_current_research'};
    return budgetedFetch({directory,scope,url,run:fetchFn,cacheVersion:FETCH_CACHE_VERSION});
  }
  if(operation==='batch_research') {
    if(!companyName)return {success:false,error:'company_name_required'};
    const fetched=[];const provided=officialUrl(input.website);
    if(provided){
      const result=await budgetedFetch({directory,scope,url:provided,run:fetchFn,cacheVersion:FETCH_CACHE_VERSION});
      fetched.push({url:provided,success:Boolean(result.success),used:result.used,limit:result.limit});
      const evidence=await storedEvidence(directory,scope,companyName,provided);
      if(evidence.facts.length && evidence.contacts.some(c=>['email','phone'].includes(c.kind)))
        return {success:true,evidence,searches:[],fetches:fetched,engine_types:[]};
    }
    // Engine selection follows this workflow's phase, not the lifetime budget counter.
    // Earlier searches may consume budget, but must not silently turn round one into Advanced.
    const searchOnce=(q,engineType)=>budgetedSearch({directory,scope,query:q,cacheVersion:'overseas-v2',
      run:text=>searchFn(text,companyName,engineType,input.website||'')});
    const first=await searchOnce([companyName,'official website company background'].join(' '),'GlobalBasic');
    const firstWeb=Array.isArray(first.data?.web)?first.data.web:[];
    const firstEvidence=await storedEvidence(directory,scope,companyName,provided);
    const hasContact=firstEvidence.contacts.some(c=>['email','phone'].includes(c.kind));
    const hasFacts=firstEvidence.facts.length>0;
    const searches=[{engineType:first.engineType||'GlobalBasic',success:Boolean(first.success),used:first.used,limit:first.limit}];
    let second=null;
    if(!first.success||!hasContact||!hasFacts) {
      const domains=firstWeb.map(item=>{try{return new URL(item.url).hostname.replace(/^www\./,'');}catch{return '';}}).filter(Boolean);
      const titles=firstWeb.map(item=>String(item.title||'').replace(/[^\p{L}\p{N} .&-]/gu,' ').trim()).filter(Boolean);
      const anchors=[...new Set([...domains.slice(0,2),...titles.slice(0,1)])].join(' ');
      const secondQuery=[companyName,anchors||provided,'contact email phone company'].filter(Boolean).join(' ').slice(0,1000);
      second=await searchOnce(secondQuery,'GlobalAdvanced');
      searches.push({engineType:second.engineType||'GlobalAdvanced',success:Boolean(second.success),used:second.used,limit:second.limit});
    }
    const allResults=[...firstWeb,...(second?.data?.web||[])];
    const sources=[...new Set([...allResults.map(x=>x.url),...firstEvidence.sources].filter(Boolean))];
    sources.sort((a,b)=>{
      const score=value=>/contact|about|team|product|service|portfolio|quality/i.test(new URL(value).pathname)?0:1;
      return score(a)-score(b);
    });
    const selected=new Set(fetched.map(item=>item.url));
    for(const pageUrl of sources.filter(url=>!selected.has(url)).slice(0,4-fetched.length)) {
      const result=await budgetedFetch({directory,scope,url:pageUrl,run:fetchFn,cacheVersion:FETCH_CACHE_VERSION});
      fetched.push({url:pageUrl,success:Boolean(result.success),used:result.used,limit:result.limit});
    }
    const evidence=await storedEvidence(directory,scope,companyName,provided);
    const candidates=[first,second].filter(Boolean).flatMap(r=>r.candidates||[]).slice(0,3);
    return {success:sources.length>0,evidence,searches,fetches:fetched,
      engine_types:searches.map(s=>s.engineType),
      ...(sources.length?{}:{error:'no_exact_company_match',...(candidates.length?{candidates}:{})})};
  }
  return {success:false,error:'invalid_operation'};
}

if(process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href===import.meta.url) {
  try {
    let raw='';for await(const chunk of process.stdin){raw+=chunk;if(raw.length>12000)throw Error('large_input');}
    const input=JSON.parse(raw);
    console.log(JSON.stringify(await runResearch(input)));
  } catch {console.log(JSON.stringify({success:false,error:'research_unavailable_do_not_repeat'}));process.exitCode=1;}
}
