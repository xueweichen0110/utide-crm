import {test} from 'node:test';
import assert from 'node:assert/strict';
import {compactResults} from './search.mjs';
import {extractEvidence, mergeEvidence} from './evidence.mjs';

test('general company facts are retained without pharmaceutical-only keywords',()=>{
 const evidence=extractEvidence({url:'https://example.com',mainText:'Example provides logistics and retail technology services worldwide. Privacy policy for our technology website.'});
 assert.ok(evidence.facts.some(item=>item.snippet.includes('logistics')));
 assert.ok(!evidence.facts.some(item=>item.snippet.includes('Privacy policy')));
});

test('caps, deduplicates, labels incomplete evidence and excludes raw provider fields',()=>{
  const item={link:'https://example.com/a',rerankScore:.9,title:'T',mainText:'x'.repeat(100000),secret:'NEVER'};
  const result=compactResults({pageItems:[item,item,...Array.from({length:10},(_,i)=>({...item,link:`https://example.com/${i}`}))]});
  assert.equal(result.data.web.length,4);
  assert.equal(result.data.web[0].description.length,800);
  assert(result.data.web[0].description_truncated);
  assert(!JSON.stringify(result).includes('NEVER'));
  assert(JSON.stringify(result).length<13000);
});

test('invalid payload, low scores and unsafe links do not become evidence',()=>{
  assert.equal(compactResults(null).data.web.length,0);
  assert.equal(compactResults({pageItems:[{link:'file:///a',rerankScore:1},{link:'https://a',rerankScore:.5}]}).success,false);
});

test('keeps exact overseas company matches without rerank scores and uses snippet when mainText is absent',()=>{
  const result=compactResults({pageItems:[
    {link:'https://ekofarmplus.ru/',title:'Главная',snippet:'EcoPharmPlus is a Russian pharmaceutical company founded in 2011.'},
    {link:'https://unrelated.cn/',title:'国内农化公司',snippet:'EcoPhage is an agricultural pesticide company.',rerankScore:.99},
  ]},'EcoPharmPlus');
  assert.equal(result.data.web.length,1);
  assert.equal(result.data.web[0].url,'https://ekofarmplus.ru/');
  assert.equal(result.data.web[0].score,null);
  assert.equal(result.data.web[0].match_status,'exact');
  assert.equal(result.evidence.facts.length>0,true);
});

test('contact details late in a long page are kept as sourced evidence, not truncated away',()=>{
  const tail='长页公司专注于多肽原料研发与生产。' + 'x'.repeat(5000)
    + ' Contact: sales@longpage.example 电话 +86 21 5888 0000 联系人 John Smith（Sales Manager）。';
  const result=compactResults({pageItems:[{link:'https://longpage.example/contact',rerankScore:.9,
    title:'Contact',mainText:tail}]},'长页公司');
  const merged=result.evidence;
  assert.equal(merged.company,'长页公司');
  assert.deepEqual(merged.verified.emails,['sales@longpage.example']);
  assert.ok(merged.verified.phones.some(p=>p.includes('5888')));
  assert.ok(merged.verified.people.some(p=>p.includes('John Smith')));
  // The 800-char description alone would have lost all of it; evidence must survive.
  assert.ok(!result.data.web[0].description.includes('sales@longpage.example'));
  assert.ok(merged.contacts.every(c=>c.source==='https://longpage.example/contact'));
  assert.ok(merged.facts.some(f=>/多肽/.test(f.snippet)&&f.source==='https://longpage.example/contact'));
  assert.equal(merged.evidence_status,'contact_found');
});

test('missing contacts are reported as gaps and never invented',()=>{
  const result=compactResults({pageItems:[{link:'https://a.example',rerankScore:.9,title:'About',
    mainText:'无联系方式公司 is a peptide manufacturer focused on cosmetic ingredients and OEM supply.'}]},'无联系方式公司');
  assert.equal(result.evidence.evidence_status,'partial');
  assert.deepEqual(result.evidence.verified.emails,[]);
  assert.deepEqual(result.evidence.missing,['email','phone']);
});

test('evidence from different sources keeps separate sources and is deduplicated',()=>{
  const a=extractEvidence({url:'https://a.example',mainText:'mail: info@a.example'});
  const b=extractEvidence({url:'https://b.example',mainText:'mail: info@a.example and sales@b.example'});
  const merged=mergeEvidence([a,b],'一家公司');
  assert.equal(merged.verified.emails.length,2);
  assert.deepEqual([...new Set(merged.contacts.map(c=>c.source))].sort(),['https://a.example','https://b.example']);
  assert.equal(merged.contacts.filter(c=>c.value==='info@a.example').length,1);
});
