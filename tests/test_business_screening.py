import unittest
from app.mail.business_screening import validate, eligible, fingerprint, header_route

class ScreeningTests(unittest.TestCase):
    def test_projection_journal_does_not_trigger_model_again(self):
        row={'subject':'s','body_text':'b','raw_data':{'mail_classification':'needs_review'}}
        original=fingerprint(row,'m')
        row['raw_data']['mail_crm_projection']={'state':'needs_review','webhook_sync_v1':{'state':'submitted_unverified'}}
        self.assertEqual(original,fingerprint(row,'m'))
    def test_screening_cache_does_not_change_its_own_fingerprint(self):
        row={'subject':'s','body_text':'b','raw_data':{'mail_classification':'needs_review'}}
        original=fingerprint(row,'m')
        row['raw_data']['business_screening']={'input_hash':original,'category':'business'}
        self.assertEqual(original,fingerprint(row,'m'))
    def setUp(self):
        self.row={'subject':'Re: sourcing','body_text':'No current need, thanks.', 'event_kind':'reply_unreviewed'}
    def test_negative_reply_can_be_business(self):
        v={'category':'business','quote':'No current need','reason':'Customer reply'}
        self.assertEqual(validate(v,self.row),v)
    def test_invented_evidence_rejected(self):
        with self.assertRaises(ValueError):validate({'category':'business','quote':'purchase now','reason':'x'},self.row)
    def test_unknown_never_projects(self):
        for category in ('uncertain','system','promotion'):
            self.assertFalse(eligible(self.row,{'input_hash':fingerprint(self.row,'m'),'category':category},'m'))
    def test_missing_and_stale_never_project(self):
        self.assertFalse(eligible(self.row,None,'m'))
        self.assertFalse(eligible(self.row,{'input_hash':'old','category':'business'},'m'))
    def test_auto_and_bounce_auxiliary(self):
        for kind in ('auto_reply','failure_notice'):
            self.assertEqual(header_route({'event_kind':kind}),'auxiliary')
    def test_extra_authorization_rejected(self):
        with self.assertRaises(ValueError):validate({'category':'business','quote':'No current need','reason':'x','approved':True},self.row)
    def test_context_change_invalidates_prior_result(self):
        row={**self.row,'thread_context':[{'body_text':'old context'}]}
        old=fingerprint(row,'m')
        row['thread_context']=[{'body_text':'new context'}]
        self.assertFalse(eligible(row,{'input_hash':old,'category':'business'},'m'))
    def test_model_and_event_change_invalidates(self):
        old=fingerprint(self.row,'m')
        self.assertNotEqual(old,fingerprint(self.row,'other-model'))
        self.assertFalse(eligible({**self.row,'event_kind':'auto_reply'}, {'input_hash':old,'category':'business'},'m'))
