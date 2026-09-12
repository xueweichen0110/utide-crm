import AiBot, { generateReqId } from '@wecom/aibot-node-sdk';
import 'dotenv/config';
import fs from 'node:fs/promises';
import path from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { deliverQueue } from './notification-delivery.mjs';
const execFileAsync = promisify(execFile);

const botId = process.env.WECOM_AI_BOT_ID;
const secret = process.env.WECOM_AI_BOT_SECRET;
const agentUrl = process.env.LOCAL_AGENT_API_URL || 'http://127.0.0.1:8000/api/agent/chat';
const notificationQueue = path.resolve('logs/wecom_bot_notifications.jsonl');

if (!botId || !secret) {
  console.error('WECOM_AI_BOT_ID and WECOM_AI_BOT_SECRET are required.');
  process.exit(1);
}

const pendingByUser = new Map();
const client = new AiBot.WSClient({ botId, secret });

function userKey(frame) {
  const body = frame.body || {};
  return `${body.from?.userid || 'unknown'}:${body.chatid || 'single'}`;
}

function formatReply(result) {
  let content = result.message || '操作完成。';
  if (Array.isArray(result.data) && result.data.length) {
    const rows = result.data.slice(0, 10).map((row) => {
      if (row.url) {
        const snippet = row.snippet ? `\n  ${row.snippet.slice(0, 280)}` : '';
        return `- [${row.title || '搜索结果'}](${row.url})${snippet}`;
      }
      const tier = row.ai_lead_tier ? ` · ${row.ai_lead_tier}` : '';
      const score = row.ai_priority_score != null ? ` · ${row.ai_priority_score}分` : '';
      const email = row.contact_email ? ` · ${row.contact_email}` : '';
      const action = row.next_action ? `\n  下一步：${row.next_action}` : '';
      const due = row.next_followup_at ? `\n  跟进时间：${row.next_followup_at}` : '';
      return `- ${row.screening_id || ''} ${row.company_name || ''}${tier}${score}${email}${action}${due}`;
    });
    content += `\n\n${rows.join('\n')}`;
  }
  if (result.output) content += `\n\n\`\`\`\n${result.output.slice(-6000)}\n\`\`\``;
  if (result.confirmation_token) content += '\n\n回复 **确认** 执行，或回复 **取消**。确认在 10 分钟后失效。';
  return content;
}

async function callLocalAgent(message, confirmationToken = null, actorUserid = null, chatType = null) {
  const headers = { 'content-type': 'application/json' };
  if (['配置我的邮箱','设置我的邮件签名','查看我的邮箱连接状态'].includes(message.trim())) {
    if (chatType !== 'single') return {message: '请通过机器人私聊配置邮箱，请勿在群聊发送授权码。'};
    try {
      headers['x-utide-mail-setup-key'] = await fs.readFile(path.resolve('.private/mail_setup/bridge.key'), 'utf8');
    } catch { return {message: '邮箱配置服务尚未初始化，请联系管理员。'}; }
  }
  const response = await fetch(agentUrl, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      message,
      confirmation_token: confirmationToken,
      actor_userid: actorUserid,
      chat_type: chatType,
    }),
    signal: AbortSignal.timeout(30 * 60 * 1000),
  });
  if (!response.ok) throw new Error(`Local agent returned HTTP ${response.status}`);
  return response.json();
}

client.on('authenticated', () => console.log('WeCom AI bot authenticated.'));

let drainingNotifications = false;
async function drainNotifications() {
  if (drainingNotifications || !client.isConnected) return;
  try { await fs.access(path.resolve('logs/notifications.paused')); return; }
  catch (error) { if (error.code !== 'ENOENT') return; }
  drainingNotifications = true;
  try {
    await deliverQueue(notificationQueue,
      (userid, message) => client.sendMessage(userid, {
        msgtype: 'markdown', markdown: { content: message },
      }),
      async () => {
        const { stdout } = await execFileAsync(path.resolve('.venv/bin/python'),
          ['scripts/notification_recipients.py'],
          { env: { ...process.env, PYTHONPATH: '.', PYTHONDONTWRITEBYTECODE: '1' }, timeout: 15000 });
        return JSON.parse(stdout);
      });
  } catch (error) {
    console.error('Notification delivery paused safely:', error.message);
  } finally {
    drainingNotifications = false;
  }
}

const notificationTimer = setInterval(drainNotifications, 5000);

client.on('event.enter_chat', async (frame) => {
  await client.replyWelcome(frame, {
    msgtype: 'text',
    text: {
      content: '你好，我是 Utide 销售情报智能体。你可以让我查看回复率、列出优先客户、运行 AI 筛选或创建邮件草稿。涉及写入的操作会先请你确认。',
    },
  });
});

client.on('message.text', async (frame) => {
  const streamId = generateReqId('utide');
  const key = userKey(frame);
  const actorUserid = frame.body?.from?.userid || null;
  const message = (frame.body?.text?.content || '').trim();
  try {
    await client.replyStream(frame, streamId, '正在处理…', false);
    let result;
    if (message === '确认') {
      const token = pendingByUser.get(key);
      if (!token) {
        result = { message: '当前没有等待确认的操作，请重新发出指令。' };
      } else {
        pendingByUser.delete(key);
        result = await callLocalAgent('', token, actorUserid);
      }
    } else if (message === '取消') {
      pendingByUser.delete(key);
      result = { message: '已取消本次操作。' };
    } else {
      result = await callLocalAgent(message, null, actorUserid, frame.body?.chattype);
      if (result.confirmation_token) pendingByUser.set(key, result.confirmation_token);
    }
    await client.replyStream(frame, streamId, formatReply(result), true);
  } catch (error) {
    console.error(error);
    await client.replyStream(frame, streamId, `处理失败：${error.message}`, true);
  }
});

client.on('message.file', async (frame) => {
  const streamId = generateReqId('exhibitors');
  const body = frame.body || {};
  if (body.chattype !== 'single') {
    await client.replyStream(frame, streamId, '请通过机器人私聊发送参展商xlsx名单。', true);
    return;
  }
  try {
    const bridge = await fs.readFile(path.resolve('.private/mail_setup/bridge.key'), 'utf8');
    const post = async data => {
      const response = await fetch(new URL('/api/agent/exhibitors/upload', agentUrl), {
        method:'POST', headers:{'content-type':'application/json','x-utide-mail-setup-key':bridge},
        body:JSON.stringify({actor_userid:body.from?.userid,chat_type:body.chattype,...data}),
        signal:AbortSignal.timeout(30000),
      });
      if (!response.ok) throw new Error('上传被拒绝');
      return response.json();
    };
    await post({preflight:true});
    if (!body.file?.url || new URL(body.file.url).protocol !== 'https:') throw new Error('文件链接无效');
    const {buffer, filename} = await client.downloadFile(body.file.url, body.file.aeskey);
    if (buffer.length > 8*1024*1024) throw new Error('文件超过8MB');
    const result = await post({filename:filename || 'exhibitors.xlsx',content:buffer.toString('base64')});
    await client.replyStream(frame, streamId, result.message, true);
  } catch {
    await client.replyStream(frame, streamId, '名单接收失败。请确认管理员权限、xlsx格式和8MB限制；未调用AI或写入CRM。', true);
  }
});

client.connect();

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    clearInterval(notificationTimer);
    client.disconnect();
    process.exit(0);
  });
}
