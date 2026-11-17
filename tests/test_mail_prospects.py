import unittest
from datetime import datetime, timezone

from app.mail.prospects import (ProspectContact, ProspectAction, ProspectSource, can_see,
                                plan_preview, normalize_contact, company_key,
                                prospect_workbench_cells, requested_sources,
                                handle_prospect_action)


class SourceAttachmentTests(unittest.TestCase):
    def test_multiple_sources_are_kept_without_choosing_one(self):
        action = ProspectAction(action='preview', operation='create', company_name='ACME',
                                sources=[ProspectSource(source_id='APC', source_ref='r1'),
                                         ProspectSource(source_name='FDA', source_ref='r2')])
        sources = requested_sources(action)
        self.assertEqual([item['source_id'] for item in sources], ['apc', 'fda'])
        self.assertEqual([item['source_ref'] for item in sources], ['r1', 'r2'])

    def test_same_source_different_imports_keep_traceability(self):
        action = ProspectAction(action='preview', operation='update',
                                prospect_code='MP-20261117-000001',
                                sources=[ProspectSource(source_id='APC', source_ref='r1',
                                                        import_batch_id='b1'),
                                         ProspectSource(source_id='apc', source_ref='r2',
                                                        import_batch_id='b2')])
        self.assertEqual(len(requested_sources(action)), 2)

    def test_blank_source_is_not_invented(self):
        action = ProspectAction(action='preview', operation='create', company_name='ACME')
        self.assertEqual(requested_sources(action), [])


class PermissionTests(unittest.TestCase):
    class Principal:
        def __init__(self, userid, admin=False):
            self.userid = userid
            self.admin = admin

        def all(self, *args):
            return self.admin

    def test_empty_owner_is_not_public(self):
        row = {'created_by': 'u2', 'owner_userid': None}
        self.assertFalse(can_see(self.Principal('u1'), row))
        self.assertTrue(can_see(self.Principal('u2'), row))
        self.assertTrue(can_see(self.Principal('u1', True), row))


class ContactTests(unittest.TestCase):
    def test_contact_needs_name_or_email(self):
        with self.assertRaisesRegex(ValueError, '联系人待补充'):
            normalize_contact({'title': '采购'})

    def test_invalid_email_is_named_not_silently_dropped(self):
        with self.assertRaisesRegex(ValueError, 'bad@'):
            normalize_contact({'name': 'A', 'email': 'bad@'})


class PlanTests(unittest.TestCase):
    def contact(self, email='buyer@example.test', name='Buyer'):
        return ProspectContact(name=name, email=email)

    def test_create_requires_company_name(self):
        with self.assertRaisesRegex(ValueError, '公司名称'):
            plan_preview('create', '', [self.contact()], {})

    def test_create_rejects_duplicate_emails_in_one_submission(self):
        with self.assertRaisesRegex(ValueError, '重复联系人邮箱'):
            plan_preview('create', 'ACME', [self.contact(), self.contact('BUYER@example.test', 'B')], {})

    def test_existing_company_same_contact_is_duplicate_not_rewrite(self):
        existing = {'prospect_code': 'MP-20261117-000001',
                    'contacts': [{'contact_name': 'Buyer', 'email': 'buyer@example.test'}]}
        plan = plan_preview('create', 'acme', [self.contact()], {}, existing)
        self.assertEqual(plan['state'], 'duplicate')
        self.assertEqual(plan['prospect_code'], 'MP-20261117-000001')

    def test_same_subject_two_sources_reuses_one_object(self):
        # Same normalized company name plus only new source tags: reuse the existing
        # object instead of creating a second prospect_id that would double count.
        existing = {'prospect_code': 'MP-20261117-000001',
                    'contacts': [{'contact_name': 'Buyer', 'email': 'buyer@example.test'}]}
        sources = [{'source_id': 'fda', 'source_name': 'FDA',
                    'source_ref': 'r2', 'import_batch_id': 'b2'}]
        plan = plan_preview('create', 'ACME, Inc.', [self.contact()], {}, existing,
                            sources=sources)
        self.assertEqual(plan['state'], 'ready')
        self.assertEqual(plan['reuse_prospect_code'], 'MP-20261117-000001')
        self.assertIn('不新建', plan['message'])

    def test_same_contact_without_sources_stays_duplicate(self):
        existing = {'prospect_code': 'MP-20261117-000001',
                    'contacts': [{'contact_name': 'Buyer', 'email': 'buyer@example.test'}]}
        plan = plan_preview('create', 'ACME', [self.contact()], {}, existing, sources=[])
        self.assertEqual(plan['state'], 'duplicate')
        self.assertNotIn('reuse_prospect_code', plan)

    def test_existing_company_with_new_contact_requires_append_operation(self):
        existing = {'prospect_code': 'MP-20261117-000001',
                    'contacts': [{'contact_name': 'Buyer', 'email': 'buyer@example.test'}]}
        plan = plan_preview('create', 'ACME', [self.contact('new@example.test', 'New')], {}, existing)
        self.assertEqual(plan['state'], 'existing')
        self.assertEqual(plan['requires_operation'], 'append_contact')
        self.assertEqual(len(plan['new_contacts']), 1)

    def test_append_contact_needs_original_record(self):
        with self.assertRaisesRegex(ValueError, '待触达编号'):
            plan_preview('append_contact', 'ACME', [self.contact()], {}, None)

    def test_update_rejects_fields_outside_allowlist(self):
        existing = {'prospect_code': 'MP-1', 'contacts': [], 'company_name': 'ACME'}
        with self.assertRaisesRegex(ValueError, '不允许'):
            plan_preview('update', 'ACME', [], {'owner_userid': 'someone'}, existing)

    def test_manual_status_cannot_set_derived_states(self):
        existing = {'prospect_code': 'MP-1', 'contacts': [], 'company_name': 'ACME',
                    'processing_status': '待触达'}
        with self.assertRaisesRegex(ValueError, '跟进中'):
            plan_preview('update', 'ACME', [], {'processing_status': '待回复'}, existing)

    def test_update_without_change_does_not_generate_preview(self):
        existing = {'prospect_code': 'MP-1', 'contacts': [], 'company_name': 'ACME',
                    'processing_status': '跟进中'}
        plan = plan_preview('update', 'ACME', [], {'processing_status': '跟进中'}, existing)
        self.assertEqual(plan['state'], 'no_change')

    def test_update_cannot_blank_company_name(self):
        existing = {'prospect_code': 'MP-1', 'contacts': [], 'company_name': 'ACME'}
        with self.assertRaisesRegex(ValueError, '公司名称不能清空'):
            plan_preview('update', 'ACME', [], {'company_name': None}, existing)

    def test_company_key_ignores_case_space_and_punctuation(self):
        self.assertEqual(company_key('ACME, Inc.'), company_key('acme inc'))


class WorkbenchCellsTests(unittest.TestCase):
    def test_only_real_facts_are_written_and_unassigned_owner_stays_blank(self):
        prospect = {'prospect_code': 'MP-20261117-000001', 'company_name': 'ACME',
                    'processing_status': '待触达', 'owner_userid': None,
                    'last_reply_at': None, 'last_reply_sender': None}
        cells = prospect_workbench_cells(prospect, [{'contact_name': 'Buyer',
                                                     'email': 'buyer@example.test'}], {})
        self.assertEqual(cells['record_id'], 'MP-20261117-000001')
        self.assertEqual(cells['processing_status'], '待触达')
        self.assertNotIn('owner', cells)
        self.assertNotIn('message_id', cells)
        self.assertNotIn('sender', cells)
        self.assertNotIn('reply_at', cells)

    def test_owner_uses_configured_label_only(self):
        prospect = {'prospect_code': 'MP-1', 'company_name': 'ACME',
                    'processing_status': '待回复', 'owner_userid': 'sales1'}
        cells = prospect_workbench_cells(prospect, [], {'sales1': '销售一'})
        self.assertEqual(cells['owner'], '销售一')
        self.assertEqual(prospect_workbench_cells(prospect, [], {}).get('owner'), None)

    def advice(self):
        return {'result_id': 'SR-20261117-abc123', 'rule_version': 'next-step-20261117-r1',
                'basis': [{'field': 'identity', 'quote': 'ACME, LLC',
                           'url': 'https://acme.test'}],
                'cooperation_hypothesis': {'text': '可能存在供货合作。', 'status': 'unconfirmed'},
                'verification_questions': ['是否采购？'],
                'suggested_action': {'code': 'identify_contact', 'reason': '先核对职能。',
                                     'target_functions': ['Sourcing']},
                'progression_conditions': ['确认需求后再报价。']}

    def test_advice_and_specific_result_version_are_rendered(self):
        prospect = {'prospect_code': 'MP-1', 'company_name': 'ACME',
                    'processing_status': '待触达'}
        cells = prospect_workbench_cells(prospect, [], {}, advice=self.advice())
        self.assertEqual(cells['score_result_version'], 'SR-20261117-abc123')
        self.assertIn('【已有依据】', cells['development_advice'])
        self.assertIn('https://acme.test', cells['development_advice'])
        self.assertIn('（尚待验证）', cells['development_advice'])

    def test_no_advice_leaves_both_new_columns_empty(self):
        prospect = {'prospect_code': 'MP-1', 'company_name': 'ACME',
                    'processing_status': '待触达'}
        cells = prospect_workbench_cells(prospect, [], {})
        self.assertNotIn('development_advice', cells)
        self.assertNotIn('score_result_version', cells)

    def test_advice_limit_blocks_instead_of_truncating(self):
        prospect = {'prospect_code': 'MP-1', 'company_name': 'ACME',
                    'processing_status': '待触达'}
        with self.assertRaisesRegex(ValueError, '超过配置上限'):
            prospect_workbench_cells(prospect, [], {}, advice=self.advice(), advice_limit=10)


class ActionGuardTests(unittest.TestCase):
    def test_confirm_must_be_submitted_alone(self):
        with self.assertRaisesRegex(ValueError, '确认必须单独'):
            handle_prospect_action(None, {'action': 'confirm',
                                          'confirmation_token': 'pp.' + 'a' * 32,
                                          'company_name': 'ACME'})

    def test_confirm_requires_token(self):
        with self.assertRaisesRegex(ValueError, '确认必须单独提交原预览令牌'):
            handle_prospect_action(None, {'action': 'confirm'})

    def test_cancel_requires_token(self):
        with self.assertRaisesRegex(ValueError, '取消需要提供原预览令牌'):
            handle_prospect_action(None, {'action': 'cancel'})

    def test_unknown_field_is_rejected_by_schema(self):
        with self.assertRaises(Exception):
            ProspectAction.model_validate({'action': 'list', 'owner_userid': 'x'})

    def test_advice_import_requires_prospect_and_structured_payload(self):
        with self.assertRaisesRegex(ValueError, '待触达编号'):
            handle_prospect_action(None, {'action': 'advice_import'})
        with self.assertRaisesRegex(ValueError, '五段建议'):
            handle_prospect_action(None, {'action': 'advice_import',
                                          'prospect_code': 'MP-20261117-000001'})

    def test_advice_get_requires_prospect_code(self):
        with self.assertRaisesRegex(ValueError, '待触达编号'):
            handle_prospect_action(None, {'action': 'advice_get'})


if __name__ == '__main__':
    unittest.main()
