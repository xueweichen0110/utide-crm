import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeCRMPreview} from '../utide-crm-tools/intake-normalization.mjs';
test('known aliases normalize with visible notices; original input is unchanged',()=>{
 const source={customer:{company:'Acme',country:'US',website:'https://example.test'},contact:{name:'Ann',title:'COO',mobile:'123'}};
 const result=normalizeCRMPreview(source,false);
 assert.equal(result.params.contact.contact_name,'Ann');assert.equal(result.params.contact.position,'COO');
 assert.equal(result.params.contact.phone,'123');assert.equal(result.params.customer.customer_name,'Acme');
 assert.equal(result.params.customer.website,undefined);assert.ok(result.notes[0].some(note=>note.includes('title')&&note.includes('position')));
 assert.equal(source.contact.title,'COO');
});
test('different phone or title values cannot silently overwrite one another',()=>{
 assert.throws(()=>normalizeCRMPreview({contact:{phone:'123',mobile:'456'}},false),/冲突/);
 assert.throws(()=>normalizeCRMPreview({contact:{title:'COO',position:'CEO'}},false),/冲突/);
});
test('unknown fields remain available for strict backend rejection',()=>{
 const result=normalizeCRMPreview({items:[{contact:{unexpected:'X'}}]},true);
 assert.equal(result.params.items[0].contact.unexpected,'X');
});
