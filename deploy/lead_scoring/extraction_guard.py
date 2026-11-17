"""Conservative field validation before deterministic grading, with an audit trail."""
import copy
VERSION='extraction-guard-20261117-r2-multirole'
REQUIRED=('identity','industry','business_model','role','demand','procurement_adverse','peptide_raw_material','channel_operations','downstream_coverage','quality_risk')
GUIDANCE='''\n字段补充约束：demand额外给basis枚举supplier_search/rfq/outsourcing_request/technology_transfer_request/current_project/existing_product/existing_supplier/quality_requirement/unknown。只有前四种且有明确原文才允许strong；其他不得以既有来源、产品或质量标准冒充新采购需求。
procurement_adverse额外给scope枚举company_wide/target_path/specific_product/specific_region/historical/unknown。局部、历史或范围不明的供应协议只保留附加事实，不能直接断言整个公司合作路径受限。
channel_operations额外给basis枚举importer/repackager/third_party_distribution/own_product_sales/shipping_only/unknown。只说出口、自有产品供货、能发货或制造规模不能独自证明进口/分装/第三方分销通路；制造与渠道可并存，需各自原文。
industry/business_model如确认不符合，额外给negative_basis=explicit_exclusion/other_business_only/no_information/unknown；只有明确排除证据可为explicit_exclusion，其他主业或未找到资料不能作为反证。
集团、候选主体或设施的能力在目标身份尚未确认时，只能作为线索，不确认到目标主体。引用逐字保留。'''

def apply_guard(raw,docs):
    if not isinstance(raw,dict) or any(not isinstance(raw.get(k),dict) for k in REQUIRED):raise ValueError('extraction_contract_incomplete')
    if not isinstance(raw.get('uncovered_signals'),list) or any(not isinstance(s,dict) or not isinstance(s.get('signal'),str) or not isinstance(s.get('evidence'),list) for s in raw['uncovered_signals']):raise ValueError('extraction_contract_invalid_signals')
    out=copy.deepcopy(raw);tasks=[];index={d['id']:d.get('text','') for d in docs}
    def change(field,key,value,reason):
        before=copy.deepcopy(out[field]);out[field][key]=value
        tasks.append(dict(type='field_review',field=field,reason=reason,before=before,after=copy.deepcopy(out[field])))
    for field in REQUIRED:
        f=out[field];key='value' if field in {'role','demand'} else 'state';v=f.get(key)
        allowed={'unknown','strong','weak'} if field=='demand' else None if field=='role' else {'确认符合','确认不符合','未知','矛盾'}
        if allowed is not None and v not in allowed:raise ValueError('extraction_contract_invalid_enum:'+field)
        if v in {'未知','unknown'}:continue
        refs=f.get('evidence',[])
        valid=isinstance(refs,list) and bool(refs) and all(isinstance(r,dict) and isinstance(r.get('quote'),str) and bool(r['quote']) and r['quote'] in index.get(r.get('doc_id'),'') for r in refs)
        if not valid:change(field,key,'unknown' if key=='value' else '未知','字段无有效逐字引用，保留原输出但判级输入置未知')
    for field in ('bulk_professional_supply','external_sourcing'):
        if field not in out:continue # frozen legacy fields are not auto-populated
        f=out[field]
        if not isinstance(f,dict) or f.get('state') not in {'确认符合','确认不符合','未知','矛盾'}:raise ValueError('extraction_contract_invalid_enum:'+field)
        refs=f.get('evidence',[])
        valid=isinstance(refs,list) and bool(refs) and all(isinstance(r,dict) and isinstance(r.get('quote'),str) and r['quote'] and r['quote'] in index.get(r.get('doc_id'),'') for r in refs)
        if f['state']!='未知' and (not valid or out['identity'].get('state')!='确认符合'):change(field,'state','未知','新事实须有逐字引用且归属已核实主体')
        if field=='bulk_professional_supply' and f.get('state')=='确认符合' and f.get('basis') not in {'bulk_api_supply','bulk_peptide_raw_material_supply'}:change(field,'state','未知','零售/成品/计划或缺业务层级不能支持专业原料批供')
        if out[field].get('state')=='矛盾':tasks.append(dict(type='business_arbitration',field=field,reason='新增合作事实矛盾，保留双方原文待核实'))
    if 'roles' in out:
        roles=out['roles']
        if not isinstance(roles,list):raise ValueError('extraction_contract_roles_must_be_list')
        for item in roles:
            if not isinstance(item,dict) or item.get('value') not in {'manufacturer','wholesaler','distributor','importer','repackager','pharma','503a','503b','cdmo','broker','hospital_research','unknown'} or item.get('state') not in {'确认符合','确认不符合','未知','矛盾'}:raise ValueError('extraction_contract_invalid_role_item')
            refs=item.get('evidence',[])
            if item['state']!='未知' and (out['identity'].get('state')!='确认符合' or not isinstance(refs,list) or not refs or not all(isinstance(r,dict) and isinstance(r.get('quote'),str) and r['quote'] and r['quote'] in index.get(r.get('doc_id'),'') for r in refs)):
                item['state']='未知';tasks.append(dict(type='field_review',field='roles',reason='角色缺有效引用或主体未确认'))
    if out['identity'].get('state')!='确认符合':
        for field in ('industry','business_model','peptide_raw_material','channel_operations','downstream_coverage','quality_risk','procurement_adverse'):
            if out[field].get('state') in {'确认符合','确认不符合'}:change(field,'state','未知','目标主体未确认，候选/集团事实不能直接归属目标')
        if out['role'].get('value')!='unknown':change('role','value','unknown','目标主体未确认，候选角色暂不参与先验')
        if out['demand'].get('value')!='unknown':change('demand','value','unknown','目标主体未确认，不归属采购需求')
    if out['demand'].get('value')=='strong' and out['demand'].get('basis') not in {'supplier_search','rfq','outsourcing_request','technology_transfer_request'}:
        change('demand','value','unknown','无明确当前寻源/RFQ/委托/TT事件类型，不能以现有来源或产品撑strong')
    if out['procurement_adverse'].get('state')=='确认符合' and out['procurement_adverse'].get('scope') not in {'company_wide','target_path'}:
        change('procurement_adverse','state','未知','采购限制范围局部/历史/未知，先核实适用路径，不扩大到整家公司')
    if out['channel_operations'].get('state')=='确认符合' and out['channel_operations'].get('basis') in {'own_product_sales','shipping_only'}:
        change('channel_operations','state','未知','仅自有产品销售/发货不能独自证明原料进口、分装或第三方分销通路')
    if out['channel_operations'].get('state')=='确认符合' and out['role'].get('value') in {'manufacturer','cdmo'} and out['channel_operations'].get('basis') not in {'importer','repackager','third_party_distribution'}:
        tasks.append(dict(type='channel_scope_review',field='channel_operations',reason='兼有制造职能，需核对渠道证据是否超出自有产品销售；不因制造身份排除合作'))
    for field in ('industry','business_model'):
        if out[field].get('state')=='确认不符合' and out[field].get('negative_basis')!='explicit_exclusion':
            change(field,'state','未知','没有明确硬反证类型，其他主业或信息缺失不判不符合')
    return out,tasks
