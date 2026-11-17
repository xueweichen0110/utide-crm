import {createHmac} from 'node:crypto';
const terminal=q=>q.crmReview && ['completed','cancelled'].includes(q.state);
const actions=q=>terminal(q)?[...(q.cursor>0?['上一页']:[]),...((q.cursor|0)<q.pages.length-1?['下一页']:[]),'只读']:[...(q.cursor>0?['上一页']:[]),...q.options];
const eventKey=(q,index)=>{
 const body=`ucr:${q.id}:${q.cursor|0}:${terminal(q)?'view:':''}${index}`;
 return body+':'+createHmac('sha256',q.cardNonce).update(body+'\n'+q.rowsHash).digest('hex').slice(0,32);
};
export function reviewCard(q){
 const page=q.cardPages[q.cursor|0];
 return {card_type:'button_interaction',task_id:q.id,
  main_title:{title:q.cardTitle,desc:q.optionCard?'可点选或回复文字':`第 ${(q.cursor|0)+1}/${q.pages.length} 页`},
  quote_area:{type:0,title:'本页明细',quote_text:page.text??q.pages[q.cursor|0]},
  sub_title_text:terminal(q)?(q.state==='cancelled'?'已取消 · 仅供查看':'处理已结束 · 仅供查看'):q.confirmAfter!==undefined && q.cardSummary ? q.cardSummary+'。'+(q.options.includes('没有联系人的也录')?'都录含无联系人行。':'') : q.options.includes('没有联系人的也录')?'录入：仅资料完整行。都录：包含联系人待补充行，联系人留空。':'请查看本页明细。',
  button_list:actions(q).map((text,index)=>({text:q.optionCard?text:({'确认录入':'录入','没有联系人的也录':'都录','只录公司':'仅公司','上一页':'上页','下一页':'下页'})[text]??text,style:1,key:eventKey(q,index)}))};
}
export function reviewCardAnswer(q,event){
 if(!q?.cardNonce || (!q.cardPages && !q.optionCard) || (q.state!=='waiting' && !terminal(q)) || event?.task_id!==q.id
   || q.deliveredCursor!==(q.cursor|0))return null;
 const index=actions(q).findIndex((_,index)=>eventKey(q,index)===event.event_key);
 return index<0?null:actions(q)[index];
}

// The channel adapter opts into cards; all existing string senders stay compatible.
export function createReviewSender(wsClient,frame,chatId){
 const send=async value=>{
  if(typeof value==='string')return wsClient.sendMessage(chatId,{msgtype:'markdown',markdown:{content:value}});
  if(value.msgtype!=='template_card')throw Error('Unsupported review message');
  const event=frame?.body?.event?.template_card_event;
  if(event?.task_id===value.template_card.task_id){
   if(typeof wsClient.updateTemplateCard!=='function')throw Error('Card update unavailable; no new approval card was sent');
   return wsClient.updateTemplateCard(frame,value.template_card,[frame.body.from.userid]);
  }
  return wsClient.sendMessage(chatId,value);
 };
 send.supportsCards=typeof wsClient.updateTemplateCard==='function';
 return send;
}
