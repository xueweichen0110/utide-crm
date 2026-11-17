"""可信地址角色解析：To 与 Cc 分开，本方地址与抄送不进入触达分母。"""


def metadata(row):
    value = row.get('raw_data')
    return value if isinstance(value, dict) else {}


def address_roles(row):
    """Return (to, cc, verified). History without evidence stays unverified."""
    headers = metadata(row).get('address_headers_v1')
    verified = isinstance(headers, dict) and all(
        isinstance(headers.get(key), list)
        and all(isinstance(item, str) for item in headers[key])
        for key in ('to', 'cc'))
    if verified:
        return headers['to'], headers['cc'], True
    return list(row.get('recipient_emails') or []), [], False


def outbound_recipients(row):
    """Unique, lower-cased To addresses excluding Cc, self mailbox and own sender."""
    to, cc, verified = address_roles(row)
    own = {
        str(row.get('mailbox') or '').strip().casefold(),
        str(row.get('sender_email') or '').strip().casefold(),
    }
    cc_keys = {str(value).strip().casefold() for value in cc}
    result = []
    for value in to:
        address = str(value or '').strip().casefold()
        if not address or address in own or (verified and address in cc_keys):
            continue
        if address not in result:
            result.append(address)
    return result, verified
