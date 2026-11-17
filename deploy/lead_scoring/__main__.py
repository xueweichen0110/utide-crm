import argparse,json,os,hashlib
from pathlib import Path
from . import score
from .pipeline import run_company,Provider
p=argparse.ArgumentParser(description='Current name-to-ICP pipeline')
g=p.add_mutually_exclusive_group(required=True);g.add_argument('--input');g.add_argument('--companies',nargs='+');g.add_argument('--research-input')
p.add_argument('--out',required=True);a=p.parse_args()
if a.input:
    Path(a.out).write_text(json.dumps(score(json.loads(Path(a.input).read_text(encoding='utf-8'))),ensure_ascii=False,indent=2),encoding='utf-8')
else:
    provider=Provider(os.environ);out=Path(a.out);out.mkdir(parents=True,exist_ok=True);summary=[]
    entries=json.loads(Path(a.research_input).read_text(encoding='utf-8')) if a.research_input else [{'company':c,'clues':{}} for c in dict.fromkeys(a.companies)]
    if isinstance(entries,dict):entries=[entries]
    if not isinstance(entries,list):raise ValueError('research_input_requires_object_or_list')
    for item in entries:
        company=item['company'];clues=item.get('clues',{})
        folder=out/hashlib.sha256(company.encode()).hexdigest()[:16]
        try:
            r=run_company(company,folder,provider,clues=clues);summary.append({'company':company,'status':r['status'],'grade':r['decision']['subgrade'],'folder':str(folder)})
        except Exception as exc:summary.append({'company':company,'status':'technical_error_ungraded','error_type':type(exc).__name__,'folder':str(folder)})
        (out/'progress.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        print(company,summary[-1]['status'],flush=True)
    if any(r['status']!='completed' for r in summary):raise SystemExit(2)
