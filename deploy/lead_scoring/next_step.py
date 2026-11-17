import copy

VERSION = 'next-step-20261117-r1'

def recommend(raw, documents, decision):
    """Evidence-linked advisory output; never grades or sends outreach."""
    index = {d['id']: d for d in documents}
    basis = []
    for field in ('identity','industry','business_model','peptide_raw_material','channel_operations','bulk_professional_supply','downstream_coverage','role','demand'):
        fact = raw.get(field, {})
        state = fact.get('state', fact.get('value'))
        if state in (None, '未知', 'unknown', '矛盾', '确认不符合'):
            continue
        for ref in fact.get('evidence', []):
            doc = index.get(ref.get('doc_id'), {})
            if isinstance(ref.get('quote'), str) and ref['quote'] and ref['quote'] in doc.get('text', ''):
                basis.append({'field': field, 'state': state, 'doc_id': ref['doc_id'],
                              'quote': ref['quote'], 'url': doc.get('url', ''),
                              'source_kind': doc.get('source_kind', 'unspecified')})
    role = decision.get('role', raw.get('role', {}).get('value', 'unknown'))
    # Use the guarded primary role; a role label never establishes a procurement need.
    if decision.get('validated_states', {}).get('identity') != '确认符合':
        role = 'unknown'
    roles = {
        '503a': ['Owner / PIC', 'Purchasing'],
        '503b': ['Supply Chain / Purchasing', 'Quality / Operations'],
        'pharma': ['Procurement / Strategic Sourcing', 'Technical / CMC'],
        'manufacturer': ['Business Development / Technical Partnerships', 'Sourcing'],
        'cdmo': ['Technical Partnerships / Project Management', 'Sourcing'],
    }
    target = roles.get(role, ['Sourcing / Supply Chain', 'Business Development（请求转接）'])
    hypothesis = '可能存在多肽原料供货合作；外采需求及准入条件尚待确认。'
    questions = ['是否采购多肽原料，涉及哪些品种及原料/制剂层级？', '是否接受新增或第二供应商，由谁负责准入？']
    if role in ('manufacturer', 'cdmo'):
        hypothesis = '可能存在专项供货或技术合作；自产不等于外采，也不等于排除合作。'
        questions = ['哪些具体肽项目或工艺环节考虑外部合作？', '外包边界、质量要求和负责职能是什么？']
    action = 'identify_contact'
    reason = '核对目标职能与可用联系入口，再验证需求；不视为已确认采购。'
    conditions = ['确认联系人职责、需求品种与适用质量/供应商准入要求后，再决定报价、送样或技术会议。']
    subgrade = decision.get('subgrade', decision.get('grade'))
    tasks = decision.get('review_tasks', [])
    if decision.get('validated_states', {}).get('identity') != '确认符合':
        action = 'verify_identity'; reason = '目标主体未确认：先核对公司名称、官网与法人/关联关系。'
        target = []; hypothesis = '主体核实前不归属候选公司的合作机会。'
        questions = ['目标公司对应哪个官网及经营主体？']; conditions = ['主体对应关系通过核实，再使用业务证据和寻找联系人。']
    elif subgrade == 'B2':
        action = 'supplement_evidence'; reason = '硬门槛证据不足或矛盾：按缺口定向补证。'
        questions = ['缺少或矛盾的行业、业务模式证据是什么？']; conditions = ['关键硬门槛得到有效证据并重新计算等级后，再确定开发动作。']
    elif decision.get('needs_arbitration') or subgrade == 'B3' or decision.get('quality_review_required'):
        action = 'review_evidence'; reason = '存在复核事项：先处理具体证据、合作限制或质量风险。'
        conditions = ['解决所列复核事项并确认适用合作路径后，再决定联系或报价。']
    elif subgrade == 'C':
        action = 'review_exclusion'; reason = '存在硬门槛反证：本轮不作为优先开发对象；如有新证据先复核。'
        target = []; conditions = ['出现有效的新事实并重新判定后，再安排开发。']
    return {'version': VERSION, 'basis': basis, 'cooperation_hypothesis': {'text': hypothesis, 'status': 'unconfirmed'},
            'verification_questions': questions, 'suggested_action': {'code': action, 'reason': reason, 'target_functions': target,
            'blocking_tasks': copy.deepcopy(tasks)}, 'progression_conditions': conditions,
            'advisory_only': True, 'automatic_contact': False, 'additional_model_calls': 0, 'additional_search_calls': 0}
