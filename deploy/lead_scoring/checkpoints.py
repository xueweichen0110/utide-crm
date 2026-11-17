"""Atomic local checkpoints and consistent technical/business status labels."""
import json,os,uuid,time

def write_json(path,value):
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temporary.open('w',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
    for attempt in range(5):
        try:
            temporary.replace(path)
            break
        except PermissionError:
            if attempt==4:raise
            time.sleep(0.1*(attempt+1))

def status_label(record):
    if record.get('status')!='completed':return '技术异常，未评级'
    tasks=record.get('decision',{}).get('review_tasks',[])
    if any(t.get('type')=='entity_verification' for t in tasks):return '已评级，主体待核'
    if any(t.get('type')=='evidence_repair' for t in tasks):return '已评级，证据待核'
    return '已评级，业务/风险待核' if tasks else '已评级'
