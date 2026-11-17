import fs from 'node:fs';
import path from 'node:path';
import {createHash,createHmac,timingSafeEqual} from 'node:crypto';
const file=(dir,who)=>path.join(dir,'crm-review',createHash('sha256').update(JSON.stringify([who.actor,who.session,who.account,who.agent])).digest('hex')+'.json');
const sign=(key,body)=>createHmac('sha256',key).update('utide-crm-review-v1\n'+JSON.stringify(body)).digest('hex');
export function saveCRMReview(dir,who,key,body){
 const target=file(dir,who);fs.mkdirSync(path.dirname(target),{recursive:true,mode:0o700});
 const temp=target+'.'+process.pid+'.tmp';fs.writeFileSync(temp,JSON.stringify({body,signature:sign(key,body)}),{mode:0o600});fs.renameSync(temp,target);
}
export function readCRMReview(dir,who,key){
 try{const record=JSON.parse(fs.readFileSync(file(dir,who),'utf8'));const a=Buffer.from(record.signature||''),b=Buffer.from(sign(key,record.body));
  if(a.length!==b.length||!timingSafeEqual(a,b)||record.body.expires<=Date.now())return null;
  return record.body;
 }catch{return null;}
}
export function crmReviewAllows(review,active,target){
 if(!review || review.target!==target || active?.automatic || active?.question?.id!==review.questionId || active.question.kind==='missing' || (review.task && active.task!==review.task))return false;
 // The approved range must be the exact range the user was shown.
 if(review.rowsHash && review.rowsHash!==active.question?.rowsHash)return false;
 if(review.pageCount && (active.question?.cursor|0)<review.pageCount-1)return false;
 if(review.pageCount && Array.isArray(active.question.pages) && (active.question.deliveredCursor??-1)<review.pageCount-1)return false;
 return (review.allowedAnswers??['确认录入']).includes(active.question.answer)
  && (active.question.state==='answered' || (review.confirmed===true && active.question.state==='completed'));
}
