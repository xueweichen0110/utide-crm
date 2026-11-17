import test from 'node:test';
import assert from 'node:assert/strict';
import {AttachmentOrder} from '../modules/wecom_entry/runtime/attachment-order.mjs';
const id={account:'default',agent:'crm',actor:'a',session:'s'};
test('text before file and file before text each run once',()=>{
 for(const order of ['text-first','file-first']){
  const state=new AttachmentOrder({now:()=>0});
  if(order==='file-first')state.receive({...id,event:'file',hasFile:true});
  assert.equal(state.receive({...id,event:'text',text:'总结一下这份资料'}).hold,true);
  if(order==='text-first')state.receive({...id,event:'file',hasFile:true});
  assert.equal(state.ready({...id,event:'file',file:{file_id:'trusted'}}).text,'总结一下这份资料');
  assert.equal(state.ready({...id,event:'file',file:{file_id:'trusted'}}).skip,true);
 }
});
test('cancellation and identity boundaries do not bind stale requests',()=>{
 const state=new AttachmentOrder({now:()=>0});
 state.receive({...id,event:'file',hasFile:true});state.receive({...id,event:'text',text:'总结这个PDF'});
 state.receive({...id,event:'cancel',text:'取消附件'});
 assert.equal(state.ready({...id,event:'file',file:{file_id:'f'}}).skip,true);
 state.receive({...id,event:'t2',text:'总结这份资料'});
 assert.equal(state.ready({...id,actor:'b',event:'f2',file:{file_id:'f'}}).text,undefined);
});
test('multiple files and expiry require clarification',()=>{
 let now=0;const state=new AttachmentOrder({now:()=>now,ttlMs:20});
 state.receive({...id,event:'f1',hasFile:true});state.receive({...id,event:'f2',hasFile:true});
 assert.match(state.receive({...id,event:'t',text:'总结这份资料'}).reply,/多个/);
 now=21;assert.equal(state.ready({...id,event:'f1',file:{file_id:'f'}}).skip,true);
});
test('ready file binds subsequent instruction; unrelated messages pass through',()=>{
 const state=new AttachmentOrder({now:()=>0});state.receive({...id,event:'file',hasFile:true});
 assert.equal(state.ready({...id,event:'file',file:{file_id:'trusted'}}).waiting,true);
 assert.deepEqual(state.receive({...id,event:'unrelated',text:'查看我的邮箱'}),{});
 const bound=state.receive({...id,event:'text',text:'总结这个PDF'});
 assert.equal(bound.bound.file_id,'trusted');assert.equal(bound.text,'总结这个PDF');
});
test('failure and timeout never execute old instructions',()=>{
 let time=0;const state=new AttachmentOrder({now:()=>time,ttlMs:10});
 state.receive({...id,event:'f1',hasFile:true});state.receive({...id,event:'t1',text:'总结这份资料'});
 assert.match(state.ready({...id,event:'f1',error:true}).reply,/失败/);
 state.receive({...id,event:'t2',text:'总结这份资料'});time=11;
 assert.equal(state.ready({...id,event:'late',file:{file_id:'old'}}).skip,true);
});
test('same-message caption, reset and account separation are conservative',()=>{
 const state=new AttachmentOrder({now:()=>0});
 state.receive({...id,event:'f',hasFile:true,text:'把这个PDF作为附件发给我指定的人'});
 assert.equal(state.ready({...id,event:'f',file:{file_id:'f'}}).text,'把这个PDF作为附件发给我指定的人');
 state.receive({...id,event:'f2',hasFile:true});state.receive({...id,event:'r',text:'/new'});
 assert.equal(state.ready({...id,event:'f2',file:{file_id:'f2'}}).skip,true);
 state.receive({...id,event:'t',text:'总结这份资料'});
 state.receive({...id,account:'production',event:'f3',hasFile:true});
 assert.equal(state.ready({...id,account:'production',event:'f3',file:{file_id:'f3'}}).waiting,true);
});
test('capacity refuses waiting requests without evicting another user',()=>{
 const state=new AttachmentOrder({now:()=>0,max:1});
 state.receive({...id,event:'t',text:'总结这份资料'});
 assert.match(state.receive({...id,actor:'b',event:'t',text:'总结这份资料'}).reply,/队列已满/);
 state.receive({...id,event:'f',hasFile:true});
 assert.equal(state.ready({...id,event:'f',file:{file_id:'f'}}).text,'总结这份资料');
});
test('explicit references do not silently attach a different pending upload',()=>{
 const state=new AttachmentOrder({now:()=>0});state.receive({...id,event:'f',hasFile:true});
 assert.deepEqual(state.receive({...id,event:'t',text:'总结这份资料',explicitReference:true}),{});
 assert.deepEqual(state.receive({...id,event:'t2',text:'总结这份资料 file_id:11111111-1111-4111-8111-111111111111'}),{});
 assert.equal(state.ready({...id,event:'f',file:{file_id:'new'}}).waiting,true);
});

test('a ready file binds an attachment instruction after 59 seconds',()=>{
 let now=0;
 const state=new AttachmentOrder({now:()=>now});
 const file={file_id:'trusted'};
 state.receive({...id,event:'file',hasFile:true});
 assert.equal(state.ready({...id,event:'file',file}).waiting,true);
 now=59000;
 assert.deepEqual(state.receive({...id,event:'bare',text:'只预览 SSG-005'}),{});
 assert.deepEqual(state.receive({...id,event:'text',text:'读取这份表格，只预览 SSG-005'}),{bound:file,text:'读取这份表格，只预览 SSG-005'});
});

test('an expired bare upload does not send a stale timeout on fresh input',()=>{
 let now=0;
 const notices=[];
 const state=new AttachmentOrder({now:()=>now});
 state.receive({...id,event:'old',hasFile:true,notify:text=>notices.push(text)});
 now=120001;
 state.receive({...id,event:'fresh',hasFile:true});
 assert.deepEqual(notices,[]);
 assert.equal(state.ready({...id,event:'fresh',file:{file_id:'fresh'}}).waiting,true);
});

test('instructions without a reference word are held while the upload is in flight',()=>{
 const state=new AttachmentOrder({now:()=>0});
 const request='先只生成测试草稿，不要发送。生成后把两封的收件人、主题、正文完整展示给我。';
 state.receive({...id,event:'upload',hasFile:true});
 const held=state.receive({...id,event:'text',text:request});
 assert.equal(held.hold,true);
 assert.match(held.reply,/正在等待本次附件接收/);
 const ready=state.ready({...id,event:'upload',file:{file_id:'xlsx-1',filename:'名单.xlsx'}});
 assert.equal(ready.text,request);
 assert.equal(state.ready({...id,event:'upload',file:{file_id:'xlsx-1'}}).skip,true);
});

test('quoting the single ready file reuses its file_id instead of importing again',()=>{
 const state=new AttachmentOrder({now:()=>0});
 const file={file_id:'xlsx-1',filename:'名单.xlsx'};
 state.receive({...id,event:'upload',hasFile:true});
 assert.equal(state.ready({...id,event:'upload',file}).waiting,true);
 const quoted=state.receive({...id,event:'quote',hasFile:true,explicitReference:true,text:'这个文件'});
 assert.equal(quoted.bound.file_id,'xlsx-1');
 assert.equal(state.ready({...id,event:'quote',file}).skip,true);
 assert.deepEqual(state.receive({...id,event:'again',text:'这个文件',explicitReference:true}),{});
});

test('a re-imported identical file merges into one candidate instead of ambiguity',()=>{
 const state=new AttachmentOrder({now:()=>0});
 const file={file_id:'same',filename:'名单.xlsx'};
 state.receive({...id,event:'first',hasFile:true});
 state.receive({...id,event:'second',hasFile:true});
 assert.equal(state.ready({...id,event:'first',file}).waiting,true);
 const result=state.ready({...id,event:'second',file});
 assert.equal(result.text,undefined);
 assert.equal(result.waiting,true);
 assert.deepEqual(state.receive({...id,event:'text',text:'按这份名单准备邮件草稿'}).bound.file_id,'same');
});

test('two distinct completed files require an explicit choice',()=>{
 const state=new AttachmentOrder({now:()=>0});
 state.receive({...id,event:'pdf',hasFile:true});
 assert.equal(state.ready({...id,event:'pdf',file:{file_id:'pdf-1',filename:'资料.pdf'}}).waiting,true);
 state.receive({...id,event:'xlsx',hasFile:true});
 assert.equal(state.ready({...id,event:'xlsx',file:{file_id:'xlsx-2',filename:'名单.xlsx'}}).skip,true);
 assert.match(state.receive({...id,event:'text',text:'按这份名单准备邮件'}).reply,/资料\.pdf/);
});


test('attachment sets sharing the first file remain separate candidates',()=>{
 const state=new AttachmentOrder({now:()=>0});
 for(const [event,second] of [['one','b'],['two','c']]){
  state.receive({...id,event,hasFile:true});
  state.ready({...id,event,file:{file_id:'a',filename:event,files:[{file_id:'a'},{file_id:second}]}});
 }
 assert.equal([...state.rows.values()][0].files.size,2);
});
test('same complete attachment set is deduplicated regardless of order',()=>{
 const state=new AttachmentOrder({now:()=>0});
 for(const [event,ids] of [['one',['a','b']],['two',['b','a']]]){
  state.receive({...id,event,hasFile:true});
  state.ready({...id,event,file:{file_id:ids[0],files:ids.map(file_id=>({file_id}))}});
 }
 assert.equal([...state.rows.values()][0].files.size,1);
});

test('ordinary draft editing without an upload does not wait for an attachment',()=>{
 const state=new AttachmentOrder({now:()=>0});
 assert.deepEqual(state.receive({...id,event:'draft-edit',text:'读取守卫验收草稿，修改正文并保留人工修改标记 A1'}),{});
 assert.equal(state.rows.size,0);
});
