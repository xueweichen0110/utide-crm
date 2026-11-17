import json,csv
from pathlib import Path
from collections import Counter
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1]/'artifacts'
refs={'545':'amgen.com','11':'lilly.com','65':'boesensnowlaw.com','34':'indufar.com.py','375':'jerseyshorepharmacy.com','400':'towntotalcompound.com','175':'cicrx.com','177':'customedica.com','232':'voshellspharmacy.com','190':'customdosing.com','262':'solutionspharmacy.com','437':'redriverrx.com','291':'stonegaterx.com','373':'hbpharmacy.com','252':'avera.org','5':'responsepharmaceuticals.com','78':'smartpracticeallergenbank.com','184':'markdrugs.com','42':'brighamandwomens.org','151':'uptownchemist.com','148':'sepharmacy.com','40':'drdianaponsky.com','182':'accumixrx.com'}
def host(u):return (urlparse(u or '').hostname or '').lower().removeprefix('www.')
def matches(u,expected):return host(u)==expected or host(u).endswith('.'+expected)
def main():
    groups={name:json.loads((ROOT/folder/'results.json').read_text(encoding='utf-8')) for name,folder in [('IQS','iqs-entity-30'),('聊天搜索','chat-entity-30')]}
    stats={}
    for name,data in groups.items():
        stats[name]={'completed':sum('choice' in v for v in data.values()),'statuses':dict(Counter(v.get('choice',{}).get('status','失败') for v in data.values())),'reference_subset':len(refs),'reference_in_candidate_urls':sum(any(matches(x['url'],domain) for x in data[k].get('candidates',[])) for k,domain in refs.items()),'selected_reference_domain':sum(matches(data[k].get('choice',{}).get('website'),domain) for k,domain in refs.items()),'released_reference_domain':sum(data[k].get('choice',{}).get('status')=='已匹配' and matches(data[k].get('choice',{}).get('website'),domain) for k,domain in refs.items()),'validation_blocks':sum(bool(v.get('choice',{}).get('validation_error')) for v in data.values())}
    out=ROOT/'iqs-entity-30'
    (out/'comparison-summary.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    rows=json.loads((ROOT/'public-priority-30/inputs.json').read_text(encoding='utf-8'))
    with (out/'search-comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['编号','公司','参考域名（非完整金标准）','IQS查询','聊天查询','查询相同','IQS原始选择','IQS放行官网','IQS状态','IQS原因','聊天原始选择','聊天放行官网','聊天状态','聊天原因','人工复核'])
        for row in rows:
            k=row['key'];a=groups['IQS'][k];b=groups['聊天搜索'][k];x=a.get('choice',{});y=b.get('choice',{})
            w.writerow([k,row['company'],refs.get(k,''),a.get('query'),b.get('query'),a.get('query')==b.get('query'),a.get('raw_choice',{}).get('website'),x.get('website'),x.get('status'),x.get('reason'),b.get('raw_choice',{}).get('website'),y.get('website'),y.get('status'),y.get('reason'),'待人工核对'])
    report=['# 公司名称检索官网：IQS与聊天搜索对照','', '## 方法','',
'同30条仅输入公司名；DeepSeek生成查询，IQS GlobalBasic最多8结果；聊天搜索复用相同查询，使用short返回。两边均由相同DeepSeek提示词判断，均进行域名及逐字引文校验。不输入原地区、原网站、地址或旧评分。优先美国市场但不强制美国主体。候选数量和可见文本长度不同，因此是可用搜索产品对照，不是纯搜索引擎公平性能基准。',
'', 'IQS首轮网址校验过严，已保存results-validation-v1.json；修正首页/同域页面与逐字引文检查后复用缓存重判。以validation_version=2结果为准。不把校验器问题归因于搜索。',
'', '## 结果','', '```json',json.dumps(stats,ensure_ascii=False,indent=2),'```','',
'23条参考域名来自此前辅助调查，不是独立盲标金标准；排除同名歧义、个人及未确认官网记录。参考域名出现在候选只说明召回，已匹配状态只是程序放行，不等于已人工确认正确。不能据此声称准确率或完全优劣。',
'', '## 下一步','',
'逐条复核放行错误；对未命中参考域名者分析是否查询词、检索召回或候选长度不足；对已出现正确官网但未放行者分析选择/引文/主体判定。保留待确认状态，优先降低误配，尚不覆盖业务表。',
'', 'search-comparison.csv为完整逐条核对表；原始IQS返回、聊天返回、DeepSeek原始选择、校验结果均保存。']
    report += ['', '## 差异复核与当前结论','',
'本次候选召回上聊天搜索较好；不据此推翻此前IQS优于Bing RSS的结果，因为对照对象和样本不同。本轮IQS仅GlobalBasic、一次生成查询；未测试换词或GlobalAdvanced补搜，不代表IQS最佳能力。',
'Customedica、Custom Dosing的IQS结果未找到对应官网，聊天搜索找到此前参考域名，属于召回差异。Lilly、Indufar的IQS返回中有官网线索，但模型从第三方页面提取官网后被选中候选域名校验拦下，不能归咎为完全未搜到。',
'Specialty、Avenue、Solutions、Parkside等名称存在歧义，仅名称输入不能保证唯一识别；待确认比随意选一家更合理。Southeastern的聊天结果同时发现FL和NC同名对象，保留待确认。',
'不要把第三方页面提及官网直接当已核实；应加入一次被引用官网的受控读取，再判断主体。固定证据编号应由程序返回，模型不重写引文。',
'', '## 用量记录','',
'本轮历史调用未保存usage，Token实际消耗无法准确汇总；不估算冒充实测。后续成功返回的DeepSeek调用已加入usage.jsonl记录（输入/输出/总量及接口提供的缓存字段、公司、步骤、耗时）。API异常没有usage时不能推定零成本。IQS搜索次数/计费另行核对。']
    (out/'comparison-report.md').write_text('\n'.join(report),encoding='utf-8')
    print(json.dumps(stats,ensure_ascii=True))
if __name__=='__main__':main()
