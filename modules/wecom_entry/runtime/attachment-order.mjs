// Bounded process-local coordination AFTER native access checks, BEFORE download.
// No file paths, credentials, or model-created identifiers enter this registry.
const reference=/(?:这份|该份|本次|刚(?:刚)?上传的?|当前|这个|附件的)(?:资料|文件|附件|名单|表格|PDF|pdf)|(?:总结|读取|解析|录入|整理).*(?:这份|这个)(?:PDF|pdf|资料)|刚上传的文件/u;
// A plain instruction sent while this session's upload is still in flight is held
// only when it reads like file/mail work; unrelated chat keeps flowing.
const taskIntent=/(?:草稿|邮件|名单|表格|附件|文件|读取|总结|解析|收件人|主题|正文|生成|发送|保存|导入|批次|xlsx|pdf|excel|名单)/iu;
const reset=/^(?:取消(?:附件)?|\/(?:new|reset)(?:\s|$)|重新开始|新任务|另外|另一个问题)/u;
const keyOf=x=>JSON.stringify([x.account,x.agent,x.actor,x.session]);
const completed=row=>row?[...row.files.values()].filter(file=>file.meta):[];
const inflight=row=>row?[...row.files.values()].filter(file=>!file.meta):[];
const namesOf=files=>files.map(file=>file.meta.filename).filter(Boolean).join('、');
const attachmentIdentity=meta=>{
 const ids=Array.isArray(meta.files)&&meta.files.length?meta.files.map(file=>file.file_id):[meta.file_id];
 return ids.length&&ids.every(id=>typeof id==='string'&&id)?JSON.stringify([...new Set(ids)].sort()):'';
};
const uniqueByMeta=row=>{
  const seen=new Map();
  for(const [event,file] of row.files)if(file.meta){
    const id=attachmentIdentity(file.meta);
    if(id && seen.has(id))row.files.delete(event);
    else if(id)seen.set(id,event);
  }
};
export class AttachmentOrder {
 constructor({now=Date.now,ttlMs=120000,max=1000}={}){this.now=now;this.ttlMs=ttlMs;this.max=max;this.rows=new Map();this.seen=new Map();}
 prune(){
  const now=this.now();
  for(const [key,row] of this.rows)if(row.expires<=now){
   this.rows.delete(key);
   if(row.request || [...row.files.values()].some(file=>file.text))row.notify?.('附件关联等待已超时，尚未执行。请引用目标附件及要求重新发起；不会使用旧附件。');
  }
  for(const [key,expires] of this.seen)if(expires<=now)this.seen.delete(key);
 }
 receive(input){
  const key=keyOf(input),text=(input.text||'').trim();
  if(!input.account||!input.agent||!input.actor||!input.session||!input.event)return {reply:'无法核实附件所属消息，请重新发送。',hold:true};
  const explicit=!input.hasFile && Boolean(input.explicitReference
    || /(?:file_id|批次)[：:=\s]+[a-f0-9-]{36}/iu.test(text));
  this.prune();
  const event=key+':'+input.event;
  if(this.seen.has(event))return {hold:true,duplicate:true};
  if(this.seen.size>=this.max*8)return {hold:true,reply:'附件消息队列已满，请稍后重试。'};
  this.seen.set(event,this.now()+5*60*1000);
  let row=this.rows.get(key);
  if(reset.test(text) && !input.hasFile){this.rows.delete(key);return {};}
  if(input.hasFile){
   if(!row){
    if(this.rows.size>=this.max)return {hold:true,reply:'附件等待队列已满，请稍后重试。'};
    row={files:new Map(),request:null,ready:null,expires:this.now()+this.ttlMs,notify:input.notify};this.rows.set(key,row);
   }
   if(input.notify)row.notify=input.notify;
   // Quoting an existing single file must reuse its trusted file_id instead of
   // importing the same bytes again (which produced a second file record).
   const done=completed(row);
   if(input.explicitReference===true && !row.request && done.length===1){
    const file=done[0].meta;
    this.rows.delete(key);
    return {bound:file,text};
   }
   row.files.set(input.event,{text,meta:null,explicit:Boolean(input.explicitReference)});
   return {};
  }
  if(explicit){
   if(!row)return {};
   if(row.request)this.rows.delete(key);
   const done=completed(row);
   if(!row.request && done.length===1){const file=done[0].meta;this.rows.delete(key);return {bound:file,text};}
   if(done.length>1)return {hold:true,reply:`当前有多个候选附件：${namesOf(done)||'未命名附件'}。请引用目标附件并附上处理要求；不会自动选择最新文件。`};
   return {};
  }
  if(!row){
   if(!reference.test(text))return {};
   if(this.rows.size>=this.max)return {hold:true,reply:'附件等待队列已满，请稍后重试。'};
   row={files:new Map(),request:null,ready:null,expires:this.now()+this.ttlMs,notify:input.notify};this.rows.set(key,row);
   if(input.notify)row.notify=input.notify;
   row.request=text;
   return {hold:true,reply:'已收到处理要求，正在等待本次附件接收；文件就绪后执行一次。若接收失败、超时或服务重启，会需要重新指定附件。'};
  }
  if(input.notify)row.notify=input.notify;
  const pending=inflight(row),done=completed(row);
  if(pending.length>1){
   if(!reference.test(text) && !taskIntent.test(text))return {};
   return {hold:true,reply:'当前有多个附件正在接收或已就绪，请明确引用目标附件并附上处理要求；不会自动选择最新文件。'};
  }
  if(pending.length){
   // Text arrived before the upload finished. Bind it to this upload instead of
   // letting the model run without the attachment context.
   if(!reference.test(text) && !taskIntent.test(text))return {};
   if(row.request)return {hold:true,reply:'已有附件处理要求等待关联，请取消后重新指定，避免执行两次。'};
   row.request=text;row.expires=this.now()+this.ttlMs;
   return {hold:true,reply:'已收到处理要求，正在等待本次附件接收；文件就绪后按此要求执行一次。若接收失败、超时或服务重启，会需要重新指定附件。'};
  }
  if(done.length>1){
   if(!reference.test(text) && !taskIntent.test(text))return {};
   return {hold:true,reply:`当前有多个候选附件：${namesOf(done)||'未命名附件'}。请引用目标附件并附上处理要求；不会自动选择最新文件。`};
  }
  if(done.length===1 && (reference.test(text) || taskIntent.test(text))){
   const file=done[0].meta;
   this.rows.delete(key);
   return {bound:file,text};
  }
  if(!reference.test(text))return {};
  if(row.request)return {hold:true,reply:'已有附件处理要求等待关联，请取消后重新指定，避免执行两次。'};
  row.request=text;
  return {hold:true,reply:'已收到处理要求，正在等待本次附件接收；文件就绪后执行一次。若接收失败、超时或服务重启，会需要重新指定附件。'};
 }
 ready(input){
  this.prune();const key=keyOf(input),row=this.rows.get(key);
  if(!row||!row.files.has(input.event))return {skip:true};
  if(input.error){this.rows.delete(key);return {skip:true,reply:'附件接收失败，未执行处理要求，请重新上传并附上要求。'};}
  const entry=row.files.get(input.event);
  entry.meta=input.file||entry.meta||{};
  row.ready=entry.meta;
  // An explicit quote of one candidate selects it; a plain upload only adds.
  if(entry.explicit && entry.meta.file_id){
   for(const [event,file] of row.files)if(event!==input.event && file.meta
     && attachmentIdentity(file.meta)!==attachmentIdentity(entry.meta))row.files.delete(event);
  }
  // A quoted re-import of the same bytes returns the same trusted file_id; treat
  // the two events as one candidate rather than asking to disambiguate.
  uniqueByMeta(row);
  const done=completed(row);
  // Several files in one message are one attachment set: the channel uploads them
  // together and reports each file_id. Only separate messages stay ambiguous.
  if(done.length>1){
   return {skip:true,reply:`收到多个候选附件：${namesOf(done)||'未命名附件'}。未自动执行，请引用目标附件并附上处理要求。`};
  }
  const own=entry.text;
  if(own && row.request && own!==row.request){this.rows.delete(key);return {skip:true,reply:'附件消息与后续文字有两份不同要求，请明确选择后重新发起。'};}
  const text=own||row.request;
  if(!text){row.ready=entry.meta;return {waiting:true};}
  this.rows.delete(key);
  return {text};
 }
}
export const attachmentOrder=new AttachmentOrder();
