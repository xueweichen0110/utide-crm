"""Guarded monitor transform: reserve attachment identity before download, bind after registration."""
from scripts.patch_wecom_ui import once
MARKER='// UTIDE_ATTACHMENT_ORDER_V1'

def patch_monitor(source):
    if MARKER in source:
        if not all(x in source for x in ('utideBoundFile','attachmentOrder.ready','attachmentOrder.receive')):raise ValueError('Incomplete attachment-order patch')
        return source
    if not all(x in source for x in ('// UTIDE_ENTRY_V1','// UTIDE_CONVERSATION_V1','conversationInput','const mailBatch = await importMailBatch')):
        raise ValueError('Verified entry and conversation baseline required')
    source=once(source,'import * as os from "os";',MARKER+'\nimport {attachmentOrder} from "./attachment-order.mjs";\nimport * as os from "os";')
    source=once(source,'    // Step 4: 下载并保存图片和文件', '''    let utideBoundFile=null;
    if (utideEntry && body.msgtype !== "event") {
        const notify=(text)=>{void wsClient.sendMessage(chatId,{msgtype:"markdown",markdown:{content:text}}).catch(()=>runtime.error?.("附件等待提示发送失败"));};
        const result=attachmentOrder.receive({account:account.accountId,agent:utideEntryRoute.agentId,
            actor:body.from.userid,session:utideEntryRoute.sessionKey,event:messageId,
            text,explicitReference:Boolean(body.quote),hasFile:fileUrls.length>0,fileCount:fileUrls.length,notify});
        const timer=setTimeout(()=>attachmentOrder.prune(),30100);timer.unref?.();
        if(result.hold){
            noteUserMessage({actor:body.from.userid,sessionKey:utideEntryRoute.sessionKey,text,
                accountId:account.accountId,agentId:utideEntryRoute.agentId,
                bridgeConfig:config.plugins?.entries?.['utide-crm-tools']?.config});
            if(result.reply)await sendWeComReply({wsClient,frame,runtime,text:result.reply,finish:true});
            return null;
        }
        utideBoundFile=result.bound || null;
    }
    // Step 4: 下载并保存图片和文件''')
    source=once(source,'    catch (err) {\n        if (err instanceof MediaOversizeError)', '''    catch (err) {
        if(utideEntry){
            const failed=attachmentOrder.ready({account:account.accountId,agent:utideEntryRoute.agentId,
                actor:body.from.userid,session:utideEntryRoute.sessionKey,event:messageId,error:true});
            if(failed.reply)await sendWeComReply({wsClient,frame,runtime,text:failed.reply,finish:true});
        }
        if (err instanceof MediaOversizeError)''')
    source=once(source,'        mediaList,\n        quoteContent,\n        messageId,','        mediaList,\n        utideBoundFile,\n        utideAttachmentReserved:utideEntry && fileUrls.length>0,\n        quoteContent,\n        messageId,')
    source=once(source,'    const { frame, account, config, runtime, wsClient, text, mediaList, quoteContent, messageId, chatId, reqId, } = entry;',
        '    let { frame, account, config, runtime, wsClient, text, mediaList, quoteContent, messageId, chatId, reqId, } = entry;')
    source=once(source,'const mailBatch = await importMailBatch','const mailBatch = entry.utideBoundFile || await importMailBatch')
    anchor='        if (await conversationInput('
    index=source.find(anchor)
    if index<0:raise ValueError('Missing conversation input anchor')
    source=source[:index]+'''        if (entryEnabled && entry.utideAttachmentReserved && !entry.utideBoundFile) {
            const ordered=attachmentOrder.ready({account:account.accountId,agent:route.agentId,
                actor:frame.body.from.userid,session:route.sessionKey,event:messageId,file:mailBatch,error:!mailBatch || mailBatch.error});
            if(ordered.skip || ordered.waiting){
                if(ordered.reply)await sendWeComReply({wsClient,frame,runtime,text:ordered.reply,finish:true});
                cleanupState();return;
            }
            if(ordered.text){text=ordered.text;entry.text=text;}
        }
'''+source[index:]
    return source
