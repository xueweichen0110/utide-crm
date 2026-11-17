import unittest

from app.mail.advice import (AdviceError, advice_cells, advice_remote_conflicts,
                            merge_advice_evidence, normalize_advice, plan_advice_import,
                            render_development_advice)


def next_step(**overrides):
    value = {
        'version': 'next-step-20261117-r1',
        'basis': [{'field': 'identity', 'state': '确认符合', 'doc_id': 'D7',
                   'quote': 'Pure Peptide Pharmaceuticals, LLC', 'url': 'https://a.test',
                   'source_kind': 'fetched_body'}],
        'cooperation_hypothesis': {'text': '可能存在专项供货或技术合作；自产不等于外采。',
                                   'status': 'unconfirmed'},
        'verification_questions': ['哪些具体肽项目考虑外部合作？', '外包边界和负责职能是什么？'],
        'suggested_action': {'code': 'review_evidence', 'reason': '存在复核事项。',
                             'target_functions': ['Sourcing'], 'blocking_tasks': []},
        'progression_conditions': ['解决复核事项后再决定联系或报价。'],
        'advisory_only': True, 'automatic_contact': False,
    }
    value.update(overrides)
    return value


class NormalizeTests(unittest.TestCase):
    def test_next_step_becomes_one_specific_result_version(self):
        advice = normalize_advice({'company': 'ACME', 'next_step': next_step(),
                                   'generated_at': '2026-11-17T10:00:00+08:00'},
                                  prospect_code='MP-1')
        self.assertRegex(advice['result_id'], r'^SR-20261117-[0-9a-f]{12}$')
        self.assertNotEqual(advice['result_id'], advice['rule_version'])
        self.assertEqual(advice['rule_version'], 'next-step-20261117-r1')
        self.assertEqual(len(advice['basis']), 1)
        self.assertEqual(advice['sources'][0]['url'], 'https://a.test')
        self.assertEqual(advice['cooperation_hypothesis']['status'], 'unconfirmed')

    def test_explicit_result_id_and_grading_rule_are_kept_separate(self):
        payload = {'decision': {'grading_rule_version': 'icp-20261117-r3'},
                   'next_step': next_step(), 'result_id': 'RESULT-20261117-001',
                   'generated_at': '2026-11-17T10:00:00+08:00'}
        advice = normalize_advice(payload, prospect_code='MP-1')
        self.assertEqual(advice['result_id'], 'RESULT-20261117-001')
        self.assertEqual(advice['rule_version'], 'next-step-20261117-r1')
        self.assertEqual(advice['grading_rule_version'], 'icp-20261117-r3')

    def test_same_content_is_stable_and_scoped_to_the_prospect(self):
        payload = {'next_step': next_step(), 'generated_at': '2026-11-17T10:00:00+08:00'}
        first = normalize_advice(payload, prospect_code='MP-1')
        again = normalize_advice(payload, prospect_code='MP-1')
        other = normalize_advice(payload, prospect_code='MP-2')
        self.assertEqual(first['result_id'], again['result_id'])
        self.assertEqual(first['fingerprint'], again['fingerprint'])
        self.assertNotEqual(first['result_id'], other['result_id'])
        later = normalize_advice({'next_step': next_step(),
                                  'generated_at': '2026-11-17T18:00:00+08:00'},
                                 prospect_code='MP-1')
        self.assertNotEqual(first['result_id'], later['result_id'])

    def test_missing_next_step_or_version_is_named(self):
        with self.assertRaisesRegex(AdviceError, 'next_step'):
            normalize_advice({'score': 80, 'version': 'v1'}, prospect_code='MP-1')
        with self.assertRaisesRegex(AdviceError, '规则版本'):
            normalize_advice({'basis': [{'quote': 'x'}]}, prospect_code='MP-1')

    def test_basis_without_quote_is_rejected_not_silently_dropped(self):
        with self.assertRaisesRegex(AdviceError, '第 1 项的原文'):
            normalize_advice({'next_step': next_step(basis=[{'field': 'identity'}])},
                             prospect_code='MP-1')

    def test_time_requires_timezone(self):
        with self.assertRaisesRegex(AdviceError, '时区'):
            normalize_advice({'next_step': next_step(), 'generated_at': '2026-11-17T10:00:00'},
                             prospect_code='MP-1')


class RenderTests(unittest.TestCase):
    def advice(self):
        return normalize_advice({'next_step': next_step(),
                                 'generated_at': '2026-11-17T10:00:00+08:00'},
                                prospect_code='MP-1')

    def test_five_sections_and_sources_are_rendered(self):
        text = render_development_advice(self.advice())
        for heading in ('【已有依据】', '【合作假设】', '【验证问题】',
                        '【建议动作与目标职能】', '【推进条件】'):
            self.assertIn(heading, text)
        self.assertIn('https://a.test', text)
        self.assertIn('（尚待验证）', text)
        self.assertIn('目标职能：Sourcing', text)

    def test_missing_sections_are_explicit_not_invented(self):
        advice = normalize_advice({'next_step': next_step(
            basis=[], cooperation_hypothesis={'text': '', 'status': 'unconfirmed'},
            verification_questions=[], suggested_action={},
            progression_conditions=['继续验证。'], version='next-step-r1')},
            prospect_code='MP-1')
        text = render_development_advice(advice)
        self.assertEqual(text.count('（本次评分未提供）'), 4)
        self.assertIn('继续验证。', text)

    def test_oversize_text_blocks_without_truncation(self):
        with self.assertRaisesRegex(AdviceError, '超过配置上限'):
            render_development_advice(self.advice(), limit=20)

    def test_cells_include_specific_result_id_and_no_advice_means_empty(self):
        cells = advice_cells(self.advice(), advice_limit=4000, version_limit=200)
        self.assertEqual(cells['score_result_version'], self.advice()['result_id'])
        self.assertTrue(cells['development_advice'].startswith('【已有依据】'))
        self.assertEqual(advice_cells(None), {})


class ImportPlanTests(unittest.TestCase):
    def test_duplicate_and_conflict(self):
        advice = normalize_advice({'next_step': next_step(),
                                   'generated_at': '2026-11-17T10:00:00+08:00'},
                                  prospect_code='MP-1')
        self.assertEqual(plan_advice_import(None, advice)['state'], 'ready')
        self.assertEqual(plan_advice_import(
            {'result_id': advice['result_id'], 'fingerprint': advice['fingerprint']},
            advice)['state'], 'duplicate')
        with self.assertRaisesRegex(AdviceError, '已存在不同内容'):
            plan_advice_import({'result_id': advice['result_id'], 'fingerprint': 'other'}, advice)


class SentSnapshotTests(unittest.TestCase):
    def test_existing_advice_version_is_never_replaced_by_later_scoring(self):
        previous = {'advice_result_id': 'SR-OLD', 'advice_version': 'next-step-r1',
                    'advice_text': '【已有依据】old', 'via': 'recipient_email'}
        merged = merge_advice_evidence(previous, {'advice_result_id': 'SR-NEW',
                                                  'advice_text': '【已有依据】new',
                                                  'reason': 'manual'})
        self.assertEqual(merged['advice_result_id'], 'SR-OLD')
        self.assertEqual(merged['advice_text'], '【已有依据】old')
        self.assertEqual(merged['reason'], 'manual')

    def test_first_link_takes_current_advice_when_no_snapshot_exists(self):
        merged = merge_advice_evidence(None, {'advice_result_id': 'SR-NEW'})
        self.assertEqual(merged['advice_result_id'], 'SR-NEW')


class RemoteConflictTests(unittest.TestCase):
    def test_only_human_edits_conflict(self):
        wanted = {'development_advice': 'NEW', 'score_result_version': 'SR-1'}
        last = {'development_advice': 'OLD', 'score_result_version': 'SR-1'}
        self.assertEqual(advice_remote_conflicts(last, {'development_advice': 'OLD'}, wanted), [])
        self.assertEqual(advice_remote_conflicts(last, {'development_advice': 'NEW'}, wanted), [])
        self.assertEqual(advice_remote_conflicts(last, {'development_advice': 'HUMAN'}, wanted),
                         ['development_advice'])
        self.assertEqual(advice_remote_conflicts({}, {'score_result_version': 'HUMAN'}, wanted),
                         ['score_result_version'])


if __name__ == '__main__':
    unittest.main()
