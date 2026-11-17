"""Real prepare_action/revision entry; synthetic storage and mailbox only."""
import unittest
from unittest.mock import patch
from tests import test_mail_pilot as fixtures
from app.mail.pilot import MailAction, DraftConflict

class DraftEntryTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.PilotWorkflowTests('test_own_grants_preview_exact_content_and_confirm_after_restart')
        self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.key=patch('app.mail.draft_merge.bridge_key',return_value=b'synthetic-only-key')
        self.key.start();self.addCleanup(self.key.stop)
        result=self.f.service.handle(self.f.a,self.f.request)
        self.f.service.confirm(self.f.a,result['confirmation_token'])
        self.identifier=result['draft_id'];self.row=self.f.store.draft(self.f.a,'a@example.test',self.identifier)
        self.snapshot={'payload':dict(self.row['payload']),'uid':'7','raw_hash':'hash-current'}
        with patch('app.mail.pilot.read_draft_snapshot',return_value=self.snapshot):
            self.read=self.f.service.handle(self.f.a,{'action':'draft_read','edit_id':self.identifier})

    def prepare(self,revision=None,snapshot=None):
        request={**self.f.request,'edit_id':self.identifier,'body':'Third version\nManual A1'}
        if revision:request['revision']=revision
        data=MailAction.model_validate(request).model_dump(mode='json',exclude_none=True)
        return self.f.service.prepare_action(self.f.a,'a@example.test',data,live_merge=True,snapshot=snapshot or self.snapshot)

    def test_real_read_revision_accepted_for_same_snapshot(self):
        self.prepare(self.read['revision'])
        self.assertEqual(len(self.f.box.appended),1)  # preparation never writes

    def test_changed_live_hash_rejects_original_revision(self):
        with self.assertRaises(DraftConflict) as caught:
            self.prepare(self.read['revision'],{**self.snapshot,'raw_hash':'manual-new-hash'})
        self.assertEqual(caught.exception.code,'draft_version_changed')
        self.assertEqual(len(self.f.box.appended),1)

    def test_expired_real_revision_rejected(self):
        with patch('app.mail.draft_merge.time.time',return_value=9999999999):
            with self.assertRaises(DraftConflict):self.prepare(self.read['revision'])

    def test_other_actor_revision_rejected(self):
        from app.mail.draft_merge import issue_revision
        token=issue_revision('pilot-b',self.identifier,'7','hash-current')
        with self.assertRaises(DraftConflict):self.prepare(token)

    def test_manual_marker_preserved_when_explicitly_reviewed(self):
        current={**self.snapshot,'payload':{**self.snapshot['payload'],'body':'Original\nManual A1'}}
        with patch('app.mail.pilot.read_draft_snapshot',return_value=current):
            read=self.f.service.handle(self.f.a,{'action':'draft_read','edit_id':self.identifier})
        self.prepare(read['revision'],current)
        self.assertEqual(len(self.f.box.appended),1)
