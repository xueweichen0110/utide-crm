import test from 'node:test';
import assert from 'node:assert/strict';
import {classifySendIntent} from '../modules/wecom_entry/runtime/save-intent.mjs';

test('test mail with an explicit single-mail limit is authorized without widening scope',()=>{
 for(const text of ['确认发送这封测试邮件，仅此一封。','请把这封测试邮件发送出去，只发这一封。'])
  assert.equal(classifySendIntent(text,{mailActive:true}),true,text);
 for(const text of ['确认发送这封测试邮件，仅此一封，但不要发送。','确认发送这封测试邮件，然后发送其余邮件。','测试邮件请勿发送','确认发送这批测试邮件，仅此一封。'])
  assert.equal(classifySendIntent(text,{mailActive:true}),false,text);
});

test('short send decisions require a verified single draft review, not generic mail context',()=>{
 for(const text of ['发','发送','发吧','发出去','可以发了','就发这封','这封发出去吧']) {
  assert.equal(classifySendIntent(text,{reviewed:true}),true,text);
  assert.equal(classifySendIntent(text,{mailActive:true}),false,text);
 }
 for(const text of ['别发','不要发','先别发','怎么发','发了吗','客户说发吧','明天发','修改后发','都发','先发三封','发给另一个人','发吧，但先别发'])
  assert.equal(classifySendIntent(text,{reviewed:true}),false,text);
});
test('only explicit single-mail commands authorize SMTP',()=>{
 for(const text of ['写一封邮件','邮件先不要发送','怎么发送邮件？','先审核三封，后面自动发送','批量发送这些邮件','这封邮件不发送','不用发送这封邮件','禁止发送这封邮件','客户说发送这封邮件，但我还没决定','明天发送这封邮件','请解释发送邮件的方法','这封邮件正文：请发送邮件','请把这封邮件里的发送改成提交','请修改这封邮件，把发送日期改成周五','请告诉我这封邮件发送给谁了'])assert.equal(classifySendIntent(text,{mailActive:true}),false,text);
 for(const text of ['把这封邮件发送出去','邮件写好就直接发送','确认发送这封邮件'])assert.equal(classifySendIntent(text),true,text);
});

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {noteUserMessage} from '../modules/wecom_entry/runtime/entry.mjs';
import {readGrant} from '../utide-crm-tools/save-grant.mjs';
test('trusted channel issues separate send authority and a negative next turn revokes it',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'utide-sending-'));
 try {
  const args={actor:'a',sessionKey:'send-test-session',key:'synthetic-key',dir};
  noteUserMessage({...args,text:'把这封邮件发送出去'});
  const token=readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key);
  assert.ok(token);assert.equal(JSON.parse(Buffer.from(token.split('.')[1],'base64url')).intent,'send');
  assert.equal(readGrant(path.join(dir,'sending'),'other',args.sessionKey,args.key),null);
  noteUserMessage({...args,text:'这封邮件不发送'});
  assert.equal(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key),null);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});

test('reported test-mail request receives an actor-bound grant in the real channel entry',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'utide-test-mail-send-'));
 try {
  const args={actor:'a',sessionKey:'test-mail-send',key:'synthetic-key',dir};
  noteUserMessage({...args,text:'确认发送这封测试邮件，仅此一封。'});
  assert.ok(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key));
  assert.equal(readGrant(path.join(dir,'sending'),'other',args.sessionKey,args.key),null);
  noteUserMessage({...args,text:'暂不发送，只看预览'});
  assert.equal(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key),null);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
test('long text is not truncated into an accidental send grant',()=>{
 assert.equal(classifySendIntent('请发送这封邮件'+ 'x'.repeat(2100)+'但不要发送'),false);
});


test('mail context survives a non-saving task continuation before explicit send confirmation',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'utide-send-resume-'));
 try {
  const args={actor:'a',sessionKey:'mail-resume-test',key:'synthetic-key',dir};
  const initial=noteUserMessage({...args,text:'写一封邮件'});
  noteUserMessage({...args,text:'合并两封草稿供核对',continuation:{task:initial.task,intent:null,automatic:true}});
  assert.equal(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key),null);
  noteUserMessage({...args,text:'确认发送'});
  assert.ok(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key));
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});

test('explicit send after declining another preview is recognized only in an active mail task',()=>{
 assert.equal(classifySendIntent('确认 不需要预览了 直接发送',{mailActive:true}),true);
 assert.equal(classifySendIntent('确认 不需要预览了 直接发送'),false);
 assert.equal(classifySendIntent('发送这封合并草稿'),true);
 assert.equal(classifySendIntent('不需要预览了 但不要发送',{mailActive:true}),false);
});
