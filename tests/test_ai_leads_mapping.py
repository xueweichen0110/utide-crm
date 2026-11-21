import os
import unittest
from unittest.mock import patch
from app.mappings.ai_leads import FIELDS,TYPES,SCHEMA,preflight,encode_cells


class LeadMappingTests(unittest.TestCase):
    def test_confirmed_new_target(self):
        self.assertEqual(FIELDS['company_name'],'f6LW6x')
        self.assertEqual(FIELDS['screening_id'],'f3eogv')
        self.assertEqual(FIELDS['next_action'],'fKeBtp')
        self.assertEqual(len(FIELDS.values()),len(set(FIELDS.values())))
        self.assertTrue(all(value in SCHEMA for value in FIELDS.values()))

    def test_actual_types(self):
        self.assertEqual(TYPES['ai_value_potential_score'],'progress')
        self.assertEqual(TYPES['contact_email'],'email')
        self.assertEqual(TYPES['human_product_match'],'text')
        self.assertEqual(TYPES['should_enter_crm'],'single_select')

    def test_check_never_prints_webhook(self):
        with patch.dict(os.environ,{'UTIDE_LEADS_WEBHOOK_URL':'https://example.invalid/secret-token','UTIDE_LEADS_SHEET_ID':'sheet'}):
            result=preflight()
        self.assertFalse(result['http_called'])
        self.assertNotIn('secret-token',str(result))

    def test_missing_config_rejected(self):
        with patch.dict(os.environ,{'UTIDE_LEADS_WEBHOOK_URL':'','UTIDE_LEADS_SHEET_ID':''}):
            with self.assertRaises(ValueError):preflight()

    def test_encode_real_types(self):
        cells=encode_cells({'screening_id':'LS-AI-1','company_name':'JRF Technology',
            'contact_email':'Richard.Fielder@JRFTechnology.com',
            'contact_phone':'+1 (555) 010-2000','ai_screening_status':'pending'})
        self.assertEqual(cells['f3eogv'],[{'type':'text','text':'LS-AI-1'}])
        self.assertEqual(cells['ftkBKr'],'richard.fielder@jrftechnology.com')
        self.assertEqual(cells['fRQqcy'],'15550102000')
        self.assertEqual(cells['fdNPZj'],[{'text':'pending'}])

    def test_unknown_option_or_type_rejected(self):
        with self.assertRaisesRegex(ValueError,'不支持选项'):
            encode_cells({'ai_screening_status':'unknown'})
        with self.assertRaisesRegex(ValueError,'progress编码尚未'):
            encode_cells({'ai_value_potential_score':88})

    def test_unknown_field_rejected(self):
        with self.assertRaisesRegex(ValueError,'未映射字段'):
            encode_cells({'company_name':'X','raw_data':{'a':1}})

    def test_relation_wire_encoding_uses_schema_type(self):
        key = 'crm_customer_record_id'
        with patch.dict(TYPES, {key: 'two_way_link_records'}):
            self.assertEqual(encode_cells({key: ['row-a', 'row-b']}),
                             {FIELDS[key]: [{'record_id': 'row-a'}, {'record_id': 'row-b'}]})

    def test_replied_keeps_contacted_touch_status_and_separate_reply_status(self):
        cells = encode_cells({'outreach_status': 'replied', 'email_reply_status': 'human_reply'})
        self.assertEqual(cells[FIELDS['outreach_status']], [{'text': 'contacted'}])
        self.assertEqual(cells[FIELDS['email_reply_status']], [{'text': 'human_reply'}])
