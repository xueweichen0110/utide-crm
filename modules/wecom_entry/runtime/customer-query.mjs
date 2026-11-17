// Supported list requests use deterministic current-turn reads, without model dispatch.
import {readFile} from 'node:fs/promises';
import {createHash,createHmac,randomBytes} from 'node:crypto';
import {resolveBridge} from '../../../utide-crm-tools/bridge-routing.mjs';
import {renderReviewText} from '../../../utide-crm-tools/review-renderer.mjs';
export function customerListScope(text='') {
 const value=text.trim().replace(/[。？！?!]+$/u,'');
 if(/^(?:请)?(?:查询|查看|列出|查一下|看看)(?:一下)?我的客户(?:列表)?$/u.test(value))return 'own';
 if(/^(?:请)?(?:查询|查看|列出)(?:全部可见|所有有权查看的)客户(?:列表)?$/u.test(value))return 'accessible';
 return null;
}
export function customerListRequest(text='') {
 const value=text.trim().replace(/[。？！?!]+$/u,'');
 const page=value.match(/第([1-9][0-9]{0,5})页$/u);
 const base=page?value.slice(0,page.index):value;
 const scope=customerListScope(base);
 return scope?{scope,offset:page?(Number(page[1])-1)*50:0}:null;
}
export async function runCustomerList(scope,read) {
 try {
  const {ok,data}=await read(scope);
  if(!ok || data?.query_status==='error' || !data?.request_id || !Array.isArray(data.results)
      || !['own','accessible'].includes(data.actual_scope) || (scope==='own' && data.actual_scope!=='own'))
   return '本轮客户查询失败或无权限，不能据此判断客户数量。';
  const label=data.actual_scope==='own'?'本人客户':'授权可见客户';
  const rows=data.results.map((r,index)=>({number:index+1,title:String(r.customer_name??''),fields:r.id?[{label:'客户编号',value:r.id}]:[]}));
  return renderReviewText({title:`本轮查询：${label}，本页${rows.length}条。`,groups:[{title:'客户',rows}]})
    +(data.has_more?'\n仍有后续记录，本页不是全部。请明确查询本人或全部可见客户的第N页。':'')+`\n查询凭据：${data.request_id}`;
 }catch{return '本轮客户查询失败，不能据此判断客户数量。';}
}
export async function handleCustomerList({entry,route,chatType,send},fetcher=fetch) {
 const request=customerListRequest(entry.text);
 const scope=request?.scope;
 if(!scope || chatType!=='direct' || entry.mediaList?.length || entry.frame?.body?.chattype!=='single')return false;
 const actor=entry.frame.body.from.userid;
 const reply=await runCustomerList(scope,async()=>{
  const config=entry.config.plugins?.entries?.['utide-crm-tools']?.config;
  const bridge=resolveBridge(config,{agentId:route.agentId,accountId:entry.account.accountId,channel:'wecom',actor,sessionKey:route.sessionKey});
  const key=(await readFile(bridge.keyPath,'utf8')).trim();
  if(!key)throw Error('missing key');
  const target='/api/customers/search?q=&scope='+scope+'&limit=50&offset='+request.offset;
  const ts=String(Math.floor(Date.now()/1000)),nonce=randomBytes(16).toString('hex');
  const canonical=[ts,nonce,'GET',target,actor,'single',createHash('sha256').update('').digest('hex')].join('\n');
  const response=await fetcher(bridge.origin+target,{redirect:'error',signal:AbortSignal.timeout(15000),headers:{
   'x-utide-actor':actor,'x-utide-chat':'single','x-utide-timestamp':ts,'x-utide-nonce':nonce,
   'x-utide-signature':createHmac('sha256',key).update(canonical).digest('hex')}});
  return {ok:response.ok,data:await response.json()};
 });
 await send(reply);return true;
}
