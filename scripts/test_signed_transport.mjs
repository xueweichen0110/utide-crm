import assert from 'node:assert/strict';
import {createHmac,createHash} from 'node:crypto';
import {mkdtemp,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {signedPost} from '../signed-transport.mjs';

const directory=await mkdtemp(join(tmpdir(),'utide-bridge-'));
const previous={...process.env};
try{
  process.env.UTIDE_API_ORIGIN='http://api:8000';
  process.env.UTIDE_BRIDGE_KEY_PATH=join(directory,'bridge.key');
  await writeFile(process.env.UTIDE_BRIDGE_KEY_PATH,'test-key');
  let calls=0;
  const fetcher=async (url,options)=>{
    calls++;
    assert.equal(url.origin,'http://api:8000');
    assert.equal(options.redirect,'error');
    const h=options.headers;
    const expected=createHmac('sha256','test-key').update([
      h['x-utide-timestamp'],h['x-utide-nonce'],'POST',url.pathname+url.search,
      'SalesA','single',createHash('sha256').update(options.body).digest('hex'),
    ].join('\n')).digest('hex');
    assert.equal(h['x-utide-signature'],expected);
    return {ok:true};
  };
  await signedPost('http://api:8000/api/agent/chat?q=%E4%B8%AD', {message:'中文'},'SalesA','single',fetcher);
  assert.equal(calls,1);
  for(const url of ['http://other:8000/api/agent/chat','http://user:pass@api:8000/api/agent/chat',
                    'http://api:8000/api/agent/chat#fragment']){
    await assert.rejects(signedPost(url,{},'SalesA','single',fetcher));
  }
  await assert.rejects(signedPost('http://api:8000/api/agent/chat',{},'SalesA','group',fetcher));
  await writeFile(process.env.UTIDE_BRIDGE_KEY_PATH,' \n');
  await assert.rejects(signedPost('http://api:8000/api/agent/chat',{},'SalesA','single',fetcher));
  assert.equal(calls,1);
  console.log('Signed transport: configured origin/key, signature, redirects and rejected requests passed.');
}finally{
  for(const name of ['UTIDE_API_ORIGIN','UTIDE_BRIDGE_KEY_PATH']){
    if(previous[name]===undefined)delete process.env[name];else process.env[name]=previous[name];
  }
  await rm(directory,{recursive:true,force:true});
}
