// Evaluation adapter: reuse bounded public fetch, at most three pages/company.
import fs from 'node:fs/promises';
import {fetchPage} from '../modules/iqs_search/fetch.mjs';
import {localProxyFetch} from './local_proxy_fetch.mjs';
const useLocalProxy=process.argv.includes('--local-proxy');
const root=new URL('../artifacts/',import.meta.url);
const read=async p=>JSON.parse(await fs.readFile(new URL(p,root),'utf8'));
const basic=await read('iqs-entity-30/results.json');
const advanced=await read('iqs-advanced-entity-30/results.json');
const dir=new URL(useLocalProxy?'entity-page-verification-local-proxy-30/':'entity-page-verification-30/',root);await fs.mkdir(dir,{recursive:true});
const dest=new URL('pages.json',dir);
let output={};try{output=JSON.parse(await fs.readFile(dest,'utf8'));}catch(e){if(e.code!=='ENOENT')throw e;}
function host(u){try{return new URL(u).hostname.replace(/^www\./,'');}catch{return '';}}
async function page(url){
  try{return {url,read_at:new Date().toISOString(),result:await fetchPage(url,{researchMode:true,browserlessEnabled:false,...(useLocalProxy?{staticFetch:localProxyFetch}:{})})};}
  catch(e){return {url,read_at:new Date().toISOString(),error:e.code||e.name};}
}
const queue=Object.keys(basic).filter(k=>!output[k]||output[k].pages.some(p=>p.error));
async function worker(){
 while(queue.length){
  const k=queue.shift();const source=['已匹配','非公司'].includes(basic[k].choice.status)?basic[k]:advanced[k];
  const website=source.choice.website||source.raw_choice?.website||'';
  const record={key:k,company:source.input.company,previous_status:source.choice.status,candidate:website,search_candidates:source.candidates,pages:[]};
  if(website&&source.choice.status!=='非公司'){
   const first=await page(website);record.pages.push(first);
   const links=(first.result?.links||[]).filter(x=>host(x.url)===host(website)&&/about|contact|location|关于|联系/i.test(x.url+' '+x.text));
   const unique=[...new Map(links.filter(x=>x.url!==website).map(x=>[x.url,x])).values()].slice(0,2);
   for(const link of unique)record.pages.push(await page(link.url));
  }
  output[k]=record;
  // Serialize snapshots after workers settle below; checkpoint each company independently.
  await fs.writeFile(new URL(k+'.json',dir),JSON.stringify(record,null,2));
  process.stdout.write(`read ${Object.keys(output).length}/30\n`);
 }
}
await Promise.all([worker(),worker(),worker()]);
await fs.writeFile(dest,JSON.stringify(output,null,2));
