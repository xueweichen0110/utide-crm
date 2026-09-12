import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { deliverQueue } from '../notification-delivery.mjs';

const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'utide-notification-'));
const queue = path.join(dir, 'queue');
const calls = [];
let fail = true;
const send = async user => {
  calls.push(user);
  if (user === 'b' && fail) throw {errcode: 846607};
};
const allowed = async () => ['a','b'];
await fs.writeFile(queue, JSON.stringify({recipients:['a','Linwork','b'],message:'test'})+'\n');
await deliverQueue(queue, send, allowed, 1000);
await deliverQueue(queue, send, allowed, 7000);
await deliverQueue(queue, send, allowed, 8000);
assert.deepEqual(calls, ['a','b']);
fail = false;
await deliverQueue(queue, send, allowed, 68000);
assert.deepEqual(calls, ['a','b','b']);
await deliverQueue(queue, send, allowed, 74000);
await deliverQueue(queue, send, allowed, 80000);
assert.deepEqual(calls, ['a','b','b']);
await fs.writeFile(queue+'.active', JSON.stringify([{recipients:['a'],inflight:'a',message:'uncertain'}]));
await deliverQueue(queue, send, allowed, 90000);
assert.equal(calls.length, 3);
console.log('Notification retry, revoked recipient, backoff and crash tests passed.');
const techQueue = path.join(dir, 'technical');
const techCalls = [];
await fs.writeFile(techQueue, JSON.stringify({
  recipients: ['QiGang', 'WangRenYou', 'cxw'],
  message: '企微邮箱回复监控失败：UndefinedTable',
}) + '\n');
await deliverQueue(techQueue, async user => techCalls.push(user),
  async () => ['QiGang', 'WangRenYou', 'cxw'], 100000);
assert.deepEqual(techCalls, ['cxw']);
console.log('Legacy technical errors only delivered to cxw.');
