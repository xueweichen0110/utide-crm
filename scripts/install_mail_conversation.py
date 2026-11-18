"""Preview-first addition to the existing official WeCom 2026.7.2 entry patch."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from scripts.patch_wecom_ui import once, apply_plan
from modules.wecom_entry.tools.patch_channel import NOTE_CALL

ROOT=Path(__file__).resolve().parents[1]
MARKER='// UTIDE_CONVERSATION_V1'
PREVIOUS_ENTRY='3538c9e38e82abe6a7c28a37fdccef0f20a2bffbc220e26a4f7b5d8882d136a7'
digest=lambda data:hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()

def patch_monitor(source):
    if MARKER in source:
        if not all(s in source for s in ('conversationInput','conversationFinished','conversationLifecycle','utideExpectedSession:row.session')):
            raise ValueError('Incomplete conversation patch')
        return source
    if not all(s in source for s in ('// UTIDE_ENTRY_V1','noteUserMessage','applyTaskContext','enqueueWeComChatTask')):
        raise ValueError('Verified entry/queue hooks required')
    source=once(source,NOTE_CALL,'')
    source=once(source,'import * as os from "os";',MARKER+'\nimport {conversationInput,conversationFinished,conversationLifecycle} from "./utide-conversation-channel.mjs";\nimport * as os from "os";')
    source=once(source,'        const intake = entryEnabled && frame.body.msgtype !== "event" ?', '''        if (await conversationInput({entry,route,ctxPayload,chatType,batchId:mailBatch?.batch_id || null,
            send:(text)=>wsClient.sendMessage(chatId,{msgtype:"markdown",markdown:{content:text}})})) {
            cleanupState();return;
        }
        const intake = !entry.utideResumed && entryEnabled && frame.body.msgtype !== "event" ?''')
    source=once(source,'    const state = { accumulatedText: "", streamId };',
        '    const state = { accumulatedText: "", streamId, streamExpired:Boolean(entry.utideContinuation) };')
    source=once(source,'if (!isShowThink && state.streamId && !state.accumulatedText)',
        'if (!isShowThink && !state.streamExpired && state.streamId && !state.accumulatedText)')
    source=once(source,'                onError: (err, info) => {',
        '                onError: (err, info) => {\n                    state.utideDispatchFailed=true;')
    source=once(source,'        await finishThinkingStream(ctx);\n        safeCleanup();',
        '        await finishThinkingStream(ctx);\n        state.utideDispatchSucceeded=!state.utideDispatchFailed;\n        safeCleanup();')
    source=once(source,'            onCleanup: cleanupState,\n        });', '''            onCleanup: cleanupState,
        });
        if (state.utideDispatchSucceeded && isEntryTurn(route,chatType)) await conversationFinished(account,route,frame.body.from.userid,
            (text)=>wsClient.sendMessage(resolvedChatId,{msgtype:"markdown",markdown:{content:text}}));''')
    source=once(source,'        // 防止 cleanup 被多次调用', '''        const utideConversations=conversationLifecycle({account,
            send:(chatId,text)=>wsClient.sendMessage(chatId,{msgtype:"markdown",markdown:{content:text}}),
            enqueue:(chatId,task)=>enqueueWeComChatTask({accountId:account.accountId,chatId,task}),
            log:(text)=>runtime.error?.(text),
            run:async(row,next)=>{
                const id=generateReqId("choice");
                const frame={headers:{req_id:id},body:{msgtype:"text",msgid:id,chattype:"single",chatid:row.chatId,
                    from:{userid:row.actor},text:{content:next.text}}};
                const access=await checkDmPolicy({senderId:row.actor,isGroup:false,account,config,runtime,wsClient,frame,probeOnly:true});
                if(!access.allowed)throw new Error("Continuation access revoked");
                await processWeComMessageNow({frame,account,config,runtime,wsClient,text:next.text,mediaList:[],quoteContent:"",
                    messageId:id,chatId:row.chatId,reqId:id,utideContinuation:next,
                    utideExpectedSession:row.session,utideExpectedAgent:row.agent});
            }});
        // 防止 cleanup 被多次调用''')
    source=once(source,'            cleanedUp = true;\n            stopMessageStateCleanup();',
        '            cleanedUp = true;\n            utideConversations.disconnected();\n            stopMessageStateCleanup();')
    source=once(source,'            setWeComWebSocket(account.accountId, wsClient);',
        '            setWeComWebSocket(account.accountId, wsClient);\n            void utideConversations.connected().catch(()=>runtime.error?.("待答状态恢复失败，未自动执行。"));')
    source=once(source,'        wsClient.on("disconnected", (reason) => {',
        '        wsClient.on("disconnected", (reason) => {\n            utideConversations.disconnected();')
    return source

def build_plan(plugin):
    plugin=Path(plugin).resolve()
    meta=json.loads((plugin/'package.json').read_text(encoding='utf-8'))
    if (meta.get('name'),meta.get('version'))!=('@wecom/wecom-openclaw-plugin','2026.7.2'):
        raise ValueError('Only official WeCom 2026.7.2 is supported')
    monitor=plugin/'dist/src/monitor.js'
    updated=patch_monitor(monitor.read_text(encoding='utf-8')).encode()
    entry=(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes()
    current=(plugin/'dist/src/utide-entry.mjs').read_bytes()
    if digest(current) not in {PREVIOUS_ENTRY,digest(entry)}:raise ValueError('Unknown entry helper; unchanged')
    adapter=(ROOT/'modules/wecom_entry/runtime/conversation-channel.mjs').read_bytes().replace(
        b"'../../../utide-crm-tools/conversation.mjs'",b"'./conversation.mjs'").replace(b"'./entry.mjs'",b"'./utide-entry.mjs'")
    files={'dist/src/monitor.js':updated,'dist/src/utide-entry.mjs':entry,
           'dist/src/utide-conversation-channel.mjs':adapter,
           'dist/src/conversation.mjs':(ROOT/'utide-crm-tools/conversation.mjs').read_bytes()}
    for name,data in files.items():
        target=plugin/name
        if target.is_symlink() or not target.resolve().is_relative_to(plugin):raise ValueError('Unsafe target')
        if name.endswith(('conversation.mjs','conversation-channel.mjs')) and target.exists() and target.read_bytes()!=data:
            raise ValueError('Unknown existing conversation helper; unchanged')
    return {name:data for name,data in files.items() if not (plugin/name).exists() or (plugin/name).read_bytes()!=data}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plugin-dir',required=True);parser.add_argument('--apply',action='store_true')
    parser.add_argument('--node-container');parser.add_argument('--backup-root',default='/root/utide-mail-backups')
    args=parser.parse_args();plugin=Path(args.plugin_dir).resolve();plan=build_plan(plugin)
    def check(data):
        command=['docker','exec','-i',args.node_container,'node'] if args.node_container else ['node']
        subprocess.run(command+['--input-type=module','--check'],input=data,capture_output=True,check=True,timeout=20)
    for data in plan.values():check(data)
    if not args.apply:print('Verified conversation patch; preview only. Files: '+', '.join(plan));return
    if not plan:print('Already installed.');return
    if build_plan(plugin)!=plan:raise ValueError('Source changed')
    backup=Path(args.backup_root)/('conversation-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    apply_plan(plugin,plan,backup,check)
    print('Installed, gateway not restarted. Backup: '+str(backup))

if __name__=='__main__':main()
