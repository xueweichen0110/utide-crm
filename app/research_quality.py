"""OpenClaw-led evidence workflow; backend performs no model calls."""
import hashlib
import json
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field,field_validator


POLICY_VERSION='openclaw-quality-v1'


class Citation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source:str=Field(default='',max_length=2000)
    quote:str=Field(default='',max_length=1500)


class Identity(Citation):
    status:Literal['matched','ambiguous','unresolved']='unresolved'
    official_website:str=Field(default='',max_length=2000)


class Fact(Citation):
    text:str=Field(max_length=600)


class Contact(Citation):
    kind:Literal['email','phone']
    value:str=Field(max_length=255)


class Person(Citation):
    name:str=Field(min_length=2,max_length=150)
    role:str=Field(min_length=2,max_length=200)
    relevance:Literal['decision_maker','influencer']
    reason:str=Field(max_length=500)
    contacts:list[Contact]=Field(default_factory=list,max_length=4)


class Assessment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    identity:Identity=Field(default_factory=Identity)
    facts:list[Fact]=Field(default_factory=list,max_length=5)
    people:list[Person]=Field(default_factory=list,max_length=3)
    missing:list[str]=Field(default_factory=list,max_length=5)
    next_queries:list[str]=Field(default_factory=list,max_length=2)
    next_urls:list[str]=Field(default_factory=list,max_length=4)

    @field_validator('next_queries','next_urls','missing')
    @classmethod
    def bounded_text(cls,items):
        if any(len(item)>2000 for item in items):raise ValueError('调查计划字段过长')
        return items


def normalize(value):
    return ' '.join(str(value).split()).casefold()


def validated_evidence(value,documents,target):
    """Quotes must exist in this task's observed text. This is provenance, not truth validation."""
    observed={doc['url']:normalize(doc.get('text','')) for doc in documents}
    def sourced(item):
        return bool(item.source in observed and item.quote.strip() and normalize(item.quote) in observed[item.source])
    identity=value.identity.model_dump()
    if value.identity.status=='matched':
        from urllib.parse import urlsplit
        host=urlsplit(value.identity.official_website).hostname
        hosts={urlsplit(doc['url']).hostname for doc in documents}
        linked=host and (host in hosts or any(host in text for text in observed.values()))
        if not sourced(value.identity) or not linked:identity['status']='unresolved'
        provided=target.get('website')
        if provided and urlsplit(provided).hostname.removeprefix('www.')!=(host or '').removeprefix('www.'):
            identity['status']='ambiguous'
    matched=identity['status']=='matched'
    facts=[item.model_dump() for item in value.facts if matched and sourced(item)]
    people=[]
    for person in value.people if matched else []:
        quote=normalize(person.quote)
        if not sourced(person) or normalize(person.name) not in quote or normalize(person.role) not in quote:continue
        # Obvious negative evidence must override a model's relevance label.
        if re.search(r'\b(former|previously|ex-)\b|曾任|前任',quote):continue
        if re.search(r'原料|多肽|peptide|ingredient',target.get('business_purpose',''),re.I) and not target.get('target_roles'):
            if re.search(r'\bsales\b|marketing|销售|市场',person.role,re.I):continue
        contacts=[]
        for contact in person.contacts:
            text=normalize(contact.quote)
            if not sourced(contact) or normalize(contact.value) not in text or normalize(person.name) not in text:continue
            if contact.kind=='email':
                if not re.fullmatch(r'[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+',contact.value):continue
                if re.match(r'^(info|sales|support|contact|hello|customerservice)@',contact.value,re.I):continue
            elif not 7<=len(re.sub(r'\D','',contact.value))<=20:continue
            contacts.append(contact.model_dump())
        people.append(dict(person.model_dump(),contacts=contacts,verification='public_evidence_not_current_employment_verified'))
    channels=[contact for person in people for contact in person['contacts']]
    missing=[]
    if not matched:missing.append('company_identity')
    elif not facts:missing.append('company_background')
    if not people:missing.append('target_people')
    elif not channels:missing.append('direct_contact')
    missing.extend(str(item)[:200] for item in value.missing if str(item)[:200] not in missing)
    return {'company':target['company_name'],'identity':identity,'facts':facts,'people':people,
        'contacts':[dict(kind='person',value=p['name'],role=p['role'],source=p['source'],snippet=p['quote']) for p in people]
            +[dict(c,snippet=c['quote']) for c in channels],
        'verified':{'people':[p['name'] for p in people],
            'emails':list(dict.fromkeys(c['value'] for c in channels if c['kind']=='email')),
            'phones':list(dict.fromkeys(c['value'] for c in channels if c['kind']=='phone'))},
        'sources':list(dict.fromkeys([p['source'] for p in people]+[f['source'] for f in facts]
            +[c['source'] for c in channels]+([identity['source']] if matched else []))),
        'missing':missing[:8],'evidence_status':'relevant_people_found' if people else 'partial',
        'verification':'public_quotes_checked_not_deliverability_or_decision_authority_verified'}


def target_context(target):
    return {key:target.get(key,[] if key=='target_roles' else '') or ([] if key=='target_roles' else '')
        for key in ('company_name','website','business_purpose','target_roles','country')}


def load_state(target,checkpoint):
    target=target_context(target)
    key=hashlib.sha256(json.dumps([POLICY_VERSION,target],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if checkpoint.exists():
        state=json.loads(checkpoint.read_text(encoding='utf-8'))
        if state.get('key')!=key:raise ValueError('research_target_changed')
        return target,state
    return target,{'key':key,'round':0,'documents':[],'calls':[],'phase':'queued','cursor':0,
        'next_queries':[] if target['website'] else ['official website company background '+target['country']],
        'next_urls':[target['website']] if target['website'] else []}


def save_state(checkpoint,state):
    checkpoint.parent.mkdir(parents=True,exist_ok=True)
    temporary=checkpoint.with_suffix('.tmp')
    with temporary.open('w',encoding='utf-8') as out:json.dump(state,out,ensure_ascii=False)
    temporary.replace(checkpoint)


def packet(target,state,document_offset=0,document_limit=4):
    evidence=dict(state.get('evidence') or {'company':target['company_name'],'identity':{'status':'unresolved'},
        'people':[],'facts':[],'contacts':[],'sources':[],'missing':['company_identity','target_people']})
    warnings=sorted({c['render_status'] for c in state['calls'] if c.get('render_status') in
        ('not_configured','failed_or_budget_exhausted')})
    if warnings:evidence['warnings']=warnings
    if state['phase']=='awaiting_review':
        # Return the same bounded text against which the server will check the review.
        documents=state['documents'][document_offset:document_offset+document_limit]
        next_offset=document_offset+len(documents)
        evidence['review_packet']={'round':state['round'],'max_rounds':3,'documents':documents,
            'document_count':len(state['documents']),
            'next_document_offset':next_offset if next_offset<len(state['documents']) else None,
            'instruction':'OpenClaw核对主体、背景、目标人员与来源；用company_step提交assessment及必要的next_queries/next_urls。'}
    return {'success':True,'awaiting_review':state['phase']=='awaiting_review','queued':state['phase']=='queued',
        'evidence':evidence,'rounds':state['round'],'stop_reason':state.get('stop_reason',''),
        'searches':[c for c in state['calls'] if c['operation']=='quality_search'],
        'fetches':[c for c in state['calls'] if c['operation']=='quality_fetch']}


def review_documents(target,*,checkpoint,document_offset=0,document_limit=4):
    checkpoint=Path(checkpoint)
    if not checkpoint.exists():return None
    target,state=load_state(target,checkpoint)
    return packet(target,state,document_offset,document_limit)


def finish(target,state,checkpoint,reason):
    state.update(phase='finished',stop_reason=reason)
    result=packet(target,state)
    result['success']=result['evidence']['identity']['status']=='matched'
    if not result['success']:result['error']='company_identity_unresolved'
    state['result']=result
    save_state(checkpoint,state)
    return result


def research_stage(target,*,checkpoint,tool,authorize=lambda:None):
    """Execute ONE bounded stage. OpenClaw supplies subsequent plans; no backend model."""
    checkpoint=Path(checkpoint);target,state=load_state(target,checkpoint)
    authorize()
    if state.get('result'):return state['result']
    if state['phase']=='awaiting_review':return packet(target,state)
    if state['round']>=3:return finish(target,state,checkpoint,'round_limit')
    discovered={doc['url'] for doc in state['documents']}
    discovered.update(link['url'] for doc in state['documents'] for link in doc.get('links',[])
        if isinstance(link,dict) and link.get('url'))
    if target['website']:discovered.add(target['website'])
    anchor=state.get('evidence',{}).get('identity',{}).get('official_website','')
    operations=[('quality_search',{'query':' '.join(filter(None,[target['company_name'],anchor,target['country'],str(query)]))[:1000]})
        for query in state.get('next_queries',[])[:2]]
    operations.extend(('quality_fetch',{'url':url}) for url in state.get('next_urls',[])[:4] if url in discovered)
    for index,(operation,params) in enumerate(operations):
        if index<state.get('cursor',0):continue
        authorize()
        result=tool(operation,**params)
        state['calls'].append({'operation':operation,'success':bool(result.get('success')),
            **{k:result[k] for k in ('used','limit','reused','error','render_status') if k in result}})
        for doc in result.get('documents',[]):
            if not isinstance(doc,dict) or not isinstance(doc.get('text'),str) or not doc.get('url'):continue
            clean={'url':str(doc['url'])[:2000],'title':str(doc.get('title',''))[:200],
                'text':doc['text'][:12000],'links':doc.get('links',[])[:30]}
            previous=next((i for i,d in enumerate(state['documents']) if d['url']==clean['url']),None)
            if previous is not None:state['documents'][previous]=clean
            elif len(state['documents'])<24:state['documents'].append(clean)
        state['cursor']=index+1
        save_state(checkpoint,state)
    state.update(round=state['round']+1,phase='awaiting_review',cursor=0)
    save_state(checkpoint,state)
    return packet(target,state)


def review_research(target,*,checkpoint,round_number,assessment):
    """Validate OpenClaw findings and persist the next plan, with idempotent round tokens."""
    checkpoint=Path(checkpoint);target,state=load_state(target,checkpoint)
    value=Assessment.model_validate(assessment)
    submission=hashlib.sha256(json.dumps([round_number,value.model_dump()],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if state.get('last_submission')==submission:
        return state.get('result') or packet(target,state)
    if state['phase']!='awaiting_review' or state['round']!=round_number:raise ValueError('调查轮次已变化，请读取最新状态')
    state['evidence']=validated_evidence(value,state['documents'],target)
    state['last_submission']=submission
    if state['round']>=3:return finish(target,state,checkpoint,'round_limit')
    if not value.next_queries and not value.next_urls:
        reason='target_people_found' if state['evidence']['people'] else 'no_further_sources'
        return finish(target,state,checkpoint,reason)
    discovered={doc['url'] for doc in state['documents']}
    discovered.update(link['url'] for doc in state['documents'] for link in doc.get('links',[]) if isinstance(link,dict) and link.get('url'))
    urls=[url for url in value.next_urls if url in discovered]
    if not value.next_queries and not urls:return finish(target,state,checkpoint,'no_allowed_followups')
    state.update(phase='queued',next_queries=value.next_queries,next_urls=urls,cursor=0)
    save_state(checkpoint,state)
    return packet(target,state)
