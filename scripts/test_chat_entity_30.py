"""Same query and judge; compare the returned search products, not hidden engines."""
import json,re
from pathlib import Path
import test_iqs_entity_30 as runner

source=runner.OUT
target=source.parent/'chat-entity-30'
target.mkdir(parents=True,exist_ok=True)
iqs=json.loads((source/'results.json').read_text(encoding='utf-8'))
records=[]
for name in ('chat-search-results.json','chat-search-additional.json'):
    records+=json.loads((source/name).read_text(encoding='utf-8'))
seed={}
for record in records:
    text=record['result']; matches=list(re.finditer(r'^(.+) \((https?://[^\s)]+)\)\n',text,re.M))
    items=[]
    for n,m in enumerate(matches[:8]):
        end=matches[n+1].start() if n+1<len(matches) else len(text)
        items.append(dict(title=m.group(1),link=m.group(2),mainText=text[m.end():end][:10000]))
    seed[record['key']]=dict(query=record['query'],search={'pageItems':items})
assert len(seed)==30
p=target/'results.json'
if not p.exists():p.write_text(json.dumps(seed,ensure_ascii=False,indent=2),encoding='utf-8')
runner.OUT=target
runner.main()
(target/'protocol.md').write_text('对照输入、查询词、DeepSeek判断提示词与IQS测试相同。候选来自本聊天搜索工具（short返回），不是IQS。两者候选数量、正文长度、排序和缓存可能不同，本实验比较可获得的搜索产品，不是控制这些因素后的底层引擎对比。没有把已知官网作为搜索提示。只保存核对副本。',encoding='utf-8')
