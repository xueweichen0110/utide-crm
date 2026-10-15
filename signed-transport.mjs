import { createHash, createHmac, randomBytes } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { isAbsolute } from 'node:path';

export async function signedPost(url, payload, actor, chatType, fetcher = fetch) {
  if (!actor || chatType !== 'single') throw new Error('客户及邮箱功能仅限已授权用户私聊');
  const target = new URL(url);
  const allowed = new URL(process.env.UTIDE_API_ORIGIN || 'http://127.0.0.1:8000');
  if (!['http:','https:'].includes(allowed.protocol) || allowed.username || allowed.password
      || allowed.pathname !== '/' || allowed.search || allowed.hash
      || target.origin !== allowed.origin || target.username || target.password || target.hash) {
    throw new Error('无效后端地址');
  }
  const body = JSON.stringify(payload);
  const stamp = String(Math.floor(Date.now()/1000));
  const nonce = randomBytes(16).toString('hex');
  const configuredKey = process.env.UTIDE_BRIDGE_KEY_PATH;
  if (configuredKey && !isAbsolute(configuredKey)) throw new Error('密钥路径必须为绝对路径');
  const key = (await readFile(configuredKey || new URL('./.private/access_control/bridge.key', import.meta.url),'utf8')).trim();
  if (!key) throw new Error('桥接密钥未配置');
  const signature = createHmac('sha256',key).update([stamp,nonce,'POST',target.pathname+target.search,actor,
    'single',createHash('sha256').update(body).digest('hex')].join('\n')).digest('hex');
  return fetcher(target,{method:'POST',body,redirect:'error',headers:{'content-type':'application/json',
    'x-utide-actor':actor,'x-utide-chat':'single','x-utide-timestamp':stamp,
    'x-utide-nonce':nonce,'x-utide-signature':signature},signal:AbortSignal.timeout(30*60*1000)});
}
