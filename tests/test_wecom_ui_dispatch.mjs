import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import { test } from 'node:test';
import * as ui from '../openclaw-handoff/channel-ui/utide-wecom-ui.mjs';

const cache = new URL('../.private/wecom-ui-review/', import.meta.url);
const monitorUrl = new URL('patched/dist/src/monitor.js', cache);
const available = fs.existsSync(monitorUrl);

async function dispatch({ raw, fail = false, agentId = 'wecom-crm' }) {
  const parser = await import(new URL('upstream/dist/src/template-card-parser.js', cache));
  const source = fs.readFileSync(monitorUrl, 'utf8');
  const extract = name => {
    const start = source.indexOf(`async function ${name}(`);
    assert.ok(start >= 0);
    return source.slice(start, source.indexOf('\n/**', start));
  };
  const messages = [], cards = [], calls = [], errors = [];
  const frame = {body:{from:{userid:'fixture-person'}}};
  const state = {streamId:'fixture-stream', accumulatedText:''};
  class StreamExpiredError extends Error {}
  const send = async params => {
    messages.push({text:ui.uiText(params.frame, params.text, params.finish), finish:params.finish});
    return 'accepted';
  };
  const context = {
    ...ui, StreamExpiredError, CHANNEL_ID:'wecom',
    maskTemplateCardBlocks: parser.maskTemplateCardBlocks,
    sendWeComReply: send,
    sendWeComReplyNonBlocking: send,
    sendThinkingReply: async () => {},
    sendMediaBatch: async () => {},
    processTemplateCardsIfNeeded: async ({state}) => {
      const extracted = parser.extractTemplateCards(state.accumulatedText);
      cards.push(...extracted.cards);
      state.hasTemplateCard = cards.length > 0;
      return cards.length ? extracted : null;
    },
    getWeComRuntime: () => ({channel:{
      session:{recordInboundSession:async () => {}},
      reply:{dispatchReplyWithBufferedBlockDispatcher:async options => {
        calls.push('dispatch');
        assert.ok(agentId !== 'wecom-crm' || messages[0]?.text.includes('已开始'));
        await options.replyOptions.onToolStart?.({name:'web_fetch',args:{url:'https://example.com/?token=hidden'}});
        await options.replyOptions.onToolResult?.({text:'{"private_tool_output":"hidden"}'});
        if (fail) throw new Error('fixture failure');
        await options.dispatcherOptions.deliver({text:raw}, {kind:'final'});
      }},
    }}),
  };
  vm.createContext(context);
  vm.runInContext(extract('finishThinkingStream') + '\n' + extract('routeAndDispatchMessage') + '\nglobalThis.run = routeAndDispatchMessage;', context);
  await context.run({
    ctxPayload:{}, route:{agentId,sessionKey:'fixture'}, storePath:'fixture', chatId:'fixture-person',chatType:'direct',
    config:{},account:{},wsClient:{sendMessage:async (id,body) => messages.push({text:body.markdown.content,finish:true})},
    frame,state,runtime:{log(){},error(...args){errors.push(args.join(' '));}},onCleanup:() => calls.push('cleanup'),
  });
  return {messages,cards,calls,errors};
}

test('native card parser receives full original data; all outgoing text stays clean', {skip:!available}, async () => {
  const good='```json\n'+JSON.stringify({card_type:'text_notice',main_title:{title:'Source'},card_action:{type:1,url:'https://example.com'}})+'\n```';
  const bad='```json\n{"card_type":"text_notice",}\n```';
  const result = await dispatch({raw:'Subject: Example\n\nHello,\nPlease reply.\n'+good+'\n'+bad});
  assert.equal(result.cards.length, 1, JSON.stringify(result));
  assert.ok(result.messages.at(-1).text.includes('Subject: Example'));
  assert.ok(result.messages.every(m => !/card_type|private_tool_output|token=hidden/.test(m.text)));
  assert.equal(result.messages.at(-1).finish, true);
  assert.equal(result.calls.filter(c => c === 'cleanup').length, 1);
});

test('card-only response closes successfully, not with a false display failure', {skip:!available}, async () => {
  const raw='```json\n'+JSON.stringify({card_type:'text_notice',main_title:{title:'Source'},card_action:{type:1,url:'https://example.com'}})+'\n```';
  const result = await dispatch({raw});
  assert.ok(result.messages.at(-1).text.includes('卡片消息已发送'));
  assert.ok(!result.messages.at(-1).text.includes('未能'));
});

test('exception still closes the stream and invokes cleanup once', {skip:!available}, async () => {
  const result = await dispatch({raw:'',fail:true});
  assert.equal(result.messages.at(-1).finish, true);
  assert.ok(result.messages.at(-1).text.includes('未完整结束'));
  assert.equal(result.calls.filter(c => c === 'cleanup').length, 1);
});

test('main agent retains its original presentation path', {skip:!available}, async () => {
  const result = await dispatch({agentId:'main', raw:'Hello from main.'});
  assert.ok(result.messages.every(m => !m.text.includes('已开始')));
  assert.equal(result.messages.at(-1).text, 'Hello from main.');
});
