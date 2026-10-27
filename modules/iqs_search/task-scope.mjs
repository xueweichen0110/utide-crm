// Trusted task identity for research budgets.
// A task scope is issued by the trusted runner (the channel/backend that holds the key).
// Model-supplied --task/--company arguments are never accepted as identity: changing them
// must not reset a company budget.

import { createHmac, createHash, timingSafeEqual } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

const CONTEXT = 'utide-iqs-task-v1';
const MAX_TTL_MS = 12 * 60 * 60 * 1000;

function encode(value) {
  return Buffer.from(JSON.stringify(value), 'utf8').toString('base64url');
}

function decode(value) {
  return JSON.parse(Buffer.from(String(value), 'base64url').toString('utf8'));
}

function signature(key, payload) {
  return createHmac('sha256', key).update(`${CONTEXT}\n${payload}`).digest('base64url');
}

export function issueTaskScope({ key, actor, task, company, now = Date.now(), ttlMs = 6 * 60 * 60 * 1000 } = {}) {
  for (const value of [key, actor, task, company]) {
    if (typeof value !== 'string' || !value.trim() || value.length > 1000) {
      throw new Error('invalid_task_scope_input');
    }
  }
  const ttl = Math.min(Number(ttlMs) > 0 ? Number(ttlMs) : 0, MAX_TTL_MS);
  if (!ttl) throw new Error('invalid_task_scope_input');
  const payload = encode({ v: 1, actor, task, company, iat: now, exp: now + ttl });
  return `v1.${payload}.${signature(key, payload)}`;
}

export function verifyTaskScope(token, { key, now = Date.now() } = {}) {
  if (typeof token !== 'string' || !token.startsWith('v1.') || token.length > 4096) return { ok: false, error: 'trusted_task_scope_required' };
  if (typeof key !== 'string' || !key) return { ok: false, error: 'missing_task_key' };
  const parts = token.split('.');
  if (parts.length !== 3) return { ok: false, error: 'trusted_task_scope_required' };
  const expected = Buffer.from(signature(key, parts[1]), 'utf8');
  const provided = Buffer.from(parts[2], 'utf8');
  if (expected.length !== provided.length || !timingSafeEqual(expected, provided)) {
    // Do not echo the token, its length or any part of the signature.
    return { ok: false, error: 'trusted_task_scope_invalid' };
  }
  let claims;
  try { claims = decode(parts[1]); } catch { return { ok: false, error: 'trusted_task_scope_invalid' }; }
  if (!claims || claims.v !== 1 || !Number.isFinite(claims.exp) || claims.exp <= now) {
    return { ok: false, error: 'trusted_task_scope_expired' };
  }
  for (const field of ['actor', 'task', 'company']) {
    if (typeof claims[field] !== 'string' || !claims[field].trim() || claims[field].length > 1000) {
      return { ok: false, error: 'trusted_task_scope_invalid' };
    }
  }
  return { ok: true, scope: { actor: claims.actor, task: claims.task, company: claims.company, expiresAt: claims.exp } };
}

function readKeyFile(file) {
  try {
    const stat = fs.statSync(file);
    if (stat.mode & 0o077) throw new Error('task_key_file_permissions');
  } catch (error) {
    if (error.code === 'ENOENT') throw new Error('missing_task_key');
    throw error;
  }
  return fs.readFileSync(file, 'utf8').trim();
}

// Key material must exist only in the trusted runner environment. A caller that can read
// the key can also issue scopes; that runner is the trusted boundary by definition.
export function resolveTaskScope(env = process.env, now = Date.now()) {
  const token = env.UTIDE_IQS_TASK_TOKEN;
  if (typeof token !== 'string' || !token) return { ok: false, error: 'trusted_task_scope_required' };
  let key = env.UTIDE_IQS_TASK_KEY;
  const keyFile = env.UTIDE_IQS_TASK_KEY_FILE;
  if ((!key || !key.trim()) && keyFile) key = readKeyFile(path.resolve(keyFile));
  if (!key || !key.trim()) return { ok: false, error: 'missing_task_key' };
  return verifyTaskScope(token, { key, now });
}

export function scopeKey(scope) {
  return JSON.stringify([scope.actor, scope.task, scope.company]);
}

// Budgets are private per trusted actor; never share a directory between untrusted users.
export function actorDirectory(directory, scope) {
  return path.join(directory, createHash('sha256').update(scope.actor).digest('hex').slice(0, 32));
}
