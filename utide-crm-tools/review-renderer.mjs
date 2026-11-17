// Business adapters provide structured content; this renderer owns the layout.
const clean=value=>String(value??'').replace(/\s+/gu,' ').trim();
const joined=values=>values.map(clean).filter(Boolean).join(' · ');
export function renderReviewText(document){
 const blocks=[clean(document.title),clean(document.summary)].filter(Boolean);
 for(const group of document.groups??[]){
  if(!group.rows?.length)continue;
  if(group.title)blocks.push(`【${clean(group.title)}（${group.rows.length}）】`);
  for(const row of group.rows){
   blocks.push([`${row.number?row.number+'. ':''}${clean(row.title)}${row.status?' · '+clean(row.status):''}`,
    ...(row.fields??[]).filter(field=>clean(field.value)).map(field=>`  ${field.label?clean(field.label)+'：':''}${clean(field.value)}`),
    ...(row.notes??[]).filter(clean).map(note=>'  '+clean(note))].join('\n'));
  }
 }
 return blocks.join('\n\n');
}
export function crmReviewDocument(items){
 const labels={ok:'可直接录入',confirmable:'联系人待补充，需明确同意',fixable:'暂未录入，请查看原因',duplicate:'疑似重复，请查询已有客户'};
 const groups=Object.entries(labels).map(([state,title])=>({state,title,rows:[]}));
 for(const [index,item] of items.entries()){
  const preview=item.preview??{},customer=preview.customer??{},contact=preview.contact??{};
  const state=item.review_state in labels?item.review_state:item.result?'fixable':'ok';
  const fields=[{value:joined([customer.customer_type,customer.country_region,customer.source,customer.status])},
   {label:'联系人',value:joined([contact.contact_name,contact.position,contact.department]) || (state==='confirmable'?'待补充':'')},
   {label:'联系方式',value:joined([contact.email,contact.phone])}];
  if(preview.previous_owner)fields.push({label:'原负责销售',value:preview.previous_owner});
  if(preview.destination_label)fields.push({label:'建议去向',value:preview.destination_label});
  if(preview.destination_reason)fields.push({label:'处理说明',value:preview.destination_reason});
  if(preview.owner_display_name)fields.push({label:'拟负责人',value:preview.owner_display_name});
  if(typeof preview.customer_code==='string' && preview.customer_code.trim())fields.unshift({label:'客户编号',value:preview.customer_code.trim()});
  else if(preview.customer_id)fields.unshift({label:'客户内部 ID',value:preview.customer_id});
  const notes=[];
  if(preview.record_update_diff){
   const diff=preview.record_update_diff;
   const labels={customer_name:'客户名称',customer_type:'客户类型',country_region:'国家/地区',source:'来源',status:'状态',state:'省/州',city:'城市',customer_rating:'客户评级',purchase_frequency:'采购频率',contact_name:'联系人姓名',position:'职位',department:'部门',email:'邮箱',phone:'电话',whatsapp:'WhatsApp',linkedin_url:'LinkedIn',preferred_contact_channel:'首选沟通渠道',product_name:'产品/项目',stage:'阶段',decision_maker:'决策人',customer_need:'客户需求',core_concern:'核心顾虑',next_action:'下一步动作',expected_close_cycle:'预计成交周期',customer_supply_chain_role:'供应链角色',purchase_source:'采购来源',purchase_specifications:'采购规格',unit:'单位',core_quality_kpi:'质量指标',notes:'备注',expected_purchase_qty_g:'预计采购量（克）',expected_quantity_g:'预计数量（克）',first_order_date:'首次订单日期',next_followup_date:'下次跟进日期'};
   fields.push({label:'更新原记录',value:({'customer':'客户','contact':'联系人','opportunity':'商机'})[diff.kind]+' '+diff.id});
   for(const [key,value] of Object.entries(diff.after??{})){
    const label=labels[key]??key;
    fields.push({label:label+'（原值）',value:clean(diff.before?.[key])||'空'});
    fields.push({label:label+'（更新后）',value:clean(value)||'空'});
   }
  }
  if(preview.activity_update_diff){
   const diff=preview.activity_update_diff;
   fields.push({label:'更新原活动',value:diff.id});
   for(const [key,label] of [['activity_date','活动日期'],['activity_type','活动类型'],['channel','渠道'],['raw_text','活动原文'],['ai_summary','沟通摘要'],['customer_request','客户需求'],['product_name','产品'],['subject','主题'],['is_effective','有效互动'],['next_action','下一步动作'],['next_followup_date','下次跟进日期'],['notes','备注']]){
    if(!Object.hasOwn(diff.after??{},key))continue;
    const before=diff.before?.[key],after=diff.after?.[key];
    fields.push({label,value:clean(before)||'空'});
    fields.push({label:label+'（更新后）',value:clean(after)||'空'});
   }
  }
  if(preview.history_note)notes.push(preview.history_note);
  if(Array.isArray(preview.identity_review_notes))notes.push(...preview.identity_review_notes);
  if(Array.isArray(preview.normalization_notes))notes.push(...preview.normalization_notes);
  if(preview.activity)notes.push('同时录入销售活动');
  if(preview.opportunity)notes.push('同时录入商机'+(preview.opportunity.product_name?'：'+clean(preview.opportunity.product_name):''));
  if(preview.similar_customers?.items?.length){
   for(const candidate of preview.similar_customers?.items??[]){
    const name=clean(candidate.company_name);
    if(!name)continue;
    const score=candidate.similarity_score;
    if(Number.isFinite(score)&&score<0.50)continue;
    notes.push((Number.isFinite(score)&&score<0.50?'名称相似（仅提示）：':'相近候选：')+name+(Number.isFinite(score)?' · 名称相似度 '+(score*100).toFixed(1)+'%':''));
   }
   if(preview.similar_customers?.truncated)notes.push('这里只显示部分候选，请使用主体核实查看。');
  }
  for(const hint of preview.similar_customers?.screening_hints??[]){
   const name=clean(hint.company_name);
   if(name&&Number.isFinite(hint.similarity_score)&&hint.similarity_score>=0.50){
    notes.push('筛选线索名称相似：'+name+' · '+(hint.similarity_score*100).toFixed(1)+'%（供核实）');
   }
  }
  if(item.result?.message)notes.push(item.result.message);
  if(state==='confirmable' && item.result?.status==='pg_saved')notes.push('客户已保存，联系人待补充');
  groups.find(group=>group.state===state).rows.push({number:item.row??index+1,
   title:customer.customer_name??preview.customer_name??(preview.customer_id?'已有客户':'（无公司名）'),status:labels[state],fields,notes});
 }
 return {title:`本次共 ${items.length} 行`,summary:groups.map(group=>`${group.title} ${group.rows.length}`).join(' · '),groups};
}

// Keep each row together when possible. Long rows continue on numbered pages.
export function reviewCardPages(document){
 const limit=960,pages=[];
 const ordered=document.groups?.some(group=>group.state==='ok');
 const groups=ordered?[...document.groups.filter(group=>group.state!=='ok'),...document.groups.filter(group=>group.state==='ok')]:document.groups;
 let normal=false;
 let blocks=[];
 const flush=()=>{
  if(!blocks.length)return;
  const text=blocks.join('\n\n');
  pages.push({text,quote:text,fields:[],normal});
  blocks=[];
 };
 for(const group of groups??[]){
  if(ordered){flush();normal=group.state==='ok';}
  for(const row of group.rows??[]){
   const text=renderReviewText({groups:[{rows:[row]}]});
   if(Buffer.byteLength(text,'utf8')<=limit){
    if(blocks.length===3||Buffer.byteLength([...blocks,text].join('\n\n'),'utf8')>limit)flush();
    blocks.push(text);
    if(ordered && document.groups.flatMap(group=>group.rows).length<=20)flush();
    continue;
   }
   flush();
   let part='';
   for(const character of text){
    if(Buffer.byteLength(part+character,'utf8')>limit){
     blocks.push(part);flush();
     part='第 '+(row.number??'')+' 行（续）\n';
    }
    part+=character;
   }
   blocks.push(part);flush();
  }
 }
 flush();
 return pages.length && pages.length<=20?pages:null;
}
