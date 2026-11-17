// Local bounded evaluator; preserve HTML separately from extracted research text.
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {fetchPage} from '../modules/iqs_search/fetch.mjs';
import {localProxyFetch} from './local_proxy_fetch.mjs';
const input=JSON.parse(await fs.readFile(process.argv[2],'utf8'));
const dir=process.argv[3];await fs.mkdir(dir,{recursive:true});
const pages=[];
for(const url of input.urls.slice(0,2)){
 try{
  const result=await fetchPage(url,{researchMode:true,browserlessEnabled:false,staticFetch:async value=>{
   const response=await localProxyFetch(value);
   await fs.writeFile(path.join(dir,crypto.createHash('sha256').update(String(value)).digest('hex')+'.html'),await response.clone().text());
   return response;
  }});
  pages.push({url,read_at:new Date().toISOString(),result});
 }catch(e){pages.push({url,error:e.code||e.name});}
}
await fs.writeFile(path.join(dir,'pages.json'),JSON.stringify(pages,null,2));
