// Channel-issued draft-saving grants. The channel (trusted runtime) issues them from the
// user's own message; the plugin only carries one; the backend verifies it.
// The model never supplies intent, and a grant never contains mailbox credentials or content.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, createHmac, timingSafeEqual } from 'node:crypto';

const CONTEXT = 'utide-save-grant-v1';
const MAX_TTL_MS = 60 * 60 * 1000;
const TOKEN_RE = /^v1\.[A-Za-z0-9_-]{1,2048}\.[A-Za-z0-9_-]{20,200}$/;

const b64u = value => Buffer.from(JSON.stringify(value), 'utf8').toString('base64url');
const unb64u = value => JSON.parse(Buffer.from(String(value), 'base64url').toString('utf8'));

function sign(key, payload) {
  return createHmac('sha256', key).update(`${CONTEXT}\n${payload}`).digest('base64url');
}

function checkText(value, max = 256) {
  return typeof value === 'string' && value.trim() && value.length <= max;
}

export function issueSaveGrant({ key, actor, session, task, intent, now = Date.now(), ttlMs = MAX_TTL_MS, jti, scope } = {}) {
  if (!checkText(key, 4096)) throw new Error('invalid_grant_key');
  if (!checkText(actor, 128) || !checkText(session, 512) || !checkText(task, 512)) throw new Error('invalid_grant_scope');
  if (!['save','no_save','send','batch_send','cleanup'].includes(intent)) throw new Error('invalid_grant_intent');
  const ttl = Math.min(Number(ttlMs) > 0 ? Number(ttlMs) : MAX_TTL_MS, MAX_TTL_MS);
  const payload = b64u({ v: 1, actor, session, task, intent, ...(scope?{scope}:{}), jti: jti || createHash('sha256').update(`${actor}|${session}|${task}|${now}|${Math.random()}`).digest('hex').slice(0, 32), iat: now, exp: now + ttl });
  return `v1.${payload}.${sign(key, payload)}`;
}

export function verifySaveGrant(token, { key, actor, now = Date.now() } = {}) {
  if (!checkText(key, 4096)) return { ok: false, error: 'missing_grant_key' };
  if (typeof token !== 'string' || !TOKEN_RE.test(token)) return { ok: false, error: 'invalid_grant_format' };
  const [, payload, provided] = token.split('.');
  const expected = Buffer.from(sign(key, payload), 'utf8');
  const got = Buffer.from(provided, 'utf8');
  if (expected.length !== got.length || !timingSafeEqual(expected, got)) return { ok: false, error: 'invalid_grant_signature' };
  let claims;
  try { claims = unb64u(payload); } catch { return { ok: false, error: 'invalid_grant_payload' }; }
  if (!claims || claims.v !== 1 || !Number.isFinite(claims.exp) || claims.exp <= now) return { ok: false, error: 'grant_expired' };
  if (!['save','no_save','send','batch_send','batch_review','cleanup'].includes(claims.intent)) return { ok: false, error: 'invalid_grant_intent' };
  if (actor && claims.actor !== actor) return { ok: false, error: 'grant_actor_mismatch' };
  if (!checkText(claims.actor, 128) || !checkText(claims.session, 512) || !checkText(claims.task, 512) || !checkText(claims.jti, 64)) {
    return { ok: false, error: 'invalid_grant_scope' };
  }
  return { ok: true, grant: claims };
}

// Grants are single-use: the plugin consumes the file after attaching it once.
export function grantFile(dir, actor, session) {
  if (!session) throw new Error('grant_session_required');
  return path.join(dir, createHash('sha256').update(JSON.stringify([actor,session])).digest('hex') + '.json');
}

export function writeGrant(dir, actor, token) {
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const claims=unb64u(token.split('.')[1]);
  const file = grantFile(dir, actor, claims.session);
  const temp = `${file}.${process.pid}.${Date.now()}.tmp`;
  fs.writeFileSync(temp, JSON.stringify({ token }), { mode: 0o600, flag: 'wx' });
  fs.renameSync(temp, file);
  return file;
}

export function consumeGrant(dir, actor, session) {
  const file = grantFile(dir, actor, session);
  let raw;
  try { raw = fs.readFileSync(file, 'utf8'); } catch { return null; }
  try {
    const parsed = JSON.parse(raw);
    const token = typeof parsed?.token === 'string' ? parsed.token : null;
    if (!token) return null;
    const claims=unb64u(token.split('.')[1]);
    if (claims.actor!==actor || claims.session!==session || claims.exp<=Date.now()) return null;
    // Only consume after the session matches; otherwise another session may still need it.
    try { fs.unlinkSync(file); } catch {}
    return token;
  } catch { return null; }
}

export function clearGrant(dir,actor,session) {
  try {fs.unlinkSync(grantFile(dir,actor,session));}
  catch(e) {if(e.code!=='ENOENT')throw e;}
}

export function grantDirFromEnv(env = process.env) {
  return env.UTIDE_SAVE_GRANT_DIR || path.join(process.cwd(), '.utide-save-grants');
}

// A conflict answer may continue only the next turn in this exact signed session.
export function hasPendingMerge(raw,session,key,now=Date.now()) {
  try {
    const token=JSON.parse(raw).mergeRevision;
    if(typeof token!=='string' || token.length>4096)return false;
    const [version,payload,signature,...extra]=token.split('.');
    if(version!=='dr1' || extra.length)return false;
    const expected=createHmac('sha256',key).update('utide-draft-revision-v1\n'+payload).digest('base64url');
    const a=Buffer.from(expected),b=Buffer.from(signature);
    if(a.length!==b.length || !timingSafeEqual(a,b))return false;
    const claims=unb64u(payload);
    return claims.session===session && Boolean(claims.blocked_jti) && now/1000<claims.exp && claims.exp<=now/1000+600;
  }catch{return false;}
}
