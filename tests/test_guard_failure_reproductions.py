"""Offline reproductions of observed recovery boundaries; no external services."""
import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock, patch

from app.mail.batch import BatchService
from app.document_files import FileService


class RecoveryReproductions(unittest.TestCase):
    def test_crm_saved_result_survives_expiry_but_not_revoked_permission(self):
        from datetime import datetime, timedelta, timezone
        from fastapi import HTTPException
        from app.access_control import Principal
        from app.crm.operations import IntakeService
        p = Principal('actor', 'sales', 'Sales', frozenset({('crm', 'write_own')}))
        conn = MagicMock()
        conn.__enter__.return_value = conn
        cur = conn.cursor.return_value.__enter__.return_value
        saved = {'type': 'result', 'status': 'pg_saved', 'objects': {'customer': {'id': 42}}}
        cur.fetchone.return_value = ('sales', {}, 'old', datetime.now(timezone.utc)-timedelta(days=1), saved)
        connect = Mock(return_value=conn)
        service = IntakeService(connect=connect, principal_loader=lambda actor:p)
        self.assertEqual(service.confirm(p, 'ci.original', 'request'), saved)
        self.assertEqual(cur.execute.call_count, 1)
        denied = Principal('actor', 'sales', 'Sales', frozenset())
        service.principal_loader = lambda actor:denied
        connect.reset_mock()
        with self.assertRaises(HTTPException) as error:
            service.confirm(p, 'ci.original', 'request')
        self.assertEqual(error.exception.status_code, 403)
        connect.assert_not_called()

    def test_crm_batch_retry_uses_same_token_after_result_recording_failure(self):
        from app.crm.batch import BatchStore, immutable_scope
        row = {'salesperson_userid': 'sales', 'state': 'approved', 'items': [
            {'row': 1, 'preview': {}, 'token': 'ci.same', 'approved': True,
             'review_state': 'ok', 'result': None}]}
        row['scope_hash'] = immutable_scope(row['items'])
        conn = MagicMock()
        conn.__enter__.return_value = conn
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = row
        failed = [False]
        def sql(statement, params):
            if statement.startswith('UPDATE') and not failed[0]:
                failed[0] = True
                raise RuntimeError('batch result recording failed')
        cur.execute.side_effect = sql
        saved = {}
        writes = []
        tokens = []
        def execute(token):
            tokens.append(token)
            if token not in saved:
                writes.append(42)
                saved[token] = {'status': 'pg_saved', 'objects': {'customer': {'id': 42}}}
            return saved[token]
        with patch('app.crm.batch.get_connection', return_value=conn):
            store = BatchStore()
            p = SimpleNamespace(userid='actor', salesperson_id='sales')
            with self.assertRaisesRegex(RuntimeError, 'batch result recording failed'):
                store.run_item(p, 'batch', 0, execute)
            self.assertTrue(store.run_item(p, 'batch', 0, execute))
        self.assertEqual(tokens, ['ci.same', 'ci.same'])
        self.assertEqual(writes, [42])

    def test_append_success_then_both_receipt_writes_fail(self):
        from tests import test_mail_pilot
        fixture = test_mail_pilot.PilotWorkflowTests('test_own_grants_preview_exact_content_and_confirm_after_restart')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        preview = fixture.service.handle(fixture.a, fixture.request)
        fixture.store.finish = Mock(side_effect=RuntimeError('receipt database unavailable'))
        result=fixture.service.confirm(fixture.a, preview['confirmation_token'])
        self.assertEqual(result['state'],'outcome_unknown')
        self.assertEqual(result['error_code'],'draft_receipt_unrecorded')
        self.assertFalse(result['retryable'])
        self.assertEqual(len(fixture.box.appended), 1)
        self.assertEqual(fixture.store.finish.call_count, 2)
        self.assertEqual(next(iter(fixture.store.actions.values()))['state'], 'creating')
        fixture.service.confirm(fixture.a, preview['confirmation_token'])
        self.assertEqual(len(fixture.box.appended), 1)

    def test_item_failure_keeps_batch_recoverable(self):
        batch = {'state': 'saving', 'items': [{'id': 1, 'state': 'suggested'}],
                 'snapshot': [{'id': 1}], 'confirmation': 'old', 'binding_hash': 'old'}
        store = Mock()
        store.lock.return_value = nullcontext()
        store.get.return_value = batch
        service = BatchService(store=store)
        service.fresh = Mock(side_effect=RuntimeError('injected identity lookup failure'))
        service.save('actor', 'mailbox', 'batch')
        self.assertEqual(store.set_item.call_args.kwargs['state'], 'failed')
        self.assertEqual(store.set_batch.call_args.args[3], 'saving')

    def test_claim_survives_executor_rejection(self):
        store = Mock()
        store.find_confirmation.return_value = {'id': 'batch'}
        store.lock.return_value = nullcontext()
        store.claim_confirmation.return_value = True
        executor = Mock()
        executor.submit.side_effect = RuntimeError('executor rejected')
        service = BatchService(store=store, executor=executor)
        service.authorize = Mock(return_value='mailbox')
        service.fresh = Mock(return_value=object())
        service.check_grant = Mock()
        result=service.confirm(SimpleNamespace(userid='actor'), 'mb.test')
        self.assertEqual(result['state'],'dispatch_failed')
        self.assertEqual(result['batch_id'],'batch')
        self.assertTrue(result['retryable'])
        store.claim_confirmation.assert_called_once()
        store.set_batch.assert_not_called()

    def test_stale_document_lock_recovers_parse(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / 'processing.lock').touch()
            metadata = directory / 'metadata.json'
            metadata.write_text(json.dumps({'state': 'processing','file_type':'pdf','expires_at':9999999999}), encoding='utf-8')
            parser = Mock(return_value={'blocks':[]})
            service = FileService(root=directory, parser=parser,principal_loader=lambda actor:SimpleNamespace(userid=actor))
            service.directory = Mock(return_value=directory)
            service.parse('actor', 'file', 'auto')
            parser.assert_called_once()
            self.assertTrue((directory / 'processing.lock').exists())
            self.assertEqual(json.loads(metadata.read_text())['state'], 'ready')
