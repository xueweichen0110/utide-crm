// Only called from the channel's trusted downloaded-media context, never a model tool.
import { open,readFile } from 'node:fs/promises';
import { constants } from 'node:fs';
import { basename } from 'node:path';
import { createHash,createHmac,randomBytes } from 'node:crypto';
import {resolveBridge} from '../../utide-crm-tools/bridge-routing.mjs';

export async function importMailBatch(ctx,fetcher=fetch) {
  const files=(ctx.mediaList??[]).filter(m=>/\.xlsx$/i.test(m.path??'') || m.contentType==='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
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
    return {error:true,message:'邮件名单接收被拒绝，请核对机器人账号与后台绑定。'};
  }
  try {
    if (files.length!==1) throw new Error('one workbook at a time');
    const progress=async text=>{ try { await ctx.onProgress?.(text); } catch { /* Presentation must not affect intake. */ } };
    await progress('步骤1/3：正在检查本人名单上传权限。');
    const key=(await readFile(bridge.keyPath,'utf8')).trim();
    if (!key) throw new Error('missing key');
    const path='/api/agent/mail-batches/upload';
    const post=async data=>{
      const body=JSON.stringify(data),ts=String(Math.floor(Date.now()/1000)),nonce=randomBytes(16).toString('hex');
      const canonical=[ts,nonce,'POST',path,actor,'single',createHash('sha256').update(body).digest('hex')].join('\n');
      const response=await fetcher(bridge.origin+path,{method:'POST',redirect:'error',signal:AbortSignal.timeout(30000),body,headers:{
        'content-type':'application/json','x-utide-actor':actor,'x-utide-chat':'single','x-utide-timestamp':ts,
        'x-utide-nonce':nonce,'x-utide-signature':createHmac('sha256',key).update(canonical).digest('hex'),
      }});
      const result=await response.json().catch(()=>({}));
      if (!response.ok) return {error:true,message:response.status===400 && typeof result.detail==='string'?result.detail:'邮件名单接收被拒绝，请核对本人权限及后台配置。'};
      return result;
    };
    const preflight=await post({preflight:true});
    if (preflight.error) return preflight;
    await progress('步骤2/3：正在读取XLSX附件，检查8MB大小限制。');
    const file=await open(files[0].path,constants.O_RDONLY|(constants.O_NOFOLLOW??0));
    let content;
    try {
      const stat=await file.stat();
      if (!stat.isFile()||stat.size>8*1024*1024) throw new Error('oversize');
      content=await file.readFile();
      if (content.length>8*1024*1024) throw new Error('oversize');
    } finally { await file.close(); }
    const filename=/\.xlsx$/i.test(files[0].path)?basename(files[0].path):'邮件名单.xlsx';
    const sheet=String(ctx.text??'').match(/^工作表[:：]\s*([^\r\n]{1,100})\s*$/m)?.[1]?.trim();
    await progress('步骤3/3：正在提交名单，由后台校验工作表、表头、有效邮箱及重复记录。');
    const result=await post({filename,content:content.toString('base64'),...(sheet?{sheet}:{})});
    if (result.error && result.message?.includes('多张非空工作表')) {
      result.message+='。请在附件消息中注明“工作表：名称”，或仅保留所需数据工作表后重新上传。';
    }
    return result;
  } catch {
    return {error:true,message:'邮件名单接收未完成。请每次上传一个8MB以内的xlsx，核对表头、本人权限及后台连接；如返回中断，可重传同一文件查询原批次。'};
  }
}
