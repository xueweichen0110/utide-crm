"""Guarded entry flow for the verified WeCom 2026.7.2 channel; preview by default."""
import argparse
import hashlib
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
from scripts.patch_wecom_ui import once, apply_plan

MARKER='// UTIDE_ENTRY_V1'
HELPER='dist/src/utide-entry.mjs'
ROOT=Path(__file__).resolve().parents[3]
V1_ENTRY_SHA256='dc6d73814304aa1c026c10229e505e8b762ad2b369ed95f443d192df48b6e1ab'
V2_WEATHER_ENTRY_SHA256='710f206c000ff07e0076d31c1aa5e39cfb141e82fbd2ca8d6cf9cb650542032f'
V2_SUMMARY_ENTRY_SHA256='95341f8e0ac4dfdac36b7b421abf97f7076dd7bf9ef8c5eea11af04d17fe47f5'
V4_ENTRY_SHA256='3af3d8674959f07b0c7b68d911e9fa37429a60a79fc9601cfb811befd7a8b1a1'
# Actual server v1 differs only by the explicit early return disabling welcomes.
V1_NO_WELCOME_ENTRY_SHA256='8e0bc9abd11e0b3395c383abf75dcc54335c5f530ed411df1dcbd5e28488ad12'
V5_ENTRY_SHA256='dcacb718a25513afb95117fce47cdf054eb36c820549b3b8b2072c360fa74566'
ACCEPTANCE_V1_ENTRY_SHA256='099662a48170b6081ee1b1e2359b3ab355f8a09bb03df6055e90bad368e373c7'


def maybe(monitor, old, new):
    """Replace only when the known old structure is present; tolerate an already-upgraded file."""
    count = monitor.count(old)
    if count == 0:
        return monitor
    if count != 1:
        raise ValueError('源文件与已验证结构不匹配，未修改；需核对现有通道代码。')
    return monitor.replace(old, new, 1)


NOTE_CALL = '''        if (frame.body.msgtype !== "event" && route?.sessionKey) {
            try { noteUserMessage({actor:frame.body.from.userid, sessionKey:route.sessionKey,
                text, batchId: mailBatch?.batch_id || null, accountId:account.accountId, agentId:route.agentId,
                bridgeConfig:config.plugins?.entries?.["utide-crm-tools"]?.config}); } catch {}
        }
'''


def upgrade_task_context(monitor):
    """Upgrade the known old intake block while preserving unrelated progress patches."""
    old_import='attachmentIntake, PAIRING_HINT } from "./utide-entry.mjs";'
    if old_import in monitor:
        monitor=once(monitor,old_import,'attachmentIntake, applyTaskContext, PAIRING_HINT } from "./utide-entry.mjs";')
    old='''Object.assign(ctxPayload, { Body: intakeText, RawBody: intakeText, CommandBody: intakeText,
                MediaPath: undefined, MediaType: undefined, MediaPaths: undefined, MediaTypes: undefined, MediaUrls: undefined });'''
    if old in monitor:
        monitor=once(monitor,old,'applyTaskContext(ctxPayload, intakeText);')
    compact='''Object.assign(ctxPayload, { Body:intakeText,RawBody:intakeText,CommandBody:intakeText,
                MediaPath:undefined,MediaType:undefined,MediaPaths:undefined,MediaTypes:undefined,MediaUrls:undefined });'''
    if compact in monitor:
        monitor=once(monitor,compact,'applyTaskContext(ctxPayload, intakeText);')
    expanded=compact.replace('CommandBody:intakeText,','CommandBody:intakeText,BodyForAgent:intakeText,BodyForCommands:intakeText,agentText:intakeText,rawText:intakeText,commandText:intakeText,')
    if expanded in monitor:
        monitor=once(monitor,expanded,'applyTaskContext(ctxPayload, intakeText);')
    if 'applyTaskContext(ctxPayload, intakeText);' not in monitor:
        raise ValueError('附件上下文结构未核对，停止升级；请提供脱敏源码核对。')
    if not any(s in monitor for s in ['attachmentIntake, applyTaskContext, PAIRING_HINT } from "./utide-entry.mjs";',
            'attachmentIntake, applyTaskContext, noteUserMessage, PAIRING_HINT } from "./utide-entry.mjs";']):
        raise ValueError('附件上下文导入未核对，停止升级。')
    # Idempotent upgrade to channel-issued task identity and draft-saving grants.
    monitor=maybe(monitor,'attachmentIntake, applyTaskContext, PAIRING_HINT } from "./utide-entry.mjs";',
        'attachmentIntake, applyTaskContext, noteUserMessage, PAIRING_HINT } from "./utide-entry.mjs";')
    if 'noteUserMessage({actor:frame.body.from.userid' not in monitor:
        monitor=maybe(monitor,'            sessionKey:route.sessionKey,text,mailBatch,hasMedia:mediaList.length>0}) : null;\n',
            '            sessionKey:route.sessionKey,text,mailBatch,hasMedia:mediaList.length>0}) : null;\n'+NOTE_CALL)
    if 'noteUserMessage, PAIRING_HINT } from "./utide-entry.mjs";' not in monitor:
        raise ValueError('可信任务标识导入未写入，停止升级。')
    if 'noteUserMessage({actor:' not in monitor:
        raise ValueError('可信任务标识调用未写入，停止升级。')
    monitor=maybe(monitor,'text, batchId: mailBatch?.batch_id || null}); } catch {}',
        'text, batchId: mailBatch?.batch_id || null, accountId:account.accountId, agentId:route.agentId,\n'
        '                bridgeConfig:config.plugins?.entries?.["utide-crm-tools"]?.config}); } catch {}')
    return monitor


def companion_updates(plugin):
    plan={}
    entry_helpers={'save-grant.mjs':'8da690fa2370edaaa71278ac45150cf8a915673b2e506136ea6b415a987768cd',
        'save-intent.mjs':'5ed29ff80ed1bba8d085d04a6e7dd04ce36ccfbfcacf6bb2b3be88d61032b878'}
    for name,previous in entry_helpers.items():
        target='dist/src/'+name
        expected=(ROOT/'modules/wecom_entry/runtime'/name).read_bytes()
        if (plugin/target).exists():
            installed=(plugin/target).read_bytes()
            if installed==expected: continue
            accepted={previous}
            if name=='save-grant.mjs':accepted.add('d08dadc29076716d9bd79f018372f28e67a65298c834ac696fc7cda78fe42fa8')
            if hashlib.sha256(installed).hexdigest() not in accepted:
                raise ValueError('未知入口依赖版本，停止升级：'+name)
        plan[target]=expected
    known={
        'utide-mail-batch.mjs':{'14676646c6175eb69fdd076c624a36b2dbe3947262f5a55b45487c28b8b7180e'},
        'utide-wecom-ui.mjs':{'91b3ffcb5c95c2a30c8566025624747091f4872346e333a4064c34207288ac88',
            '9247d6c9830d69fe794915307db4fea4dfd76ee23803feed458ff365ae1c5142',
            'ddc9bf9858b2cc223065362eed74ac59d43abb3cbfd921874bb3a41ed3915a93',
            '33f27cca9fd68193b575ff53fede31fc937509e293733cd192476035cda28912',
            'bfa0dff9508f23aee4d4b6cc090f007984b67a1e201ab2ebafc268b6d0367837'},
    }
    for name,hashes in known.items():
        target='dist/src/'+name
        installed=(plugin/target).read_bytes()
        expected=(ROOT/'openclaw-handoff/channel-ui'/name).read_bytes()
        if name=='utide-mail-batch.mjs':
            expected=expected.replace(b"'../../utide-crm-tools/bridge-routing.mjs'",b"'./utide-bridge-routing.mjs'")
            # Hashes above refer to source before its import is relocated for installation.
            original=installed.replace(b"'./utide-bridge-routing.mjs'",b"'../../utide-crm-tools/bridge-routing.mjs'")
        else: original=installed
        if installed==expected: continue
        if hashlib.sha256(original).hexdigest() not in hashes:
            raise ValueError('已有展示/名单helper不是已核对版本，请先核对，未修改：'+name)
        plan[target]=expected
    return plan


def build_patch(plugin, helper):
    plugin=Path(plugin).resolve()
    meta=json.loads((plugin/'package.json').read_text(encoding='utf-8'))
    if meta.get('name')!='@wecom/wecom-openclaw-plugin' or meta.get('version')!='2026.7.2':
        raise ValueError('只支持已核对的企微通道2026.7.2，未修改。')
    monitor=(plugin/'dist/src/monitor.js').read_text(encoding='utf-8')
    dm=(plugin/'dist/src/dm-policy.js').read_text(encoding='utf-8')
    if MARKER in monitor or MARKER in dm:
        if MARKER in monitor and MARKER in dm:
            installed=(plugin/HELPER).read_bytes()
            if installed==helper or hashlib.sha256(installed).hexdigest() in {V1_ENTRY_SHA256,V1_NO_WELCOME_ENTRY_SHA256,V2_WEATHER_ENTRY_SHA256,V2_SUMMARY_ENTRY_SHA256,V4_ENTRY_SHA256,V5_ENTRY_SHA256,ACCEPTANCE_V1_ENTRY_SHA256}:
                updated=upgrade_task_context(monitor)
                plan=companion_updates(plugin)
                if installed!=helper: plan[HELPER]=helper
                if updated!=monitor: plan['dist/src/monitor.js']=updated.encode()
                return plan
        raise ValueError('发现不同版本或不完整入口补丁，请核对备份，未修改。')
    if '// UTIDE_MAIL_BATCH_V2' not in monitor or '// UTIDE_WECOM_UI_V1' not in monitor:
        raise ValueError('请先安装已核对的名单V2与展示补丁，再安装入口补丁。')
    # Reuse exactly the native authorization logic; a welcome probe never creates a pairing request.
    dm=once(dm,'export async function checkDmPolicy(params) {',MARKER+'\nexport async function checkDmPolicy(params) {')
    dm=once(dm,'if (dmPolicy === "pairing") {','if (dmPolicy === "pairing") {\n        if (params.probeOnly) return { allowed: false };')
    monitor=once(monitor,'import { importMailBatch } from "./utide-mail-batch.mjs";',
        'import { importMailBatch } from "./utide-mail-batch.mjs";\n'+MARKER+'\nimport { isEntryTurn, entryRoute, classifyEntry, handleWelcome, attachmentIntake, applyTaskContext, noteUserMessage, PAIRING_HINT } from "./utide-entry.mjs";')
    monitor=once(monitor,'    // Step 3: DM Policy 访问控制检查（仅私聊）', '''    const utideEntryRoute = chatType === "direct"
        ? entryRoute({core:getWeComRuntime(),config,account,frame}) : null;
    const utideEntry = isEntryTurn(utideEntryRoute,chatType);
    // Step 3: DM Policy 访问控制检查（仅私聊）''')
    monitor=once(monitor,'''    if (!dmPolicyResult.allowed) {
        return null;
    }
    // Step 4: 下载并保存图片和文件''','''    if (!dmPolicyResult.allowed) {
        if (utideEntry && !dmPolicyResult.pairingSent) {
            await sendWeComReply({wsClient,frame,runtime,finish:true,text:
                account.config.dmPolicy === "pairing" ? "配对尚未完成，请按配对提示联系管理员批准；若未收到配对码，请联系管理员检查待配对记录。" : "当前机器人未开放你的访问权限，请联系管理员。"});
        }
        return null;
    }
    if (utideEntry) {
        const fixed = classifyEntry({text,hasMedia:imageUrls.length>0 || fileUrls.length>0,
            isEvent:body.msgtype === "event" || Boolean(body.quote)});
        if (fixed) {
            await sendWeComReply({wsClient,frame,runtime,text:fixed,finish:true});
            return null;
        }
    }
    // Step 4: 下载并保存图片和文件''')
    old='''    const mailBatch = await importMailBatch({ frame, account, config, mediaList, route, chatType, text });
    if (mailBatch) {
        const intakeText = mailBatch.message + "\\n这是文件接收结果。仅向用户说明接收情况并查看批次预览；不要自动生成、登记或确认草稿。";
        Object.assign(ctxPayload, { Body: intakeText, RawBody: intakeText, CommandBody: intakeText,
            MediaPath: undefined, MediaType: undefined, MediaPaths: undefined, MediaTypes: undefined, MediaUrls: undefined });
    }'''
    new='''    try {
        const entryEnabled = isEntryTurn(route,chatType);
        const mailBatch = await importMailBatch({ frame, account, config, mediaList, route, chatType, text,
            onProgress: entryEnabled ? (text) => sendWeComReply({wsClient,frame,runtime,text,streamId,finish:false}) : undefined });
        const intake = entryEnabled && frame.body.msgtype !== "event" ? attachmentIntake({accountId:account.accountId,actor:frame.body.from.userid,
            sessionKey:route.sessionKey,text,mailBatch,hasMedia:mediaList.length>0}) : null;
        if (frame.body.msgtype !== "event" && route?.sessionKey) {
            try { noteUserMessage({actor:frame.body.from.userid, sessionKey:route.sessionKey,
                text, batchId: mailBatch?.batch_id || null, accountId:account.accountId, agentId:route.agentId,
                bridgeConfig:config.plugins?.entries?.["utide-crm-tools"]?.config}); } catch {}
        }
        if (intake?.reply) {
            await sendWeComReply({wsClient,frame,runtime,text:intake.reply,streamId,finish:true});
            cleanupState();
            return;
        }
        if (intake?.text || mailBatch) {
            const intakeText = intake?.text || mailBatch.message;
            applyTaskContext(ctxPayload, intakeText);
        }
    } catch (error) {
        cleanupState();
        await sendWeComReply({wsClient,frame,runtime,streamId,finish:true,text:"附件接收未完成，请核对后重试；尚未进入业务对话。"});
        return;
    }'''
    monitor=once(monitor,old,new)
    monitor=once(monitor,'        // 监听普通消息', '''        // Welcome uses native authorization in probe mode, within the event response window.
        wsClient.on("event.enter_chat", async (frame) => {
            try {
                const route = entryRoute({core:getWeComRuntime(),config,account,frame});
                await handleWelcome({enabled:isEntryTurn(route,"direct"),frame,account,
                    checkAccess:(options) => checkDmPolicy({...options,wsClient,runtime}),
                    reply:(content) => wsClient.replyWelcome(frame,{msgtype:"text",text:{content}})});
            } catch { runtime.error?.("[utide-entry] Welcome could not be delivered."); }
        });
        // 监听普通消息''')
    return {**companion_updates(plugin),'dist/src/monitor.js':monitor.encode(),'dist/src/dm-policy.js':dm.encode(),HELPER:helper}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plugin-dir',required=True)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--backup-root')
    parser.add_argument('--node-container')
    args=parser.parse_args()
    if not args.plugin_dir.strip(): parser.error('插件目录不能为空。')
    plugin=Path(args.plugin_dir).resolve()
    helper=(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes()
    plan=build_patch(plugin,helper)
    if not plan:
        print('同版入口补丁已安装，未重复修改。');return
    command=['docker','exec','-i',args.node_container,'node'] if args.node_container else [shutil.which('node') or 'node']
    def check(data):
        subprocess.run(command+['--input-type=module','--check'],input=data,capture_output=True,check=True,timeout=20)
    for data in plan.values(): check(data)
    if not args.apply:
        print('入口顺序、通道结构及语法检查通过。仅检查，未修改。');return
    if not args.backup_root: parser.error('应用前必须指定 --backup-root。')
    backup=Path(args.backup_root)/('wecom-entry-before-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    apply_plan(plugin,plan,backup,check)
    print('入口补丁已写入，尚未重启。备份：'+str(backup))


if __name__=='__main__': main()
