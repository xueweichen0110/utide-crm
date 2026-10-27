// Fail-stop only for a signed current turn; batch network policy is opt-in per Agent.
import fs from 'node:fs';
import path from 'node:path';
import {createHmac,timingSafeEqual} from 'node:crypto';
import {grantFile,readGrant} from './save-grant.mjs';

const signature=(key,token)=>createHmac('sha256',key).update('utide-turn-stop-v1\n'+token).digest('hex');
export function blockTurn(dir,actor,session,key,token){
  if(!token || readGrant(dir,actor,session,key)!==token)return;
  const file=grantFile(dir,actor,session);
  const parsed=JSON.parse(fs.readFileSync(file,'utf8'));
  if(parsed.token!==token)return;
  fs.writeFileSync(file,JSON.stringify({...parsed,stopped:signature(key,token)}),{mode:0o600});
}
export function turnBlocked(dir,actor,session,key,token){
  if(!token || readGrant(dir,actor,session,key)!==token)return false;
  try{
    const state=JSON.parse(fs.readFileSync(grantFile(dir,actor,session),'utf8'));
    const a=Buffer.from(signature(key,token)),b=Buffer.from(state.stopped||'');
    return a.length===b.length && timingSafeEqual(a,b);
  }catch{return false;}
}
// Save only a backend-signed version proof, never email text or a model assertion.
export function rememberMergeConflict(dir,actor,session,key,token,revision){
  if(!token || readGrant(dir,actor,session,key)!==token || typeof revision!=='string' || revision.length>4096)return;
  const file=grantFile(dir,actor,session);
  const state=JSON.parse(fs.readFileSync(file,'utf8'));
  if(state.token===token)fs.writeFileSync(file,JSON.stringify({...state,mergeRevision:revision}),{mode:0o600});
}
export function researchToolDecision(tool,task){
  if(!['exec','process','browser','web_fetch','web_search','nodes'].includes(tool))return;
  if(typeof task==='string' && /(?::research|:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i.test(task))
    return {block:true,blockReason:'当前为公司调查任务。只用utide_agent_command的research_action：无附件用company_start/company_status，有名单用batch_start/batch_status。禁止通过命令、浏览器或其他联网工具绕过预算；无需指定渲染工具。'};
}

// Recover the batch boundary after Gateway restart only from an authorized status response.
// This writes a no-save task envelope, never a draft-saving authorization.
export function rememberBatch(dir,actor,session,key,batchId){
  if(!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(batchId))return;
  const contextDir=path.join(dir,'contexts');
  const token=readGrant(contextDir,actor,session,key);
  if(!token)return;
  const claims=JSON.parse(Buffer.from(token.split('.')[1],'base64url').toString('utf8'));
  if(/:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(claims.task))return;
  const payload=Buffer.from(JSON.stringify({...claims,intent:'no_save',task:claims.task+':'+batchId})).toString('base64url');
  const signature=createHmac('sha256',key).update('utide-save-grant-v1\n'+payload).digest('base64url');
  fs.writeFileSync(grantFile(contextDir,actor,session),JSON.stringify({token:`v1.${payload}.${signature}`}),{mode:0o600});
}
