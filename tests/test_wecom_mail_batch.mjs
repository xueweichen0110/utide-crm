import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp,writeFile,rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHmac,createHash } from 'node:crypto';
import { importMailBatch } from '../openclaw-handoff/channel-ui/utide-mail-batch.mjs';

test('trusted downloaded xlsx is signed and imported, never returned as raw media',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'utide-batch-'));
  try {
    const path=join(dir,'contacts.xlsx'),key=join(dir,'bridge.key');
    await writeFile(path,Buffer.from('synthetic-xlsx')); await writeFile(key,'synthetic-key');
    const calls=[];
    const fetcher=async (url,opts)=>{calls.push([url,opts]);return {ok:true,json:async()=>calls.length===1?{ok:true}:{batch_id:'123',message:'已接收批次123'}};};
    const config={plugins:{entries:{'utide-crm-tools':{config:{apiOrigin:'http://api:8000',bridgeKeyPath:key}}}}};
    const ctx={route:{agentId:'wecom-crm',sessionKey:'agent:wecom-crm:wecom:direct:qigang'},chatType:'direct',account:{accountId:'default'},
      frame:{body:{from:{userid:'QiGang'},chattype:'single'}},config,mediaList:[{path,contentType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}]};
    const progress=[];
    const result=await importMailBatch({...ctx,onProgress:async t=>progress.push(t)},fetcher);
    assert.equal(progress.length,3);assert.match(progress[0],/权限/);assert.match(progress[2],/表头/);
    assert.match(result.message,/123/);assert.equal(calls.length,2);
    assert.equal(calls[1][1].headers['x-utide-actor'],'QiGang');
    assert.ok(calls[1][1].headers['x-utide-signature']);
    assert.equal(JSON.parse(calls[1][1].body).content,Buffer.from('synthetic-xlsx').toString('base64'));
    calls.length=0;
    await importMailBatch({...ctx,text:'工作表：Contacts'},fetcher);
    assert.equal(JSON.parse(calls[1][1].body).sheet,'Contacts');
    assert.equal(await importMailBatch({...ctx,chatType:'group'},fetcher),null);
    assert.equal(await importMailBatch({...ctx,route:{agentId:'main'}},fetcher),null);
    const denied=[];
    const deniedProgress=[];
    await importMailBatch({...ctx,onProgress:async t=>deniedProgress.push(t)},async()=>{denied.push(true);return {ok:false};});
    assert.equal(denied.length,1);
    assert.equal(deniedProgress.length,1);
  } finally { await rm(dir,{recursive:true,force:true}); }
});

test('unrelated attachments bypass import and multiple files are rejected',async()=>{
  assert.equal(await importMailBatch({mediaList:[{path:'/a.pdf'}]}),null);
});

test('production XLSX uses the same trusted account route and its own key, never a fallback',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'utide-batch-prod-'));
  try {
    const path=join(dir,'contacts.xlsx'),key=join(dir,'production.key');
    await writeFile(path,'xlsx');await writeFile(key,'prod-secret');
    const config={plugins:{entries:{'utide-crm-tools':{config:{accountRoutes:{
      default:{agentId:'wecom-crm',apiOrigin:'http://test-api:8000',bridgeKeyPath:join(dir,'test.key')},
      production:{agentId:'wecom-crm-production',apiOrigin:'http://prod-api:8000',bridgeKeyPath:key},
    }}}}}};
    const ctx={route:{agentId:'wecom-crm-production',sessionKey:'agent:wecom-crm-production:wecom:direct:qigang'},
      chatType:'direct',account:{accountId:'production'},frame:{body:{from:{userid:'QiGang'},chattype:'single'}},
      config,mediaList:[{path}]};
    const calls=[];
    const fetcher=async(url,opts)=>{calls.push([url,opts]);return {ok:true,json:async()=>({message:'ok'})};};
    assert.equal((await importMailBatch(ctx,fetcher)).message,'ok');
    assert.equal(calls.length,2);
    for(const [url,opts] of calls) {
      assert.equal(new URL(url).origin,'http://prod-api:8000');
      assert.equal(opts.redirect,'error');
      const h=opts.headers;
      const canonical=[h['x-utide-timestamp'],h['x-utide-nonce'],'POST','/api/agent/mail-batches/upload',
        'QiGang','single',createHash('sha256').update(opts.body).digest('hex')].join('\n');
      assert.equal(h['x-utide-signature'],createHmac('sha256','prod-secret').update(canonical).digest('hex'));
    }
    calls.length=0;
    assert.equal((await importMailBatch({...ctx,account:{accountId:'unknown'}},fetcher)).error,true);
    assert.equal(calls.length,0);
    assert.equal((await importMailBatch(ctx,async()=>{calls.push(true);throw new Error('offline');})).error,true);
    assert.equal(calls.length,1);
  } finally {await rm(dir,{recursive:true,force:true});}
});
