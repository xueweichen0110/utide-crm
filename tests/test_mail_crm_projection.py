import unittest
from datetime import datetime,timezone

class ProjectionTests(unittest.TestCase):
    def test_explicit_business_cold_mail_can_enter_workbench_without_crm_creation(self):
        from app.mail.crm_projection import project
        row=self.row();row['business_lead_id']=None;row['raw_data']={'mail_classification':'business'}
        with self.assertRaises(ValueError):project(row,'utide_test')
        value=project(row,'utide_test',allow_unlinked=True)
        self.assertEqual(value['target_kind'],'unlinked')
        self.assertEqual(value['target_id'],'')
        row['raw_data']={}
        with self.assertRaises(ValueError):project(row,'utide_test',allow_unlinked=True)
    def test_webhook_write_reuses_existing_record_id(self):
        from app.mail.crm_projection import WeComMailSink
        from unittest.mock import patch
        sink=WeComMailSink.__new__(WeComMailSink)
        with patch.dict('os.environ',{'UTIDE_MAIL_CRM_WEBHOOK_URL':'https://example.test/private-webhook'}),patch('app.wecom_client.send_add_record',return_value='record-1') as add,patch('app.wecom_client.send_update_record') as update:
            self.assertEqual(sink.write(None,{'field':'value'}),'record-1')
            self.assertEqual(sink.write('record-1',{'field':'changed'}),'record-1')
            self.assertEqual(add.call_count,1)
            update.assert_called_once_with('https://example.test/private-webhook','record-1',{'field':'changed'})

    def test_prospect_target_requires_explicit_allow_and_is_not_named_lead(self):
        from app.mail.crm_projection import project
        row=self.row();row['business_lead_id']=None;row['prospect_id']=7;row['raw_data']={}
        with self.assertRaises(ValueError):project(row,'utide_test')
        value=project(row,'utide_test',allow_unlinked=True)
        self.assertEqual(value['target_kind'],'prospect')
        self.assertEqual(value['target_id'],'7')
        self.assertEqual(value['record_no'],'MF-00000001')
    def test_new_address_roles_do_not_mix_cc_with_to(self):
        from app.mail.crm_projection import project
        row=self.row();row['recipient_emails']=['to@example.test','cc@example.test']
        row['raw_data']['address_headers_v1']={'to':['to@example.test'],'cc':['cc@example.test']}
        value=project(row,'utide_test')
        self.assertEqual(value['recipients'],'to@example.test')
        self.assertEqual(value['cc'],'cc@example.test')
        legacy=project(self.row(),'utide_test')
        self.assertFalse(legacy['address_roles_verified'])
    def row(self):
        return {'id':1,'actor_userid':'a','mailbox':'own@example.test','message_id':'m@example.test','logical_key':'one',
            'direction':'inbound','event_kind':'reply_unreviewed','sender_email':'client@example.test','recipient_emails':['own@example.test'],
            'subject':'Client question','body_text':'Full original body','received_at':datetime.now(timezone.utc),
            'business_lead_id':3,'raw_data':{}}
    def test_full_original_and_target_are_exported_without_duplicate_body_storage(self):
        from app.mail.crm_projection import project
        value=project(self.row(),'utide_test')
        self.assertEqual(value['body'],'Full original body');self.assertEqual(value['target_kind'],'business_lead')
        self.assertEqual(value['target_id'],'3');self.assertIn('m@example.test',value['message_id'])
        self.assertEqual(value['source_id'],'1')
    def test_security_promotion_and_unlinked_mail_cannot_leak_to_crm(self):
        from app.mail.crm_projection import project
        for kind in ('security_notice','promotion'):
            row=self.row();row['raw_data']={'mail_classification':kind}
            with self.assertRaises(ValueError):project(row,'utide_test')
        row=self.row();row['business_lead_id']=None
        with self.assertRaises(ValueError):project(row,'utide_test')
    def test_partial_body_is_never_claimed_as_full_original(self):
        from app.mail.crm_projection import project
        row=self.row();row['body_text']='[邮件超过2MB，试验仅保存邮件头；请到原邮箱查看正文和附件]'
        with self.assertRaises(ValueError):project(row,'utide_test')
