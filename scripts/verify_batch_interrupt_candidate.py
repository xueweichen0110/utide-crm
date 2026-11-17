"""批次中断恢复验收（仅隔离环境，真实 PG + 真实 IMAP 草稿写入）。

流程：构造 3 行批次并审核 -> 子进程执行保存 -> 第一行成功后 SIGKILL ->
父进程恢复保存 -> 校验每行恰好 1 封草稿、第一行未重复执行。
只打印行状态与数量，不打印令牌、正文或凭证。
"""
import hashlib
import imaplib
import os
import secrets
import signal
import subprocess
import sys
import time
import uuid

sys.path.insert(0, '/app')

ACTOR = 'nep'
ADDRESS = 'nep@utidebio.com'
SUBJECT_PREFIX = 'candidate batch'


def store():
    from app.mail.batch_store import BatchStore
    return BatchStore()


def service():
    from app.mail.batch import BatchService
    return BatchService()


def draft_counts(subjects):
    from email.header import decode_header, make_header
    from app.mail.accounts import mail_environment
    env = mail_environment(ACTOR)
    client = imaplib.IMAP4_SSL('imap.exmail.qq.com', 993, timeout=20)
    client.login('nep@utidebio.com', env['WECOM_MAIL_APP_PASSWORD'])
    client.select(env['WECOM_MAIL_DRAFTS_FOLDER'])
    typ, data = client.search(None, 'ALL')
    ids = data[0].split() if data and data[0] else []
    titles = []
    for uid in ids:
        typ, item = client.fetch(uid, '(BODY.PEEK[HEADER.FIELDS (SUBJECT)])')
        raw = item[0][1].decode('utf-8', 'replace')
        value = raw.split(':', 1)[1].strip() if ':' in raw else raw.strip()
        try:
            titles.append(str(make_header(decode_header(value))).strip())
        except Exception:
            titles.append(value)
    client.logout()
    result = {subject: titles.count(subject) for subject in subjects}
    result['__total__'] = len(ids)
    return result


def build_batch(tag, claim=True):
    from app.access_control import load_principal
    from app.mail.batch import binding_fingerprint
    rows = [{'row_number': index + 2,
             'input': {'email': 'verify+batch%d-%s@example.invalid' % (index + 1, tag),
                       'company_name': 'Candidate Verify'},
             'state': 'ready', 'error': ''} for index in range(3)]
    preview = {'sheet': 'Sheet1',
               'file_hash': hashlib.sha256(('verify-%s' % tag).encode()).hexdigest(),
               'rows': rows}
    batch_id = store().create(ACTOR, ADDRESS, 'verify-%s.xlsx' % tag, preview)
    batch = store().get(ACTOR, ADDRESS, batch_id)
    subjects = {}
    for index, row in enumerate(sorted(batch['items'], key=lambda item: item['row_number'])):
        subject = '%s %s row %d' % (SUBJECT_PREFIX, tag, index + 1)
        subjects[row['id']] = subject
        store().set_item(ACTOR, ADDRESS, batch_id, row['id'], subject=subject,
                         body='Candidate isolation verification draft, do not send.',
                         state='suggested')
    batch = store().get(ACTOR, ADDRESS, batch_id)
    principal = load_principal(ACTOR)
    snapshots = []
    for row in sorted(batch['items'], key=lambda item: item['row_number']):
        payload = dict(to=row['input']['email'], subject=row['subject'], body=row['body'],
                       company_name=row['input'].get('company_name'))
        action = service().pilot.prepare_action(principal, ADDRESS, payload)
        action.pop('_confirmation_token', None)
        snapshots.append(dict(id=row['id'], version=row['version'],
                              payload=action['payload'], target_hash=action['target_hash']))
    token = 'mb.' + secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    store().set_batch(ACTOR, ADDRESS, batch_id, 'review', snapshots, digest,
                      binding_fingerprint(ACTOR))
    claimed = bool(store().claim_confirmation(ACTOR, ADDRESS, digest)) if claim else False
    return batch_id, subjects, claimed, digest


def states(batch_id):
    batch = store().get(ACTOR, ADDRESS, batch_id)
    return {row['id']: row['state'] for row in batch['items']}, batch['state']


def version_check():
    from app.db import get_connection
    tag = uuid.uuid4().hex[:6]
    batch_id, subjects, _, digest = build_batch(tag, claim=False)
    items = store().get(ACTOR, ADDRESS, batch_id)['items']
    target = sorted(items, key=lambda item: item['row_number'])[0]
    with get_connection() as conn:
        conn.execute('UPDATE mail_batch_items SET version=version+1 WHERE batch_id=%s AND id=%s',
                     (batch_id, target['id']))
    claimed = bool(store().claim_confirmation(ACTOR, ADDRESS, digest))
    print('batch', batch_id, 'claimed', claimed)
    before = draft_counts(list(subjects.values())).get('__total__', 0)
    service().save(ACTOR, ADDRESS, batch_id)
    final, batch_state = states(batch_id)
    after = draft_counts(list(subjects.values())).get('__total__', 0)
    print('states_final', [final[key] for key in sorted(final)], 'batch', batch_state,
          'drafts', before, '->', after)
    failures = []
    if not claimed:
        failures.append('审核后的确认未被领取')
    if after != before:
        failures.append('版本变化后仍写入了草稿: %s -> %s' % (before, after))
    if batch_state == 'done':
        failures.append('版本变化后批次不应标记完成')
    if failures:
        for item in failures:
            print('FAIL', item)
        return 1
    print('OK 审核后行版本变化被拒绝，未写草稿')
    return 0


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--child':
        service().save(ACTOR, ADDRESS, sys.argv[2])
        return 0
    if len(sys.argv) == 2 and sys.argv[1] == '--version-check':
        return version_check()

    tag = uuid.uuid4().hex[:6]
    batch_id, subjects, claimed, _ = build_batch(tag)
    print('batch', batch_id, 'claimed', claimed)
    if not claimed:
        print('FAIL 批次确认未被领取')
        return 1
    before = draft_counts(list(subjects.values()))
    before_total = before.get('__total__', 0)
    print('drafts_before', before_total)

    child = subprocess.Popen([sys.executable, os.path.abspath(__file__), '--child', batch_id])
    killed_at = ''
    deadline = time.time() + 180
    while time.time() < deadline:
        current, batch_state = states(batch_id)
        created = [key for key, value in current.items() if value == 'draft_created']
        unfinished = [key for key, value in current.items() if value not in ('draft_created',)]
        if created and unfinished:
            os.kill(child.pid, signal.SIGKILL)
            killed_at = 'after_first_row'
            break
        if child.poll() is not None:
            break
        time.sleep(0.05)
    child.wait()
    current, batch_state = states(batch_id)
    print('killed', killed_at or 'no', 'states_after_kill',
          [current[key] for key in sorted(current)], 'batch', batch_state)

    service().save(ACTOR, ADDRESS, batch_id)
    final, batch_state = states(batch_id)
    print('states_final', [final[key] for key in sorted(final)], 'batch', batch_state)

    after = draft_counts(list(subjects.values()))
    after_total = after.get('__total__', 0)
    print('draft_counts', {key: value for key, value in after.items() if key != '__total__'},
          'total', after_total)

    failures = []
    if not killed_at:
        failures.append('未能在第一行完成后中断保存进程')
    if batch_state != 'done':
        failures.append('恢复后批次状态不是 done: %s' % batch_state)
    if any(value != 'draft_created' for value in final.values()):
        failures.append('恢复后仍有行未完成: %s' % final)
    if any(after.get(subject, 0) != 1 for subject in subjects.values()):
        failures.append('存在重复或缺失草稿: %s' % after)
    if after_total - before_total != 3:
        failures.append('草稿增量不是 3: %s' % (after_total - before_total))
    if failures:
        for item in failures:
            print('FAIL', item)
        return 1
    print('OK 批次中断后恢复：成功行不重复，未完成行补齐')
    return 0


if __name__ == '__main__':
    sys.exit(main())
