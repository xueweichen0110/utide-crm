"""Local evidence snapshots and bounded, auditable model inputs. No network."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()

FIELDS=('identity','industry','business_model','role','demand','procurement_adverse')

def build_snapshot(company, docs, raw):
    documents, aliases, evidence, fields = {}, {}, {}, {}
    for doc in docs:
        key='DOC-'+digest(doc.get('url','')+'\n'+doc['text'])[:24]
        if key not in documents:
            documents[key]=dict(url=doc.get('url',''),text=doc['text'],title=doc.get('title',''),
                content_sha256=digest(doc['text']),source_kind=doc.get('source_kind','unknown'),aliases=[])
        documents[key]['aliases'].append(doc['id']);aliases[doc['id']]=key
    def refs(items):
        result=[]
        for item in items if isinstance(items,list) else []:
            if not isinstance(item,dict):
                item={'doc_id':'','quote':str(item)}
            alias=item.get('doc_id','');quote=item.get('quote','');key=aliases.get(alias)
            doc=documents.get(key,{})
            start=doc.get('text','').find(quote) if isinstance(quote,str) and quote else -1
            eid='EV-'+digest(json.dumps([key,alias,quote],ensure_ascii=False))[:24]
            evidence[eid]=dict(document_id=key,source_alias=alias,url=doc.get('url',''),quote=quote,
                valid=start>=0,start=start,end=start+len(quote) if start>=0 else -1,
                source_kind=doc.get('source_kind','unknown'),content_sha256=doc.get('content_sha256'))
            result.append(eid)
        return result
    for name in FIELDS:
        item=raw.get(name,{})
        if not isinstance(item,dict):item={}
        value=item.get('state',item.get('value','未知'))
        ids=refs(item.get('evidence',[]))
        valid=bool(ids) and all(evidence[k]['valid'] for k in ids)
        fields[name]=dict(value=value if value in {'未知','unknown'} or valid else ('未知' if 'state' in item else 'unknown'),
            reported_value=value,evidence_ids=ids,basis='extracted_claim',citation_valid=valid)
    signals=[]
    for item in raw.get('uncovered_signals',[]):
        signals.append(dict(signal=item.get('signal',''),evidence_ids=refs(item.get('evidence',[])),status='待仲裁'))
    return dict(schema_version='icp-evidence-v1',company=company,created_at=datetime.now(timezone.utc).isoformat(),
        documents=documents,evidence=evidence,fields=fields,uncovered_signals=signals,
        cooperation_hypothesis=raw.get('cooperation_hypothesis',''),missing=raw.get('missing',''),
        raw_extraction=raw)

def changed_fields(previous,current):
    return [k for k in FIELDS if previous['fields'][k]['value']!=current['fields'][k]['value']]

def make_payload(snapshot, new_document_ids, budget_chars=12000):
    # Always retain cited field evidence; budget overflow must be explicit.
    pinned={k for f in snapshot['fields'].values() for k in f['evidence_ids'] if snapshot['evidence'][k]['valid']}
    snippets=[dict(id=k,quote=snapshot['evidence'][k]['quote'],url=snapshot['evidence'][k]['url'],
                   document_id=snapshot['evidence'][k]['document_id']) for k in sorted(pinned)]
    for signal in snapshot['uncovered_signals']:
        for k in signal['evidence_ids']:
            if k not in pinned and snapshot['evidence'][k]['valid']:
                snippets.append(dict(id=k,quote=snapshot['evidence'][k]['quote'],url=snapshot['evidence'][k]['url'],
                                     document_id=snapshot['evidence'][k]['document_id']));pinned.add(k)
    payload=dict(company=snapshot['company'],current_fields=snapshot['fields'],evidence=snippets,
                 uncovered_signals=snapshot['uncovered_signals'],new_passages=[],omitted=[])
    payload['invalid_evidence']=[dict(id=k,reason='原文或来源未通过校验，不能支持确认状态') for k,e in snapshot['evidence'].items() if not e['valid']]
    used=len(json.dumps(payload,ensure_ascii=False));candidates=[]
    constraint=re.compile(r'exclusiv|rolling out|select global markets|spin.out|proposed|not yet|subject to|独家|分拆|计划|尚未|限制',re.I)
    for key in new_document_ids:
        doc=snapshot['documents'][key];text=doc['text'];ranges=[(0,min(300,len(text)))]
        ranges += [(max(0,m.start()-250),min(len(text),m.end()+600)) for m in re.finditer(r'peptid|多肽|BPC|spin.out|supplier|procurement|technology transfer|采购|分拆',text,re.I)]
        merged=[]
        for start,end in sorted(ranges):
            if merged and start<=merged[-1][1]:merged[-1]=(merged[-1][0],max(end,merged[-1][1]))
            else:merged.append((start,end))
        # Constraint windows are discovered separately, not only around positive keywords.
        merged += [(max(0,m.start()-200),min(len(text),m.end()+450)) for m in constraint.finditer(text)]
        seen=set()
        for start,end in merged:
            for offset in range(start,end,720):
                stop=min(end,offset+900)
                if (offset,stop) in seen:continue
                seen.add((offset,stop));body=text[offset:stop]
                score=10 if constraint.search(body) else 2 if re.search(r'peptid|多肽|BPC',body,re.I) else 1
                candidates.append((score,dict(document_id=key,url=doc['url'],source_kind=doc['source_kind'],start=offset,end=stop,text=body)))
    selected=[]
    for score,item in sorted(candidates,key=lambda pair:-pair[0]):
        # Avoid paying twice for a fully covered overlapping block.
        if any(v['document_id']==item['document_id'] and v['start']<=item['start'] and v['end']>=item['end'] for v in selected):continue
        size=len(json.dumps(item,ensure_ascii=False))
        if used+size<=budget_chars:
            payload['new_passages'].append(item);selected.append(item);used+=size
        else:payload['omitted'].append(dict(document_id=item['document_id'],start=item['start'],end=item['end'],constraint_candidate=score==10,reason='输入预算，原文仍归档，可按缺口补读'))
    payload['requires_supplement']=any(v.get('constraint_candidate') for v in payload['omitted'])
    payload['budget_exceeded']=len(json.dumps(payload,ensure_ascii=False))>budget_chars
    return payload

