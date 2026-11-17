"""Validate separately reviewed repairs before replacing failed batch checkpoints."""
import hashlib,json
from .icp_context import evaluate

def reviewed_record(candidate,sample,input_path,old_failure):
    if candidate.get('review_status')!='provisionally_usable':raise ValueError('repair_not_reviewed')
    payload=json.loads(input_path.read_text(encoding='utf-8'))
    if candidate.get('source_input_sha256')!=hashlib.sha256(input_path.read_bytes()).hexdigest():raise ValueError('input_changed')
    if candidate.get('company')!=sample['company'] or payload.get('company')!=sample['company']:raise ValueError('company_mismatch')
    if candidate.get('documents')!=payload.get('documents'):raise ValueError('documents_changed')
    raw=candidate['raw']
    required=('identity','industry','business_model','role','demand','procurement_adverse','peptide_raw_material','channel_operations','downstream_coverage','quality_risk')
    if any(not isinstance(raw.get(k),dict) for k in required):raise ValueError('incomplete_contract')
    decision=evaluate(raw,payload['documents'],candidate.get('contexts',[]))
    if decision['invalid_fields']:raise ValueError('invalid_field_citations')
    if decision['grade']=='C':raise ValueError('negative_requires_separate_review')
    return dict(company=sample['company'],sample=sample,status='completed',raw=raw,documents=payload['documents'],decision=decision,
      original_failure=old_failure,repair_request=candidate.get('request'),repair_review=candidate.get('review_note',candidate.get('semantic_review','')),
      repair_source_input_sha256=candidate['source_input_sha256'],observed_tokens=(candidate.get('usage') or {}).get('total_tokens',0),
      elapsed_seconds=candidate.get('elapsed_seconds'),trace=[dict(step='reviewed_cached_repair',scope='复用冻结输入，无新增搜索/读页')])
