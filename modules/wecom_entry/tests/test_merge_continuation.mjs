import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHmac} from 'node:crypto';
import {noteUserMessage} from '../runtime/entry.mjs';
import {rememberMergeConflict,blockTurn} from '../../../utide-crm-tools/turn-guard.mjs';

test('signed conflict choice continues only next own turn; opt-out and unrelated turns revoke it',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'merge-choice-'));
 const actor='channel-user',sessionKey='agent:wecom-crm:wecom:direct:channel-user',key='test-key';
 const args={actor,sessionKey,key,dir};
 function pending(){
  const first=noteUserMessage({...args,text:'修改草稿'});
  const grant=JSON.parse(Buffer.from(first.token.split('.')[1],'base64url').toString());
  // Backend actor can be mapped to a different userid; session remains bound.
  const claims={actor:'mapped-user',draft:'draft-id',uid:'7',hash:'hash',session:sessionKey,
      blocked_jti:grant.jti,exp:Math.floor(Date.now()/1000)+600};
  const payload=Buffer.from(JSON.stringify(claims)).toString('base64url');
  const sig=createHmac('sha256',key).update('utide-draft-revision-v1\n'+payload).digest('base64url');
  rememberMergeConflict(dir,actor,sessionKey,key,first.token,`dr1.${payload}.${sig}`);
  blockTurn(dir,actor,sessionKey,key,first.token);
 }
 try{
  pending();assert.equal(noteUserMessage({...args,text:'周一'}).intent,'save');
  assert.equal(noteUserMessage({...args,text:'周一'}).intent,null);
  pending();assert.equal(noteUserMessage({...args,text:'只展示，不保存'}).intent,'no_save');
  pending();assert.equal(noteUserMessage({...args,text:'你好'}).intent,null);
  assert.equal(noteUserMessage({...args,text:'周一'}).intent,null);
  pending();assert.equal(noteUserMessage({...args,actor:'other',sessionKey:'other',text:'周一'}).intent,null);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
