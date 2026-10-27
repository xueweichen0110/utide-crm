import {test} from 'node:test';
import assert from 'node:assert/strict';
import {renderWithBrowserless} from './browserless.mjs';
import {fetchPage} from './fetch.mjs';

const target='https://example.com/contact';

test('renders via authenticated POST without exposing token in the URL',async()=>{
  let request;
  const result=await renderWithBrowserless(target,{endpoint:'http://utide-browser:3000',token:'secret',fetchImpl:async(url,options)=>{
    request={url,options};
    return new Response('<html>Contact sales@example.com</html>',{status:200,headers:{
      'x-response-code':'200','x-response-url':target,'x-response-ip':'93.184.216.34',
    }});
  }});
  assert.equal(new URL(request.url).pathname,'/content');
  assert.equal(new URL(request.url).search,'');
  assert.equal(request.options.headers.authorization,'Bearer secret');
  const body=JSON.parse(request.options.body);
  assert.equal(body.url,target);
  assert.equal(body.bestAttempt,true);
  assert.equal(body.waitForTimeout,1500);
  assert.deepEqual(body.rejectResourceTypes,['image','media','font']);
  assert(body.rejectRequestPattern.length>0);
  assert.equal(result.html,'<html>Contact sales@example.com</html>');
  assert.equal(result.finalUrl,target);
});

test('disabled configuration returns a stable error without making a request',async()=>{
  await assert.rejects(renderWithBrowserless(target,{endpoint:'',token:'',fetchImpl:()=>assert.fail('unexpected request')}),
    error=>error.code==='browserless_not_configured');
});

test('rejects rendered redirects to another host and private response IPs',async()=>{
  const mock=headers=>async()=>new Response('<html>private</html>',{status:200,headers});
  await assert.rejects(renderWithBrowserless(target,{endpoint:'http://utide-browser:3000',token:'secret',fetchImpl:mock({'x-response-url':'https://other.example/contact'})}),
    error=>error.code==='browserless_untrusted_result');
  await assert.rejects(renderWithBrowserless(target,{endpoint:'http://utide-browser:3000',token:'secret',fetchImpl:mock({'x-response-ip':'127.0.0.1'})}),
    error=>error.code==='browserless_untrusted_result');
});

test('refuses upstream HTTP errors and bodies above the size limit',async()=>{
  await assert.rejects(renderWithBrowserless(target,{endpoint:'http://utide-browser:3000',token:'secret',fetchImpl:async()=>new Response('unauthorized',{status:401})}),
    error=>error.code==='browserless_failed');
  await assert.rejects(renderWithBrowserless(target,{endpoint:'http://utide-browser:3000',token:'secret',fetchImpl:async()=>new Response('x'.repeat(2*1024*1024+1),{status:200})}),
    error=>error.code==='browserless_response_too_large');
});

test('static contact evidence avoids rendering; JS shell falls back and keeps source attribution',async()=>{
  let rendered=0;
  const staticFetch=async()=>new Response('<html><body>Email sales@utidebio.com</body></html>',{
    status:200,headers:{'content-type':'text/html'},
  });
  const first=await fetchPage(target,{staticFetch,render:async()=>{rendered++;throw Error('must not run');},browserlessEnabled:true});
  assert.equal(rendered,0);
  assert(first.contacts.some(c=>c.value==='sales@utidebio.com'));

  const jsShell=async()=>new Response('<html><script>__NEXT_DATA__</script><div id="root"></div></html>',{
    status:200,headers:{'content-type':'text/html'},
  });
  const dynamic=await fetchPage(target,{staticFetch:jsShell,browserlessEnabled:true,render:async url=>{
    rendered++;return {finalUrl:url,html:'<html><h1>Contact</h1><p>Email dynamic@utidebio.com</p><p>We manufacture peptide API products.</p></html>'};
  }});
  assert.equal(rendered,1);
  assert(dynamic.contacts.some(c=>c.value==='dynamic@utidebio.com'&&c.source===target));
  assert(dynamic.facts.some(f=>f.source===target));
  assert(!JSON.stringify(dynamic).includes('__NEXT_DATA__'));
});

test('missing Browserless config leaves static evidence usable',async()=>{
  const result=await fetchPage(target,{staticFetch:async()=>new Response('<html><p>We manufacture peptide API products.</p></html>',{
    status:200,headers:{'content-type':'text/html'},
  }),browserlessEnabled:false,render:()=>assert.fail('disabled fallback called')});
  assert.equal(result.success,true);
  assert.equal(result.facts[0].source,target);
});

test('a static 403 falls back once to the same verified page',async()=>{
  let targetUsed='';
  const result=await fetchPage(target,{browserlessEnabled:true,
    staticFetch:async()=>new Response('blocked',{status:403,headers:{'content-type':'text/html'}}),
    render:async url=>{targetUsed=url;return {finalUrl:url,html:'<p>Contact: global@utidebio.com</p>'};}});
  assert.equal(targetUsed,target);
  assert.equal(result.contacts[0].value,'global@utidebio.com');
  assert.equal(result.contacts[0].source,target);
});
