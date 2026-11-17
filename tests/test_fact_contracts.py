"""守卫试点：纯谓词单测 + 与真实服务实现的对照（合成数据，不连邮箱/数据库）。"""
import hashlib
import unittest
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.access_control import Principal
from app.fact_contracts import (DRAFT_SAVE, DRAFT_CREATE, DRAFT_UPDATE, SEND_BATCH_APPROVE, Fact, check_guard,
    facts_for_draft_save, facts_for_send_batch_approve)
from app.mail.store import fingerprint
from tests.test_mail_pilot import CONFIG, FakeMailbox, FakeStore
from tests.test_mail_sending_batch import Held, Jobs, Receipts

NOW = datetime.now(timezone.utc)


def permission(actor='pilot-a', address='a@example.test', allowed=True):
    return {'allowed': allowed, 'owner': actor, 'address': address}


def approval(actor='pilot-a', intent='save', scope=None, expires_at=None, used=False):
    return {'actor': actor, 'intent': intent, 'scope': scope or {}, 'expires_at': expires_at if expires_at is not None else NOW + timedelta(minutes=5), 'used': used}


class DraftSaveFactTests(unittest.TestCase):
    def facts(self, *, actor='pilot-a', mailbox='a@example.test', perm=None, appr=None,
              draft=None, binding=None, target_hash='t1', now=NOW):
        return facts_for_draft_save(actor=actor, mailbox=mailbox, permission=perm or permission(),
            approval=appr if appr is not None else approval(scope={'target_id': '7', 'target_hash': 't1'}),
            draft_row=draft or {'id': '7', 'state': 'draft_created', 'revision': 'uid:1/raw:aa'},
            db_row=binding or {'id': '7', 'state': 'pending', 'target_hash': 't1', 'expires_at': NOW + timedelta(minutes=5)},
            target_hash=target_hash, now=now, identity_verified=True, target_snapshot={'target_hash': target_hash})

    def check(self, facts, *, now=NOW, target_hash='t1', scope=None):
        return check_guard(DRAFT_SAVE, facts, {'actor': 'pilot-a', 'mailbox': 'a@example.test',
            'now': now, 'intent': 'save', 'scope': scope or {'target_id': '7', 'target_hash': target_hash},
            'target_hash': target_hash, 'versions': {'draft_snapshot': 'uid:1/raw:aa'}})

    def test_legal_save_is_allowed(self):
        result = self.check(self.facts())
        self.assertTrue(result.allowed, result.as_dict())
        self.assertEqual(result.contract_version, 'fact-contract-v2')

    def test_missing_approval_is_reported_with_next_step(self):
        facts = self.facts(); facts.pop('approval')
        result = self.check(facts)
        self.assertFalse(result.allowed)
        self.assertEqual(result.missing_facts, ('approval',))
        self.assertEqual(result.reason_codes, ('approval_absent',))
        self.assertIn('请先预览并确认', result.as_dict()['next_steps'][0])

    def test_expired_approval_blocks(self):
        facts = self.facts(appr=approval(scope={'target_id': '7', 'target_hash': 't1'}, expires_at=NOW - timedelta(seconds=1)))
        result = self.check(facts)
        self.assertFalse(result.allowed)
        self.assertIn('approval_expired', result.reason_codes)

    def test_consumed_approval_blocks(self):
        facts = self.facts(appr=approval(scope={'target_id': '7', 'target_hash': 't1'}, used=True))
        self.assertIn('approval_consumed', self.check(facts).reason_codes)

    def test_scope_mismatch_blocks(self):
        facts = self.facts()
        result = self.check(facts, scope={'target_id': '7', 'target_hash': 'changed'})
        self.assertIn('approval_scope_mismatch', result.reason_codes)

    def test_other_actor_cannot_save(self):
        facts = self.facts(appr=approval(actor='pilot-b', scope={'target_id': '7', 'target_hash': 't1'}))
        result = self.check(facts)
        self.assertIn('approval_actor_mismatch', result.reason_codes)
        self.assertIn('identity_scope_mismatch', self.check(self.facts(actor='pilot-b')).reason_codes)

    def test_permission_denied_is_actionable(self):
        result = self.check(self.facts(perm=permission(allowed=False)))
        self.assertEqual(result.reason_codes, ('permission_denied',))
        self.assertIn('联系管理员', result.as_dict()['next_steps'][0])

    def test_unknown_draft_presence_is_not_treated_as_true(self):
        facts = self.facts()
        facts['draft_snapshot'] = Fact('draft_snapshot', None, 'imap.live_snapshot', '7', NOW, state='unknown')
        result = self.check(facts)
        self.assertFalse(result.allowed)
        self.assertEqual(result.unknown_facts, ('draft_snapshot',))
        self.assertIn('draft_snapshot_unknown', result.reason_codes)


class SendBatchApproveFactTests(unittest.TestCase):
    def facts(self, *, enabled=True, items=None, job=None, appr=None):
        job = job or {'id': 'job-1', 'state': 'review', 'approval_hash': 'h' * 64, 'deadline': None}
        items = items if items is not None else [
            {'state': 'preview', 'expires_at': NOW + timedelta(minutes=10)}, {'state': 'preview', 'expires_at': NOW + timedelta(minutes=10)}]
        scope = {'send_batch_id': 'job-1', 'approval_hash': job['approval_hash']}
        return facts_for_send_batch_approve(actor='actor', mailbox='own@example.test',
            permission=permission('actor', 'own@example.test'), approval=appr or approval('actor', 'batch_send', scope),
            job=job, send_rows=items, enabled=enabled, now=NOW, identity_verified=True)

    def check(self, facts, *, approval_hash='h' * 64):
        return check_guard(SEND_BATCH_APPROVE, facts, {'actor': 'actor', 'mailbox': 'own@example.test',
            'now': NOW, 'intent': 'batch_send', 'scope': {'send_batch_id': 'job-1', 'approval_hash': approval_hash},
            'approval_hash': approval_hash})

    def test_legal_approve_is_allowed(self):
        self.assertTrue(self.check(self.facts()).allowed)

    def test_item_no_longer_preview_blocks(self):
        result = self.check(self.facts(items=[{'state': 'sending', 'expires_at': NOW + timedelta(minutes=10)}]))
        self.assertIn('batch_items_not_ready', result.reason_codes)

    def test_expired_preview_blocks(self):
        result = self.check(self.facts(items=[{'state': 'preview', 'expires_at': NOW - timedelta(minutes=1)}]))
        self.assertIn('batch_items_not_ready', result.reason_codes)

    def test_hash_mismatch_blocks(self):
        self.assertIn('approval_scope_mismatch', self.check(self.facts(), approval_hash='a' * 64).reason_codes)

    def test_already_approved_batch_is_not_reviewable(self):
        result = self.check(self.facts(job={'id': 'job-1', 'state': 'queued', 'approval_hash': 'h' * 64,
            'deadline': NOW + timedelta(hours=4)}))
        self.assertIn('batch_not_reviewable', result.reason_codes)

    def test_send_disabled_blocks(self):
        self.assertIn('send_disabled', self.check(self.facts(enabled=False)).reason_codes)


class DraftSaveEquivalenceTests(unittest.TestCase):
    """同一场景：旧实现结果与守卫判定必须一致。"""

    def setUp(self):
        from app.mail.pilot import PilotService
        self.env = patch.dict('os.environ', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG, 'UTIDE_MAIL_PILOT_USERS': 'pilot-a,pilot-b'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.a = Principal('pilot-a', 'crm-a', 'A', frozenset({('mail:a@example.test', 'read_own'), ('mail:a@example.test', 'write_own')}))
        self.store, self.box = FakeStore(), FakeMailbox()
        self.service = PilotService(self.store, lambda uid: self.a, lambda uid: (self.box, 'Drafts'), lambda uid: 'Signed A')
        self.request = dict(action='draft', target_kind='lead', target_id=1, to='client@example.test',
                            subject='Samples', body='Proposed text')

    def pending(self):
        result = self.service.handle(self.a, dict(self.request))
        digest = hashlib.sha256(result['confirmation_token'].encode()).hexdigest()
        row = self.store.actions[digest]
        return result['confirmation_token'], row

    def guard(self, row, *, now=NOW, target_hash=None):
        target_hash = target_hash or row['target_hash']
        return check_guard(DRAFT_CREATE, facts_for_draft_save(actor='pilot-a', mailbox='a@example.test',
            permission=permission(), approval=approval(scope={'target_id': str(row['id']), 'target_hash': target_hash},
                expires_at=row['expires_at']), draft_row={'id': str(row['id']), 'state': 'draft_created', 'revision': 'uid:1'},
            db_row=row, target_hash=target_hash, now=now, identity_verified=True, target_snapshot={'target_hash': target_hash}),
            {'actor': 'pilot-a', 'mailbox': 'a@example.test', 'now': now, 'intent': 'save',
             'scope': {'target_id': str(row['id']), 'target_hash': target_hash}, 'target_hash': target_hash})

    def test_legal_pending_row_passes_guard_and_old_service_saves(self):
        token, row = self.pending()
        self.assertTrue(self.guard(row).allowed)
        result = self.service.confirm(self.a, token)
        self.assertEqual(result['state'], 'draft_created')
        self.assertEqual(len(self.box.appended), 1)

    def test_expired_pending_row_fails_both_guard_and_old_service(self):
        token, row = self.pending()
        past = NOW - timedelta(minutes=1)
        row['expires_at'] = past
        self.assertIn('approval_expired', self.guard(row, now=NOW).reason_codes)
        with self.assertRaises(ValueError) as ctx: self.service.confirm(self.a, token)
        self.assertIn('确认已过期', str(ctx.exception))

    def test_changed_target_fails_both_guard_and_old_service(self):
        token, row = self.pending()
        self.store.target['company_name'] = 'Synthetic Beta'
        current = fingerprint(self.service.validate_target(self.a, row['payload']))
        self.assertNotEqual(current, row['target_hash'])
        self.assertIn('target_changed', self.guard(row, target_hash=current).reason_codes)
        with self.assertRaises(ValueError) as ctx: self.service.confirm(self.a, token)
        self.assertIn('已变更', str(ctx.exception))


class SendBatchApproveEquivalenceTests(unittest.TestCase):
    def setUp(self):
        from app.mail.sending import SendingService
        from app.mail.sending_batch import BatchSendingService
        self.actor = SimpleNamespace(userid='actor'); self.address = 'own@example.test'; self.calls = []
        self.drafts, self.live = {}, {}
        for index in range(2):
            key = str(uuid.uuid4())
            payload = {'to': f'client{index}@example.test', 'subject': f'Subject {index}', 'body': 'Dear team, we can provide product details.'}
            self.drafts[key] = dict(id=key, state='draft_created', actor_userid='actor', mailbox=self.address, payload=payload)
            self.live[key] = dict(payload=deepcopy(payload), raw_hash='raw-' + key)
        self.receipts = Receipts(self.drafts); self.jobs = Jobs(self.receipts); self.receipts.jobs = self.jobs
        self.executor = Held()
        pilot = SimpleNamespace(authorize=lambda *a: self.address,
            connector=lambda *a: (SimpleNamespace(logout=lambda: None), 'Drafts'),
            store=SimpleNamespace(draft=lambda p, address, key: self.drafts[str(key)]),
            live_snapshot=lambda p, address, row: deepcopy(self.live[str(row['id'])]))
        self.single = SendingService(self.receipts, pilot, lambda *a: self.actor, lambda *a: self.calls.append(a) or {'state': 'accepted'})
        self.service = BatchSendingService(self.jobs, self.single, source=SimpleNamespace(), executor=self.executor, sleeper=lambda *a: None)
        for context in (patch.dict('os.environ', {'UTIDE_MAIL_SEND_ENABLED': '1'}),
                        patch('app.mail.sending_batch.read_draft_snapshot', side_effect=lambda box, folder, old: deepcopy(self.live[str(old['id'])])),
                        patch('app.mail.auto_save.bridge_key', return_value=b'synthetic-key')):
            context.start(); self.addCleanup(context.stop)
        self.context = dict(actor='actor', session='s', task='s#1')

    def preview(self):
        return self.service.handle(self.actor, {'action': 'batch_preview', 'draft_ids': list(self.drafts)}, context=self.context)

    def grant(self, job, **override):
        value = dict(actor='actor', intent='batch_send', session='s', jti='approval',
                     scope={'send_batch_id': job, 'approval_hash': self.jobs.rows[job]['approval_hash']})
        value.update(override)
        return value

    def guard(self, job, *, approval_hash=None):
        row = self.jobs.rows[job]
        approval_hash = approval_hash or row['approval_hash']
        scope = {'send_batch_id': str(job), 'approval_hash': approval_hash}
        return check_guard(SEND_BATCH_APPROVE, facts_for_send_batch_approve(actor='actor', mailbox=self.address,
            permission={'allowed': True, 'owner': 'actor', 'address': self.address},
            approval={'actor': 'actor', 'intent': 'batch_send', 'scope': scope, 'used': False, 'expires_at': NOW + timedelta(minutes=5)},
            job=row, send_rows=[self.receipts.rows[item['send_id']] for item in row['items']], enabled=True, now=NOW, identity_verified=True),
            {'actor': 'actor', 'mailbox': self.address, 'now': NOW, 'intent': 'batch_send',
             'scope': scope, 'approval_hash': approval_hash})

    def test_legal_approve_passes_guard_and_old_service_queues(self):
        job = self.preview()['send_batch_id']
        self.assertTrue(self.guard(job).allowed)
        self.service.handle(self.actor, {'action': 'batch_approve', 'send_batch_id': job}, grant=self.grant(job))
        self.assertEqual(self.jobs.rows[job]['state'], 'queued')
        self.assertEqual(self.calls, [])

    def test_wrong_hash_fails_both_guard_and_old_service(self):
        from fastapi import HTTPException
        job = self.preview()['send_batch_id']
        wrong = 'a' * 64
        self.assertIn('approval_scope_mismatch', self.guard(job, approval_hash=wrong).reason_codes)
        with self.assertRaises(HTTPException):
            self.service.handle(self.actor, {'action': 'batch_approve', 'send_batch_id': job},
                                grant=self.grant(job, scope={'send_batch_id': job, 'approval_hash': wrong}))

    def test_edit_after_preview_fails_old_service(self):
        job = self.preview()['send_batch_id']
        key = list(self.live)[-1]; self.live[key]['payload']['body'] = 'Edited'
        with self.assertRaises(ValueError): self.service.handle(self.actor, {'action': 'batch_approve', 'send_batch_id': job}, grant=self.grant(job))


if __name__ == '__main__':
    unittest.main()


class FactHardeningTests(DraftSaveFactTests):
    def test_identity_missing_verification_rejected(self):
        from dataclasses import replace
        facts=self.facts();f=facts['actor_identity']
        facts['actor_identity']=replace(f,value={'userid':'pilot-a'})
        self.assertIn('identity_unverified',self.check(facts).reason_codes)

    def test_cross_object_fact_rejected(self):
        from dataclasses import replace
        facts=self.facts();facts['db_binding']=replace(facts['db_binding'],scope='other')
        self.assertIn('fact_scope_mismatch',self.check(facts).reason_codes)

    def test_create_does_not_require_existing_draft(self):
        facts=self.facts();facts.pop('draft_snapshot')
        ctx={'actor':'pilot-a','mailbox':'a@example.test','now':NOW,'intent':'save',
             'scope':{'target_id':'7','target_hash':'t1'},'target_hash':'t1'}
        self.assertTrue(check_guard(DRAFT_CREATE,facts,ctx).allowed)
        self.assertFalse(check_guard(DRAFT_UPDATE,facts,ctx).allowed)

    def test_missing_target_query_not_manufactured(self):
        facts=facts_for_draft_save(actor='pilot-a',mailbox='a@example.test',permission=permission(),
            approval=approval(),draft_row={'id':'7'},db_row={},target_hash='t1',now=NOW)
        self.assertIsNone(facts['target_ownership'].value)
        self.assertIs(facts['actor_identity'].value['verified'],False)


class MetadataTests(DraftSaveFactTests):
    def test_missing_expiry_blocks(self):
        from dataclasses import replace
        f=self.facts();v=dict(f['approval'].value);v.pop('expires_at')
        f['approval']=replace(f['approval'],value=v,expires_at=None)
        self.assertIn('expiry_missing',self.check(f).reason_codes)

    def test_model_source_blocks(self):
        from dataclasses import replace
        f=self.facts();f['permission']=replace(f['permission'],source='llm')
        self.assertIn('fact_source_invalid',self.check(f).reason_codes)

    def test_stale_revision_blocks(self):
        from dataclasses import replace
        f=self.facts();f['draft_snapshot']=replace(f['draft_snapshot'],version='old')
        self.assertIn('fact_version_mismatch',self.check(f).reason_codes)
