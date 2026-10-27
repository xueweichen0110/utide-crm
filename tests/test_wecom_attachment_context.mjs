import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
test('attachment context replaces stale finalized aliases without replacing session identity',()=>{
 const source=fs.readFileSync(new URL('../dist/utide-wecom-progress-20261023-v3/payload/dist/src/monitor.js',import.meta.url),'utf8');
 const start=source.indexOf('Object.assign(ctxPayload, { Body:intakeText');
 assert.ok(start>=0);
 const end=source.indexOf('});',start)+3;
 const ctxPayload={BodyForAgent:'old three companies',agentText:'old three companies',SessionKey:'trusted-session',SenderId:'trusted-user',MediaPaths:['old.xlsx']};
 vm.runInNewContext(source.slice(start,end),{ctxPayload,intakeText:'batch-six: current task'});
 for(const k of ['Body','RawBody','CommandBody','BodyForAgent','BodyForCommands','agentText','rawText','commandText']) assert.equal(ctxPayload[k],'batch-six: current task');
 assert.equal(ctxPayload.SessionKey,'trusted-session');
 assert.equal(ctxPayload.SenderId,'trusted-user');
 assert.equal(ctxPayload.MediaPaths,undefined);
 assert.match(source,/status 读取该批次全部记录/);
});
