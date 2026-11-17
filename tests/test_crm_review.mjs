import test from 'node:test';import assert from 'node:assert/strict';
import {crmReviewAllows} from '../utide-crm-tools/crm-review.mjs';
test('only human confirmation of the exact stored preview permits a CRM write',()=>{
 const review={target:'ci.preview',questionId:'server-question'};
 assert.equal(crmReviewAllows(review,{question:{id:'server-question',state:'waiting'}},'ci.preview'),false);
 assert.equal(crmReviewAllows(review,{question:{id:'server-question',state:'answered',answer:'确认录入'}},'ci.other'),false);
 assert.equal(crmReviewAllows(review,{question:{id:'server-question',state:'answered',answer:'取消'}},'ci.preview'),false);
 assert.equal(crmReviewAllows(review,{question:{id:'server-question',state:'answered',answer:'确认录入'}},'ci.preview'),true);
 assert.equal(crmReviewAllows({...review,confirmed:true},{automatic:true},'ci.preview'),false);
});
test('CRM confirmation displays its complete bounded review instead of hiding it in context',async()=>{
 const {ConversationStore}=await import('../utide-crm-tools/conversation.mjs');
 const store=new ConversationStore();
 const text=store.format({question:{question:'确认录入？',context:'第一行公司\n第二行公司',options:['确认录入','取消'],crmReview:true}});
 assert.match(text,/第一行公司/);assert.match(text,/第二行公司/);
});
