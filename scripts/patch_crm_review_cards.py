"""Add card transport only to the existing CRM conversation hooks."""
from scripts.patch_wecom_ui import once
MARKER='// UTIDE_CRM_REVIEW_CARDS_R12'

def patch_monitor(source):
    if MARKER in source:
        if 'createReviewSender' not in source:raise ValueError('Incomplete CRM card patch')
        return source
    if '// UTIDE_CONVERSATION_V1' not in source:raise ValueError('Conversation patch required')
    source=once(source,'import {conversationInput,conversationFinished,conversationLifecycle} from "./utide-conversation-channel.mjs";',
                MARKER+'\nimport {createReviewSender} from "./review-card.mjs";\nimport {conversationInput,conversationFinished,conversationLifecycle} from "./utide-conversation-channel.mjs";')
    for message_type,body in [('markdown','markdown'),('text','text')]:
        source=source.replace(f'send:(text)=>wsClient.sendMessage(chatId,{{msgtype:"{message_type}",{body}:{{content:text}}}})',
                              'send:createReviewSender(wsClient,frame,chatId)')
        source=source.replace(f'(text)=>wsClient.sendMessage(resolvedChatId,{{msgtype:"{message_type}",{body}:{{content:text}}}})',
                              'createReviewSender(wsClient,frame,resolvedChatId)')
    source=once(source,'const utideConversations=conversationLifecycle({account,',
                'const utideConversations=conversationLifecycle({account,\n            reviewSender:(chatId)=>createReviewSender(wsClient,null,chatId),')
    if 'send:createReviewSender(wsClient,frame,chatId)' not in source or 'createReviewSender(wsClient,frame,resolvedChatId)' not in source:
        raise ValueError('Unknown conversation sender; no partial patch')
    return source
