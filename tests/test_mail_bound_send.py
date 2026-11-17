import unittest
from unittest.mock import patch
from tests import test_mail_sending as sending_tests
from app.mail.auto_save import verify_save_grant

class BoundSendTests(unittest.TestCase):
    setUp=sending_tests.ServiceTests.setUp
    def test_unscoped_send_cannot_use_a_historical_or_other_turn_draft(self):
        sid=self.service.handle(self.actor,{'action':'preview','draft_id':self.draft})['send_id']
        self.grant.pop('scope',None)
        self.grant.update(task='t',iat=1000)
        self.pilot.store.draft=lambda *a:{'id':self.draft,'payload':{'_mail_origin':{'session':'session','task':'other','iat':1000}}}
        with self.assertRaises(Exception):
            self.service.handle(self.actor,{'action':'send','send_id':sid},self.grant)
        self.assertEqual(self.calls,[])

    def test_write_then_send_can_use_draft_saved_in_the_same_trusted_turn(self):
        sid=self.service.handle(self.actor,{'action':'preview','draft_id':self.draft})['send_id']
        self.grant.pop('scope',None)
        self.grant.update(task='t',iat=1000)
        self.pilot.store.draft=lambda *a:{'id':self.draft,'payload':{'_mail_origin':{'session':'session','task':'t','iat':1000}}}
        self.assertEqual(self.service.handle(self.actor,{'action':'send','send_id':sid},self.grant)['state'],'accepted')
    def test_review_proof_is_not_permission_and_binding_rejects_other_draft(self):
        from app.mail.auto_save import issue_mail_review
        ctx={'actor':'actor','session':'s','task':'t'}
        with patch('app.mail.auto_save.bridge_key',return_value=b'test-key'):
            token=issue_mail_review(ctx,self.draft,self.snapshot)
            self.assertIsNone(verify_save_grant({'x-utide-grant':token},'actor',intents=('send',)))
            proof=verify_save_grant({'x-utide-grant':token},'actor',intents=('send_review',))
        self.assertEqual(proof['scope']['draft_id'],self.draft)
        sid=self.service.handle(self.actor,{'action':'preview','draft_id':self.draft})['send_id']
        self.grant['scope']={'draft_id':'other','raw_hash':'hash','subject_hash':'unused'}
        with self.assertRaises(Exception):self.service.handle(self.actor,{'action':'send','send_id':sid},self.grant)
        self.assertEqual(self.calls,[])
    def test_bound_grant_can_send_only_reviewed_version(self):
        sid=self.service.handle(self.actor,{'action':'preview','draft_id':self.draft})['send_id']
        self.grant['scope']={'draft_id':self.draft,'raw_hash':'wrong','subject_hash':'unused'}
        with self.assertRaises(Exception):self.service.handle(self.actor,{'action':'send','send_id':sid},self.grant)
        self.assertEqual(self.calls,[])
