"""Compare local transports against the same already-selected public URLs."""
import json,csv
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from collections import Counter
from enrich_public_priority_30 import fetch

OUT=Path(__file__).resolve().parents[1]/'artifacts/entity-page-verification-30'
def main():
    original=json.loads((OUT/'pages.json').read_text(encoding='utf-8'))
    path=OUT/'local-http-comparison.json'
    alt=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    targets={k:r['pages'][0]['url'] for k,r in original.items() if r['pages']}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs={pool.submit(fetch,url):k for k,url in targets.items() if k not in alt}
        for job in as_completed(jobs):
            alt[jobs[job]]=job.result()
            path.write_text(json.dumps(alt,ensure_ascii=False,indent=2),encoding='utf-8')
    with (OUT/'local-reader-comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['编号','公司','同一读取网址','受控抓取状态','常规读取状态','正文字符数','常规最终网址','主体结论'])
        for k,r in original.items():
            a=alt.get(k,{})
            node=r['pages'][0] if r['pages'] else {}
            w.writerow([k,r['company'],targets.get(k,''),node.get('error','read' if node else '无已选网址'),a.get('status','未尝试'),len(a.get('text','')),a.get('final_url',''),'尚未判断'])
    stats=dict(records=len(original),same_url_attempts=len(targets),controlled_errors=dict(Counter(original[k]['pages'][0].get('error','read') for k in targets)),http_results=dict(Counter(v['status'] for v in alt.values())),http_readable=sum(len(v.get('text',''))>=200 for v in alt.values()))
    (OUT/'local-reader-summary.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'local-reader-report.md').write_text('# 本地读取通路对照\n\n'+json.dumps(stats,ensure_ascii=False,indent=2)+'\n\n只比较原自动选择的相同首页URL，未手填已知官网，未连接服务器。Node受控工具的系统DNS失败；同机Python requests能读取部分相同网址，具体网络路由差异尚未完全定位，不能声称工具代码已修复。Python为评估对照通路，不替换生产publicFetch，不宣称具有同等公网地址锁定与防护。HTTP200和正文长度不证明主体正确；未进行模型主体核实。动态渲染未配置，不能据此评价其能力。',encoding='utf-8')
    print(json.dumps(stats,ensure_ascii=True))
if __name__=='__main__':main()
