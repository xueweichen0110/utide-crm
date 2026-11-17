"""Evaluation-only public page snapshots. No CRM writes."""
import json, hashlib, re
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
import requests

OUT=Path(__file__).resolve().parents[1]/'artifacts/public-priority-30-round2'
# Candidate URLs selected by name/state/official-site research; not automatic identity approval.
URLS={
'545':['https://www.amgen.com/en/about','https://www.amgen.com/partners'],
'47':['https://clinicaltrials.gov/api/v2/studies/NCT06721507'],
'11':['https://www.lilly.com/about','https://www.lilly.com/suppliers','https://supply.lilly.com/'],
'65':['https://www.boesensnowlaw.com/'],
'34':['https://www.indufar.com.py/blog/65','https://www.indufar.com.py/blog/35'],
'55':['https://specialtypharmacyonline.com/'],
'375':['https://jerseyshorepharmacy.com/','https://jerseyshorepharmacy.com/about-us'],
'400':['https://towntotalcompound.com/about/about-town-total/'],
'175':['https://cicrx.com/'],
'177':['https://www.customedica.com/','https://www.customedica.com/contact'],
'232':['https://voshellspharmacy.com/about/','https://voshellspharmacy.com/faq/'],
'273':['https://www.bbb.org/us/tx/beaumont/profile/compounding-pharmacy/daleo-compounding-pharmacy-and-wellness-center-0845-10010879'],
'190':['https://customdosing.com/','https://customdosing.com/meet-our-team/'],
'123':['https://www.pathwaysrx.com/'],
'262':['https://solutionspharmacy.com/about-solutions-pharmacy/','https://solutionspharmacy.com/states-we-ship-to/'],
'437':['https://www.redriverrx.com/'],
'291':['https://www.stonegaterx.com/about','https://www.stonegaterx.com/about/faqs'],
'373':['https://hbpharmacy.com/'],
'73':['http://www.medpharmholdings.com/'],
'252':['https://locations.avera.org/avera-compounding-pharmacy-sioux-falls'],
'5':['https://www.responsepharmaceuticals.com/about','https://www.responsepharmaceuticals.com/'],
'78':['https://www.smartpracticeallergenbank.com/Apps/WebObjects/SPAllergenBank.woa/page/aboutus','https://www.smartpracticeallergenbank.com/Apps/WebObjects/SPAllergenBank.woa/page/faq'],
'99':['https://myparksidepharmacy.com/about','https://myparksidepharmacy.com/quality-assurance'],
'184':['https://markdrugs.com/','https://markdrugs.com/roselle/'],
'42':['https://www.brighamandwomens.org/research'],
'288':['https://kirbyvilleareachamber.com/membership-directory'],
'151':['https://www.uptownchemist.com/'],
'148':['https://sepharmacy.com/'],
'40':['https://drdianaponsky.com/about/dr-ponsky/'],
'182':['https://accumixrx.com/','https://licensesearch.wi.gov/OrganizationLicense/SearchResultsSummary?chid=1362560'],
}
NOTES={
'47':'原记录是个人名，不能自动替换为公司；通过试验记录核实其机构与角色。',
'190':'原网站mycompoundingsolutions.com与此次customdosing.com不同，需结合地址电话核对。',
'437':'原网站pinepharmaceuticals.com指向另一品牌。本轮候选redriverrx.com，需比对原联系人地址。',
'184':'原网站maddoxdrugs.com与Mark Drugs不符。本轮候选markdrugs.com。',
'73':'同名药房多；原Medpharm关联尚未证实，保持主体待核实。',
'99':'仅NorCA地点，Sacramento Parkside为候选，未证明与原行唯一对应。',
'288':'S&R在Texas存在多个地点，未唯一确认原行主体。',
'40':'诊所候选不等于药房，不推断原料采购资格。',
}
class Text(HTMLParser):
    def __init__(self): super().__init__(); self.hidden=0; self.parts=[]
    def handle_starttag(self,t,a):
        if t in ('script','style','noscript','svg'): self.hidden+=1
    def handle_endtag(self,t):
        if t in ('script','style','noscript','svg'): self.hidden=max(0,self.hidden-1)
    def handle_data(self,d):
        if not self.hidden and d.strip(): self.parts.append(d.strip())
def fetch(url):
    try:
        r=requests.get(url,timeout=25,headers={'User-Agent':'Mozilla/5.0 (public company research)'})
        r.raise_for_status()
        if len(r.content)>4_000_000: return dict(url=url,status='too_large')
        if 'json' in r.headers.get('Content-Type',''):
            text=json.dumps(r.json(),ensure_ascii=False)
        else:
            p=Text(); p.feed(r.text); text='\n'.join(p.parts)
        return dict(url=url,final_url=r.url,status='read',read_at=datetime.now(timezone.utc).isoformat(),text=text,sha256=hashlib.sha256(text.encode()).hexdigest())
    except Exception as e: return dict(url=url,status='unavailable',error=type(e).__name__)
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    path=OUT/'pages.json'; pages=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs={pool.submit(fetch,u):u for urls in URLS.values() for u in urls if pages.get(u,{}).get('status')!='read'}
        for f in as_completed(jobs):
            pages[jobs[f]]=f.result()
            path.write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
    old=json.loads((OUT.parent/'public-priority-30/inputs.json').read_text(encoding='utf-8'))
    rows=[]
    for r in old:
        ev={k:v for k,v in r['evidence'].items() if k not in ('官网正文摘录','官网产品信号词','抓到的公开邮箱','抓到的人员')}
        ev['主体核实注意事项']=NOTES.get(r['key'],'候选官网与名称/地区匹配，法定主体及当前牌照仍需按证据核实。')
        for i,u in enumerate(URLS[r['key']],1):
            page=pages[u]; ev[f'公开来源{i}']=u
            ev[f'公开正文{i}']=page.get('text','')[:22000]
            ev[f'读取状态{i}']=page['status']
        rows.append(dict(**{k:v for k,v in r.items() if k!='evidence'},evidence=ev))
    (OUT/'inputs.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'records':len(rows),'pages':len(pages),'read':sum(p['status']=='read' for p in pages.values())}))
if __name__=='__main__': main()
