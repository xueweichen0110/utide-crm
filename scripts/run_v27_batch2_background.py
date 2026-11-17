"""Independent background job with durable status and automatic workbook output."""
import json,subprocess,os,time,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
LOG=ROOT/'artifacts/v27-random20-20261114-batch2';LOG.mkdir(exist_ok=True)
OUT=ROOT/'outputs/v27-random20-batch2-20261114';OUT.mkdir(exist_ok=True)
started=time.time()
def status(stage,**more):
 value=dict(stage=stage,elapsed_seconds=round(time.time()-started,1),updated_at=time.strftime('%Y-%m-%d %H:%M:%S'),**more)
 (LOG/'后台状态.json').write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def run(args,**kwargs):
 print('STAGE',args[1] if len(args)>1 else args[0],flush=True)
 subprocess.run(args,check=True,cwd=str(ROOT),**kwargs)
env=os.environ.copy();env['PYTHONIOENCODING']='utf-8';env['UTIDE_V27_OUTPUT']='v27-random20-batch2-20261114';env['UTIDE_V27_FILENAME']='v27_最新AI评级_第二批20家及历史累计_20261114.xlsx'
python=str(ROOT/'.venv/Scripts/python.exe')
try:
 status('运行自动评分')
 run([python,'scripts/run_v27_random20.py','--batch','batch2','--seed','20261115'],env=env)
 status('合并评级记录')
 run([python,'scripts/prepare_v27_writeback.py'],env=env)
 status('生成表格回填与预览')
 node='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-737-0_26.1112.737.0_x64__3k8sg7r9htsxt/dependencies/node/bin/node.exe'
 subprocess.run([node,str(ROOT/'outputs/v27-random20-20261114/build_cells.mjs')],check=True,cwd=str(OUT),env=env)
 status('校验表格保真')
 run([python,'scripts/package_v27_rating.py'],env=env)
 summary=json.loads((LOG/'summary.json').read_text(encoding='utf-8'))
 cumulative={}
 for p in (ROOT/'artifacts').glob('v27-random20-20261114*/summary.json'):
  cumulative[p.parent.name]=json.loads(p.read_text(encoding='utf-8')).get('tokens',{})
 (OUT/'批次用量.json').write_text(json.dumps(dict(current=summary,cumulative_batches=cumulative,cumulative_tokens=sum(v.get('total_tokens',0) for v in cumulative.values())),ensure_ascii=False,indent=2),encoding='utf-8')
 status('完成',completed=summary['completed'],output=str(OUT/env['UTIDE_V27_FILENAME']),issues=summary.get('issues',{}))
except Exception as exc:
 status('失败，查看后台错误日志',error=type(exc).__name__)
 traceback.print_exc()
