// Trusted store for roster-import confirmations.
//
// The backend token is a sensitive execution credential. It must never travel
// through the model context (that is how MI-20261117-000004 turned into "***").
// The channel adapter keeps the real token here, bound to the exact preview the
// user was shown, and resolves it only after the user answered that preview's
// confirmation question in this chat.
import fs from 'node:fs';
import path from 'node:path';
import {createHash,createHmac,timingSafeEqual} from 'node:crypto';

const file=(dir,who)=>path.join(dir,'roster-review',createHash('sha256').update(JSON.stringify([who.actor,who.session,who.account,who.agent])).digest('hex')+'.json');
const sign=(key,body)=>createHmac('sha256',key).update('utide-roster-review-v1\n'+JSON.stringify(body)).digest('hex');
const MAX_ENTRIES=8;

function readAll(dir,who,key){
  try{
    const record=JSON.parse(fs.readFileSync(file(dir,who),'utf8'));
    const a=Buffer.from(record.signature||''),b=Buffer.from(sign(key,record.body));
    if(a.length!==b.length||!timingSafeEqual(a,b))return null;
    return record.body;
  }catch{return null;}
}
function writeAll(dir,who,key,body){
  const target=file(dir,who);
  fs.mkdirSync(path.dirname(target),{recursive:true,mode:0o700});
  const temp=target+'.'+process.pid+'.tmp';
  fs.writeFileSync(temp,JSON.stringify({body,signature:sign(key,body)}),{mode:0o600});
  fs.renameSync(temp,target);
}
// Keep confirmed entries (needed to replay a stored result) and drop long-expired ones.
function prune(previews,now){
  const keep=Object.entries(previews||{}).filter(([,value])=>value
    && (value.confirmed===true || !value.expires || value.expires>now-24*60*60*1000));
  return Object.fromEntries(keep.slice(-MAX_ENTRIES));
}
export function rememberRosterPreview(dir,who,key,entry){
  const body=readAll(dir,who,key)||{previews:{}};
  const now=Date.now();
  writeAll(dir,who,key,{previews:prune({...(body.previews||{}),[entry.batch]:{...entry,savedAt:now}},now)});
}
export function readRosterPreview(dir,who,key,batch){
  const entry=readAll(dir,who,key)?.previews?.[String(batch||'')];
  return entry?{...entry}:null;
}
export function markRosterConfirmed(dir,who,key,batch){
  const body=readAll(dir,who,key),entry=body?.previews?.[String(batch||'')];
  if(!entry)return false;
  entry.confirmed=true;entry.confirmedAt=Date.now();
  writeAll(dir,who,key,body);return true;
}
export function forgetRosterPreview(dir,who,key,batch){
  const body=readAll(dir,who,key);
  if(!body?.previews?.[String(batch||'')])return false;
  delete body.previews[String(batch||'')];
  writeAll(dir,who,key,body);return true;
}
