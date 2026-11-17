const aliases={customer:{company:'customer_name',company_name:'customer_name',country:'country_region'},
 contact:{name:'contact_name',title:'position',role:'position',mobile:'phone',whatsapp:'phone',tel:'phone',mail:'email'}};
const omitted=new Set(['website','rating','customer_relation']);
export function normalizeCRMPreview(params,batch){
 const notes=[];
 const normalize=(row,index)=>{
  const out={...row},messages=[];
  for(const [section,mapping] of Object.entries(aliases)){
   if(!row[section]||typeof row[section]!=='object'||Array.isArray(row[section]))continue;
   const fields={...row[section]};
   for(const [key,value] of Object.entries(row[section])){
    if(omitted.has(key)){delete fields[key];messages.push(`${section}.${key} 无对应录入字段，本次未保存该项`);continue;}
    const target=mapping[key];if(!target)continue;
    if(Object.hasOwn(fields,target)&&fields[target]!==value)throw Error(`${section}.${key} 与 ${target} 内容冲突，请明确保留哪个值`);
    fields[target]=value;delete fields[key];messages.push(`${section}.${key} 已按 ${target} 处理`);
   }
   out[section]=fields;
  }
  notes[index]=messages;return out;
 };
 return {params:batch?{...params,items:params.items.map(normalize)}:normalize(params,0),notes};
}
