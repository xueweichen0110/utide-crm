// Optional, bounded JavaScript rendering fallback. Never log credentials or page HTML.
import {publicAddress} from './public-fetch.mjs';

const MAX_HTML_BYTES=2*1024*1024;
const RENDER_BODY={
  bestAttempt:true,
  waitForTimeout:1500,
  rejectResourceTypes:['image','media','font'],
  rejectRequestPattern:[
    '/^https?:\\/\\/(?:localhost|[^/]+\\.localhost|[^/]+\\.local)(?::\\d+)?(?:\\/|$)/i',
    '/^https?:\\/\\/(?:127\\.|10\\.|192\\.168\\.|169\\.254\\.|172\\.(?:1[6-9]|2\\d|3[01])\\.)/i',
    '/^https?:\\/\\/\\[(?:::1|fc[0-9a-f]{2}:|fe80:)/i',
  ],
};

function failure(code){return Object.assign(new Error(code),{code});}

function validEndpoint(value){
  try{
    const endpoint=new URL(value);
    if(!['http:','https:'].includes(endpoint.protocol)||endpoint.username||endpoint.password
      ||endpoint.search||endpoint.hash||!['','/'].includes(endpoint.pathname))return null;
    return endpoint;
  }catch{return null;}
}

function samePublicTarget(target,finalUrl,ip){
  let actual;
  try{actual=new URL(finalUrl||target);}catch{return false;}
  const expected=new URL(target);
  const host=url=>url.hostname.toLowerCase().replace(/^www\./,'');
  if(!['http:','https:'].includes(actual.protocol)||host(actual)!==host(expected)
    ||actual.username||actual.password)return false;
  if(ip){
    const address=String(ip).replace(/^\[|\]$/g,'');
    if(!publicAddress(address))return false;
  }
  return true;
}

async function limitedText(response){
  if(!response.body)return '';
  const reader=response.body.getReader();const chunks=[];let size=0;
  try{
    for(;;){
      const {done,value}=await reader.read();if(done)break;
      size+=value.byteLength;
      if(size>MAX_HTML_BYTES){await reader.cancel();throw failure('browserless_response_too_large');}
      chunks.push(Buffer.from(value));
    }
  }finally{reader.releaseLock();}
  return Buffer.concat(chunks).toString('utf8');
}

export async function renderWithBrowserless(target,{endpoint=process.env.BROWSERLESS_URL,
  token=process.env.BROWSERLESS_TOKEN,fetchImpl=fetch,timeoutMs=15000}={}){
  const base=validEndpoint(endpoint);
  if(!base||!String(token||'').trim())throw failure('browserless_not_configured');
  let page;
  try{page=new URL(target);}catch{throw failure('browserless_untrusted_result');}
  if(page.protocol!=='https:'||page.username||page.password)throw failure('browserless_untrusted_result');
  const api=new URL('/content',base);
  let response;
  try{
    response=await fetchImpl(api,{method:'POST',headers:{
      authorization:`Bearer ${String(token).trim()}`,
      'content-type':'application/json',
      accept:'text/html',
    },body:JSON.stringify({url:page.href,...RENDER_BODY}),signal:AbortSignal.timeout(timeoutMs)});
  }catch{throw failure('browserless_failed');}
  if(!response.ok)throw failure('browserless_failed');
  const siteStatus=Number(response.headers.get('x-response-code')||200);
  if(!Number.isInteger(siteStatus)||siteStatus<200||siteStatus>=300)throw failure('browserless_failed');
  if(!samePublicTarget(page.href,response.headers.get('x-response-url'),response.headers.get('x-response-ip')))
    throw failure('browserless_untrusted_result');
  return {html:await limitedText(response),finalUrl:response.headers.get('x-response-url')||page.href};
}

export const BROWSERLESS_LIMITS=Object.freeze({timeoutMs:15000,maxHtmlBytes:MAX_HTML_BYTES,waitForTimeout:1500});
