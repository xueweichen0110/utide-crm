// Only called from the channel's trusted downloaded-media context, never a model tool.
import { open,readFile } from 'node:fs/promises';
import { constants } from 'node:fs';
import { basename } from 'node:path';
import { createHash,createHmac,randomBytes } from 'node:crypto';
import {resolveBridge} from '../../utide-crm-tools/bridge-routing.mjs';

export async function importMailBatch(ctx,fetcher=fetch) {
  const types={'application/pdf':'pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document':'docx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':'xlsx'};
  const files=(ctx.mediaList??[]).filter(m=>/\.(pdf|docx|xlsx)$/i.test(m.path??'') || types[m.contentType]);
  if (!files.length) return null;
  const actor=ctx.frame?.body?.from?.userid;
  if (ctx.chatType!=='direct' || ctx.frame?.body?.chattype!=='single' || !actor) return null;
  const config=ctx.config?.plugins?.entries?.['utide-crm-tools']?.config;
  let bridge;
  try {
    bridge=resolveBridge(config,{agentId:ctx.route?.agentId,accountId:ctx.account?.accountId,
      channel:'wecom',actor,sessionKey:ctx.route?.sessionKey});
  } catch {
    // Keep unrelated agents' normal attachment flow. Refuse invalid CRM account routes explicitly.
    if (!String(ctx.route?.agentId??'').startsWith('wecom-crm')) return null;
    return {error:true,message:'文件接收被拒绝，请核对机器人账号与后台绑定。'};
  }
  try {
    if (files.length>5) return {error:true,message:'一条消息最多接收 5 个文件；本次未接收，请拆分后重试，或逐个发送。'};
    const progress=async text=>{ try { await ctx.onProgress?.(text); } catch { /* Presentation must not affect intake. */ } };
    await progress('步骤1/3：正在检查本人文件上传权限。');
    const key=(await readFile(bridge.keyPath,'utf8')).trim();
    if (!key) throw new Error('missing key');
    const path='/api/agent/files/upload';
    const deadline=Date.now()+60000;
    const post=async data=>{
      const remaining=deadline-Date.now();
      if(remaining<=0)throw new Error('upload deadline');
      const body=JSON.stringify(data),ts=String(Math.floor(Date.now()/1000)),nonce=randomBytes(16).toString('hex');
      const canonical=[ts,nonce,'POST',path,actor,'single',createHash('sha256').update(body).digest('hex')].join('\n');
      const response=await fetcher(bridge.origin+path,{method:'POST',redirect:'error',signal:AbortSignal.timeout(Math.min(30000,remaining)),body,headers:{
        'content-type':'application/json','x-utide-actor':actor,'x-utide-chat':'single','x-utide-timestamp':ts,
        'x-utide-nonce':nonce,'x-utide-signature':createHmac('sha256',key).update(canonical).digest('hex'),
      }});
      const result=await response.json().catch(()=>({}));
      if (!response.ok) return {error:true,message:response.status===400 && typeof result.detail==='string'?result.detail:'文件接收被拒绝，请核对本人权限及后台配置。'};
      return result;
    };
    const preflight=await post({preflight:true});
    if (preflight.error) return preflight;
    await progress('步骤2/3：正在逐个读取文件附件，检查每个8MB大小限制。');
    const seen=new Map(),uploaded=[],failures=[];
    for (let index=0;index<files.length;index++){
      const item=files[index];
      const filename=/\.(pdf|docx|xlsx)$/i.test(item.path??'')?basename(item.path):'附件.'+types[item.contentType];
      let content;
      try {
        const file=await open(item.path,constants.O_RDONLY|(constants.O_NOFOLLOW??0));
        try {
          const stat=await file.stat();
          if (!stat.isFile()||stat.size>8*1024*1024) throw new Error('oversize');
          content=await file.readFile();
          if (content.length>8*1024*1024) throw new Error('oversize');
        } finally { await file.close(); }
      } catch (error) {
        failures.push({filename,message:error?.message==='oversize'?'超过8MB未接收':'读取失败未接收'});
        continue;
      }
      const digest=createHash('sha256').update(content).digest('hex');
      if (seen.has(digest)) { failures.push({filename,message:`与《${seen.get(digest)}》内容相同，已跳过`}); continue; }
      seen.set(digest,filename);
      await progress(`步骤3/3：正在接收第 ${uploaded.length+1} 个文件（共 ${files.length} 个）。`);
      let result;
      try {result=await post({filename,content:content.toString('base64')});}
      catch {failures.push({filename,message:'接收超时或连接中断，未确认接收；请查询后再重试'});continue;}
      if (result.error) { failures.push({filename,message:result.message||'文件接收被拒绝。'}); continue; }
      if (typeof result.file_id!=='string' || !result.file_id.trim()) {
        failures.push({filename,message:'后台未返回文件编号，接收结果待核对，请勿据此继续处理'});continue;
      }
      if (result.message?.includes('多张非空工作表')) result.message+='。请在附件消息中注明“工作表：名称”，或仅保留所需数据工作表后重新上传。';
      uploaded.push({file_id:result.file_id,filename:result.filename||filename,message:result.message});
    }
    if (!uploaded.length) {
      const detail=failures.map(f=>`《${f.filename}》${f.message}`).join('；');
      return {error:true,message:`文件接收未完成：${detail}。请核对本人权限及后台连接后重试。`};
    }
    const first=uploaded[0];
    const names=uploaded.map(f=>`《${f.filename}》`).join('、');
    let message=`已接收 ${uploaded.length} 个文件：${names}。`;
    if (failures.length) message+=`未接收：${failures.map(f=>`《${f.filename}》${f.message}`).join('；')}。`;
    if (uploaded.length>1) message+='\n多个文件可分别读取，也可一次作为同一封邮件的多个附件；多份XLSX需点名其中一份作为邮件名单，不自动选择。';
    return {file_id:first.file_id,filename:uploaded.length>1?names:first.filename,message,file_ids:uploaded.map(f=>f.file_id),files:uploaded,failures};
  } catch {
    return {error:true,message:'文件接收未完成。请上传8MB以内的PDF、DOCX或XLSX（一条消息最多5个），核对本人权限及后台连接。'};
  }
}
