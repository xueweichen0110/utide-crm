// Shared by model tools and trusted channel uploads. Never select a route from tool arguments.
import {isAbsolute} from 'node:path';

function deployment(config) {
  const url=new URL(config.apiOrigin??'http://127.0.0.1:8000');
  if (!['http:','https:'].includes(url.protocol)||url.username||url.password
    ||url.pathname!=='/'||url.search||url.hash||!isAbsolute(config.bridgeKeyPath??'')) {
    throw new Error('Invalid bridge configuration');
  }
  return {origin:url.origin,keyPath:config.bridgeKeyPath};
}

const literal=value=>String(value).replace(/[.*+?^${}()|[\]\\]/g,'\\$&');

// Some runtime-initiated turns (attachment ingest, post-timeout continuation) carry the channel
// session but no requester sender id. The session key is issued by the channel, never by the model,
// so it may supply the same actor — only when its agent/account segments match the configured route.
// When both are present they must agree; a mismatch is rejected rather than resolved.
export function resolveActor(ctx,agentId,accountId){
  if(!ctx||ctx.channel!=='wecom'||typeof agentId!=='string'||!agentId)
    throw new Error('Trusted WeCom identity required');
  const sessionKey=typeof ctx.sessionKey==='string'?ctx.sessionKey:'';
  const sender=typeof ctx.actor==='string'?ctx.actor.trim():'';
  const account=typeof accountId==='string'&&accountId?accountId:'default';
  const pattern=new RegExp(`^agent:${literal(agentId)}:wecom:(?:(?:${literal(account)}):)?direct:(.+)$`,'i');
  const matched=pattern.exec(sessionKey);
  const fromSession=matched?matched[1]:'';
  if(!sender&&!fromSession)throw new Error('Trusted WeCom identity required');
  if(sender&&fromSession&&sender.toLowerCase()!==fromSession.toLowerCase())
    throw new Error('Conflicting WeCom identity');
  return {actor:sender||fromSession,source:sender?'sender':'session'};
}

export function resolveBridge(config,ctx) {
  if (!config||!ctx||ctx.channel!=='wecom') {
    throw new Error('Trusted WeCom identity required');
  }
  let selected,agentId,accountId=ctx.accountId;
  if (Object.hasOwn(config,'accountRoutes')) {
    const routes=config.accountRoutes;
    if (!routes||typeof routes!=='object'||Array.isArray(routes)||!Object.keys(routes).length
      ||typeof accountId!=='string'||!Object.hasOwn(routes,accountId)) {
      throw new Error('No configured channel account');
    }
    const agents=new Set(),origins=new Set(),keys=new Set();
    for (const [id,route] of Object.entries(routes)) {
      if (!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(id)||!route
        ||!/^[-a-z0-9_]+$/.test(route.agentId??'')||!route.apiOrigin) {
        throw new Error('Invalid account route');
      }
      const target=deployment(route);
      if (agents.has(route.agentId)||origins.has(target.origin)||keys.has(target.keyPath)) {
        throw new Error('Account routes must use separate agents, backends and key paths');
      }
      agents.add(route.agentId);origins.add(target.origin);keys.add(target.keyPath);
    }
    selected=routes[accountId];agentId=selected.agentId;
  } else {
    // Compatibility with the deployed single-account plugin; never applies to a named account.
    if (accountId && accountId!=='default') throw new Error('Default account required');
    accountId='default';agentId='wecom-crm';selected=config;
  }
  if (ctx.agentId!==agentId) throw new Error('Agent mismatch');
  const {actor}=resolveActor(ctx,agentId,accountId);
  // The private-session pattern is still enforced; it now also covers turns that only carry a session.
  if (![
    `agent:${agentId}:wecom:direct:${actor.toLowerCase()}`,
    `agent:${agentId}:wecom:${accountId}:direct:${actor.toLowerCase()}`,
  ].includes(ctx.sessionKey)) throw new Error('Private session mismatch');
  return {actor,...deployment(selected)};
}
