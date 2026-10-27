import test from 'node:test';
import assert from 'node:assert/strict';
import {resolveBridge} from '../utide-crm-tools/bridge-routing.mjs';

const context = {agentId:'wecom-crm',accountId:'default',channel:'wecom',actor:'QiGang',
  sessionKey:'agent:wecom-crm:wecom:direct:qigang'};
const config = {accountRoutes:{
  default:{agentId:'wecom-crm',apiOrigin:'http://test-api:8000',bridgeKeyPath:'/test.key'},
  production:{agentId:'wecom-crm-production',apiOrigin:'http://production-api:8000',bridgeKeyPath:'/production.key'},
}};

test('two production senders share one agent but cannot use each other private session',()=>{
  for (const actor of ['cxw','nep']) {
    const ctx={agentId:'wecom-crm-production',accountId:'production',channel:'wecom',actor,
      sessionKey:`agent:wecom-crm-production:wecom:direct:${actor}`};
    assert.equal(resolveBridge(config,ctx).actor,actor);
    assert.equal(resolveBridge(config,ctx).origin,'http://production-api:8000');
    const other=actor==='cxw'?'nep':'cxw';
    assert.throws(()=>resolveBridge(config,{...ctx,
      sessionKey:`agent:wecom-crm-production:wecom:direct:${other}`}));
  }
});

test('trusted channel account selects separate origin, key and agent, preserving sender case',()=>{
  assert.equal(resolveBridge(config,context).origin,'http://test-api:8000');
  const prod={...context,accountId:'production',agentId:'wecom-crm-production',
    sessionKey:'agent:wecom-crm-production:wecom:direct:qigang'};
  assert.deepEqual(resolveBridge(config,prod),{actor:'QiGang',origin:'http://production-api:8000',keyPath:'/production.key'});
  assert.equal(resolveBridge(config,{...prod,sessionKey:'agent:wecom-crm-production:wecom:production:direct:qigang'}).actor,'QiGang');
  for(const change of [{accountId:'unknown'},{accountId:undefined},{agentId:'wecom-crm'},
    {channel:'webchat'},{actor:undefined},{sessionKey:'agent:wecom-crm-production:wecom:default:direct:qigang'},
    {sessionKey:'agent:wecom-crm-production:wecom:group:qigang'},
    {sessionKey:'agent:wecom-crm-production:wecom:direct:other'}]) {
    assert.throws(()=>resolveBridge(config,{...prod,...change}));
  }
  assert.throws(()=>resolveBridge({...config,apiOrigin:'http://fallback:8000',bridgeKeyPath:'/fallback.key'},
    {...context,accountId:'unknown'}));
});

test('legacy default remains usable; nondefault never inherits legacy credentials',()=>{
  const legacy={apiOrigin:'http://test-api:8000',bridgeKeyPath:'/test.key'};
  assert.equal(resolveBridge(legacy,context).keyPath,'/test.key');
  assert.equal(resolveBridge(legacy,{...context,accountId:undefined}).actor,'QiGang');
  assert.throws(()=>resolveBridge(legacy,{...context,accountId:'production'}));
  assert.throws(()=>resolveBridge({...legacy,accountRoutes:{}},context));
});

test('multiple routes cannot share an agent, backend or key path',()=>{
  for(const field of ['agentId','apiOrigin','bridgeKeyPath']) {
    const bad=structuredClone(config);
    bad.accountRoutes.production[field]=bad.accountRoutes.default[field];
    assert.throws(()=>resolveBridge(bad,context));
  }
  for(const apiOrigin of ['file:///tmp','http://user:secret@api','http://api/prefix','http://api/?token=x']) {
    assert.throws(()=>resolveBridge({apiOrigin,bridgeKeyPath:'/test.key'},context));
  }
});
