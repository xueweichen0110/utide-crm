"""Synthetic tests for channel-issued draft-saving authorization. No mailbox, no database."""
import base64
import hashlib
import hmac
import json
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.access_control import Principal
from app.mail.pilot import PilotService
from app.mail.auto_save import verify_save_grant, grant_allows_saving
from tests.test_mail_pilot import FakeStore, FakeMailbox, CONFIG
from tests.test_mail_batch import MemoryBatches, Inline


def b64u(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def make_grant(key, actor, intent='save', task='task-1', session='session-1',
               now=None, ttl_ms=600000):
    now = int((now or time.time()) * 1000)
    payload = b64u(json.dumps({'v': 1, 'actor': actor, 'session': session, 'task': task,
                               'intent': intent, 'jti': 'jti-1', 'iat': now, 'exp': now + ttl_ms}).encode())
    signature = b64u(hmac.new(key, f'utide-save-grant-v1\n{payload}'.encode(), hashlib.sha256).digest())
    return f'v1.{payload}.{signature}'


class GrantVerificationTests(unittest.TestCase):
    key = b'synthetic-bridge-key'

    def setUp(self):
        self.patcher = patch('app.mail.auto_save.bridge_key', lambda: self.key)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.now = time.time()

    def headers(self, token):
        return {'x-utide-grant': token} if token else {}

    def test_valid_grant_is_accepted(self):
        grant = verify_save_grant(self.headers(make_grant(self.key, 'pilot-a', now=self.now)), 'pilot-a', now=self.now)
        self.assertTrue(grant)
        self.assertEqual(grant['intent'], 'save')
        self.assertEqual(grant['task'], 'task-1')

    def test_no_header_means_no_auto_save(self):
        self.assertIsNone(verify_save_grant({}, 'pilot-a', now=self.now))
        self.assertFalse(grant_allows_saving({}, 'pilot-a', now=self.now))

    def test_other_actor_expired_and_tampered_grants_are_rejected(self):
        token = make_grant(self.key, 'pilot-a', now=self.now)
        self.assertIsNone(verify_save_grant(self.headers(token), 'pilot-b', now=self.now))
        self.assertIsNone(verify_save_grant(self.headers(token), 'pilot-a', now=self.now + 3600))
        head, payload, signature = token.split('.')
        self.assertIsNone(verify_save_grant(self.headers(f'{head}.{payload}.{signature[:-2]}zz'), 'pilot-a', now=self.now))
        self.assertIsNone(verify_save_grant(self.headers('v1.bad.token'), 'pilot-a', now=self.now))
        self.assertIsNone(verify_save_grant(self.headers(make_grant(b'other-key', 'pilot-a', now=self.now)), 'pilot-a', now=self.now))

    def test_no_save_intent_never_allows_saving(self):
        token = make_grant(self.key, 'pilot-a', intent='no_save', now=self.now)
        grant = verify_save_grant(self.headers(token), 'pilot-a', now=self.now)
        self.assertEqual(grant['intent'], 'no_save')
        self.assertFalse(grant_allows_saving(self.headers(token), 'pilot-a', now=self.now))

    def test_grant_issued_in_the_future_is_rejected(self):
        token = make_grant(self.key, 'pilot-a', now=self.now + 3600)
        self.assertIsNone(verify_save_grant(self.headers(token), 'pilot-a', now=self.now))


class AutoSaveDraftTests(unittest.TestCase):
    def test_saved_draft_keeps_trusted_turn_binding_without_changing_dedupe(self):
        grant={'actor':'pilot-a','intent':'save','session':'s','task':'t','iat':1234}
        bound=self.pilot.prepare_action(self.p,'a@example.test',dict(self.draft),grant=grant)
        plain=self.pilot.prepare_action(self.p,'a@example.test',dict(self.draft))
        self.assertEqual(bound['payload']['_mail_origin'],{'session':'s','task':'t','iat':1234})
        self.assertEqual(bound['dedupe_hash'],plain['dedupe_hash'])
        self.assertNotIn('_mail_origin',plain['payload'])

    def setUp(self):
        env = patch.dict('os.environ', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG, 'UTIDE_MAIL_PILOT_USERS': 'pilot-a,pilot-b'})
        env.start(); self.addCleanup(env.stop)
        self.p = Principal('pilot-a', None, 'A', frozenset({('mail:a@example.test', 'read_own'), ('mail:a@example.test', 'write_own')}))
        self.store = FakeStore(); self.box = FakeMailbox()
        self.pilot = PilotService(self.store, lambda uid: self.p, lambda uid: (self.box, 'Drafts'), lambda uid: '')
        self.draft = {'action': 'draft', 'subject': 'Samples', 'body': 'Hello', 'to': 'client@example.test'}

    def test_authorized_generation_saves_immediately_without_a_token(self):
        result = self.pilot.save_reviewed(self.p, dict(self.draft), grant={'intent': 'save', 'task': 't'})
        self.assertEqual(result['state'], 'draft_created')
        self.assertEqual(len(self.box.appended), 1)
        self.assertIn('未发送', result['message'])

    def test_repeated_identical_save_does_not_create_a_second_draft(self):
        self.pilot.save_reviewed(self.p, dict(self.draft), grant={'intent': 'save'})
        self.box.source=self.box.appended[0]
        again = self.pilot.save_reviewed(self.p, dict(self.draft), grant={'intent': 'save'})
        self.assertEqual(again['state'], 'draft_created')
        self.assertEqual(len(self.box.appended), 1)

    def test_missing_recipient_is_saved_and_marked(self):
        from email.parser import BytesParser
        data = dict(self.draft, to='', company_name='Acme')
        result = self.pilot.save_reviewed(self.p, data)
        self.assertEqual(result['state'], 'draft_created')
        from email.header import decode_header, make_header
        saved = BytesParser().parsebytes(self.box.appended[0])
        self.assertIn('待补收件人', str(make_header(decode_header(saved['Subject']))))
        self.assertIsNone(saved['To'])

    def test_omitted_recipient_uses_same_validation_as_normal_draft_entry(self):
        data=dict(self.draft);data.pop('to')
        self.assertEqual(self.pilot.save_reviewed(self.p,data)['state'],'draft_created')
        with self.assertRaises(ValueError):
            self.pilot.save_reviewed(self.p,dict(data,body='x'*30001))

    def test_explicit_no_save_returns_content_without_persisting(self):
        result = self.pilot.preview_only(self.p, dict(self.draft), grant={'intent': 'no_save'})
        self.assertEqual(result['state'], 'preview_only')
        self.assertEqual(self.box.appended, [])
        self.assertEqual(self.store.actions, {})
        self.assertIn('Hello', result['message'])

    def test_saving_still_requires_the_persons_own_mailbox_write_grant(self):
        readonly = Principal('pilot-a', None, 'A', frozenset({('mail:a@example.test', 'read_own')}))
        with self.assertRaises(Exception):
            self.pilot.save_reviewed(readonly, dict(self.draft))
        self.assertEqual(self.box.appended, [])

    def test_draft_belongs_to_the_authorized_mailbox_only(self):
        from email import policy
        from email.parser import BytesParser
        self.pilot.save_reviewed(self.p, dict(self.draft))
        saved = BytesParser(policy=policy.default).parsebytes(self.box.appended[0])
        self.assertEqual(saved['From'], 'a@example.test')
        identity = ('message-id', 'in-reply-to', 'references')
        leaked = [name for name in saved.keys()
                  if name.lower() not in identity and 'b@example.test' in str(saved[name]).lower()]
        self.assertEqual(leaked, [])

    def test_failed_append_is_reported_as_unknown_and_not_retried(self):
        self.box.fail = True
        result = self.pilot.save_reviewed(self.p, dict(self.draft))
        self.assertEqual(result['state'], 'outcome_unknown')
        self.assertIn('不自动重试', result['message'])
        self.assertEqual(len(self.store.actions), 1)


class BatchAutoSaveTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict('os.environ', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG, 'UTIDE_MAIL_PILOT_USERS': 'pilot-a,pilot-b'})
        env.start(); self.addCleanup(env.stop)
        self.p = Principal('pilot-a', None, 'A', frozenset({('mail:a@example.test', 'read_own'), ('mail:a@example.test', 'write_own')}))
        self.store = MemoryBatches(); self.box = FakeMailbox()
        self.pilot = PilotService(FakeStore(), lambda uid: self.p, lambda uid: (self.box, 'Drafts'), lambda uid: '')
        from app.mail.batch import BatchService
        from tests.test_mail_batch_xlsx import workbook
        self.service = BatchService(self.store, self.pilot, None,
            lambda row: dict(subject='Samples', body='Hello', facts_version='facts-v1'),
            lambda uid: 'binding', Inline(), customer_lookup=lambda p, rows: {}, suspect_lookup=lambda p, rows: {})
        self.preview = workbook([['company', 'email'], ['Acme', 'client@example.test']])
        self.bid = self.service.upload(self.p, 'sample.xlsx', self.preview)['batch_id']
        self.service.handle(self.p, dict(action='generate', batch_id=self.bid, item_ids=[1]))

    def review(self, grant=None):
        if grant is not None:grant=dict(grant,task='task:'+str(self.bid))
        return self.service.handle(self.p, dict(action='review', batch_id=self.bid, items=[dict(id=1, version=1)]), grant=grant)

    def test_channel_authorized_review_saves_without_a_confirmation_token(self):
        result = self.review(grant={'intent': 'save', 'task': 'task-1'})
        self.assertEqual(result['type'], 'result')
        self.assertNotIn('confirmation_token', result)
        self.assertEqual(len(self.box.appended), 1)
        self.assertEqual(self.store.batches[self.bid]['items'][0]['state'], 'draft_created')

    def test_without_grant_the_review_flow_still_requires_confirmation(self):
        result = self.review()
        self.assertEqual(result['type'], 'confirmation')
        self.assertTrue(result['confirmation_token'].startswith('mb.'))
        self.assertEqual(self.box.appended, [])

    def test_explicit_no_save_shows_content_and_persists_nothing(self):
        result = self.review(grant={'intent': 'no_save'})
        self.assertEqual(result['state'], 'preview_only')
        self.assertIsNone(self.store.batches[self.bid]['confirmation'])
        self.assertEqual(self.box.appended, [])
        self.assertIn('Hello', result['message'])

    def test_unknown_save_is_isolated_and_other_rows_are_attempted_once(self):
        from tests.test_mail_batch_xlsx import workbook
        bid=self.service.upload(self.p,'two.xlsx',workbook([
            ['company','email'],['First','first@example.test'],['Second','second@example.test']]))['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1,2]))
        self.box.fail=True
        self.service.handle(self.p,dict(action='review',batch_id=bid,
            items=[dict(id=1,version=1),dict(id=2,version=1)]),grant={'intent':'save','task':'task:'+str(bid)})
        rows=self.store.batches[bid]['items']
        self.assertEqual(rows[0]['state'],'outcome_unknown')
        self.assertEqual(rows[1]['state'],'outcome_unknown')
        self.assertEqual(len(self.pilot.store.actions),2)

    def test_other_batch_grant_cannot_save_current_attachment(self):
        with self.assertRaises(ValueError):
            self.service.handle(self.p,dict(action='review',batch_id=self.bid,
                items=[dict(id=1,version=1)]),grant={'intent':'save','task':'other-batch'})
        self.assertEqual(self.box.appended,[])


if __name__ == '__main__':
    unittest.main()
