// Reads (and consumes) a channel-issued draft-saving grant. The plugin never creates or
// signs grants; it only carries the one issued for this actor. No credentials or content.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, createHmac, timingSafeEqual } from 'node:crypto';

export function grantDirFromEnv(env = process.env) {
  return env.UTIDE_SAVE_GRANT_DIR || path.join(process.cwd(), '.utide-save-grants');
}

export function grantFile(dir, actor, session) {
  if (!session) throw new Error('grant_session_required');
  return path.join(dir, createHash('sha256').update(JSON.stringify([actor,session])).digest('hex') + '.json');
}

// Reusable only within the current user turn; channel revokes it on every new turn.
// This supports multiple drafts/groups without re-asking the user for authorization.
export function readGrant(dir, actor, session, key, now=Date.now()) {
  if (!actor || !session || !key) return null;
  const file = grantFile(dir, actor, session);
  let raw;
  try { raw = fs.readFileSync(file, 'utf8'); } catch { return null; }
  try {
    const parsed = JSON.parse(raw);
    const token=parsed?.token;
    if(typeof token!=='string' || token.length>4096)return null;
    const [version,payload,signature,...extra]=token.split('.');
    if(version!=='v1' || !payload || !signature || extra.length)return null;
    const expected=createHmac('sha256',key).update(`utide-save-grant-v1\n${payload}`).digest('base64url');
    const a=Buffer.from(expected),b=Buffer.from(signature);
    if(a.length!==b.length || !timingSafeEqual(a,b))return null;
    const claims=JSON.parse(Buffer.from(payload,'base64url').toString('utf8'));
    if(claims.actor!==actor || claims.session!==session || claims.exp<=now
        || claims.iat>now+60000 || claims.exp-claims.iat>3600000
        || !['save','no_save','send','batch_send','batch_review','cleanup'].includes(claims.intent))return null;
    return token;
  } catch { return null; }
}
