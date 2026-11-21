import unittest
from app.mappings.mail_workbench import (MAIL_WORKBENCH_FIELDS, MAIL_WORKBENCH_OPTIONAL_FIELDS,
                                         encode_mail_workbench)


class WorkbenchMappingTests(unittest.TestCase):
    def test_exact_21_confirmed_fields_stay_unchanged(self):
        self.assertEqual(len(MAIL_WORKBENCH_FIELDS), 21)
        self.assertEqual(len({v[0] for v in MAIL_WORKBENCH_FIELDS.values()}), 21)

    def test_two_new_columns_have_titles_but_no_fabricated_ids(self):
        self.assertEqual(MAIL_WORKBENCH_OPTIONAL_FIELDS,
                         {'development_advice': '开发建议', 'score_result_version': '评分结果版本'})
        self.assertNotIn('development_advice', MAIL_WORKBENCH_FIELDS)
        self.assertNotIn('score_result_version', MAIL_WORKBENCH_FIELDS)

    def test_text_and_select_have_distinct_wire_types(self):
        cells = encode_mail_workbench(
            {'contact': 'PG联系人12', 'mail_type': '业务邮件', 'message_id': '<m@example.test>'},
            {'mail_type': ['业务邮件']})
        self.assertEqual(cells['fCZyJZ'], 'PG联系人12')
        self.assertEqual(cells['fel8sj'], [{'text': '业务邮件'}])
        self.assertEqual(cells['fnGHwD'], '<m@example.test>')

    def test_extra_columns_use_verified_ids_only(self):
        extra = {'development_advice': 'fDEV123', 'score_result_version': 'fVER456'}
        cells = encode_mail_workbench(
            {'development_advice': '【已有依据】x', 'score_result_version': 'SR-1'}, {}, extra)
        self.assertEqual(cells['fDEV123'], '【已有依据】x')
        self.assertEqual(cells['fVER456'], 'SR-1')

    def test_extra_column_requires_explicit_mapping(self):
        with self.assertRaisesRegex(ValueError, '未配置'):
            encode_mail_workbench({'development_advice': 'x'}, {})

    def test_unknown_extra_name_is_rejected(self):
        with self.assertRaisesRegex(ValueError, '未知的可选字段'):
            encode_mail_workbench({}, {}, {'other': 'fX'})

    def test_example_option_is_not_implicitly_authorized(self):
        with self.assertRaises(ValueError):
            encode_mail_workbench({'mail_type': '测试选项'}, {})

    def test_unknown_or_untyped_values_fail(self):
        for values in ({'unknown': 'x'}, {'contact': {'record_id': 'x'}}):
            with self.assertRaises(ValueError):
                encode_mail_workbench(values, {})

    def test_missing_values_do_not_erase_or_invent(self):
        self.assertEqual(encode_mail_workbench({'reply_at': None, 'delivery_status': ''}, {}), {})

    def test_verified_relation_and_score_option_encode_as_distinct_cells(self):
        fields = {'lead_relation': 'fNEW', 'score_result_version': 'fPvrR3'}
        cells = encode_mail_workbench(
            {'lead_id': 'LS-000609', 'lead_relation': ['ma0KGO', 'ma0KGO'],
             'score_result_version': 'V3'},
            {'score_result_version': ['V3']}, fields)
        self.assertEqual(cells['ftcpaA'], 'LS-000609')
        self.assertEqual(cells['fNEW'], [{'record_id': 'ma0KGO'}])
        self.assertEqual(cells['fPvrR3'], [{'text': 'V3'}])
        with self.assertRaises(ValueError):
            encode_mail_workbench({'lead_relation': 609}, {}, fields)
        with self.assertRaises(ValueError):
            encode_mail_workbench({'score_result_version': 'A'}, {}, fields)

    def test_converted_lead_column_accepts_only_remote_record_ids(self):
        fields = {'lead_relation': 'ftcpaA'}
        self.assertEqual(encode_mail_workbench({'lead_relation': 'ma0KGO'}, {}, fields),
                         {'ftcpaA': [{'record_id': 'ma0KGO'}]})
        with self.assertRaises(ValueError):
            encode_mail_workbench({'lead_id': 'LS-000609'}, {}, fields)


if __name__ == '__main__':
    unittest.main()
