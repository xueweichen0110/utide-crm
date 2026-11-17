import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHmac} from 'node:crypto';
import {noteUserMessage} from '../modules/wecom_entry/runtime/entry.mjs';
import {classifyBatchSendIntent} from '../modules/wecom_entry/runtime/save-intent.mjs';
import {readGrant} from '../utide-crm-tools/save-grant.mjs';
import {rememberBatchSendReview} from '../utide-crm-tools/turn-guard.mjs';
const proof=(actor,session,key)=>{
 const data={v:1,actor,session,task:'task',intent:'batch_review',jti:'review',iat:Date.now(),exp:Date.now()+600000,scope:{send_batch_id:'11111111-1111-4111-8111-111111111111',approval_hash:'a'.repeat(64)}};
 const payload=Buffer.from(JSON.stringify(data)).toString('base64url');
 return 'v1.'+payload+'.'+createHmac('sha256',key).update('utide-save-grant-v1\n'+payload).digest('base64url');
};
test('full batch commands only, not a question, quote, future action or negation',()=>{
 for(const text of ['确认发送这批邮件','样稿通过并发送本批邮件','确认发送这两封','确认发送这两封邮件'])assert.equal(classifyBatchSendIntent(text),true);
 for(const text of ['不要发送这批邮件','怎么确认发送这批邮件？','明天发送这批邮件','客户说确认发送这批邮件','这批邮件先改一下再发送'])assert.equal(classifyBatchSendIntent(text),false);
});
test('approval requires the immediately preceding own backend review, scoped to job and hash',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'utide-batch-send-'));
 try {
  const actor='a',session='s',key='test-key',args={actor,sessionKey:session,key,dir,text:'确认发送这批邮件'};
  noteUserMessage(args);assert.equal(readGrant(path.join(dir,'batch-sending'),actor,session,key),null);
  rememberBatchSendReview(dir,actor,session,key,proof(actor,session,key));
  noteUserMessage(args);const token=readGrant(path.join(dir,'batch-sending'),actor,session,key);
  const claims=JSON.parse(Buffer.from(token.split('.')[1],'base64url'));
  assert.equal(claims.intent,'batch_send');assert.equal(claims.scope.approval_hash,'a'.repeat(64));
  assert.equal(readGrant(path.join(dir,'batch-sending'),'other',session,key),null);
  noteUserMessage({...args,text:'不要发送这批邮件'});assert.equal(readGrant(path.join(dir,'batch-sending'),actor,session,key),null);
  rememberBatchSendReview(dir,actor,session,key,proof('other',session,key));noteUserMessage(args);
  assert.equal(readGrant(path.join(dir,'batch-sending'),actor,session,key),null);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
