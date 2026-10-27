"""Guarded, reversible presentation hotfix for the installed WeCom 2026.7.2 plugin."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

MARKER = '// UTIDE_WECOM_UI_V1'
HELPER_PATH = 'dist/src/utide-wecom-ui.mjs'
V1_HELPER_SHA256 = '33f27cca9fd68193b575ff53fede31fc937509e293733cd192476035cda28912'
PRODUCTS_HELPER_SHA256 = 'bfa0dff9508f23aee4d4b6cc090f007984b67a1e201ab2ebafc268b6d0367837'


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('源文件与已验证结构不匹配，未修改；需核对现有通道代码。')
    return source.replace(old, new, 1)


def build_patch(plugin, helper):
    plugin = Path(plugin).resolve()
    meta = json.loads((plugin/'package.json').read_text(encoding='utf-8'))
    if meta.get('name') != '@wecom/wecom-openclaw-plugin' or meta.get('version') != '2026.7.2':
        raise ValueError('只支持 @wecom/wecom-openclaw-plugin 2026.7.2，未修改。')
    monitor = (plugin/'dist/src/monitor.js').read_text(encoding='utf-8')
    sender = (plugin/'dist/src/message-sender.js').read_text(encoding='utf-8')
    if MARKER in monitor or MARKER in sender:
        if MARKER in monitor and MARKER in sender:
            installed=(plugin/HELPER_PATH).read_bytes()
            if installed == helper: return {}
            if hashlib.sha256(installed).hexdigest() in (V1_HELPER_SHA256,PRODUCTS_HELPER_SHA256):
                return {HELPER_PATH:helper}
        raise ValueError('发现不完整或不同版本补丁，停止；请核对备份。')
    if 'onToolStart:' in monitor or 'onToolResult:' in monitor:
        raise ValueError('已有工具阶段回调，需人工合并；未修改。')
    import_line = 'import { maskTemplateCardBlocks } from "./template-card-parser.js";'
    monitor = once(monitor, import_line, import_line + '\n' + MARKER + '\nimport { isUiTurn, enableUiFrame, uiText, createProgress } from "./utide-wecom-ui.mjs";')
    # Preserve a previously installed onPartialReply implementation verbatim.
    if 'import { sendWeComReply, StreamExpiredError }' in monitor:
        monitor = once(monitor, 'import { sendWeComReply, StreamExpiredError }', 'import { sendWeComReply, sendWeComReplyNonBlocking, StreamExpiredError }')
    imports = re.findall(r'import \{([^}]+)\} from "\./message-sender\.js";', monitor)
    if len(imports) != 1 or 'sendWeComReplyNonBlocking' not in imports[0]:
        raise ValueError('消息发送导入结构不匹配，未修改。')
    monitor = once(monitor, 'const ctx = { wsClient, frame, state, account, runtime };', '''const utideUi = isUiTurn(route, chatType);
    if (utideUi) enableUiFrame(frame);
    const ctx = { wsClient, frame, state, account, runtime, utideUi };
    const utideProgress = createProgress({
        enabled: utideUi && Boolean(state.streamId),
        readText: () => state.accumulatedText,
        send: (text) => sendWeComReplyNonBlocking({ wsClient, frame, text, runtime, streamId: state.streamId, finish: false }),
        warn: (text) => runtime.log?.(`[utide-wecom-ui] ${text}`),
    });''')
    monitor = once(monitor, 'cleanedUp = true;\n            onCleanup();', 'cleanedUp = true;\n            void utideProgress.stop();\n            onCleanup();')
    monitor = once(monitor, 'let isShowThink = !(account.sendThinkingMessage ?? true);\n    try {', '''let isShowThink = !(account.sendThinkingMessage ?? true);
    try {
        if (utideUi) { await utideProgress.start(); isShowThink = true; }''')
    monitor = once(monitor, 'replyOptions: {', '''replyOptions: {
                allowToolLifecycleWhenProgressHidden: utideUi ? true : undefined,
                suppressToolProgressMessages: utideUi ? true : undefined,
                onToolStart: utideUi ? (event) => utideProgress.toolStart(event) : undefined,
                onToolResult: utideUi ? () => utideProgress.toolResult() : undefined,''')
    if monitor.count('await finishThinkingStream(ctx);') != 2:
        raise ValueError('结束/错误清理结构不匹配，未修改。')
    monitor = monitor.replace('await finishThinkingStream(ctx);', 'await utideProgress.stop();\n        await finishThinkingStream(ctx);')
    error_log = 'runtime.error?.(`[wecom][plugin] Failed to process message: ${String(err)}`);'
    monitor = once(monitor, error_log, error_log + '''
        if (utideUi) state.accumulatedText = "本次处理未完整结束，请核对结果后再继续。\\n\\n" + (state.accumulatedText || "");''')
    monitor = once(monitor, 'const visibleText = state.accumulatedText;\n    let finishText', '''if (ctx.utideUi && state.accumulatedText) {
        const filtered = uiText(frame, state.accumulatedText, true);
        state.accumulatedText = filtered;
    }
    const visibleText = state.accumulatedText;
    let finishText''')
    # Both stream expiry and event replies use sendMessage directly.
    monitor = once(monitor, 'markdown: { content: finishText },', 'markdown: { content: uiText(frame, finishText, true) },')
    sender = MARKER + '\nimport { uiText } from "./utide-wecom-ui.mjs";\n' + sender
    sender = once(sender, 'wsClient.replyStream(frame, streamId, text, finish)', 'wsClient.replyStream(frame, streamId, uiText(frame, text, finish), finish)')
    sender = once(sender, 'wsClient.replyStreamNonBlocking(frame, streamId, text, finish)', 'wsClient.replyStreamNonBlocking(frame, streamId, uiText(frame, text, finish), finish)')
    sender = once(sender, 'markdown: { content: text },', 'markdown: { content: uiText(frame, text, true) },')
    return {'dist/src/monitor.js':monitor.encode(), 'dist/src/message-sender.js':sender.encode(), HELPER_PATH:helper}


def apply_plan(plugin, plan, backup, syntax_check):
    plugin, backup = Path(plugin).resolve(), Path(backup).resolve()
    for data in plan.values():
        syntax_check(data)
    original = {name:(plugin/name).read_bytes() if (plugin/name).exists() else None for name in plan}
    backup.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = {'plugin':str(plugin), 'files':{}}
    for name, data in original.items():
        if data is not None:
            dest = backup/name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        manifest['files'][name] = {'existed':data is not None, 'before':hashlib.sha256(data).hexdigest() if data is not None else None, 'after':hashlib.sha256(plan[name]).hexdigest()}
    (backup/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        for name, data in plan.items():
            dest = plugin/name
            with tempfile.NamedTemporaryFile(dir=dest.parent, prefix='.utide-ui-', suffix='.tmp', delete=False) as temp:
                temp.write(data)
                pending = Path(temp.name)
            os.chmod(pending, 0o644)
            os.replace(pending, dest)
    except Exception:
        # A new helper may remain unreferenced; restore every existing original file.
        for name, data in original.items():
            if data is not None:
                (plugin/name).write_bytes(data)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plugin-dir', required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--backup-root')
    parser.add_argument('--node-container', help='在指定 Docker 容器内只做 Node 语法检查')
    args = parser.parse_args()
    if not args.plugin_dir.strip():
        parser.error('插件目录为空；请先设置 UTIDE_WECOM_PLUGIN，或直接传入插件的绝对路径。')
    helper = Path(__file__).resolve().parents[1]/'openclaw-handoff/channel-ui/utide-wecom-ui.mjs'
    plugin = Path(args.plugin_dir).resolve()
    plan = build_patch(plugin, helper.read_bytes())
    if not plan:
        print('同版补丁已存在，未重复修改。')
        return
    command = ['docker','exec','-i',args.node_container,'node'] if args.node_container else [shutil.which('node') or 'node']
    def check(data):
        subprocess.run(command + ['--input-type=module','--check'], input=data, check=True, capture_output=True, timeout=20)
    for data in plan.values():
        check(data)
    print('版本、结构和 Node 语法检查通过。待更新：' + ', '.join(plan))
    if not args.apply:
        print('仅检查，尚未修改。实际写入需 --apply 和 --backup-root。')
        return
    if not args.backup_root:
        raise ValueError('应用前必须指定 --backup-root。')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    backup = Path(args.backup_root)/('wecom-ui-before-' + stamp)
    apply_plan(plugin, plan, backup, check)
    print('补丁已写入；尚未重启 Gateway。备份：' + str(backup))


if __name__ == '__main__':
    main()
