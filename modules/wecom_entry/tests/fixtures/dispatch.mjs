// Runs actual patched monitor/native pairing functions, without a server, SDK, DB or model.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import * as entry from '../../runtime/entry.mjs';

const [monitorPath,dmPath]=process.argv.slice(2);
const monitor=fs.readFileSync(monitorPath,'utf8');
function extract(name) {
  const start=monitor.indexOf(`async function ${name}(`);
  const next=monitor.indexOf('\n/**',start);
  assert.ok(start>=0 && next>start);
  return monitor.slice(start,next);
}
const events=[],replies=[];
let allowed=false,preparedFile=false,parsedText='帮我查天气',batch=null;
const frame={headers:{req_id:'r'},body:{msgid:'m',from:{userid:'A'},chattype:'single'}};
const account={accountId:'default',config:{dmPolicy:'pairing'}};
const core={channel:{routing:{resolveAgentRoute:()=>({agentId:'wecom-crm',sessionKey:'s'})}}};
const context={...entry,
  getWeComRuntime:()=>core,
  parseMessageContent:()=>({textParts:[parsedText],imageUrls:[],imageAesKeys:new Map(),fileUrls:preparedFile?['f']:[],fileAesKeys:new Map()}),
  checkDmPolicy:async()=>{events.push('auth');return {allowed,pairingSent:true};},
  checkGroupPolicy:()=>({allowed:true}),
  sendWeComReply:async p=>{events.push('reply');replies.push(p.text);},
  downloadAndSaveImages:async()=>{events.push('download');return [];},
  downloadAndSaveFiles:async()=>[],MediaOversizeError:class extends Error {},
  setReqIdForChat(){},generateReqId:()=> 'stream',setMessageState(){},deleteMessageState(){events.push('cleanup');},
  buildMessageContext:()=>({ctxPayload:{Body:parsedText},route:{agentId:'wecom-crm',sessionKey:'s'},chatId:'A',chatType:'direct'}),
  setSessionChatInfo(){},importMailBatch:async ctx=>{if (batch) await ctx.onProgress?.('reading');return batch;},
  routeAndDispatchMessage:async p=>{events.push('model');replies.push(p.ctxPayload.Body);p.onCleanup();},
};
vm.createContext(context);
vm.runInContext(extract('prepareWeComMessage')+'\n'+extract('processWeComMessageNow')+'\nglobalThis.prepare=prepareWeComMessage;globalThis.process=processWeComMessageNow;',context);
const params={frame,account,config:{},runtime:{log(){},error(){}},wsClient:{}};
assert.equal(await context.prepare(params),null);
assert.deepEqual(events,['auth']); // No download, fixed reply or model before authorization.
events.length=0;allowed=true;
assert.equal(await context.prepare(params),null);
assert.deepEqual(events,['auth','reply']);assert.match(replies.pop(),/天气查询/);
events.length=0;preparedFile=true;parsedText='';batch={batch_id:'b1',message:'已接收'};
const file=await context.prepare(params);await context.process(file);
assert.ok(!events.includes('model'));assert.match(replies.at(-1),/发送.*要求/);assert.ok(events.includes('cleanup'));
events.length=0;preparedFile=false;batch=null;parsedText='仅处理美国客户，准备开发信';
await context.process(await context.prepare(params));
assert.ok(events.includes('model'));assert.match(replies.at(-1),/b1/);assert.match(replies.at(-1),/仅处理美国客户/);

// Exercise the actual native access checker: probe performs no pairing writes/replies.
let pairingWrites=0,pairingReplies=0;
const native={getWeComRuntime:()=>({channel:{pairing:{readAllowFromStore:async()=>[],
  upsertPairingRequest:async()=>{pairingWrites++;return {code:'synthetic',created:true};},buildPairingReply:()=> 'pair'}}}),
  CHANNEL_ID:'wecom',isSenderAllowed:()=>false,sendWeComReply:async()=>pairingReplies++};
vm.createContext(native);
const dm=fs.readFileSync(dmPath,'utf8').replace(/^import .*;\r?\n/gm,'').replace('export async function','async function');
vm.runInContext(dm+'\nglobalThis.check=checkDmPolicy;',native);
await native.check({...params,senderId:'A',isGroup:false,probeOnly:true});
assert.equal(pairingWrites,0);assert.equal(pairingReplies,0);
await native.check({...params,senderId:'A',isGroup:false});
assert.equal(pairingWrites,1);assert.equal(pairingReplies,1);
console.log('Actual monitor dispatch and native pairing probe passed.');
