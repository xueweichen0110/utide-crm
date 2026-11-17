import unittest
from unittest.mock import patch
from tests import test_mail_pilot


class UncertainDraftReadTests(unittest.TestCase):
    def test_creating_and_unknown_can_only_read_without_repair_or_revision(self):
        fixture=test_mail_pilot.PilotWorkflowTests('test_own_grants_preview_exact_content_and_confirm_after_restart')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        preview=fixture.service.handle(fixture.a,fixture.request)
        row=next(iter(fixture.store.actions.values()))
        snapshot={'payload':row['payload'],'uid':'7','raw_hash':'abc'}
        for state in ('creating','outcome_unknown'):
            row['state']=state
            with patch('app.mail.pilot.read_draft_snapshot',return_value=snapshot):
                result=fixture.service.handle(fixture.a,{'action':'draft_read','edit_id':row['id']})
            self.assertTrue(result['mailbox_verified'])
            self.assertTrue(result['reconciliation_required'])
            self.assertFalse(result['editable'])
            self.assertNotIn('revision',result)
            self.assertEqual(row['state'],state)
        self.assertEqual(fixture.box.appended,[])
