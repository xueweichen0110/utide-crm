import os
import unittest
from unittest.mock import MagicMock,patch
from app.mail import business_screening as screening


class JsonbCacheTests(unittest.TestCase):
    def test_excluded_test_account_has_no_model_or_database_call(self):
        with patch.dict(os.environ,{'UTIDE_MAIL_WEBHOOK_EXCLUDED_ACTORS':'nep'}), \
                patch.object(screening,'get_connection') as connect:
            model=MagicMock()
            self.assertEqual(screening.screen('nep',{'id':1},model)['state'],'excluded_actor')
        connect.assert_not_called();model.assert_not_called()
    def setUp(self):
        self.actor='sales'
        self.mailbox='sales@example.test'
        self.row={'id':1,'actor_userid':self.actor,'mailbox':self.mailbox,
                  'direction':'outbound','event_kind':'sent','subject':'Sourcing',
                  'body_text':'Please confirm the specification.',
                  'raw_data':{'mail_classification':'needs_review','mail_crm_projection':{'record_id':'keep'}}}

    def test_semantic_cache_is_usable_for_explicit_screening(self):
        row=dict(self.row,raw_data={**self.row['raw_data'],'business_screening':{
            'input_hash':screening.fingerprint(self.row,'m'),'category':'business'}})
        self.assertTrue(screening.eligible(row, screening.cached_result(row), 'm'))

    def test_stale_content_holds(self):
        row=dict(self.row,body_text='Changed',raw_data={'business_screening':{
            'input_hash':screening.fingerprint(self.row,'m'),'category':'business'}})
        self.assertFalse(screening.eligible(row, screening.cached_result(row), 'm'))

    def test_cache_reuse_does_not_call_model(self):
        row=dict(self.row,raw_data={**self.row['raw_data'],'business_screening':{
            'input_hash':screening.fingerprint(self.row,'m'),'category':'business',
            'result':{'category':'business','quote':'Please confirm','reason':'targeted communication'}}})
        model=MagicMock(side_effect=AssertionError('must not call model'))
        conn=MagicMock();cur=conn.cursor.return_value.__enter__.return_value
        with patch.dict(os.environ,{'UTIDE_MAIL_SCREENING_ENABLED':'1','UTIDE_MAIL_SCREENING_MODEL':'m'}), \
                patch.object(screening,'get_connection',return_value=conn), \
                patch.object(screening,'load_principal'), \
                patch.object(screening,'authorize_mail',return_value=self.mailbox), \
                patch.object(screening,'load_mail',return_value=row):
            self.assertEqual(screening.screen(self.actor,{'id':1},model)['state'],'cached')
        model.assert_not_called()

    def test_store_updates_only_own_jsonb_key_and_preserves_other_metadata(self):
        conn=MagicMock();conn.__enter__.return_value=conn
        cur=conn.cursor.return_value.__enter__.return_value
        cur.rowcount=1;cur.fetchone.return_value={'id':1}
        result={'category':'business','quote':'Please confirm','reason':'targeted communication'}
        with patch.dict(os.environ,{'UTIDE_MAIL_SCREENING_ENABLED':'1','UTIDE_MAIL_SCREENING_MODEL':'m'}), \
                patch.object(screening,'get_connection',return_value=conn), \
                patch.object(screening,'load_principal'), \
                patch.object(screening,'authorize_mail',return_value=self.mailbox), \
                patch.object(screening,'load_mail',return_value=self.row):
            self.assertEqual(screening.screen(self.actor,{'id':1},lambda *_:(result,{}))['state'],'screened')
        updates=[c for c in cur.execute.call_args_list if str(c.args[0]).lstrip().startswith('UPDATE')]
        self.assertEqual(len(updates),1)
        query=updates[0].args[0]
        self.assertIn('jsonb_set',query)
        self.assertIn("'{business_screening}'",query)
        self.assertIn('actor_userid=%s',query)
        self.assertIn('mailbox=%s',query)
        self.assertEqual(self.row['raw_data']['mail_crm_projection'],{'record_id':'keep'})
        self.assertFalse(any('mail_business_screening' in str(c) for c in cur.execute.call_args_list))

    def test_changed_body_before_save_does_not_store_old_result(self):
        conn=MagicMock();conn.__enter__.return_value=conn
        cur=conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value={'id':1}
        result={'category':'business','quote':'Please confirm','reason':'targeted communication'}
        with patch.dict(os.environ,{'UTIDE_MAIL_SCREENING_ENABLED':'1','UTIDE_MAIL_SCREENING_MODEL':'m'}), \
                patch.object(screening,'get_connection',return_value=conn), \
                patch.object(screening,'load_principal'), \
                patch.object(screening,'authorize_mail',return_value=self.mailbox), \
                patch.object(screening,'load_mail',side_effect=[self.row,dict(self.row,body_text='Changed')]):
            with self.assertRaisesRegex(ValueError,'context changed'):
                screening.screen(self.actor,{'id':1},lambda *_:(result,{}))
        self.assertFalse(any(str(c.args[0]).lstrip().startswith('UPDATE') for c in cur.execute.call_args_list))

    def test_model_failure_stored_as_uncertain_without_retry(self):
        conn=MagicMock();conn.__enter__.return_value=conn
        cur=conn.cursor.return_value.__enter__.return_value
        cur.rowcount=1;cur.fetchone.return_value={'id':1}
        model=MagicMock(side_effect=TimeoutError())
        with patch.dict(os.environ,{'UTIDE_MAIL_SCREENING_ENABLED':'1','UTIDE_MAIL_SCREENING_MODEL':'m'}), \
                patch.object(screening,'get_connection',return_value=conn), \
                patch.object(screening,'load_principal'), \
                patch.object(screening,'authorize_mail',return_value=self.mailbox), \
                patch.object(screening,'load_mail',return_value=self.row):
            self.assertEqual(screening.screen(self.actor,{'id':1},model)['category'],'uncertain')
        model.assert_called_once()
        update=next(c for c in cur.execute.call_args_list if str(c.args[0]).lstrip().startswith('UPDATE'))
        self.assertEqual(update.args[1][0].obj['category'],'uncertain')
