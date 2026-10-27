import assert from 'node:assert/strict';
import { test } from 'node:test';
import { sanitizeUiText, enableUiFrame, uiText, createProgress, isUiTurn } from '../openclaw-handoff/channel-ui/utide-wecom-ui.mjs';

test('malformed and unfinished card JSON never replaces the email with source code', () => {
  const email = 'Subject: Peptide sourcing\n\nHi Dr. Talla,\nWe develop peptides.\n';
  for (const card of [
    '```json\n{"card_type":"text_notice",}\n```',
    '```json\n{"card_type":"text_notice"',
    '````json\n{"card_type":"text_notice",}\n````',
    '```\n{"card_type":"text_notice",}\n```',
    '{"card_type":"text_notice","source":{}}',
    '{"card_type":"text_notice",',
  ]) {
    const output = sanitizeUiText(email + card);
    assert.ok(output.includes(email.trim()), output);
    assert.ok(!output.includes('card_type'), output);
    assert.ok(!output.includes('```'), output);
  }
});

test('every streaming prefix of a JSON block hides its fields', () => {
  const payload = '```json\n{"card_type":"text_notice","source":{"desc":"test"}}\n```';
  for (let i = 1; i <= payload.length; i++) {
    const output = sanitizeUiText('Email\n' + payload.slice(0, i), { preview: true });
    assert.ok(!output.includes('card_type'), `${i}: ${output}`);
    assert.ok(!output.includes('"source"'), `${i}: ${output}`);
  }
});

test('ordinary prose, links, draft preview and non-JSON code stay intact', () => {
  const text = '收件人：buyer@example.com\n主题：Example\n\nHello,\nPlease reply.\nhttps://example.com/about\n```text\nReview the email.\n```';
  assert.equal(sanitizeUiText(text), text);
});

test('UI scope is per frame and only intended private agent is eligible', () => {
  const raw = '```json\n{"card_type":"text_notice"}\n```';
  const main = {}, crm = {};
  enableUiFrame(crm);
  assert.equal(uiText(main, raw, true), raw);
  assert.ok(!uiText(crm, raw, true).includes('card_type'));
  assert.equal(isUiTurn({ agentId: 'wecom-crm' }, 'direct'), true);
  assert.equal(isUiTurn({ agentId: 'wecom-crm-production' }, 'direct'), true);
  assert.equal(isUiTurn({ agentId: 'main' }, 'direct'), false);
  assert.equal(isUiTurn({ agentId: 'wecom-crm' }, 'group'), false);
});

test('progress uses actual tool names without exposing arguments or success claims', async () => {
  const messages = [];
  const progress = createProgress({ enabled:true, send:async text => { messages.push(text); return 'accepted'; }, readText:() => '', intervalMs:0, minGapMs:0 });
  await progress.start();
  await progress.toolStart({ name:'read', args:{path:'/private/secret'} });
  await progress.toolStart({ name:'web_search', args:{query:'private prospect'} });
  await progress.toolStart({ name:'web_fetch', args:{url:'https://example.com/?token=secret'} });
  await progress.toolResult();
  await progress.stop();
  const text = messages.join('\n');
  assert.ok(text.includes('已开始'));
  assert.ok(text.includes('读取'));
  assert.ok(text.includes('查询公开资料'));
  assert.ok(text.includes('核实网页'));
  assert.ok(!/secret|private prospect|成功|已发送/.test(text));
  const length = messages.length;
  await progress.toolStart({name:'web_fetch'});
  assert.equal(messages.length, length);
});

test('overlapping progress coalesces, cleanup waits, and failed progress is non-fatal', async () => {
  let release;
  let calls = 0;
  const progress = createProgress({ enabled:true, send:() => { calls++; return new Promise(resolve => { release=resolve; }); }, intervalMs:0, minGapMs:0 });
  const pending = progress.start();
  await progress.toolStart({name:'web_fetch'});
  assert.equal(calls, 1);
  const stopping = progress.stop();
  release('accepted');
  await Promise.all([pending, stopping]);
  await progress.toolResult();
  assert.equal(calls, 1);
  const failed = createProgress({ enabled:true, send:async () => { throw new Error('secret'); }, intervalMs:0 });
  assert.equal(await failed.start(), false);
  await failed.stop();
});

test('an unresponsive progress send cannot indefinitely block the model task', async () => {
  const progress = createProgress({enabled:true, send:() => new Promise(() => {}), intervalMs:0, sendTimeoutMs:10});
  assert.equal(await progress.start(), false);
  await progress.stop();
});

test('lead stages reflect parsed actions and safe results without exposing payloads',async()=>{
  const messages=[];
  const p=createProgress({enabled:true,send:async t=>messages.push(t),intervalMs:0,minGapMs:0});
  await p.start();
  await p.toolStart({name:'utide_agent_command',args:{lead_action:{action:'ensure',email:'secret@example.test'}}});
  await p.toolResult({result:{business_stage:'needs_review',private:'sensitive'}});
  await p.toolResult({result:{business_stage:'lead_ready'}});
  await p.toolStart({name:'utide_agent_command',args:{mail_action:{action:'draft',body:'private-body'}}});
  await p.stop();
  const text=messages.join('\n');
  assert.ok(text.includes('查重'));
  // SDK onToolResult is a ReplyPayload, not a trusted backend status envelope.
  // Never infer success or conflict from invented fields on this callback.
  assert.ok(!text.includes('线索已就绪'));
  assert.ok(text.includes('审核'));
  assert.ok(!/secret|sensitive|private-body/.test(text));
});

test('batch progress reports actual operations without claiming completed row counts',async()=>{
  const messages=[];
  const p=createProgress({enabled:true,send:async t=>messages.push(t),intervalMs:0,minGapMs:0});
  await p.start();
  for(const action of ['status','generate','review','resume']) await p.toolStart({name:'utide_agent_command',args:{mail_batch_action:{action,batch_id:'private-id'}}});
  await p.stop();
  assert.match(messages.join('\n'),/批次.*进度/);
  assert.match(messages.join('\n'),/建议生成/);
  assert.match(messages.join('\n'),/审核.*预览/);
  assert.ok(!messages.join('\n').includes('private-id'));
});
