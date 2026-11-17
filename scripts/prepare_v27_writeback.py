"""Merge only explicit new-ICP decisions, keep uncertain record linkage separate."""
import json,re,os
from pathlib import Path
import openpyxl
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs'/os.environ.get('UTIDE_V27_OUTPUT','v27-random20-20261114');A=ROOT/'artifacts';OUT.mkdir(parents=True,exist_ok=True)
source=Path('C:/Users/sailo/Desktop/utide crm_去重比对_校准_有效信息汇总_v27_正式推送_20261114.xlsx')
def load(p):return json.loads(p.read_text(encoding='utf-8'))
def canonical(s):
 words=re.sub(r'[^a-z0-9]+',' ',str(s).lower()).split()
 return ''.join(w for w in words if w not in {'inc','llc','ltd','limited','co','corporation','company','spa'})
w=openpyxl.load_workbook(source,read_only=True,data_only=False);values=list(w['AI客户线索筛选'].values)
index={}
for row,v in enumerate(values,1):
 if row>1 and v[3]:index.setdefault(canonical(v[3]),[]).append(row)
entries=[];unmatched=[]
paths=[('icp-shadow-seven-20261114/results.json','decision'),('gap-research-20261114/results.json','after'),('gap-research-short-20261114/results.json','after'),('icp-ten-release-20261114/enriched/results.json','after')]
resolved=load(A/'autosearch-three-20261114/results.json')
for rel,key in paths:
 path=A/rel
 for name,record in load(path).items():
  if key not in record:continue
  names=[name]
  if name in resolved:names.append(resolved[name].get('open_assessment',{}).get('company_name',''))
  matches=sorted({r for n in names if n for r in index.get(canonical(n),[])})
  if len(matches)!=1:unmatched.append(dict(company=name,source=rel,matching_rows=matches));continue
  entries.append(dict(row=matches[0],grade=record[key]['subgrade'],record=record,source=rel,mtime=path.stat().st_mtime))
merged={}
for entry in sorted(entries,key=lambda e:e['mtime']):merged[entry['row']]=entry
for batch in sorted(A.glob('v27-random20-20261114*'),key=lambda p:p.stat().st_mtime):
 if not (batch/'results.json').exists() or not (batch/'sample.json').exists():continue
 random=load(batch/'results.json')
 for sample in load(batch/'sample.json'):
  record=random.get(str(sample['row']),{})
  if record.get('status')!='completed':continue
  merged[sample['row']]=dict(row=sample['row'],grade=record['decision']['subgrade'],record=record,source=str((batch/'results.json').relative_to(A)))
rows=[]
for row,e in sorted(merged.items()):
 v=values[row-1];rows.append(dict(row=row,company=v[3],grade=e['grade'],old_grade=v[18],old_confidence=v[20],source=e['source'],arbitration=(e['record'].get('after') or e['record'].get('decision') or {}).get('needs_arbitration',False)))
(OUT/'writeback.json').write_text(json.dumps(dict(rows=rows,unmatched=unmatched),ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(total=len(rows),random=20,previous=len(rows)-20,unmatched=unmatched),ensure_ascii=False))
