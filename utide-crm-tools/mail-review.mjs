// Persist backend-signed read-only review proofs, never model authorization.
import fs from 'node:fs';import path from 'node:path';
import {createHash,createHmac,timingSafeEqual} from 'node:crypto';
const file=(dir,actor,session,kind)=>path.join(dir,kind,createHash('sha256').update(JSON.stringify([actor,session])).digest('hex')+'.json');
// Narrow a current human send instruction using a backend-signed internal read.
// Preserve its identity, expiry and idempotency key; never mint permission.
export function bindSendingReview(dir,actor,session,key,token,now=Date.now()){
 const review=verifyReview(token,actor,session,key,'send_review',now);
 if(!review)return false;
 const target=file(dir,actor,session,'sending');
 let temp;
 try{
  const original=fs.readFileSync(target,'utf8');
  const current=JSON.parse(original).token;
  const [v,p,s,...extra]=current.split('.');
  if(v!=='v1'||!p||!s||extra.length)return false;
  const expected=Buffer.from(createHmac('sha256',key).update('utide-save-grant-v1\n'+p).digest('base64url'));
  const provided=Buffer.from(s);
  if(expected.length!==provided.length||!timingSafeEqual(expected,provided))return false;
  const c=JSON.parse(Buffer.from(p,'base64url'));
  if(c.v!==1||c.actor!==actor||c.session!==session||c.task!==review.task||c.intent!=='send'
    ||c.scope!==undefined||!c.jti||!Number.isFinite(c.iat)||!Number.isFinite(c.exp)
    ||c.exp<=now||c.iat>now+60000||c.exp<=c.iat||c.exp-c.iat>3600000)return false;
  const payload=Buffer.from(JSON.stringify({...c,scope:review.scope})).toString('base64url');
  const narrowed='v1.'+payload+'.'+createHmac('sha256',key).update('utide-save-grant-v1\n'+payload).digest('base64url');
  // No await: transitions share the gateway's per-chat queue.
  if(fs.readFileSync(target,'utf8')!==original)return false;
  temp=target+'.'+process.pid+'.'+Date.now()+'.tmp';
  fs.writeFileSync(temp,JSON.stringify({token:narrowed}),{mode:0o600,flag:'wx'});
  fs.renameSync(temp,target);return true;
 }catch{return false;}finally{if(temp)try{fs.unlinkSync(temp);}catch{}}
}
export function verifyReview(token,actor,session,key,kind,now=Date.now()){
 try{
  if(!['send_review','cleanup_review'].includes(kind)||typeof token!=='string'||token.length>4096)return null;
  const [v,p,s,...extra]=token.split('.');if(v!=='v1'||!p||!s||extra.length)return null;
  const a=Buffer.from(createHmac('sha256',key).update('utide-save-grant-v1\n'+p).digest('base64url')),b=Buffer.from(s);
  if(a.length!==b.length||!timingSafeEqual(a,b))return null;
  const c=JSON.parse(Buffer.from(p,'base64url'));
  if(c.actor!==actor||c.session!==session||c.intent!==kind||!Number.isFinite(c.iat)||!Number.isFinite(c.exp)||c.exp<=now||c.iat>now+60000||c.exp-c.iat>3600000||!c.scope)return null;
  if(kind==='send_review' && (typeof c.scope.draft_id!=='string'||typeof c.scope.raw_hash!=='string'||!/^[a-f0-9]{64}$/.test(c.scope.subject_hash)))return null;
  return c;
 }catch{return null;}
}
export function rememberReview(dir,actor,session,key,token,kind){
 if(!verifyReview(token,actor,session,key,kind))return;
 const target=file(dir,actor,session,kind);fs.mkdirSync(path.dirname(target),{recursive:true,mode:0o700});
 const temp=target+'.'+process.pid+'.'+Date.now()+'.tmp';fs.writeFileSync(temp,JSON.stringify({token}),{mode:0o600,flag:'wx'});fs.renameSync(temp,target);
}
export function takeReview(dir,actor,session,key,kind,now=Date.now()){
 const target=file(dir,actor,session,kind);
 try{return verifyReview(JSON.parse(fs.readFileSync(target,'utf8')).token,actor,session,key,kind,now);}
 catch{return null;}finally{try{fs.unlinkSync(target);}catch{}}
}
export function matchesReviewedSubject(text,subjectHash){
 if(typeof text!=='string'||text.length>1000)return false;
 const m=text.trim().match(/^(.{1,320}?)[，,：:]?(?:请)?(?:将|把)草稿箱(?:中|里|中的|里的)?(?:这|这一|该)封(?:邮件|草稿)(?:直接)?发送(?:出去)?[。！!]?$/u);
 if(!m || /[\r\n]/u.test(m[1]))return false;
 const title=m[1].replace(/^[《「“"]|[》」”"]$/gu,'').replace(/\s+/gu,'').replace(/[，,：:]$/u,'');
 return createHash('sha256').update(title).digest('hex')===subjectHash;
}
