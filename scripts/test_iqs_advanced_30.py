"""Frozen-query GlobalAdvanced comparison and conditional fallback evaluation."""
import json,time
from concurrent.futures import ThreadPoolExecutor,as_completed
import requests
import test_iqs_entity_30 as runner

SOURCE=runner.OUT
OUT=SOURCE.parent/'iqs-advanced-entity-30'

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    basic=json.loads((SOURCE/'results.json').read_text(encoding='utf-8'))
    cfg,_=runner.iqs.load_env();assert cfg.get('IQS_API_KEY')
    path=OUT/'search-cache.json';cache=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    def search(k,v):
        start=time.time()
        try:
            r=requests.post(cfg.get('IQS_ENDPOINT',runner.iqs.DEFAULT_ENDPOINT),headers={'Authorization':'Bearer '+cfg['IQS_API_KEY']},json={'query':v['query'],'engineType':'GlobalAdvanced','contents':{'mainText':True}},timeout=65)
            r.raise_for_status();body=r.json()
            return k,dict(query=v['query'],search=body,elapsed_seconds=round(time.time()-start,3),http_status=r.status_code)
        except Exception as e:return k,dict(query=v['query'],error=type(e).__name__,elapsed_seconds=round(time.time()-start,3))
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs=[pool.submit(search,k,v) for k,v in basic.items() if 'search' not in cache.get(k,{})]
        for job in as_completed(jobs):
            k,v=job.result();cache[k]=v
            path.write_text(json.dumps(cache,ensure_ascii=False,indent=2),encoding='utf-8')
            print('search',sum('search' in v for v in cache.values()),'/30',flush=True)
    target=OUT/'results.json'
    results=json.loads(target.read_text(encoding='utf-8')) if target.exists() else {}
    for k,v in basic.items():
        if 'search' in cache.get(k,{}) and 'choice' not in results.get(k,{}):results[k]=dict(query=v['query'],search=cache[k]['search'])
    if len(results)!=30 or any('search' not in v for v in results.values()):
        raise RuntimeError('Advanced search incomplete; inspect safe error categories in search-cache.json')
    target.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    runner.OUT=OUT;runner.main()
    (OUT/'protocol.md').write_text('GlobalAdvanced全30条使用既有Basic查询，不重新生成，不传原表地区/官网/参考答案。请求仅query、engineType和contents.mainText，不传不支持的advancedParams；判断器和validation v2与Basic相同，最多8候选。另按Basic未匹配才调用Advanced的策略做离线组合对照；不把全量30次实验当成实际只补搜13次。DeepSeek usage独立保存，IQS响应与延时保留；费用以供应商账单为准。官方接口依据：https://help.aliyun.com/zh/document_detail/2883041.html',encoding='utf-8')
if __name__=='__main__':main()
