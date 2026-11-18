import {handleCustomerList} from './customer-query.mjs';
import {ConversationStore} from '../../../utide-crm-tools/conversation.mjs';
import {noteUserMessage,applyTaskContext} from './entry.mjs';
import {reviewCard} from '../../../utide-crm-tools/review-card.mjs';
import {readCRMReview,crmReviewAllows} from '../../../utide-crm-tools/crm-review.mjs';
import {resolveBridge} from '../../../utide-crm-tools/bridge-routing.mjs';
import {grantDirFromEnv} from './save-grant.mjs';
import {readFile} from 'node:fs/promises';
import {createHash,createHmac,randomBytes} from 'node:crypto';

const store=new ConversationStore();
const who=(account,route,actor)=>({actor,session:route.sessionKey,account:account.accountId,agent:route.agentId});
const enabled=(route,chatType)=>chatType==='direct' && ['wecom-crm','wecom-crm-production'].includes(route.agentId);

async function confirmCRMReview(identity,active,config){
  // Roster approval belongs to the plugin's signed roster binding, never the
  // CRM direct-submit path. Returning null continues through that existing gate.
  if(active?.question?.rosterBatch)return null;
  if(active?.automatic || active?.question?.crmReview!==true || active.question.state!=='answered')return null;
  const bridge=resolveBridge(config,{actor:identity.actor,sessionKey:identity.session,accountId:identity.account,agentId:identity.agent,channel:'wecom'});
  const key=(await readFile(bridge.keyPath,'utf8')).trim();
  if(!key)throw Error('missing_bridge_key');
  const review=readCRMReview(grantDirFromEnv(),identity,key);
  if(!review)return '本次 CRM 确认无法核验或已过期，未提交保存。请重新发起预览。';
  if(!crmReviewAllows(review,active,review.target))return '本次预览未获得有效确认，未提交保存。请核对当前预览。';
  const batch=!review.target.startsWith('ci.');
  if(batch && (!/^[a-f0-9-]{36}$/iu.test(review.target) || !/^[a-f0-9]{64}$/u.test(review.rowsHash??'')))
    return '本次批次确认范围无法核对，未提交保存。请重新预览。';
  const target=batch?'/api/crm/batches/action':'/api/crm/intake/confirm';
  const include_company_only=['没有联系人的也录','只录公司'].includes(active.question.answer);
  const submit=async payload=>{
    const body=JSON.stringify(payload);
    const timestamp=String(Math.floor(Date.now()/1000));
    const nonce=randomBytes(16).toString('hex');
    const canonical=[timestamp,nonce,'POST',target,identity.actor,'single',createHash('sha256').update(body).digest('hex')].join('\n');
    const response=await fetch(bridge.origin+target,{method:'POST',body,redirect:'error',signal:AbortSignal.timeout(15000),headers:{
      'content-type':'application/json','x-utide-actor':identity.actor,'x-utide-chat':'single',
      'x-utide-timestamp':timestamp,'x-utide-nonce':nonce,
      'x-utide-signature':createHmac('sha256',key).update(canonical).digest('hex')}});
    return {response,result:await response.json()};
  };
  try{
    let {response,result}=await submit(batch
      ?{action:'confirm',batch_id:review.target,scope_hash:review.rowsHash,include_company_only}
      :{confirmation_token:review.target,include_company_only});
    if(batch && response.ok && Array.isArray(result?.items)){
      for(let round=1;round<5 && result.has_more;round++){
        const previous=result.items.filter(item=>item.result!=null).length;
        const next=await submit({action:'resume',batch_id:review.target,scope_hash:review.rowsHash}).catch(()=>null);
        if(!next?.response.ok || !Array.isArray(next.result?.items))break;
        result=next.result;
        if(result.items.filter(item=>item.result!=null).length<=previous)break;
      }
      const saved=result.items.filter(item=>item.result?.status==='pg_saved');
      const details=saved.map(item=>{
        const id=item.result.objects?.customer?.id;
        const company=item.preview?.customer?.customer_name??('第 '+item.row+' 行');
        return company+(Number.isSafeInteger(id)?'（客户 ID '+id+'）':'');
      });
      return '本批 PG 已保存 '+saved.length+' 行，未保存 '+(result.items.length-saved.length)+' 行。'
        +(details.length?'\n'+details.join('、'):'')
        +(result.has_more?'\n仍有已批准行未完成，请查询原批次后续办。':'')
        +(saved.some(item=>item.result.sync_status==='pending')?'\n企微同步待确认。':'')
        +'\n批次编号：'+review.target;
    }
    if(response.ok && result?.type==='result' && result.status==='pg_saved'){
      const labels={customer:'客户',contact:'联系人',opportunity:'商机',activity:'销售活动'};
      const ids=Object.entries(labels).flatMap(([kind,label])=>{
        const id=result.objects?.[kind]?.id;
        const code=kind==='customer'?result.objects?.customer?.customer_code:null;
        if(typeof code==='string' && code.trim())return [`客户编号 ${code.trim()}`];
        return Number.isSafeInteger(id)?[`${label}内部 ID ${id}`]:[];
      });
      const owner=result.objects?.customer?.owner_display_name;
      if(typeof owner==='string' && owner.trim())ids.push('新负责销售 '+owner.trim());
      const sync=result.sync_status==='not_configured'?'该去向尚未配置企微同步。':'企微 CRM 同步状态待确认。';
      return `已保存至 PG。${ids.length?ids.join('，')+'。':''}${sync}`;
    }
    if(response.ok && result?.customer_id)return `已保存至 PG。客户 ID ${result.customer_id}。企微 CRM 同步状态待确认。`;
    const reasons={
      preview_expired:'原 CRM 预览已过期，本次未保存。请重新预览并确认。',
      related_data_changed:'关联对象资料已变化，本次未保存。请读取最新资料后重新预览。',
      duplicate_lookup_unavailable:'查重服务暂不可用，本次确认未完成。请先查询原批次结果，恢复后处理尚未保存的行。',
      possible_duplicate:'存在疑似重复，本次确认未完成。请查询原批次结果，核实待处理行的候选主体。',
      existing_customer:'已匹配已有客户，本次确认未完成。请查询原批次结果，再选择已有客户补录。',
    };
    const reason=response.headers.get('x-utide-error-code');
    if(reasons[reason])return reasons[reason];
    if([400,403,404,409,422].includes(response.status))return '本次 CRM 确认未获通过。请先查询原批次或目标记录的结果，再核对预览、对象和权限。';
  }catch{}
  return '本次 CRM 保存结果未能核实。请先查询目标记录，核对后再处理。';
}

export async function conversationInput({entry,route,ctxPayload,chatType,send,batchId=null,store:states=store}) {
  if(!enabled(route,chatType))return false;
  let stage='identity';
  try {
  const {frame,account,config,text,mediaList}=entry,actor=frame.body.from.userid;
  const identity=who(account,route,actor);
  if(entry.utideContinuation && (entry.utideExpectedSession!==route.sessionKey || entry.utideExpectedAgent!==route.agentId))
    throw Error('continuation_route_changed');
  stage='state_read';
  const before=states.read(identity);
  const cardEvent=frame.body.msgtype==='event'?frame.body.event?.template_card_event:null;
  const beforeKey=before?.display?.id===cardEvent?.task_id?'display':'question';
  const beforeQuestion=before?.[beforeKey];
  stage='answer';
  const answer=entry.utideContinuation || (cardEvent?.event_key?.startsWith('ucr:')
    ?states.cardAnswer(identity,cardEvent):states.answer(identity,text,{hasMedia:mediaList.length>0}));
  if(answer?.archiveCard){await send({msgtype:'template_card',template_card:answer.archiveCard});return true;}
  if(cardEvent && send.supportsCards && beforeQuestion?.cardNonce && beforeQuestion.cardPages && answer && !answer.page
    && states.read(identity)?.[beforeKey]?.state!==beforeQuestion.state){
    const current=states.read(identity)?.[beforeKey];
    const card=reviewCard(current?.state==='cancelled'?current:beforeQuestion);
    if(current?.state!=='cancelled'){
      card.sub_title_text='正在处理，请以录入回执为准。';
      card.button_list=[{text:'处理中',style:1,key:'ucr:expired'}];
    }
    // Authorization was already durably claimed. Cosmetic update failure must
    // not replay the callback or create a second approval.
    try{await send({msgtype:'template_card',template_card:card});}catch{}
  }
  if(answer?.reply){
    stage='reply_context';
    // Early replies are still human turns and must revoke previous authority.
    noteUserMessage({actor,sessionKey:route.sessionKey,text,
      accountId:account.accountId,agentId:route.agentId,
      bridgeConfig:config.plugins?.entries?.['utide-crm-tools']?.config});
    stage='reply_delivery';
    if(answer.page)await states.deliver(identity,send);else await send(answer.reply);return true;
  }
  stage='continuation_context';
  const note=noteUserMessage({actor,sessionKey:route.sessionKey,text:answer?.intentText ?? text,
    batchId:answer?.resume?.batchId || batchId,accountId:account.accountId,agentId:route.agentId,
    bridgeConfig:config.plugins?.entries?.['utide-crm-tools']?.config,
    continuation:answer?.resume?{...answer.resume,automatic:Boolean(answer.automatic)}:null});
  stage='customer_query';
  if(!answer && !entry.utideContinuation && await handleCustomerList({entry,route,chatType,send}))return true;
  stage='task_binding';
  const existing=states.read(identity);
  states.bind({...identity,chatId:entry.chatId,task:note.task,intent:note.intent,mailActive:note.mailActive,batchId:note.batchId || null,
    request:answer?existing?.request??text:text,automatic:Boolean(answer?.automatic)});
  if(answer?.text && !answer.automatic){
    stage='crm_confirmation';
    const result=await confirmCRMReview(identity,states.read(identity),config.plugins?.entries?.['utide-crm-tools']?.config);
    if(result){
      states.finish(identity);
      const q=states.read(identity)?.question;
      if(cardEvent && send.supportsCards && q?.cardPages && q.cardNonce && q.state==='completed'){
        try{await send({msgtype:'template_card',template_card:reviewCard(q)});}catch{}
      }
      await send(result);return true;
    }
  }
  stage='task_context';
  if(answer?.text){applyTaskContext(ctxPayload,answer.text);entry.utideResumed=true;}
  return false;
  } catch(cause) {
    const error=new Error('CRM conversation processing interrupted',{cause});
    error.utideStage=stage;
    error.utideCode=/^[A-Z][A-Z0-9_]{1,60}$/.test(cause?.code??'')?cause.code:
      /^(?:invalid_|missing_|grant_|channel_)[a-z_]{1,60}$/.test(cause?.message??'')?cause.message:'unclassified';
    throw error;
  }
}

export async function conversationFinished(account,route,actor,send){
  store.finish(who(account,route,actor));
  await store.deliver(who(account,route,actor),send);
}

// Use the bot's existing authenticated connection and existing chat queue.
// No model process remains running during the wait; due events claim inside the queue.
export function conversationLifecycle({account,send,reviewSender,enqueue,run,log=()=>{},store:states=store}){
  let timer=null,busy=false,online=false,initialized=false;
  const queued=new Set();
  async function tick(){
    if(busy || !online)return;busy=true;
    try{
      for(const row of states.due(account.accountId)){
        if(queued.has(row.question.id))continue;
        queued.add(row.question.id);
        const result=enqueue(row.chatId,async()=>{
          try{
            if(!online)return;
            const next=states.timeout(row);if(!next)return;
            await send(row.chatId,'5分钟内未收到选择，已按推荐选项继续原任务。');
            await run(row,next);
          }catch{log('企微任务续接中断，请在原会话描述要求后继续；未自动重试。');}
          finally{queued.delete(row.question.id);}
        });
        if(result?.status==='rejected')queued.delete(row.question.id);
      }
    }catch{log('企微待答状态检查失败，自动续办暂缓。');}finally{busy=false;}
  }
  return {
    async connected(){
      online=true;states.recover(account.accountId,!initialized);initialized=true;
      for(const row of states.undelivered(account.accountId)){
        try{await states.deliver(row,reviewSender?reviewSender(row.chatId):text=>send(row.chatId,text));}catch{log('待答问题未送达；没有启动自动执行。');}
      }
      if(!timer){timer=setInterval(tick,1000);timer.unref?.();}
    },
    disconnected(){online=false;if(timer)clearInterval(timer);timer=null;},
    tick,
  };
}
