#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { budgetedSearch } from './budget.mjs';
import { extractEvidence, mergeEvidence } from './evidence.mjs';
import { resolveTaskScope, actorDirectory } from './task-scope.mjs';

const plainText=value=>typeof value==='string'?value.replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').trim():'';
const entityKey=value=>String(value||'').normalize('NFKC').toLocaleLowerCase().replace(/[^\p{L}\p{N}]/gu,'');

function matchStatus(item,company,officialWebsite,text) {
  let host='';try{host=new URL(item.link).hostname.toLowerCase().replace(/^www\./,'');}catch{}
  let expected='';try{expected=new URL(/^https?:\/\//i.test(officialWebsite)?officialWebsite:`https://${officialWebsite}`).hostname.toLowerCase().replace(/^www\./,'');}catch{}
  if(expected && (host===expected || host.endsWith('.'+expected)))return 'exact';
  const key=entityKey(company);
  if(!key)return typeof item.rerankScore==='number'&&item.rerankScore<=0.5?'unmatched':'exact';
  const title=entityKey(item.title),url=entityKey(item.link),body=entityKey(text);
  if(title.includes(key)||url.includes(key)||body.includes(key))return 'exact';
  // Keep only plausible near-name candidates for an explicit "possible match" section.
  if(key.length>=7 && [title,url,body].some(value=>value.includes(key.slice(0,Math.min(8,key.length)))))return 'possible';
  return 'unmatched';
}

export function compactResults(data, company = '', {officialWebsite='',researchText=false} = {}) {
  const exact=[];const candidates=[];const seen=new Set();
  for (const item of Array.isArray(data?.pageItems) ? data.pageItems : []) {
    if (typeof item.link !== 'string' || item.link.length > 2000 || !/^https?:\/\//i.test(item.link) || seen.has(item.link)) continue;
    seen.add(item.link);
    const main=plainText(item.mainText),text=main||plainText(item.snippet||item.summary||item.description);
    const status=matchStatus(item,company,officialWebsite,text);
    if(status==='unmatched')continue;
    const evidence = extractEvidence({ title: item.title, url: item.link, mainText: text });
    const output={
      title: String(item.title || '').slice(0, 200),url: item.link,
      description: text.slice(0, 800),description_truncated: text.length > 800,
      score: typeof item.rerankScore==='number'?item.rerankScore:null,
      match_status:status,evidence_status:evidence.evidence_status,contacts:evidence.contacts,facts:evidence.facts,
      ...(researchText?{research_text:text.slice(0,12000)}:{}),
    };
    (status==='exact'?exact:candidates).push(output);
  }
  const byQuality=(a,b)=>(a.match_status==='exact'?0:1)-(b.match_status==='exact'?0:1)
    ||(b.score??-1)-(a.score??-1);
  exact.sort(byQuality);candidates.sort(byQuality);
  const items=exact.slice(0,researchText?8:4).map((item,index)=>({...item,position:index+1}));
  const possible=candidates.slice(0,2).map(({title,url,score})=>({title,url,score,match_status:'possible'}));
  return {
    success: items.length > 0,
    data: { web: items },
    ...(possible.length?{candidates:possible}:{}),
    // Evidence snippets, not a blind prefix: late-page contacts stay visible with their source.
    evidence: mergeEvidence(items, company),
    evidence_note: 'description 仅为体积受限概览；联系方式与业务证据以 evidence（含各自 source）为准，截断不代表已阅读全文。',
    limits: { max_results: 4, max_description_chars: 800, max_evidence_chars: 6000 },
  };
}

function getApiKey() {
  if (process.env.ALI_IQS_API_KEY) return process.env.ALI_IQS_API_KEY;
  const file = path.join(process.cwd(), '.env');
  if (fs.existsSync(file)) {
    const match = fs.readFileSync(file, 'utf8').match(/^\s*ALI_IQS_API_KEY\s*=\s*(.+)\s*$/m);
    if (match) return match[1].trim().replace(/^(['"])(.*)\1$/, '$2');
  }
  throw new Error('missing_api_key');
}

export async function search(query, company = '', engineType = 'GlobalBasic', officialWebsite = '', researchText=false) {
  if(!['GlobalBasic','GlobalAdvanced','Generic'].includes(engineType))throw Object.assign(new Error('invalid_engine'),{code:'search_failed'});
  const response = await fetch('https://cloud-iqs.aliyuncs.com/search/unified', {
    method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${getApiKey()}` },
    body: JSON.stringify({ query, engineType, contents: { mainText: true, markdownText: false, summary: false } }),
    signal: AbortSignal.timeout(20000), redirect: 'error' });
  if (!response.ok) throw Object.assign(new Error(`http_${response.status}`), { code: 'search_failed' });
  // Limit provider response before parsing; never emit raw bodies or error responses.
  const reader = response.body.getReader(); const chunks = []; let bytes = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read(); if (done) break;
      bytes += value.byteLength;
      if (bytes > 2 * 1024 * 1024) { await reader.cancel(); throw Object.assign(new Error('response_too_large'), { code: 'search_failed' }); }
      chunks.push(Buffer.from(value));
    }
  } finally { reader.releaseLock(); }
  return { ...compactResults(JSON.parse(Buffer.concat(chunks).toString('utf8')), company, {officialWebsite,researchText}), engineType };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const query = process.argv[2];
  const resolved = resolveTaskScope();
  if (!query || query.length > 1000) {
    console.log(JSON.stringify({ success: false, error: 'invalid_query' })); process.exitCode = 1;
  } else if (!resolved.ok) {
    // No trusted scope means no networking. --task/--company never establish identity.
    console.log(JSON.stringify({ success: false, error: resolved.error,
      hint: '任务与公司由可信运行器签发的 UTIDE_IQS_TASK_TOKEN 决定，模型参数不能重置预算。' }));
    process.exitCode = 1;
  } else {
    try {
      const result = await budgetedSearch({
        directory: actorDirectory(process.env.UTIDE_IQS_BUDGET_DIR || path.join(process.cwd(), '.utide-iqs-budget'), resolved.scope),
        scope: resolved.scope, query, run: (q,attempt) => search(q, resolved.scope.company.split(':').slice(1).join(':')||resolved.scope.company,attempt===1?'GlobalBasic':'GlobalAdvanced'),
      });
      console.log(JSON.stringify(result));
      if (!result.success) process.exitCode = 1;
    } catch (error) {
      const category = /^http_\d+$|^missing_api_key$|^response_too_large$/.test(error.message) ? error.message
        : ['TimeoutError', 'AbortError'].includes(error.name) ? 'timeout' : 'search_failed';
      console.log(JSON.stringify({ success: false, error: category })); process.exitCode = 1;
    }
  }
}
