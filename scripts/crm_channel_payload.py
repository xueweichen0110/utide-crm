"""One explicit source list for CRM and send-authorization channel dependencies."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SOURCES={
 'dist/src/conversation.mjs':'utide-crm-tools/conversation.mjs',
 'dist/src/crm-review.mjs':'utide-crm-tools/crm-review.mjs',
 'dist/src/review-card.mjs':'utide-crm-tools/review-card.mjs',
 'dist/src/review-renderer.mjs':'utide-crm-tools/review-renderer.mjs',
 'dist/src/customer-query.mjs':'modules/wecom_entry/runtime/customer-query.mjs',
 'dist/src/utide-conversation-channel.mjs':'modules/wecom_entry/runtime/conversation-channel.mjs',
 'dist/src/utide-entry.mjs':'modules/wecom_entry/runtime/entry.mjs',
 'dist/src/save-intent.mjs':'modules/wecom_entry/runtime/save-intent.mjs',
 'dist/src/mail-review.mjs':'utide-crm-tools/mail-review.mjs',
 'dist/src/save-grant.mjs':'modules/wecom_entry/runtime/save-grant.mjs',
 'dist/src/utide-bridge-routing.mjs':'utide-crm-tools/bridge-routing.mjs',
}

def channel_payload(root=ROOT):
    output={}
    replacements={
      '../../../utide-crm-tools/conversation.mjs':'./conversation.mjs',
      '../../../utide-crm-tools/crm-review.mjs':'./crm-review.mjs',
      '../../../utide-crm-tools/review-card.mjs':'./review-card.mjs',
      '../../../utide-crm-tools/review-renderer.mjs':'./review-renderer.mjs',
      '../../../utide-crm-tools/bridge-routing.mjs':'./utide-bridge-routing.mjs',
      '../../../utide-crm-tools/mail-review.mjs':'./mail-review.mjs',
      './entry.mjs':'./utide-entry.mjs',
    }
    for target,source in SOURCES.items():
        data=(root/source).read_bytes().replace(b'\r\n',b'\n')
        for old,new in replacements.items():data=data.replace(("'"+old+"'").encode(),("'"+new+"'").encode())
        if b'../../../utide-crm-tools/' in data:raise ValueError('Unresolved repository import: '+target)
        output[target]=data
    return output
