#!/usr/bin/env node
// Bounded page fetch for evidence completion: 4 pages per trusted task/company.
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { budgetedFetch } from './budget.mjs';
import { extractEvidence } from './evidence.mjs';
import { resolveTaskScope, actorDirectory, verifyTaskScope } from './task-scope.mjs';
import {publicFetch} from './public-fetch.mjs';
import {renderWithBrowserless} from './browserless.mjs';

const MAX_TEXT = 200000;

function htmlToText(html) {
  return String(html)
    .replace(/<(script|style|noscript)[^>]*>[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<[^>]*>/g, ' ')
    .replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&#39;|&apos;/g, "'")
    .replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/\s+/g, ' ')
    .trim();
}

async function readLimited(response) {
  const reader = response.body.getReader();
  const chunks = [];
  let bytes = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > 2 * 1024 * 1024) { await reader.cancel(); throw Object.assign(new Error('response_too_large'), { code: 'fetch_failed' }); }
      chunks.push(Buffer.from(value));
    }
  } finally { reader.releaseLock(); }
  return Buffer.concat(chunks).toString('utf8');
}

function pageEvidence(url,body){
  const title=(body.match(/<title[^>]*>([\s\S]{0,200}?)<\/title>/i)||[])[1]||'';
  const text=htmlToText(body).slice(0,MAX_TEXT);
  return extractEvidence({url,title,mainText:text});
}

function researchContent(url,body){
  const links=[];const seen=new Set();
  for(const match of body.matchAll(/<a\b[^>]*href\s*=\s*["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)){
    try{
      const target=new URL(match[1].replace(/&amp;/g,'&'),url);target.hash='';
      if(!['http:','https:'].includes(target.protocol)||target.username||target.password||seen.has(target.href))continue;
      seen.add(target.href);links.push({url:target.href,text:htmlToText(match[2]).slice(0,100)});
    }catch{}
  }
  // Prioritize staff pages while keeping only bounded public navigation.
  links.sort((a,b)=>Number(!/team|leadership|people|staff|about|management|profile/i.test(a.url+' '+a.text))
    -Number(!/team|leadership|people|staff|about|management|profile/i.test(b.url+' '+b.text)));
  const text=htmlToText(body);
  // Keep the beginning plus windows around roles; footers cannot crowd out personnel.
  const windows=[text.slice(0,4000)];
  for(const match of text.matchAll(/procurement|purchas|supply chain|research|formulat|director|chief|manager|采购|研发|负责人/gi)){
    if(windows.join(' ').length>=11000)break;
    windows.push(text.slice(Math.max(0,match.index-250),match.index+650));
  }
  return {research_text:windows.join(' … ').slice(0,12000),links:links.slice(0,40)};
}

function mergePageEvidence(primary,rendered){
  const contacts=[];const seenContacts=new Set();
  for(const item of [...primary.contacts,...rendered.contacts]){
    const key=`${item.kind}:${item.value}`;
    if(seenContacts.has(key)||contacts.length>=4)continue;
    seenContacts.add(key);contacts.push(item);
  }
  const facts=[];const seenFacts=new Set();
  for(const item of [...primary.facts,...rendered.facts]){
    const key=String(item.snippet||'').slice(0,60).toLowerCase();
    if(seenFacts.has(key)||facts.length>=3)continue;
    seenFacts.add(key);facts.push(item);
  }
  const hasDirect=contacts.some(c=>['email','phone'].includes(c.kind));
  return {...primary,title:primary.title||rendered.title,contacts,facts,
    evidence_status:hasDirect?'contact_found':contacts.length||facts.length?'partial':'none'};
}

function needsRender(url,evidence,text,html,researchMode=false){
  if(!researchMode&&evidence.contacts.some(c=>['email','phone'].includes(c.kind)))return false;
  let pathname='';try{pathname=new URL(url).pathname;}catch{}
  return text.length<500
    || /(?:^|\/)(?:contact|about|team|leadership|location|locations|people)(?:\/|$)/i.test(pathname)
    || /__NEXT_DATA__|id=["'](?:root|app)["'][^>]*>\s*<\/(?:div|main)/i.test(html)
    || /javascript enabled|enable javascript|rendering\.{0,3}/i.test(text);
}

export async function fetchPage(url,{staticFetch=publicFetch,render=renderWithBrowserless,
  browserlessEnabled=Boolean(process.env.BROWSERLESS_URL&&process.env.BROWSERLESS_TOKEN),researchMode=false}={}) {
  const response = await staticFetch(url);
  if(!response.ok){
    if(!browserlessEnabled||![401,403,406].includes(response.status))
      throw Object.assign(new Error(`http_${response.status}`), { code: 'fetch_failed' });
    await response.body?.cancel().catch(()=>{});
    const rendered=await render(response.url||url);
    const evidence=pageEvidence(rendered.finalUrl,rendered.html);
    return {success:Boolean(evidence.contacts.length||evidence.facts.length||researchMode),kind:'page_fetch',...evidence,
      ...(researchMode?{render_status:'rendered'}:{}),
      ...(researchMode?researchContent(rendered.finalUrl,rendered.html):{})};
  }
  const type = (response.headers.get('content-type') || '').toLowerCase();
  if (type && !/text\/html|text\/plain|application\/json/.test(type)) {
    throw Object.assign(new Error('unsupported_content_type'), { code: 'fetch_failed' });
  }
  const body = await readLimited(response);
  const finalUrl=response.url||url;
  const text=htmlToText(body).slice(0,MAX_TEXT);
  const evidence=pageEvidence(finalUrl,body);
  let renderStatus=browserlessEnabled?'not_needed':'not_configured';
  if(browserlessEnabled&&needsRender(finalUrl,evidence,text,body,researchMode)){
    try{
      const rendered=await render(finalUrl);
      const renderedEvidence=pageEvidence(rendered.finalUrl,rendered.html);
      const merged=mergePageEvidence(evidence,renderedEvidence);
      const extra=researchMode?researchContent(rendered.finalUrl,rendered.html):{};
      if(researchMode){
        const original=researchContent(finalUrl,body);
        extra.research_text=(extra.research_text+' '+original.research_text).slice(0,18000);
        extra.links=[...extra.links,...original.links].filter((x,i,all)=>all.findIndex(y=>y.url===x.url)===i).slice(0,40);
      }
      return {success:Boolean(merged.contacts.length||merged.facts.length||researchMode),kind:'page_fetch',...merged,...extra,
        ...(researchMode?{render_status:'rendered'}:{})};
    }catch(error){
      renderStatus='failed_or_budget_exhausted';
      // Rendering is optional: retain verified static facts and contacts if it fails.
      if(!evidence.contacts.length&&!evidence.facts.length&&!(researchMode&&text))throw Object.assign(new Error('browserless_fallback_failed'),{code:'fetch_failed'});
    }
  }
  return { success: Boolean(evidence.contacts.length || evidence.facts.length || researchMode&&text), kind: 'page_fetch', ...evidence,
    ...(researchMode?{...researchContent(finalUrl,body),render_status:renderStatus}:{}) };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const url = process.argv[2];
  const resolved = resolveTaskScope();
  if (!resolved.ok || !url) {
    console.log(JSON.stringify({ success: false, error: resolved.ok ? 'invalid_url' : resolved.error }));
    process.exitCode = 1;
  } else {
    try {
      const result = await budgetedFetch({
        directory: actorDirectory(process.env.UTIDE_IQS_BUDGET_DIR || path.join(process.cwd(), '.utide-iqs-budget'), resolved.scope),
        scope: resolved.scope, url, run: fetchPage, cacheVersion:'page-fetch-browserless-v1',
      });
      console.log(JSON.stringify(result));
      if (!result.success) process.exitCode = 1;
    } catch (error) {
      const code = error && ['TimeoutError', 'AbortError'].includes(error.name) ? 'timeout' : 'fetch_failed';
      console.log(JSON.stringify({ success: false, error: code }));
      process.exitCode = 1;
    }
  }
}

export { verifyTaskScope };
