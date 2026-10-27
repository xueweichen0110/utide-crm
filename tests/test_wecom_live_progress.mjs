import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createProgress} from '../openclaw-handoff/channel-ui/utide-wecom-ui.mjs';
test('partial user-facing text streams without changing final transcript or exposing reasoning',async()=>{
 const sent=[]; const p=createProgress({enabled:true,send:async t=>sent.push(t),intervalMs:0,minGapMs:0});
 await p.start();
 await p.partial({text:'正在核查两家公司的官网。'});
 assert.match(sent.at(-1),/两家公司/);
 await p.partial({text:'private reasoning',phase:'reasoning'});
 assert.ok(!sent.join('').includes('private reasoning'));
 await p.toolStart({name:'functions.exec',args:{code:'secret'}});
 assert.ok(!sent.join('').includes('secret'));
 await p.stop(); const n=sent.length;
 await p.partial({text:'late'}); assert.equal(sent.length,n);
});
