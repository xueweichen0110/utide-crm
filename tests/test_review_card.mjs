import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewCard,reviewCardAnswer} from '../utide-crm-tools/review-card.mjs';
const question={id:'server-question',rowsHash:'a'.repeat(64),state:'waiting',cursor:0,deliveredCursor:0,cardNonce:'random',pages:['A','B'],cardPages:[{fields:[{keyname:'1',value:'Acme'}],group:'可直接录入'},{fields:[],group:'可直接录入'}],cardTitle:'2 家客户',cardSummary:'可直接录入 2',options:['下一页','取消']};
test('card actions bind question, fingerprint, page and server nonce',()=>{
 const card=reviewCard(question);
 assert.equal(card.card_type,'button_interaction');
 assert.ok(card.button_list.length<=6);
 const event={task_id:question.id,event_key:card.button_list[0].key};
 assert.equal(reviewCardAnswer(question,event),'下一页');
 assert.equal(reviewCardAnswer({...question,cursor:1},event),null);
 assert.equal(reviewCardAnswer({...question,rowsHash:'b'.repeat(64)},event),null);
 assert.equal(reviewCardAnswer({...question,cardNonce:'changed'},event),null);
 assert.equal(reviewCardAnswer({...question,state:'answered'},event),null);
 assert.equal(reviewCardAnswer(question,{...event,task_id:'other'}),null);
});

test('short decision labels retain canonical signed actions and no clipped row fields',()=>{
 const q={...question,options:['确认录入','没有联系人的也录','取消']};
 const card=reviewCard(q);
 assert.deepEqual(card.button_list.map(button=>button.text),['录入','都录','取消']);
 assert.equal(card.horizontal_content_list,undefined);
 assert.match(card.sub_title_text,/联系人待补充/);
 assert.equal(reviewCardAnswer(q,{task_id:q.id,event_key:card.button_list[1].key}),'没有联系人的也录');
});
