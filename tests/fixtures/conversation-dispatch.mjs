import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const source=fs.readFileSync(process.argv[2],'utf8');
const start=source.indexOf('async function routeAndDispatchMessage(');
assert.ok(start>=0);
const fn=source.slice(start,source.indexOf('\n/**',start));
for(const mode of ['success','throw','callback']){
  const state={accumulatedText:'',streamId:'stream'},progress={start:async()=>{},stop:async()=>{}};
  const context={isUiTurn:()=>false,createProgress:()=>progress,CHANNEL_ID:'wecom',
    getWeComRuntime:()=>({channel:{session:{recordInboundSession:async()=>{}},reply:{
      dispatchReplyWithBufferedBlockDispatcher:async options=>{
        if(mode==='throw')throw Error('dispatch interrupted');
        if(mode==='callback')options.dispatcherOptions.onError(Error('delivery failed'),{kind:'final'});
      }}}}),
    processTemplateCardsIfNeeded:async()=>null,finishThinkingStream:async()=>{},
  };
  vm.createContext(context);vm.runInContext(fn+'\nglobalThis.run=routeAndDispatchMessage;',context);
  await context.run({ctxPayload:{},route:{sessionKey:'s'},config:{},account:{},state,frame:{},
    runtime:{error(){}},chatType:'direct',chatId:'A',onCleanup(){}});
  assert.equal(Boolean(state.utideDispatchSucceeded),mode==='success',mode);
}
