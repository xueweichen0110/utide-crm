import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {classifySaveIntent, isNewTaskBoundary} from '../runtime/save-intent.mjs';

test('explicit attachment edits authorize saving while upload and reading do not',()=>{
 for(const text of ['把它作为附件加到刚才那封草稿','将这个PDF附到这封邮件','给刚才那封草稿添加附件','已经放置进去了 帮我把附件添加到剩下的所有草稿中'])
   assert.equal(classifySaveIntent(text),'save',text);
 for(const text of ['总结这份附件','读取这个PDF','我上传了一个附件','不要给草稿添加附件','怎么给草稿添加附件？'])
   assert.equal(classifySaveIntent(text),null,text);
 assert.equal(classifySaveIntent('把它作为附件加到刚才那封草稿，先不要保存'),'no_save');
});
import {issueSaveGrant, verifySaveGrant, writeGrant, consumeGrant, grantDirFromEnv} from '../runtime/save-grant.mjs';
import {noteUserMessage, currentTaskId, attachmentIntake} from '../runtime/entry.mjs';
import {writingHandoff, assertNoRawResearch} from '../runtime/research-budget.mjs';
import {rememberBatch} from '../../../utide-crm-tools/turn-guard.mjs';

test('attachment scope number reply retains the original save authority',async()=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'attachment-choice-'));
 try{
  const args={dir,actor:'a',sessionKey:'attachment-scope',key:'test-key'};
  const first=noteUserMessage({...args,text:'已经放置进去了 帮我把附件添加到剩下的所有草稿中'});
  assert.equal(first.intent,'save');
  const next=noteUserMessage({...args,text:'只加到本人测试邮箱的五封内部草稿',
    continuation:{task:first.task,intent:first.intent,mailActive:first.mailActive,automatic:false}});
  assert.equal(next.intent,'save');
  assert.equal(verifySaveGrant(next.token,{key:args.key,actor:args.actor}).grant.intent,'save');
 }finally{await fs.rm(dir,{recursive:true,force:true});}
});

test('explicit company investigation marks a controlled research turn without saving authority',async()=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'utide-company-turn-'));
 try{
  const result=noteUserMessage({actor:'a',sessionKey:'company-session',text:'调查 Strive Pharmacy 公司背景和联系方式',key:'test-key',dir});
  assert.match(result.task,/:research$/);assert.equal(result.token,null);
 }finally{await fs.rm(dir,{recursive:true,force:true});}
});

test('generation and modification requests default to saving',()=>{
  assert.equal(classifySaveIntent('帮我写一封开发信给这家公司'),'save');
  assert.equal(classifySaveIntent('根据这份名单准备开发信'),'save');
  assert.equal(classifySaveIntent('把邮件保存到我的草稿箱'),'save');
  assert.equal(classifySaveIntent('修改一下这封邮件的正文'),'save');
  assert.equal(classifySaveIntent('改短一点',{batchActive:true}),'save');
});

test('explicit opt-out and non-mail requests never authorize saving',()=>{
  assert.equal(classifySaveIntent('先给我看看，不要保存'),'no_save');
  assert.equal(classifySaveIntent('只展示正文，不用存草稿'),'no_save');
  assert.equal(classifySaveIntent('帮我调查这家公司的联系方式'),null);
  assert.equal(classifySaveIntent('你好'),null);
  assert.equal(classifySaveIntent('查看我的待跟进客户'),null);
  assert.equal(classifySaveIntent('改短一点'),null);
});

test('task identity is stable per task and changes on a new attachment or task boundary',()=>{
  const session='agent:wecom-crm:wecom:direct:a';
  const first=currentTaskId({sessionKey:session,text:'帮我写开发信',now:1000});
  const same=currentTaskId({sessionKey:session,text:'再改一下',now:2000});
  assert.equal(first,same);
  const newBatch=currentTaskId({sessionKey:session,batchId:'batch-2',now:3000});
  assert.notEqual(newBatch,first);
  const otherSession=currentTaskId({sessionKey:'agent:wecom-crm:wecom:direct:b',text:'帮我写开发信',now:1000});
  assert.notEqual(otherSession,first);
  assert.ok(isNewTaskBoundary('新任务：帮我写一封会议总结'));
});

test('a grant is issued only with a trusted key and is single use',async()=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'utide-grant-'));
  try{
    assert.equal(noteUserMessage({actor:'u1',sessionKey:'s1',text:'帮我写开发信'}).token,null);
    const issued=noteUserMessage({actor:'u1',sessionKey:'s1',text:'帮我写开发信',key:'k'.repeat(32),dir});
    assert.equal(issued.intent,'save');
    const token=consumeGrant(dir,'u1','s1');
    assert.equal(verifySaveGrant(token,{key:'k'.repeat(32),actor:'u1'}).ok,true);
    assert.equal(consumeGrant(dir,'u1','s1'),null);
    const optOut=noteUserMessage({actor:'u1',sessionKey:'s1',text:'只展示不要保存',key:'k'.repeat(32),dir});
    assert.equal(optOut.intent,'no_save');
    assert.equal(verifySaveGrant(consumeGrant(dir,'u1','s1'),{key:'k'.repeat(32),actor:'u1'}).grant.intent,'no_save');
    // Another actor must not be able to use this grant.
    const foreign=verifySaveGrant(issueSaveGrant({key:'k'.repeat(32),actor:'u1',session:'s',task:'t',intent:'save'}),{key:'k'.repeat(32),actor:'u2'});
    assert.equal(foreign.error,'grant_actor_mismatch');
  } finally {
    if(path.dirname(dir)!==os.tmpdir()||!path.basename(dir).startsWith('utide-grant-'))throw Error('unsafe cleanup');
    await fs.rm(dir,{recursive:true});
  }
});

test('new user turns revoke stale grants and robot routes use their own bridge key',async()=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'utide-grant-route-'));
  try {
    const testKey=path.join(dir,'test.key'),prodKey=path.join(dir,'prod.key');
    await fs.writeFile(testKey,'test-only');await fs.writeFile(prodKey,'prod-only');
    const bridgeConfig={accountRoutes:{default:{agentId:'wecom-crm',bridgeKeyPath:testKey},
      production:{agentId:'wecom-crm-production',bridgeKeyPath:prodKey}}};
    const testSession='agent:wecom-crm:wecom:direct:u1';
    const prodSession='agent:wecom-crm-production:wecom:direct:u1';
    noteUserMessage({actor:'u1',sessionKey:testSession,text:'帮我写邮件',dir,bridgeConfig,accountId:'default',agentId:'wecom-crm'});
    noteUserMessage({actor:'u1',sessionKey:prodSession,text:'帮我写邮件',dir,bridgeConfig,accountId:'production',agentId:'wecom-crm-production'});
    const prod=consumeGrant(dir,'u1',prodSession);
    assert.equal(verifySaveGrant(prod,{key:'prod-only',actor:'u1'}).ok,true);
    assert.equal(verifySaveGrant(prod,{key:'test-only',actor:'u1'}).ok,false);
    assert.equal(noteUserMessage({actor:'u1',sessionKey:prodSession,text:'改短一点',dir,bridgeConfig,
      accountId:'production',agentId:'wecom-crm-production'}).intent,'save');
    noteUserMessage({actor:'u1',sessionKey:testSession,text:'只调查公司',dir,bridgeConfig,accountId:'default',agentId:'wecom-crm'});
    assert.equal(consumeGrant(dir,'u1',testSession),null);
  } finally {
    if(path.dirname(dir)!==os.tmpdir()||!path.basename(dir).startsWith('utide-grant-route-'))throw Error('unsafe cleanup');
    await fs.rm(dir,{recursive:true});
  }
});

test('a new attachment starts a new task and does not reuse the previous batch',()=>{
  const intake=attachmentIntake({accountId:'acct',actor:'u1',sessionKey:'sess-new',
    mailBatch:{batch_id:'batch-1',message:'名单已接收'}});
  assert.match(intake.reply,/名单已接收/);
  const next=attachmentIntake({accountId:'acct',actor:'u1',sessionKey:'sess-new',
    mailBatch:{batch_id:'batch-2',message:'名单已接收'}});
  assert.match(next.reply,/替换/);
});

test('a text-only save keeps the batch boundary recorded by the batch tool',async()=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'utide-batch-restore-'));
  const batch='11111111-1111-4111-8111-111111111111';
  try{
    const session='sess-restore',key='restore-key';
    // The batch came back from import_file, so the inbound turn itself never carried a batch id.
    const first=noteUserMessage({dir,actor:'u1',sessionKey:session,key,text:'根据这份名单准备开发信'});
    assert.ok(!/:11111111-1111-4111-8111-111111111111$/.test(first.task));
    rememberBatch(dir,'u1',session,key,batch);
    const save=noteUserMessage({dir,actor:'u1',sessionKey:session,key,text:'保存草稿'});
    assert.equal(save.intent,'save');
    assert.match(save.task,new RegExp(':'+batch+'$'));
    assert.equal(verifySaveGrant(save.token,{key,actor:'u1'}).grant.task,save.task);
    // The next turn must keep the boundary; it cannot be spent by the first save attempt.
    const again=noteUserMessage({dir,actor:'u1',sessionKey:session,key,text:'保存这批草稿'});
    assert.match(again.task,new RegExp(':'+batch+'$'));
  }finally{await fs.rm(dir,{recursive:true,force:true});}
});

test('a new attachment or an explicit new task clears the restored batch',async()=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'utide-batch-restore-reset-'));
  const oldBatch='11111111-1111-4111-8111-111111111111',newBatch='22222222-2222-4222-8222-222222222222';
  try{
    const key='reset-key';
    for(const session of ['sess-reset-attachment','sess-reset-task']){
      noteUserMessage({dir,actor:'u1',sessionKey:session,key,text:'根据这份名单准备开发信'});
      rememberBatch(dir,'u1',session,key,oldBatch);
    }
    const attachment=noteUserMessage({dir,actor:'u1',sessionKey:'sess-reset-attachment',key,
      batchId:newBatch,text:'按这份名单准备邮件'});
    assert.match(attachment.task,new RegExp(':'+newBatch+'$'));
    const boundary=noteUserMessage({dir,actor:'u1',sessionKey:'sess-reset-task',key,
      text:'新任务：帮我写一封会议总结'});
    assert.ok(!/:11111111-1111-4111-8111-111111111111$/.test(boundary.task));
  }finally{await fs.rm(dir,{recursive:true,force:true});}
});

test('writing handoff keeps facts and sources but never raw research text',()=>{
  const handoff=writingHandoff({company:'Acme',business:'多肽原料供应商',email:'a@acme.test',
    sources:['https://acme.test'],raw:'FULL PAGE HTML',page_text:'x'.repeat(5000),html:'<html>'});
  assert.equal(handoff.company,'Acme');
  assert.equal(handoff.email,'a@acme.test');
  assert.equal(handoff.research_text_removed,true);
  assert.ok(!JSON.stringify(handoff).includes('FULL PAGE HTML'));
  assert.ok(!('raw' in handoff) && !('page_text' in handoff) && !('html' in handoff));
  assert.throws(()=>assertNoRawResearch({raw:'x'}));
  assert.equal(assertNoRawResearch({company:'Acme'}),true);
});
