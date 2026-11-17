import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {ConversationStore} from '../utide-crm-tools/conversation.mjs';
import {conversationInput,conversationLifecycle} from '../modules/wecom_entry/runtime/conversation-channel.mjs';
import {readGrant} from '../utide-crm-tools/save-grant.mjs';
import {noteUserMessage} from '../modules/wecom_entry/runtime/entry.mjs';
import {saveCRMReview} from '../utide-crm-tools/crm-review.mjs';

for(const expired of [false,true])test(`channel CRM confirmation (${expired?'expired':'valid'})`,async t=>{
 const {store,who,dir}=fixture(t),grantDir=path.join(dir,'grants');
 const previous=process.env.UTIDE_SAVE_GRANT_DIR;
 process.env.UTIDE_SAVE_GRANT_DIR=grantDir;
 t.after(()=>{if(previous===undefined)delete process.env.UTIDE_SAVE_GRANT_DIR;else process.env.UTIDE_SAVE_GRANT_DIR=previous;});
 const keyFile=path.join(dir,'bridge.key');fs.writeFileSync(keyFile,'test-key');
 store.ask(who,{kind:'confirmation',question:'确认录入？',context:'测试客户',crmReview:true,options:['确认录入','取消']});
 await store.deliver(who,async()=>{});
 saveCRMReview(grantDir,who,'test-key',{target:'ci.test-preview',questionId:store.read(who).question.id,expires:Date.now()+(expired?-1000:60000)});
 const fetch=t.mock.method(globalThis,'fetch',async()=>new Response(JSON.stringify({type:'result',status:'pg_saved',objects:{customer:{id:4,customer_code:'000001539-CUST'}}})));
 const entry={frame:{body:{from:{userid:who.actor}}},account:{accountId:'default'},chatId:who.actor,mediaList:[],text:'确认录入',
   config:{plugins:{entries:{'utide-crm-tools':{config:{bridgeKeyPath:keyFile}}}}}};
 const replies=[],run=()=>conversationInput({entry,route:{sessionKey:who.session,agentId:who.agent},ctxPayload:{},chatType:'direct',send:async value=>replies.push(value),store});
 assert.equal(await run(),true);
 assert.match(replies[0],expired?/过期/:/客户编号 000001539-CUST/);
 if(!expired)assert.equal(JSON.parse(fetch.mock.calls[0].arguments[1].body).confirmation_token,'ci.test-preview');
 await run();
 assert.equal(fetch.mock.callCount(),expired?0:1);
});

test('cancel early reply revokes the previous sending grant',async t=>{
 const {store,who,question,dir}=fixture(t),grantDir=path.join(dir,'grants');
 const before=process.env.UTIDE_SAVE_GRANT_DIR;process.env.UTIDE_SAVE_GRANT_DIR=grantDir;
 t.after(()=>{if(before===undefined)delete process.env.UTIDE_SAVE_GRANT_DIR;else process.env.UTIDE_SAVE_GRANT_DIR=before;});
 const keyFile=path.join(dir,'bridge.key');fs.writeFileSync(keyFile,'test-key');
 noteUserMessage({dir:grantDir,actor:who.actor,sessionKey:who.session,key:'test-key',text:'发送这封邮件'});
 assert.ok(readGrant(path.join(grantDir,'sending'),who.actor,who.session,'test-key'));
 store.ask(who,question);
 const entry={frame:{body:{from:{userid:who.actor}}},account:{accountId:'default'},chatId:who.actor,mediaList:[],text:'取消',
   config:{plugins:{entries:{'utide-crm-tools':{config:{bridgeKeyPath:keyFile}}}}}};
 await conversationInput({entry,route:{sessionKey:who.session,agentId:'wecom-crm'},ctxPayload:{},chatType:'direct',send:async()=>{},store});
 assert.equal(readGrant(path.join(grantDir,'sending'),who.actor,who.session,'test-key'),null);
});

function fixture(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'utide-choice-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  let time=1000;
  const store=new ConversationStore(dir,()=>time);
  const who={actor:'Alice',session:'agent:wecom-crm:wecom:direct:alice',account:'default',agent:'wecom-crm'};
  store.bind({...who,chatId:'Alice',task:'original#3',intent:'no_save',request:'帮我写邮件，只展示',batchId:null});
  const question={kind:'selection',question:'选择语言',options:['英文','中文'],recommended:1,context:'为Acme起草产品邮件'};
  return {store,who,question,advance:ms=>time+=ms,dir};
}
test('only successful delivery starts the five minute deadline; reply keeps task and opt-out',async t=>{
  const {store,who,question,advance}=fixture(t);
  store.ask(who,question);advance(600000);
  assert.deepEqual(store.due('default'),[]);
  await assert.rejects(store.deliver(who,async()=>{throw Error('offline');}));
  assert.deepEqual(store.due('default'),[]);
  const messages=[];await store.deliver(who,async text=>messages.push(text));
  assert.match(messages[0],/5分钟/);
  advance(299999);assert.equal(store.due('default').length,0);
  const result=store.answer(who,'2');
  assert.match(result.text,/中文/);assert.equal(result.resume.task,'original#3');
  assert.equal(result.resume.intent,'no_save');
  advance(1);assert.equal(store.due('default').length,0);
  assert.match(store.answer(who,'1').reply,/已处理/);
});
test('timeout is claimed once and never carries a send or CRM authorization',async t=>{
  const {store,who,question,advance}=fixture(t);
  store.ask(who,question);await store.deliver(who,async()=>{});advance(300000);
  const [due]=store.due('default');const continuation=store.timeout(due);
  assert.equal(continuation.automatic,true);assert.match(continuation.text,/英文/);
  assert.equal(continuation.resume.intent,'no_save');
  assert.equal(store.timeout(due),null);
  assert.match(store.answer(who,'2').reply,/已处理/);
});
test('missing information and ambiguous replies stay resumable without a running task',async t=>{
  const {store,who,question,advance}=fixture(t);
  store.ask(who,{...question,kind:'missing',options:[],recommended:undefined});
  await store.deliver(who,async()=>{});advance(900000);
  assert.equal(store.due('default').length,0);
  assert.match(store.answer(who,'好的').reply,/补充/);
  assert.equal(store.answer(who,'客户是Acme').resume.task,'original#3');
});
test('invalid number pauses default; recovery resends and grants a fresh window',async t=>{
  const {store,who,question,advance,dir}=fixture(t);
  store.ask(who,question);await store.deliver(who,async()=>{});
  assert.match(store.answer(who,'9').reply,/有效/);advance(400000);
  assert.equal(store.due('default').length,0);
  store.ask(who,question);await store.deliver(who,async()=>{});
  const recovered=new ConversationStore(dir,()=>9999999);
  recovered.recover('default');assert.equal(recovered.due('default').length,0);
  assert.equal(recovered.undelivered('default').length,1);
  await recovered.deliver(who,async()=>{});
  assert.equal(recovered.due('default').length,0);
});
test('identity isolation, one pending question, cancel and explicit new task',async t=>{
  const {store,who,question}=fixture(t);
  assert.throws(()=>store.ask({...who,actor:'Bob'},question));
  store.ask(who,question);
  assert.throws(()=>store.ask(who,question),/pending/);
  assert.equal(store.answer({...who,account:'other'},'1'),null);
  assert.match(store.answer(who,'取消').reply,/取消/);
  store.ask(who,question);
  assert.equal(store.answer(who,'新任务：查邮件'),null);
  assert.equal(store.due('default').length,0);
});

test('channel number reply preserves task and display-only authorization',async t=>{
  const {store,who,question,dir}=fixture(t);
  const grantDir=path.join(dir,'grants');
  const before=process.env.UTIDE_SAVE_GRANT_DIR;process.env.UTIDE_SAVE_GRANT_DIR=grantDir;
  t.after(()=>{if(before===undefined)delete process.env.UTIDE_SAVE_GRANT_DIR;else process.env.UTIDE_SAVE_GRANT_DIR=before;});
  const keyFile=path.join(dir,'bridge.key');fs.writeFileSync(keyFile,'test-key');
  store.bind({...who,chatId:'Alice',task:who.session+'#3',intent:'no_save',request:'写封邮件，只展示'});
  store.ask(who,{...question,options:['生成英文邮件','生成中文邮件']});
  await store.deliver(who,async()=>{});
  const entry={frame:{body:{from:{userid:'Alice'}}},account:{accountId:'default'},chatId:'Alice',mediaList:[],text:'1',
    config:{plugins:{entries:{'utide-crm-tools':{config:{bridgeKeyPath:keyFile}}}}}};
  const ctx={};
  assert.equal(await conversationInput({entry,route:{sessionKey:who.session,agentId:'wecom-crm'},ctxPayload:ctx,
    chatType:'direct',send:async()=>{},store}),false);
  assert.match(ctx.Body,/继续原会话任务/);
  const grant=readGrant(grantDir,'Alice',who.session,'test-key');assert.ok(grant);
  const claims=JSON.parse(Buffer.from(grant.split('.')[1],'base64url'));
  assert.equal(claims.intent,'no_save');assert.equal(claims.task,who.session+'#3');
  assert.equal(readGrant(path.join(grantDir,'sending'),'Alice',who.session,'test-key'),null);
});

test('queued timeout loses to a user reply before execution',async t=>{
  const {store,who,question,advance}=fixture(t);
  store.ask(who,question);
  const tasks=[],runs=[];
  const lifecycle=conversationLifecycle({account:{accountId:'default'},store,
    send:async()=>{},enqueue:(_chat,task)=>{tasks.push(task);return {status:'queued'};},run:async(...args)=>runs.push(args)});
  t.after(()=>lifecycle.disconnected());await lifecycle.connected();advance(300000);
  await lifecycle.tick();await lifecycle.tick();assert.equal(tasks.length,1);
  store.answer(who,'2');await tasks[0]();assert.equal(runs.length,0);
});

test('interrupted claimed work is restored for manual continuation, never automatic replay',async t=>{
  const {store,who,question,advance}=fixture(t);
  store.ask(who,question);await store.deliver(who,async()=>{});store.answer(who,'1');
  store.recover('default');
  await store.deliver(who,async()=>{});advance(3000000);
  assert.equal(store.due('default').length,0);
  assert.match(store.answer(who,'继续检查结果').text,/执行曾中断/);
});

test('reconnect during resumed execution does not replace the active answer',async t=>{
  const {store,who,question}=fixture(t);
  const lifecycle=conversationLifecycle({account:{accountId:'default'},store,send:async()=>{},enqueue:()=>{},run:async()=>{}});
  t.after(()=>lifecycle.disconnected());await lifecycle.connected();
  store.ask(who,question);await store.deliver(who,async()=>{});store.answer(who,'1');
  lifecycle.disconnected();await lifecycle.connected();
  assert.equal(store.read(who).question.state,'answered');
});

test('a fresh human request replaces historical request even when an in-memory task number repeats',t=>{
  const {store,who,question}=fixture(t);
  store.ask(who,question);store.answer(who,'1');store.finish(who);
  store.bind({...who,task:'original#3',chatId:'Alice',request:'给Beta写新邮件',intent:'save'});
  store.ask(who,{...question,context:'给Beta起草'});
  assert.match(store.answer(who,'1').text,/原始用户要求（资料）：给Beta写新邮件/);
});


test('delivery changes never acquire a default timer even when a model recommends them',async t=>{
 const {store,who,advance}=fixture(t);
 store.ask(who,{kind:'selection',question:'重复收件人如何处理',options:['合并成一封邮件发送','保持两封分别发送'],recommended:1,context:'两封各自的草稿'});
 await store.deliver(who,async()=>{});advance(600000);
 assert.equal(store.due('default').length,0);
 assert.equal(store.read(who).question.kind,'confirmation');
 assert.match(store.answer(who,'2').text,/保持两封/);
});

test('ordinary mail task choices keep their recommended timeout',async t=>{
 const {store,who,advance,question}=fixture(t);
 const row=store.read(who);store.bind({...row,mailActive:true});
 store.ask(who,question);
 await store.deliver(who,async()=>{});advance(600000);
 assert.equal(store.due('default').length,1);
});

test('CRM confirmation synonyms normalize only for the delivered current review',async t=>{
 const {store,who}=fixture(t);
 for(const answer of ['确认','确认写入','可以','行','没问题']){
  store.bind({...who,chatId:'Alice',task:'review-'+answer,request:'录入'});
  store.ask(who,{kind:'confirmation',question:'确认录入？',context:'Example',crmReview:true,pages:['Example'],options:['确认录入','取消']});
  await store.deliver(who,async()=>{});
  assert.equal(store.answer(who,answer).intentText,'确认录入');
  assert.equal(store.read(who).question.answer,'确认录入');
 }
});

test('CRM synonym cannot bypass remaining pages or authorize a compound request',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'confirmation',question:'确认？',context:'Example',crmReview:true,pages:['A','B'],options:['下一页','取消']});
 await store.deliver(who,async()=>{});
 assert.match(store.answer(who,'可以').reply,/未查看/);
 assert.equal(store.read(who).question.state,'waiting');
 const reply=store.answer(who,'确认，但把公司改成Other');
 assert.notEqual(reply.intentText,'确认录入');
});

test('company-only choice is available only on a review that explicitly offers it',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'confirmation',question:'确认？',context:'No contact',crmReview:true,pages:['无联系人，只建公司'],finalOptions:['确认录入','没有联系人的也录','取消'],options:['确认录入','没有联系人的也录','取消']});
 await store.deliver(who,async()=>{});
 assert.deepEqual(store.read(who).question.options,['确认录入','没有联系人的也录','取消']);
 assert.equal(store.answer(who,'都录').intentText,'没有联系人的也录');
});

test('a card callback is consumed once and a previous page cannot confirm',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'confirmation',question:'确认？',context:'A',crmReview:true,rowsHash:'a'.repeat(64),pages:['A','B'],cardPages:[{fields:[],group:'客户'},{fields:[],group:'客户'}],cardTitle:'客户',cardSummary:'两行',options:['下一页','取消']});
 const cards=[];const send=async value=>cards.push(value);send.supportsCards=true;
 await store.deliver(who,send);
 const card=cards.filter(value=>typeof value!=='string')[0].template_card,event={task_id:card.task_id,event_key:card.button_list[0].key};
 assert.equal(store.cardAnswer(who,event).page,true);
 await store.deliver(who,send);
 assert.match(store.cardAnswer(who,event).reply,/失效/);
 const last=cards.filter(value=>typeof value!=='string')[1].template_card;
 const approval={task_id:last.task_id,event_key:last.button_list.find(button=>button.text==='录入').key};
 assert.equal(store.cardAnswer(who,approval).intentText,'确认录入');
 assert.match(store.cardAnswer(who,approval).reply,/失效/);
});

test('explicit company-only follow-up reuses completed preview without repeating successful rows',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'confirmation',question:'确认？',context:'A',crmReview:true,pages:['A'],finalOptions:['确认录入','没有联系人的也录','取消'],options:['确认录入','没有联系人的也录','取消']});
 await store.deliver(who,async()=>{});
 store.answer(who,'确认录入');store.finish(who);
 assert.equal(store.answer(who,'没有联系人的也录').intentText,'没有联系人的也录');
});

test('generic read-only lists never offer CRM confirmation or resume a write',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'missing',question:'调查结果',context:'只读',readOnly:true,pages:['A','B'],finalOptions:['关闭'],options:['下一页','关闭']});
 await store.deliver(who,async()=>{});
 assert.deepEqual(store.read(who).question.options,['下一页','关闭']);
 store.answer(who,'下一页');await store.deliver(who,async()=>{});
 assert.deepEqual(store.read(who).question.options,['关闭']);
 assert.equal(store.answer(who,'关闭').reply,'已关闭清单。');
 assert.equal(store.read(who).question.state,'cancelled');
});

test('result lists preserve the original approved CRM question and its remaining scope',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'confirmation',question:'录入？',context:'A',crmReview:true,pages:['A'],finalOptions:['确认录入','没有联系人的也录','取消'],options:['确认录入','没有联系人的也录','取消']});
 await store.deliver(who,async()=>{});store.answer(who,'确认录入');
 const id=store.read(who).question.id;
 store.ask(who,{kind:'missing',question:'处理结果',context:'只读',readOnly:true,pages:['结果'],finalOptions:['关闭'],options:['关闭']});
 store.finish(who);await store.deliver(who,async()=>{});
 assert.equal(store.read(who).question.id,id);assert.equal(store.read(who).display.state,'waiting');
 assert.equal(store.answer(who,'关闭').reply,'已关闭清单。');
 assert.equal(store.answer(who,'没有联系人的也录入').intentText,'没有联系人的也录');
});

test('text approval with 录入 suffix keeps the delivered CRM review binding',async t=>{
 const {store,who}=fixture(t);
 const options=['确认录入','没有联系人的也录','取消'];
 store.ask(who,{kind:'confirmation',question:'确认录入？',context:'测试批次',crmReview:true,
   pages:['第一页','第二页'],finalOptions:options,options:['下一页','取消']});
 await store.deliver(who,async()=>{});
 assert.equal(store.answer(who,'下一页').page,true);
 await store.deliver(who,async()=>{});
 const id=store.read(who).question.id;
 assert.equal(store.answer(who,'没有联系人的也录入').intentText,'没有联系人的也录');
 assert.equal(store.read(who).question.id,id);
 assert.equal(store.read(who).question.kind,'confirmation');
});


test('the original CRM card contains the full page and must arrive before confirmation',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'confirmation',question:'确认？',context:'完整配对',crmReview:true,rowsHash:'a'.repeat(64),pages:['客户A → 联系人A'],cardPages:[{fields:[],group:'客户'}],cardTitle:'客户',cardSummary:'1行',options:['确认录入','取消']});
 const sent=[];const send=async value=>{sent.push(value);if(typeof value!=='string')throw Error('card offline');};send.supportsCards=true;
 await assert.rejects(store.deliver(who,send));
 assert.equal(sent.length,1);
 assert.equal(store.read(who).question.state,'unsent');
 assert.notEqual(store.read(who).question.deliveredCursor,0);
 const card=sent[0].template_card;
 assert.match(card.quote_area.quote_text,/客户A → 联系人A/);
 assert.match(store.cardAnswer(who,{task_id:card.task_id,event_key:card.button_list[0].key}).reply,/未送达|失效|尚未/);
});

test('a CRM edit invalidates the old write approval while preserving the original task',async t=>{
 const {store,who}=fixture(t);
 store.ask(who,{kind:'confirmation',question:'录入？',context:'A-E',crmReview:true,rowsHash:'a'.repeat(64),pages:['A-E'],finalOptions:['确认录入','取消'],options:['确认录入','取消']});
 await store.deliver(who,async()=>{});
 const original=store.read(who).question.id;
 const result=store.answer(who,'第一家公司已经存在不录，后面四家不同，请重新核实');
 assert.equal(result.resume.task,'original#3');
 assert.equal(store.read(who).question.id,original);
 assert.equal(store.read(who).question.kind,'missing');
 assert.doesNotMatch(result.text,/请直接调用对应的确认工具完成写入/);
});

test('preview UUID is durable per task and payload, including after store reload',t=>{
 const {store,who,dir}=fixture(t);
 const first=store.previewRequestKey(who,[{customer:{customer_name:'A'},contact:{contact_name:'Ann'}}]);
 const restored=new ConversationStore(dir);
 assert.equal(restored.previewRequestKey(who,[{contact:{contact_name:'Ann'},customer:{customer_name:'A'}}]),first);
 assert.notEqual(restored.previewRequestKey(who,[{customer:{customer_name:'B'}}]),first);
 assert.match(first,/^[0-9a-f-]{36}$/);
});

test('conversation failure identifies safe substage without putting key paths in message',async t=>{
 const {store,who,dir}=fixture(t);
 const entry={frame:{body:{from:{userid:who.actor},chattype:'single'}},account:{accountId:'default'},chatId:who.actor,mediaList:[],text:'继续核实',config:{plugins:{entries:{'utide-crm-tools':{config:{bridgeKeyPath:path.join(dir,'secret-key-does-not-exist')}}}}}};
 await assert.rejects(conversationInput({entry,route:{sessionKey:who.session,agentId:'wecom-crm'},ctxPayload:{},chatType:'direct',send:async()=>{},store}),error=>{
   assert.equal(error.utideStage,'continuation_context');
   assert.equal(error.utideCode,'ENOENT');
   assert.doesNotMatch(error.message,/secret-key/);return true;
 });
});

test('generic questions send one card or one text message and resume the original task',async t=>{
 for(const mode of ['short','long','long-option','missing']){
  const {store,who,question}=fixture(t);
  const data=mode==='missing'
   ?{kind:'missing',question:'请补充公司名称',options:[],context:question.context}
   :{...question,question:mode==='long'?'请核对说明\n'+'具体内容'.repeat(110):'选择语言\n也可以补充用途'};
  if(mode==='long-option')data.options=['暂停，等 CRM 管理员指定 QiGang','取消'];
  store.ask(who,data);
  const messages=[];
  const send=async message=>messages.push(message);
  send.supportsCards=true;
  await store.deliver(who,send);
  await store.deliver(who,send);
  assert.equal(messages.length,1);
  if(mode==='short'){
   const card=messages[0].template_card;
   assert.match(card.quote_area.quote_text,/选择语言\n也可以补充用途/);
   assert.equal(card.button_list[1].text,'中文');
   const result=store.cardAnswer(who,{task_id:card.task_id,event_key:card.button_list[1].key});
   assert.equal(result.resume.task,'original#3');
   assert.match(result.text,/中文/);
  }else{
   assert.equal(typeof messages[0],'string');
   assert.ok(messages[0].includes(data.question));
   if(mode==='long-option')assert.ok(messages[0].includes(data.options[0]));
   const result=store.answer(who,'补充公司名称为 Acme');
   assert.equal(result.resume.task,'original#3');
   assert.match(result.text,/Acme/);
  }
 }
});

test('explicit owner from the bound human request blocks mismatched or omitted approval',t=>{
 const {store,who,question}=fixture(t);
 store.bind({...store.read(who),request:'将这批客户归 QiGang'});
 const review={...question,kind:'confirmation',recommended:undefined,crmReview:true};
 assert.throws(()=>store.ask(who,review),/crm_owner_confirmation_mismatch/);
 assert.throws(()=>store.ask(who,{...review,crmOwnerIds:['nep']}),/crm_owner_confirmation_mismatch/);
 assert.equal(store.ask(who,{...review,crmOwnerIds:['QiGang']}).state,'awaiting_user');
 assert.throws(()=>store.ask(who,{...review,crmOwnerIds:['QiGang','nep']}),/crm_owner_confirmation_mismatch/);
 assert.equal(store.read(who).question.state,'cancelled');
});

test('exception-first cards allow confirmation after the required prefix',async t=>{
 const {store,who,question}=fixture(t);
 store.ask(who,{...question,kind:'confirmation',recommended:undefined,crmReview:true,
  options:['下一页','取消'],finalOptions:['确认录入','没有联系人的也录','取消'],
  pages:['疑似重复','联系人待补充','可录入甲','可录入乙'],confirmAfter:2});
 const send=async()=>{};
 await store.deliver(who,send);
 assert.match(store.answer(who,'确认录入').reply,/未查看/);
 store.answer(who,'下一页');
 await store.deliver(who,send);
 assert.match(store.answer(who,'没有联系人的也录').reply,/未查看/);
 store.answer(who,'下一页');
 await store.deliver(who,send);
 assert.deepEqual(store.read(who).question.options,['下一页','确认录入','没有联系人的也录','取消']);
 assert.ok(store.answer(who,'2').resume);
 assert.equal(store.read(who).question.answer,'确认录入');
});


test('long blocked CRM reason is sent once in full and exposes no write action',async t=>{
 const {store,who}=fixture(t);
 const detail='第1行未录入：线索和候选池只支持公司资料，若要保存联系人、销售活动和商机，请改选客户表后重新预览。';
 store.ask(who,{kind:'confirmation',question:'核对预览',crmReview:true,rowsHash:'a'.repeat(64),
  pages:[detail],cardPages:[{fields:[],text:detail}],options:['取消'],finalOptions:['取消']});
 const messages=[];
 const send=async value=>messages.push(value);
 send.supportsCards=true;
 await store.deliver(who,send);
 assert.equal(messages.length,1);
 assert.equal(typeof messages[0],'string');
 assert.ok(messages[0].includes(detail));
 assert.doesNotMatch(messages[0],/确认录入/);
 assert.equal(store.answer(who,'确认录入').resume,undefined);
});
