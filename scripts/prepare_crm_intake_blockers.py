"""Prepare a narrow fix from the r9 files matching reported production MD5s."""
import hashlib,json
from pathlib import Path
from scripts.build_mail_html_browserless_release import archive_files
ROOT=Path(__file__).resolve().parents[1]
EXPECTED={'app/leads/store.py':'719edc8d72524a046d7d18d0cd4aba7c','app/crm/operations.py':'e6723e28b3a318a9c554204a65543c8a','app/crm/batch.py':'c87765a903467f2e780672ea7523eb11'}

def once(source,old,new):
    if source.count(old)!=1:raise ValueError('Production baseline anchor mismatch')
    return source.replace(old,new,1)

def payload():
    baseline=archive_files(ROOT/'outputs/utide-unified-20261031-r9.tar.gz')
    original={name:baseline[name].replace(b'\r\n',b'\n') for name in EXPECTED}
    for name,data in original.items():
        if hashlib.md5(data).hexdigest()!=EXPECTED[name]:raise ValueError('Reported production MD5 mismatch: '+name)
    operations=original['app/crm/operations.py'].decode()
    operations=once(operations,'def snapshot(cur,p,payload):','def snapshot(cur,p,payload,diagnostics=None):')
    operations=once(operations,"existing=guard_customer_intake(cur,p,payload.customer.customer_name,payload.contact.email if payload.contact else '')","existing=guard_customer_intake(cur,p,payload.customer.customer_name,payload.contact.email if payload.contact else '',diagnostics=diagnostics)")
    operations=once(operations,'            version=snapshot(cur,p,payload)','            diagnostics={}\n            version=snapshot(cur,p,payload,diagnostics=diagnostics)')
    operations=once(operations,"        return dict(type='confirmation',confirmation_token=token,preview=payload.model_dump(mode='json',exclude_none=True),message=", "        preview=payload.model_dump(mode='json',exclude_none=True)\n        if diagnostics.get('history_note'):preview['history_note']=diagnostics['history_note']\n        return dict(type='confirmation',confirmation_token=token,preview=preview,message=")
    operations=once(operations,"raise ValueError('不支持的业务字段')","raise ValueError('不支持的业务字段：'+key+'.'+', '.join(sorted(set(fields)-set(model.model_fields)))+'；允许：'+', '.join(model.model_fields))")
    batch=original['app/crm/batch.py'].decode()
    batch=once(batch,'            except (ValueError,HTTPException):\n                if payload is not None:', '            except (ValueError,HTTPException) as error:\n                if payload is not None:')
    batch=once(batch,"message='本行字段、归属或重复需要核对；未写入'","message=f'第 {index+1} 行：{preview_error(error)}；未写入'")
    helper='''\n\ndef preview_error(error):
    from app.leads.store import IntakeConflictError
    from pydantic import ValidationError
    if isinstance(error,IntakeConflictError):return str(error)[:120]
    if isinstance(error,ValidationError):
        errors=error.errors(include_input=False,include_url=False)
        errors.sort(key=lambda item:(item['type']!='missing',str(item['loc'])))
        first=errors[0]
        field='.'.join(map(str,first['loc']))
        message=('缺少必填字段 '+field) if first['type']=='missing' else (field+'：' if field else '')+first['msg']
        return message[:120]
    if isinstance(error,HTTPException):return '当前账号无权录入，或关联对象不可用；请核对CRM权限和客户编号'
    if str(error)=='已有客户，请明确选择已有客户编号重新预览':return '已有匹配客户，请使用已有客户编号补充资料，不要重复建客户'
    return '关联资料发生变化或存在冲突，请核对原客户或线索后重新预览'
'''
    batch=once(batch,'\nclass BatchPreview(BaseModel):',helper+'\nclass BatchPreview(BaseModel):')
    contents={'app/leads/store.py':(ROOT/'app/leads/store.py').read_bytes().replace(b'\r\n',b'\n'),'app/crm/operations.py':operations.encode(),'app/crm/batch.py':batch.encode()}
    manifest={}
    for name,data in contents.items():
        compile(data,name,'exec')
        manifest[name]={'before_md5':EXPECTED[name],'before_sha256':hashlib.sha256(original[name]).hexdigest(),'after_sha256':hashlib.sha256(data).hexdigest()}
    return contents,manifest

if __name__=='__main__':
    contents,manifest=payload();out=ROOT/'outputs/crm-intake-blockers-20261103-candidate'
    for name,data in contents.items():
        dest=out/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
    (out/'MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps({'output':str(out),'files':manifest},indent=2))
