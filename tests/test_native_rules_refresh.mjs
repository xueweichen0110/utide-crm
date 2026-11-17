// Exercises installed 2026.9.5 native refresh kernels with synthetic workspaces.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

test('native bootstrap refreshes two existing session keys without resetting private files',async()=>{
 const {i:get}=await import('../utide-crm-tools/node_modules/openclaw/dist/bootstrap-cache-CEpXmByl.mjs');
 const dir=await mkdtemp(join(tmpdir(),'crm-rules-'));
 try{
  await writeFile(join(dir,'AGENTS.md'),'Company rules version one');
  await writeFile(join(dir,'private-test-history'),'synthetic private history');
  for(const sessionKey of ['synthetic-a','synthetic-b'])assert.match((await get({workspaceDir:dir,sessionKey})).find(f=>f.name==='AGENTS.md').content,/version one/);
  await writeFile(join(dir,'AGENTS.md'),'Company rules version two');
  for(const sessionKey of ['synthetic-a','synthetic-b'])assert.match((await get({workspaceDir:dir,sessionKey})).find(f=>f.name==='AGENTS.md').content,/version two/);
  assert.equal(await readFile(join(dir,'private-test-history'),'utf8'),'synthetic private history');
 }finally{await rm(dir,{recursive:true,force:true});}
});

test('native watcher invalidates existing skill snapshot version',async()=>{
 const {n:watch,t:close}=await import('../utide-crm-tools/node_modules/openclaw/dist/refresh-BaTmrO8p.mjs');
 const {r:version,s:refresh}=await import('../utide-crm-tools/node_modules/openclaw/dist/refresh-state-DHnXO3IV.mjs');
 const dir=await mkdtemp(join(tmpdir(),'crm-skills-'));
 try{
  const folder=join(dir,'skills','synthetic-refresh');await mkdir(folder,{recursive:true});
  const file=join(folder,'SKILL.md');
  await writeFile(file,'---\nname: synthetic-refresh\ndescription: version-one\n---\nOne');
  watch({workspaceDir:dir,agentId:'synthetic',config:{skills:{load:{watch:true}}}});
  const old=version(dir);
  await new Promise(r=>setTimeout(r,150));
  await writeFile(file,'---\nname: synthetic-refresh\ndescription: version-two\n---\nTwo');
  const deadline=Date.now()+5000;
  while(version(dir)<=old&&Date.now()<deadline)await new Promise(r=>setTimeout(r,100));
  assert.equal(refresh(old,version(dir)),true);
 }finally{await close();await rm(dir,{recursive:true,force:true});}
});
