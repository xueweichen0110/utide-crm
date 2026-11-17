"""Offline candidate grouping only; never changes fields or grades."""
import json,re
from pathlib import Path
from collections import defaultdict
root=Path(__file__).resolve().parents[1]
results=json.loads((root/'artifacts/v27-random20-20261114/results.json').read_text(encoding='utf-8'))
patterns=[('主体或项目归属变化',r'分拆|并购|收购|spin.out|acquisition|ownership'),
          ('采购或合作限制',r'独家|排他|集采|采购权|供应商|exclusive|supplier|采购'),
          ('质量法规及资质要求',r'质量|合规|FDA|GMP|资质|监管|法规|认证|警告|召回|许可|法律|许可证'),
          ('项目阶段与技术边界',r'研发|临床|项目|制剂|灌装|技术|开发|研究|生产|规模|产能|manufactur'),
          ('渠道及市场覆盖',r'市场|覆盖|渠道|客户|区域|医院|药房|零售|network')]
groups=defaultdict(list)
for row,v in results.items():
 for signal in (v.get('raw') or {}).get('uncovered_signals',[]):
  text=signal.get('signal','');label=next((label for label,pat in patterns if re.search(pat,text,re.I)),'其他待归类')
  groups[label].append(dict(row=int(row),company=v['company'],**signal))
out=root/'outputs/v27-random20-20261114'
(out/'规则外信号归并.json').write_text(json.dumps(groups,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# 规则外信号候选归并','', '仅离线按文本主题初步分组，不是已核实的新规则。相同主题不等于相同业务含义，需结合原文再筛选；没有自动改等级，也没有新增模型费用。','']
for label,items in groups.items():
 lines += [f'## {label}：{len(items)}条，涉及{len({i["company"] for i in items})}家公司','']
 for i in items:lines.append(f'- 原表第{i["row"]}行，{i["company"]}：{i["signal"]}')
 lines.append('')
(out/'规则外信号归并.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps({k:len(v) for k,v in groups.items()},ensure_ascii=False))
