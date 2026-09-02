import AiBot, { generateReqId } from '@wecom/aibot-node-sdk';
import 'dotenv/config';
import fs from 'node:fs/promises';
import path from 'node:path';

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
      return `- ${row.screening_id || ''} ${row.company_name || ''}${tier}${score}${email}`;
    });
    content += `\n\n${rows.join('\n')}`;
  }
  if (result.output) content += `\n\n\`\`\`\n${result.output.slice(-6000)}\n\`\`\``;
  if (result.confirmation_token) content += '\n\n回复 **确认** 执行，或回复 **取消**。确认在 10 分钟后失效。';
  return content;
}

async function callLocalAgent(message, confirmationToken = null, actorUserid = null) {
  const response = await fetch(agentUrl, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      message,
      confirmation_token: confirmationToken,
      actor_userid: actorUserid,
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
  drainingNotifications = true;
  const processingFile = `${notificationQueue}.processing-${process.pid}`;
  try {
    await fs.rename(notificationQueue, processingFile);
  } catch (error) {
    if (error.code !== 'ENOENT') console.error('Unable to claim notification queue:', error);
    drainingNotifications = false;
    return;
  }
  try {
    const content = await fs.readFile(processingFile, 'utf8');
    const items = content.split('\n').filter(Boolean).map((line) => JSON.parse(line));
    for (const item of items) {
      for (const userid of item.recipients || []) {
        await client.sendMessage(userid, {
          msgtype: 'markdown',
          markdown: { content: item.message },
        });
      }
    }
    await fs.unlink(processingFile);
  } catch (error) {
    console.error('Unable to send queued WeCom notification:', error);
    try {
      const failed = await fs.readFile(processingFile, 'utf8');
      await fs.appendFile(notificationQueue, failed, 'utf8');
      await fs.unlink(processingFile);
    } catch (restoreError) {
      console.error('Unable to restore notification queue:', restoreError);
    }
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
      result = await callLocalAgent(message, null, actorUserid);
      if (result.confirmation_token) pendingByUser.set(key, result.confirmation_token);
    }
    await client.replyStream(frame, streamId, formatReply(result), true);
  } catch (error) {
    console.error(error);
    await client.replyStream(frame, streamId, `处理失败：${error.message}`, true);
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
