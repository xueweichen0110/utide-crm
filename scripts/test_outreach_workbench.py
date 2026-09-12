"""Offline regression tests: no DB, mailbox, AI, or WeCom connections."""
import unittest
from email.message import EmailMessage
from datetime import datetime, timezone
from app.agent.outreach import header_kind, message_id, occurred_at, record_headers
from app.agent.service import LocalAgentService
from scripts.test_local_agent import FakeRepository
from scripts.monitor_wecom_email_replies import fetch_headers


class Repository(FakeRepository):
    def get_user(self, user):
        if user == 'sales':
            return {'role': 'sales', 'is_active': True}
        return super().get_user(user)

    def followup_queue(self, queue):
        return [{'screening_id': 'LS-000001', 'next_action': queue}]

    def review_outreach(self, **kwargs):
        return 1


class Tests(unittest.TestCase):
    def test_ledger_replay_and_older_thread(self):
        class Conn:
            def __init__(self): self.events = []; self.updates = []
            def cursor(self, **kwargs): return Cursor(self)
        class Cursor:
            def __init__(self, conn): self.conn = conn; self.rows = []; self.rowcount = 0
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def execute(self, sql, params=None):
                if params:
                    assert sql.count('%s') == len(params)
                self.rowcount = 0
                if 'INSERT INTO outreach_email_events' in sql:
                    lead, box, mid, kind, when = params
                    if not any(e['message_id'] == mid and e['lead_id'] == lead for e in self.conn.events):
                        self.conn.events.append(dict(lead_id=lead, message_id=mid, event_kind=kind, occurred_at=when))
                        self.rowcount = 1
                elif 'SELECT message_id, lead_id' in sql:
                    self.rows = [(e['message_id'], e['lead_id']) for e in self.conn.events if e['event_kind'] == 'sent']
                elif 'SELECT * FROM outreach_email_events' in sql:
                    self.rows = sorted(self.conn.events, key=lambda e: e['occurred_at'])
                elif 'UPDATE lead_screening_results' in sql:
                    self.conn.updates.append(params)
            def fetchall(self): return self.rows
        def msg(mid, day, ref=None):
            m = EmailMessage(); m['Message-ID'] = f'<{mid}>'; m['To'] = 'one@example.com'
            m['Date'] = f'Fri, 0{day} Sep 2026 00:00:00 +0000'
            if ref: m['In-Reply-To'] = f'<{ref}>'
            return m
        conn = Conn(); leads = [{'id': 1, 'contact_email': 'one@example.com'}]
        sent = [msg('OLD', 1), msg('NEW', 2)]
        reply = msg('REPLY', 3, 'OLD')
        first = record_headers(conn, 'box', leads, sent, [reply])
        self.assertEqual(first['sent_matches'], 2)
        self.assertEqual(first['reply_matches'], 1)
        self.assertEqual(conn.updates[-1][0], 2)
        second = record_headers(conn, 'box', leads, sent, [reply])
        self.assertEqual(second['changed_leads'], 0)
        self.assertEqual(len(conn.events), 3)

    def test_classification(self):
        msg = EmailMessage()
        self.assertEqual(header_kind(msg), 'reply_unreviewed')
        msg['Auto-Submitted'] = 'auto-replied'
        self.assertEqual(header_kind(msg), 'auto_reply')
        msg['Content-Type'] = 'multipart/report; report-type=delivery-status'
        self.assertEqual(header_kind(msg), 'failure_notice')
        self.assertEqual(message_id('<ABC@domain>'), 'ABC@domain')
        self.assertIsNone(occurred_at(msg))

    def test_permissions_and_confirmation(self):
        agent = LocalAgentService(Repository(), lambda *a: self.fail('unexpected external action'))
        self.assertEqual(agent.handle('今日待跟进', actor_userid='sales')['type'], 'forbidden')
        self.assertEqual(agent.handle('今日待跟进', actor_userid='QiGang')['data'][0]['next_action'], 'due')
        pending = agent.handle('禁止触达 LS-000001', actor_userid='QiGang')
        token = pending['confirmation_token']
        self.assertEqual(agent.handle('', token)['type'], 'forbidden')
        self.assertEqual(agent.handle('', token, actor_userid='QiGang')['type'], 'result')
        self.assertEqual(agent.handle('', token, actor_userid='QiGang')['type'], 'error')

    def test_read_only_mailbox(self):
        class Mailbox:
            def select(self, folder, readonly):
                assert readonly is True
                return 'OK', []
            def search(self, *args):
                return 'OK', [b'1']
            def fetch(self, number, fields):
                assert 'BODY.PEEK[HEADER.FIELDS' in fields
                assert 'AUTO-SUBMITTED' in fields
                return 'OK', [(b'1', b'Message-ID: <x>\r\n\r\n')]
        self.assertEqual(len(fetch_headers(Mailbox(), 'INBOX', datetime.now(timezone.utc))), 1)

    def test_skip_ambiguous_email(self):
        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def execute(self, sql, params=None):
                assert 'INSERT' not in sql
            def fetchall(self): return []
        class Conn:
            def cursor(self, **kwargs): return Cursor()
        msg = EmailMessage()
        msg['To'] = 'shared@example.com'
        msg['Message-ID'] = '<one>'
        msg['Date'] = 'Fri, 04 Sep 2026 00:00:00 +0000'
        leads = [{'id': i, 'contact_email': 'shared@example.com'} for i in (1, 2)]
        self.assertEqual(record_headers(Conn(), 'sender', leads, [msg], [])['sent_matches'], 0)


if __name__ == '__main__':
    unittest.main()
