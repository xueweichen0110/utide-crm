import test from 'node:test';
import assert from 'node:assert/strict';
import {crmReviewDocument,renderReviewText} from '../utide-crm-tools/review-renderer.mjs';

test('CRM review includes valid and invalid rows grouped with decision fields',()=>{
 const rows=[
  {row:1,preview:{customer:{customer_name:'Acme',country_region:'US',customer_type:'CDMO',source:'展会'},contact:{contact_name:'Ann',position:'COO',email:'ann@example.com',phone:'123'}}},
  {row:2,review_state:'fixable',preview:{customer:{customer_name:'Other'}},result:{status:'needs_review',message:'title 请改成 position'}}
 ];
 const text=renderReviewText(crmReviewDocument(rows));
 for(const value of ['Acme','US','CDMO','展会','Ann','COO','ann@example.com','123','Other','title 请改成 position'])assert.ok(text.includes(value),value);
 assert.ok(text.indexOf('可直接录入 1')<text.indexOf('Acme'));
 assert.ok(text.indexOf('Acme')<text.indexOf('Other'));
 assert.ok(!text.includes('customer_name'));
});
test('review exposes existing customer id and preserves subordinate object intentions',()=>{
 const text=renderReviewText(crmReviewDocument([{row:1,preview:{customer_id:42,contact:{contact_name:'Ann'},activity:{raw_text:'met at show'},opportunity:{product_name:'Peptide'}}}]));
 for(const value of ['42','Ann','销售活动','商机'])assert.ok(text.includes(value),value);
});
test('generic renderer supports other structured business lists without exposing unknown fields',()=>{
 const text=renderReviewText({title:'处理结果',summary:'已完成',groups:[{title:'客户',rows:[{number:1,title:'Acme',status:'已保存',fields:[{label:'客户编号',value:42}],private_token:'secret'}]}]});
 assert.match(text,/客户编号：42/);assert.ok(!text.includes('secret'));
});

test('twenty normal-size rows fit bounded card pages without losing details',async()=>{
 const {reviewCardPages}=await import('../utide-crm-tools/review-renderer.mjs');
 const items=Array.from({length:20},(_,i)=>({row:i+1,review_state:i<12?'ok':i<17?'confirmable':'fixable',preview:{customer:{customer_name:'Company '+(i+1),country_region:'US'},contact:i<12?{contact_name:'Buyer '+i,email:'buyer'+i+'@example.test'}:undefined},result:i>=17?{message:'联系人姓名缺失'}:null}));
 const pages=reviewCardPages(crmReviewDocument(items));
 assert.ok(pages.length>=7 && pages.length<=20);
 assert.ok(pages.every(page=>Buffer.byteLength(page.quote,'utf8')<=960));
 const all=pages.map(page=>JSON.stringify([page.fields,page.quote])).join('\n');
 for(let index=1;index<=20;index++)assert.ok(all.includes('Company '+index));
});

test('long rows continue across card pages without dropping the final reason',async()=>{
 const {reviewCardPages}=await import('../utide-crm-tools/review-renderer.mjs');
 const pages=reviewCardPages(crmReviewDocument([{row:7,review_state:'duplicate',
  preview:{customer:{customer_name:'示例公司'},contact:{contact_name:'示例联系人'}},
  result:{message:'核实依据'.repeat(150)+'请按公司名查询已有客户'}}]));
 assert.ok(pages.length>1);
 assert.match(pages[0].text,/示例公司[\s\S]*示例联系人/);
 assert.match(pages.at(-1).text,/^第 7 行（续）/);
 assert.match(pages.map(page=>page.text.replace(/^第 7 行（续）\n/u,'')).join(''),/请按公司名查询已有客户/);
 assert.ok(pages.every(page=>Buffer.byteLength(page.text,'utf8')<=960));
});

test('generic update preview labels original and new values without hiding zero',()=>{
 const text=renderReviewText(crmReviewDocument([{preview:{customer_id:197,record_update_diff:{kind:'customer',id:197,before:{expected_purchase_qty_g:5,next_followup_date:null},after:{expected_purchase_qty_g:0,next_followup_date:'2026-11-03'}}}}]));
 assert.match(text,/预计采购量（克）（原值）：5/);
 assert.match(text,/预计采购量（克）（更新后）：0/);
 assert.match(text,/下次跟进日期（更新后）：2026-11-03/);
});
