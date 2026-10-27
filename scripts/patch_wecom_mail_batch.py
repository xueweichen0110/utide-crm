"""Reversible mail XLSX ingress hook for the verified WeCom channel 2026.7.2."""
import argparse
import hashlib
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import subprocess
from scripts.patch_wecom_ui import once,apply_plan

MARKER='// UTIDE_MAIL_BATCH_V2'
HELPER='dist/src/utide-mail-batch.mjs'
ROUTING='dist/src/utide-bridge-routing.mjs'
V1_HASH='9d2545482fb237c015f7f79ccfcc01a65be751351e272d7b878411c30c8a1736'


def build_patch(plugin,helper):
    plugin=Path(plugin).resolve()
    meta=json.loads((plugin/'package.json').read_text(encoding='utf-8'))
    if meta.get('name')!='@wecom/wecom-openclaw-plugin' or meta.get('version')!='2026.7.2':
        raise ValueError('仅支持已核对的企微通道2026.7.2。')
    path=plugin/'dist/src/monitor.js'
    source=path.read_text(encoding='utf-8')
    routing=(Path(__file__).resolve().parents[1]/'utide-crm-tools/bridge-routing.mjs').read_bytes()
    helper=helper.replace(b"'../../utide-crm-tools/bridge-routing.mjs'",b"'./utide-bridge-routing.mjs'")
    if MARKER in source:
        if (plugin/HELPER).read_bytes()==helper and (plugin/ROUTING).read_bytes()==routing: return {}
        raise ValueError('已安装不同的名单补丁，请先核对备份与版本。')
    if '// UTIDE_MAIL_BATCH_V1' in source:
        if hashlib.sha256((plugin/HELPER).read_bytes()).hexdigest()!=V1_HASH:
            raise ValueError('已有名单补丁不是已发布版本，停止并人工核对。')
        return {'dist/src/monitor.js':source.replace('// UTIDE_MAIL_BATCH_V1',MARKER,1).encode(),HELPER:helper,ROUTING:routing}
    source=once(source,'import * as path from "path";',
        'import * as path from "path";\n'+MARKER+'\nimport { importMailBatch } from "./utide-mail-batch.mjs";')
    anchor='    try {\n        await routeAndDispatchMessage({'
    injected='''    // Upload uses trusted channel media and sender, never model-supplied paths.
    const mailBatch = await importMailBatch({ frame, account, config, mediaList, route, chatType, text });
    if (mailBatch) {
        const intakeText = mailBatch.message + "\\n这是文件接收结果。仅向用户说明接收情况并查看批次预览；不要自动生成、登记或确认草稿。";
        Object.assign(ctxPayload, { Body: intakeText, RawBody: intakeText, CommandBody: intakeText,
            MediaPath: undefined, MediaType: undefined, MediaPaths: undefined, MediaTypes: undefined, MediaUrls: undefined });
    }
    try {
        await routeAndDispatchMessage({'''
    source=once(source,anchor,injected)
    return {'dist/src/monitor.js':source.encode(),HELPER:helper,ROUTING:routing}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plugin-dir',required=True)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--backup-root')
    parser.add_argument('--node-container')
    args=parser.parse_args()
    plugin=Path(args.plugin_dir).resolve()
    helper=(Path(__file__).resolve().parents[1]/'openclaw-handoff/channel-ui/utide-mail-batch.mjs').read_bytes()
    plan=build_patch(plugin,helper)
    if not plan:
        print('同版补丁已安装，无需修改。'); return
    command=['docker','exec','-i',args.node_container,'node'] if args.node_container else [shutil.which('node') or 'node']
    def check(data):
        subprocess.run(command+['--input-type=module','--check'],input=data,capture_output=True,check=True,timeout=20)
    for data in plan.values(): check(data)
    if not args.apply:
        print('结构及语法检查通过，仅预览，未修改。'); return
    if not args.backup_root: raise ValueError('必须指定备份目录。')
    backup=Path(args.backup_root)/('wecom-mail-batch-before-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    apply_plan(plugin,plan,backup,check)
    print('补丁已写入，尚未重启。备份：'+str(backup))


if __name__=='__main__': main()
