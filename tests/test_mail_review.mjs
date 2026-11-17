import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';import os from 'node:os';import path from 'node:path';
import {createHash,createHmac} from 'node:crypto';
import {noteUserMessage} from '../modules/wecom_entry/runtime/entry.mjs';
import {readGrant} from '../utide-crm-tools/save-grant.mjs';
import {rememberReview,bindSendingReview} from '../utide-crm-tools/mail-review.mjs';

test('internal preview narrows an existing send instruction once, never creates permission',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mail-bind-'));
 try{
  const args={dir,actor:'a',sessionKey:'bind-session',key:'test-key'};
  noteUserMessage({...args,text:'发送这封邮件'});
  const claims=JSON.parse(Buffer.from(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key).split('.')[1],'base64url'));
  const scope={draft_id:'draft-a',raw_hash:'hash-a',subject_hash:'a'.repeat(64)};
  const proof=(s)=>{
   const payload=Buffer.from(JSON.stringify({...claims,intent:'send_review',scope:s})).toString('base64url');
   return 'v1.'+payload+'.'+createHmac('sha256',args.key).update('utide-save-grant-v1\n'+payload).digest('base64url');
  };
  bindSendingReview(dir,'a',args.sessionKey,args.key,proof(scope));
  const bound=readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key);
  assert.deepEqual(JSON.parse(Buffer.from(bound.split('.')[1],'base64url')).scope,scope);
  bindSendingReview(dir,'a',args.sessionKey,args.key,proof({...scope,draft_id:'draft-b'}));
  assert.equal(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key),bound);
  noteUserMessage({...args,text:'不要发送'});
  bindSendingReview(dir,'a',args.sessionKey,args.key,proof(scope));
  assert.equal(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key),null);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});

test('a new attachment cannot inherit the previous draft review',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mail-review-boundary-'));
 try{
  const args={dir,actor:'a',sessionKey:'attachment-boundary',key:'synthetic-key'};
  const now=Date.now(),scope={draft_id:'old-draft',raw_hash:'old-hash',subject_hash:'a'.repeat(64)};
  const claims={v:1,actor:'a',session:args.sessionKey,task:'old-task',intent:'send_review',scope,jti:'proof',iat:now,exp:now+600000};
  const payload=Buffer.from(JSON.stringify(claims)).toString('base64url');
  const token='v1.'+payload+'.'+createHmac('sha256',args.key).update('utide-save-grant-v1\n'+payload).digest('base64url');
  rememberReview(dir,'a',args.sessionKey,args.key,token,'send_review');
  noteUserMessage({...args,text:'发送这封邮件',batchId:'new-attachment'});
  const grant=readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key);
  assert.ok(grant);
  assert.equal(JSON.parse(Buffer.from(grant.split('.')[1],'base64url')).scope,undefined);
  rememberReview(dir,'a',args.sessionKey,args.key,token,'send_review');
  noteUserMessage({...args,text:'写一封邮件并直接发送'});
  const generated=readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key);
  assert.ok(generated);
  assert.equal(JSON.parse(Buffer.from(generated.split('.')[1],'base64url')).scope,undefined);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});

test('verified prior preview permits short confirmation and exact subject command after state restart',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mail-review-'));
 try{
  const title='Drafts for review: RISE PHARMACEUTICALS and EcoPharmPlus',now=Date.now();
  const args={dir,actor:'a',sessionKey:'restored-single',key:'synthetic-key'};
  const scope={draft_id:'11111111-1111-4111-8111-111111111111',raw_hash:'hash',subject_hash:createHash('sha256').update(title.replace(/\s+/gu,'')).digest('hex')};
  const claims={v:1,actor:'a',session:args.sessionKey,task:'t',intent:'send_review',scope,jti:'proof',iat:now,exp:now+600000};
  const payload=Buffer.from(JSON.stringify(claims)).toString('base64url');
  const token='v1.'+payload+'.'+createHmac('sha256',args.key).update('utide-save-grant-v1\n'+payload).digest('base64url');
  for(const text of ['确认发送',title+'将草稿箱中这一封邮件发送']){
   rememberReview(dir,'a',args.sessionKey,args.key,token,'send_review');
   noteUserMessage({...args,text});
   const grant=readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key);assert.ok(grant,text);
   assert.deepEqual(JSON.parse(Buffer.from(grant.split('.')[1],'base64url')).scope,scope);
  }
  for(const text of [title+'不要发送','其他主题将草稿箱中这一封邮件发送','如何发送这封邮件？']){
   rememberReview(dir,'a',args.sessionKey,args.key,token,'send_review');noteUserMessage({...args,text});
   assert.equal(readGrant(path.join(dir,'sending'),'a',args.sessionKey,args.key),null,text);
  }
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
