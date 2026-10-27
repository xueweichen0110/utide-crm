import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {issueSaveGrant,writeGrant} from '../modules/wecom_entry/runtime/save-grant.mjs';
import {blockTurn,turnBlocked,researchToolDecision,rememberBatch} from '../utide-crm-tools/turn-guard.mjs';
import {readGrant} from '../utide-crm-tools/save-grant.mjs';

test('edit failure blocks only this signed user turn and new user grant clears it',()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'utide-stop-'));
  try {
    const args={key:'test',actor:'a',session:'s',task:'s#1',intent:'save'};
    const token=issueSaveGrant(args);writeGrant(dir,'a',token);
    blockTurn(dir,'a','s','test',token);
    assert.equal(turnBlocked(dir,'a','s','test',token),true);
    assert.equal(turnBlocked(dir,'a','other','test',token),false);
    const next=issueSaveGrant({...args,task:'s#2'});writeGrant(dir,'a',next);
    assert.equal(turnBlocked(dir,'a','s','test',next),false);
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
});

test('batch tasks block network bypass but allow own controlled tools and local reads',()=>{
  const batch='agent:wecom-crm:wecom:direct:a#1:11111111-1111-4111-8111-111111111111';
  for(const tool of ['exec','process','browser','web_fetch','web_search','nodes'])
    assert.equal(researchToolDecision(tool,batch)?.block,true);
  assert.equal(researchToolDecision('utide_agent_command',batch),undefined);
  assert.equal(researchToolDecision('read',batch),undefined);
  assert.equal(researchToolDecision('browser','session#2'),undefined);
});

test('a company research turn without a workbook also blocks native browsing',()=>{
 for(const tool of ['browser','exec','web_fetch','web_search'])assert.equal(researchToolDecision(tool,'session#1:research')?.block,true);
 assert.equal(researchToolDecision('utide_agent_command','session#1:research'),undefined);
});

test('authorized batch status restores no-save context without issuing save authorization',()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'utide-context-'));
  try{
    writeGrant(path.join(dir,'contexts'),'a',issueSaveGrant({key:'test',actor:'a',session:'s',task:'s#1',intent:'no_save'}));
    rememberBatch(dir,'a','s','test','11111111-1111-4111-8111-111111111111');
    const token=readGrant(path.join(dir,'contexts'),'a','s','test');
    const claims=JSON.parse(Buffer.from(token.split('.')[1],'base64url').toString());
    assert.equal(claims.intent,'no_save');
    assert.match(claims.task,/:11111111-1111-4111-8111-111111111111$/);
    assert.equal(readGrant(dir,'a','s','test'),null);
    rememberBatch(dir,'a','s','test','22222222-2222-4222-8222-222222222222');
    assert.equal(readGrant(path.join(dir,'contexts'),'a','s','test'),token);
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
