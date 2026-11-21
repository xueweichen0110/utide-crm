"""Follow-up accepts real sent and received messages."""


def is_actual_sent(row):
    return (row.get('direction')=='outbound' and row.get('event_kind')=='sent'
            and row.get('sent_at') is not None)


def in_followup_scope(cur,row,actor,mailbox):
    return is_actual_sent(row) or (
        row.get('direction') == 'inbound' and row.get('received_at') is not None
    )
