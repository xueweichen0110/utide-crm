"""Identify the failing entry stage without logging payloads or claiming rollback."""
from scripts.patch_wecom_ui import once
MARKER='// UTIDE_CRM_ENTRY_ERRORS_R12_2'

def patch_monitor(source):
    if MARKER in source:return source
    source=once(source,'    // Upload uses trusted channel media and sender, never model-supplied paths.\n    try {',
        '    // Upload uses trusted channel media and sender, never model-supplied paths.\n    '+MARKER+'\n    let utideEntryStage="attachment";\n    try {')
    source=once(source,'        if (await conversationInput({entry,route,ctxPayload,chatType,',
        '        utideEntryStage="conversation";\n        if (await conversationInput({entry,route,ctxPayload,chatType,')
    source=once(source,'text:"附件接收未完成，请核对后重试；尚未进入业务对话。"',
        'text:utideEntryStage==="attachment"?"附件接收未完成，请核对后重试。":"对话续接或确认卡片处理失败，请先核对本批次结果；已保存记录不会因此撤销，请勿重复录入整批。"')
    source=once(source,'    } catch (error) {\n        cleanupState();\n        await sendWeComReply({wsClient,frame,runtime,streamId,finish:true,text:utideEntryStage',
        '    } catch (error) {\n        runtime.error?.(`[utide-entry] stage=${utideEntryStage} type=${error?.name||"Error"}`);\n        cleanupState();\n        await sendWeComReply({wsClient,frame,runtime,streamId,finish:true,text:utideEntryStage')
    return source
