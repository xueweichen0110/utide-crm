"""Shared deterministic checks for the current single or batch send snapshot."""
import re
from app.mail.pilot import RECIPIENT_RE


def quality_issues(payload, expected_to=None):
    issues = []
    recipient = payload.get('to', '').strip()
    if not RECIPIENT_RE.fullmatch(recipient):
        issues.append('recipient_invalid')
    if expected_to and recipient.casefold() != expected_to.strip().casefold():
        issues.append('recipient_changed')
    subject, body = payload.get('subject', ''), payload.get('body', '')
    if not subject.strip() or not body.strip():
        issues.append('empty_content')
    if re.search(r'[\x00-\x1f\x7f]', subject) or '\x00' in body:
        issues.append('invalid_control_character')
    if re.search(r'\{\{[^}]+\}\}|\[(?:name|company|recipient|姓名|公司|待补)[^\]]*\]|待补充|待填写|\bTODO\b|<insert\b',
                 subject + '\n' + body, re.I):
        issues.append('placeholder')
    return issues
