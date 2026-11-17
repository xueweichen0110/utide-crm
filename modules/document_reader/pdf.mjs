// Public clawpdf API, loaded only from an operator-controlled module directory.
import {pathToFileURL} from 'node:url';
import path from 'node:path';
import fs from 'node:fs/promises';
let raw='';for await(const chunk of process.stdin){raw+=chunk;if(raw.length>10000)throw Error('large_input');}
try{
 const input=JSON.parse(raw);
 // clawpdf 0.3.x is ESM-only and exports only an "import" condition, so a CommonJS require.resolve cannot see it.
 const packagePath=path.join(input.modules,'clawpdf','package.json');
 const pkg=JSON.parse(await fs.readFile(packagePath,'utf8'));
 const exported=pkg.exports?.['.']??pkg.exports;
 const entry=(typeof exported==='string'?exported:exported?.import??exported?.default??exported?.node)??pkg.module??pkg.main;
 if(!entry)throw Error('no_entry');
 const {createEngine}=await import(pathToFileURL(path.join(path.dirname(packagePath),entry)).href);
 const source=await fs.readFile(input.file);if(source.length>8*1024*1024)throw Error('large_file');
 const engine=await createEngine();const pdf=await engine.open(new Uint8Array(source));
 try{
  const blocks=[],warnings=['pdf_text_only_table_structure_not_verified'];let chars=0,needsOcr=false;
  for(let page=1;page<=Math.min(pdf.pageCount,100);page++){
   const text=pdf.page(page).text();if(!text.trim())needsOcr=true;
   for(let start=0;start<text.length;start+=4000){
    if(chars>=2_000_000)break;
    const part=text.slice(start,start+4000);chars+=part.length;
    blocks.push({id:`page:${page}:part:${start/4000+1}`,text:part,location:{page}});
   }
  }
  if(pdf.pageCount>100||chars>=2_000_000)warnings.push('content_limit');
  if(needsOcr)warnings.push('pages_without_text_need_ocr');
  console.log(JSON.stringify({engine:'clawpdf',blocks,warnings,needs_ocr:needsOcr,page_count:pdf.pageCount}));
 }finally{pdf.destroy();}
}catch{process.stdout.write(JSON.stringify({error:'native_pdf_unavailable'}));process.exitCode=1;}
