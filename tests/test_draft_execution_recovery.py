"""Exercise real recovery branches with synthetic mailbox/state dependencies."""
from contextlib import contextmanager
import unittest
from unittest.mock import patch, MagicMock
from tests import test_mail_pilot as fixtures
from app.mail.store import MailStore


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.PilotWorkflowTests('test_own_grants_preview_exact_content_and_confirm_after_restart')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.service.handle(self.f.a,self.f.request)
        self.row=next(iter(self.f.store.actions.values()))
        self.row['state']='outcome_unknown'
        self.acquired=True
        self.repairs=[]
        @contextmanager
        def lock(*args):
            yield self.acquired
        def repair(p,address,identifier,receipt):
            self.repairs.append(receipt)
            self.row['state']='draft_created'
            return True
        self.f.store.execution_lock=lock
        self.f.store.reconcile_receipt=repair

    def read(self,**changes):
        payload=dict(self.row['payload']);payload.update(changes)
        snapshot={'payload':payload,'uid':'7','raw_hash':'verified'}
        with patch('app.mail.pilot.read_draft_snapshot',return_value=snapshot),patch('app.mail.setup.resolve_signature',side_effect=lambda actor,body:body):
            return self.f.service.handle(self.f.a,{'action':'draft_read','edit_id':self.row['id']})

    def test_unique_unchanged_draft_repairs_once_without_append_or_revision(self):
        result=self.read()
        self.assertFalse(result['reconciliation_required'])
        self.assertFalse(result['editable'])
        self.assertNotIn('revision',result)
        self.assertEqual(len(self.repairs),1)
        self.assertEqual(self.f.box.appended,[])

    def test_active_executor_does_not_reconcile(self):
        self.acquired=False
        self.assertTrue(self.read()['reconciliation_required'])
        self.assertEqual(self.repairs,[])

    def test_changed_body_does_not_reconcile(self):
        self.assertTrue(self.read(body='manual edit')['reconciliation_required'])
        self.assertEqual(self.repairs,[])

    def test_html_edit_and_attachment_are_not_automatically_reconciled(self):
        for key,value in [('_html_body','<p>body</p>'),('edit_id','old-id'),('attachments',[{'id':'x'}])]:
            with self.subTest(key=key):
                self.row['payload'][key]=value
                with patch.object(self.f.service,'attachment_summary',return_value=[]):
                    self.assertTrue(self.read()['reconciliation_required'])
                del self.row['payload'][key]
        self.assertEqual(self.repairs,[])

    def test_revoked_write_permission_cannot_repair(self):
        from fastapi import HTTPException
        self.f.current=fixtures.Principal('pilot-a','crm-a','A',frozenset({('mail:a@example.test','read_own')}))
        with self.assertRaises(HTTPException):self.read()
        self.assertEqual(self.repairs,[])

    def test_active_executor_blocks_actual_save(self):
        self.acquired=False
        result=self.f.service.execute_reviewed_action(self.f.a,'a@example.test',self.row)
        self.assertEqual(result['error_code'],'draft_executor_active')
        self.assertEqual(self.f.box.appended,[])


class StoreLockTests(unittest.TestCase):
    def test_lock_released_after_exception(self):
        conn=MagicMock();conn.execute.return_value.fetchone.return_value=(True,)
        with patch('app.mail.store.get_connection') as connect:
            connect.return_value.__enter__.return_value=conn
            with self.assertRaises(RuntimeError):
                with MailStore().execution_lock(fixtures.Principal('a',None,'A',frozenset()),'a@example.test','id') as held:
                    self.assertTrue(held)
                    raise RuntimeError('synthetic')
        queries=[x.args[0] for x in conn.execute.call_args_list]
        self.assertIn('pg_try_advisory_lock',queries[0])
        self.assertIn('pg_advisory_unlock',queries[-1])

    def test_receipt_update_scopes_owner_mailbox_and_uncertain_states(self):
        conn=MagicMock();conn.execute.return_value.rowcount=1
        with patch('app.mail.store.get_connection') as connect:
            connect.return_value.__enter__.return_value=conn
            self.assertTrue(MailStore().reconcile_receipt(fixtures.Principal('a',None,'A',frozenset()),'a@example.test','id',{'raw_hash':'x'}))
        query,params=conn.execute.call_args.args
        self.assertIn("state IN ('creating','outcome_unknown')",query)
        self.assertEqual(params[1:],('id','a','a@example.test'))
