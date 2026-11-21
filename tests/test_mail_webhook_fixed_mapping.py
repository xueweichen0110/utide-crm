import os
import unittest
from unittest.mock import patch
from app.mail import webhook_sync
from app.mappings.mail_workbench import MAIL_WEBHOOK_OPTIONAL_SCHEMA


class FixedMappingTests(unittest.TestCase):
    def test_relation_resolves_only_the_linked_contact_on_the_configured_sheet(self):
        from unittest.mock import MagicMock
        from app.mail.lead_link import lead_sheet_record_id

        cur = MagicMock()
        cur.fetchall.return_value = [{'bindings': {
            'contact-id:c1': {'state': 'submitted_unverified', 'record_id': 'row-1'},
            'contact-id:c2': {'state': 'attempt_started', 'record_id': 'row-2'},
        }}]
        with patch('app.mappings.ai_leads.target', return_value={'fingerprint': 'target'}):
            mail = {'raw_data': {'mail_lead_link': {'lead_id': 609, 'contact_id': 'c1'}}}
            self.assertEqual(lead_sheet_record_id(cur, 609, mail), 'row-1')
            self.assertEqual(cur.execute.call_args.args[1], ('target', '609'))
            mail['raw_data']['mail_lead_link']['contact_id'] = 'c2'
            self.assertIsNone(lead_sheet_record_id(cur, 609, mail))

    def test_imported_next_action_preserved_without_fake_version(self):
        snapshot = {'next_action': 'Ask for target specification',
                    'grading_version': 'shadow-rule', 'context_version': 'context'}
        value = webhook_sync.imported_advice(snapshot)
        self.assertEqual(value, snapshot['next_action'])
        self.assertNotIn('shadow-rule', value)
        self.assertNotIn('context', value)

    def test_missing_advice_is_not_generated(self):
        self.assertIsNone(webhook_sync.imported_advice({'rating': 'A'}))

    def test_structured_next_action_requires_mapping(self):
        with self.assertRaises(ValueError):
            webhook_sync.imported_advice({'next_action': {'unknown': 'value'}})

    def test_confirmed_advice_only(self):
        self.assertEqual(webhook_sync.optional_fields(MAIL_WEBHOOK_OPTIONAL_SCHEMA),
                         {'development_advice': 'fxDldB', 'lead_relation': 'ftcpaA'})
        self.assertNotIn('score_result_version', MAIL_WEBHOOK_OPTIONAL_SCHEMA)

    def test_no_env_mapping_required_or_used(self):
        with patch.dict(os.environ, {
            'UTIDE_MAIL_CRM_WEBHOOK_URL': 'https://example.test/hook',
            'UTIDE_MAIL_WEBHOOK_OPTIONAL_SCHEMA_JSON': 'invalid obsolete configuration',
        }, clear=True):
            self.assertEqual(webhook_sync.config()[2], {
                'development_advice': 'fxDldB', 'lead_relation': 'ftcpaA'})

class ManualAdviceTests(unittest.TestCase):
    def test_manual_nonempty_text(self):
        self.assertEqual(webhook_sync.manual_development_advice({'manual_development_advice':{'text':'Ask for specification'}}),'Ask for specification')
    def test_manual_invalid_not_silently_fallback(self):
        for value in ('', ' ', 'x'*4001, None, 4):
            with self.assertRaises(ValueError):
                webhook_sync.manual_development_advice({'manual_development_advice':{'text':value}})
    def test_manual_priority_and_real_version_preserved(self):
        class Cur:
            def execute(self,*args):pass
            def fetchall(self):return []
            def fetchone(self):return {'result_id':'actual-result','basis':[]}
        row={'id':1,'prospect_code':'MP-1','company_name':'Test','score_snapshot':{'next_action':'older'},
             'extended_data':{'manual_development_advice':{'text':'Manual action'}}}
        with patch('app.mail.webhook_sync.advice_cells',return_value={'development_advice':'old source advice','score_result_version':'actual-result'}),patch('app.mail.reply_projection.append_reply_advice'),patch('app.mail.webhook_sync.encode_mail_workbench',side_effect=lambda cells,*_:cells):
            cells=webhook_sync.payload(Cur(),'prospect',row,'nep',{'development_advice':'x','score_result_version':'y'},{},{})
        self.assertEqual(cells['development_advice'],'Manual action')
        self.assertEqual(cells['score_result_version'],'actual-result')
    def test_manual_without_result_no_fake_version(self):
        class Cur:
            def execute(self,*args):pass
            def fetchall(self):return []
            def fetchone(self):return None
        row={'id':1,'prospect_code':'MP-1','company_name':'Test','extended_data':{'manual_development_advice':{'text':'Manual action'}},'score_snapshot':{'grading_version':'rule'}}
        with patch('app.mail.reply_projection.append_reply_advice'),patch('app.mail.webhook_sync.encode_mail_workbench',side_effect=lambda cells,*_:cells):
            cells=webhook_sync.payload(Cur(),'prospect',row,'nep',{'development_advice':'x','score_result_version':'y'},{},{})
        self.assertEqual(cells['development_advice'],'Manual action')
        self.assertNotIn('score_result_version',cells)
