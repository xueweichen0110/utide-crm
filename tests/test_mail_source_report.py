import unittest
from datetime import datetime, timezone

from app.mail.source_report import UNKNOWN_SOURCE, beijing_window, source_report

UTC = timezone.utc


def when(day, hour=10):
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def source(source_id, name, imported=1):
    return {'source_id': source_id, 'source_name': name, 'imported_at': when(imported)}


def prospect(pid, code, sources, imported=1, gap=False):
    return {'id': pid, 'prospect_code': code, 'company_name': code, 'sources': sources,
            'imported_at': when(imported), 'traceability_gap': gap}


def sent(pid, row_id, day, message='m1', to=('client@example.test',), lead=1):
    return {'id': row_id, 'prospect_id': pid, 'actor_userid': 'a', 'mailbox': 'own@example.test',
            'direction': 'outbound', 'event_kind': 'sent', 'message_id': message,
            'logical_key': message, 'recipient_emails': list(to),
            'sent_at': when(day), 'received_at': None, 'refs': [],
            'business_lead_id': lead,
            'raw_data': {'mail_classification': 'business',
                         'address_headers_v1': {'to': list(to), 'cc': []}}}


def reply(pid, row_id, day, message='r1', ref='m1', kind='human_reply',
          sender='client@example.test', status='human_reply', delivery=None):
    raw = {'mail_classification': 'business'}
    if delivery:
        raw['delivery_status'] = delivery
    return {'id': row_id, 'prospect_id': pid, 'actor_userid': 'a', 'mailbox': 'own@example.test',
            'direction': 'inbound', 'event_kind': kind, 'message_id': message,
            'logical_key': message, 'recipient_emails': [], 'sender_email': sender,
            'sent_at': None, 'received_at': when(day), 'refs': [ref],
            'response_status': status, 'raw_data': raw}


class DateWindowTests(unittest.TestCase):
    def test_month_is_beijing_midnight_and_end_is_exclusive(self):
        now = datetime(2026, 11, 17, 12, tzinfo=UTC)
        start, end, meta = beijing_window('2026-11-01', '2026-12-01', now=now)
        self.assertEqual(start.isoformat(), '2026-11-01T00:00:00+08:00')
        self.assertEqual(end.isoformat(), '2026-12-01T00:00:00+08:00')
        self.assertEqual(meta['timezone'], 'Asia/Shanghai')

    def test_invalid_or_empty_window_is_named(self):
        with self.assertRaisesRegex(ValueError, '开始日期'):
            beijing_window('2026-11-20', '2026-11-01')
        with self.assertRaisesRegex(ValueError, '格式无效'):
            beijing_window('2026/11/01', '2026-12-01')


class SourceReportTests(unittest.TestCase):
    def setUp(self):
        self.prospects = [
            prospect(1, 'MP-1', [source('apc', 'APC'), source('fda', 'FDA')]),
            prospect(2, 'MP-2', [source('fda', 'FDA', 2)], 2),
            prospect(3, 'MP-3', []),
            prospect(4, 'MP-4', [source('dact', 'DACT', 15)], 15),
        ]
        self.rows = [
            sent(1, 1, 1, 'm1'),
            reply(1, 2, 2, 'r1', 'm1'),
            sent(1, 3, 3, 'm3'),
            sent(2, 4, 2, 'm2', ('other@example.test',)),
            reply(2, 5, 3, 'r2', 'm2', kind='auto_reply', sender='other@example.test', status='pending'),
            reply(2, 6, 3, 'r3', 'm2', kind='failure_notice', sender='other@example.test',
                  status='pending', delivery='hard_bounce'),
            sent(3, 7, 3, 'm3u'),
            sent(4, 8, 15, 'm4', ('late@example.test',)),
            dict(sent(1, 9, 1, 'm1')),  # duplicate sent identity
            dict(reply(1, 10, 2, 'r1', 'm1')),  # duplicate reply identity
            reply(1, 11, 4, 'rx', 'unrelated', status='human_reply'),  # unmatched reply
        ]
        self.start = when(1, 0)
        self.end = when(20, 0)
        self.as_of = when(20, 12)

    def report(self, **kwargs):
        start = kwargs.pop('start', self.start)
        end = kwargs.pop('end', self.end)
        return source_report(self.rows, self.prospects, start=start, end=end,
                             as_of=self.as_of, **kwargs)

    def group(self, report, source_id):
        return next(item for item in report['sources'] if item['source_id'] == source_id)

    def test_same_company_in_two_sources_and_global_counts_once(self):
        report = self.report()
        apc = self.group(report, 'apc')
        fda = self.group(report, 'fda')
        self.assertEqual(apc['contacted_objects'], 1)
        self.assertEqual(fda['contacted_objects'], 2)
        # p1 is in both groups; global counts it once (4 objects, not 7 rows).
        self.assertEqual(report['global']['contacted_objects'], 4)
        self.assertEqual(report['source_overlap']['multi_source_objects'], 1)

    def test_duplicate_imports_and_replies_do_not_inflate(self):
        report = self.report()
        apc = self.group(report, 'apc')
        self.assertEqual(apc['sent_messages'], 2)
        self.assertEqual(apc['human_replies'], 1)
        self.assertEqual(apc['contacts'], 1)

    def test_no_unique_attribution_is_required(self):
        report = self.report()
        self.assertNotIn('attribution_error', report)
        self.assertEqual(self.group(report, 'apc')['human_reply_objects'], 1)
        self.assertEqual(self.group(report, 'fda')['human_reply_objects'], 1)

    def test_unknown_source_is_listed_separately(self):
        report = self.report()
        self.assertIsNotNone(report['unknown_source'])
        self.assertEqual(report['unknown_source']['source_id'], UNKNOWN_SOURCE)
        self.assertEqual(report['unknown_source']['contacted_objects'], 1)
        self.assertEqual(report['unknown_source']['roster_objects'], 1)

    def test_similar_names_are_not_merged(self):
        prospects = [prospect(1, 'MP-1', [source('apc', 'APC')]),
                     prospect(9, 'MP-9', [source('apc', 'APC')])]
        prospects[1]['company_name'] = 'ACME, Inc.'
        prospects[0]['company_name'] = 'ACME Inc'
        report = source_report([sent(1, 1, 1, 'a'), sent(9, 2, 1, 'b')], prospects,
                               start=self.start, end=self.end, as_of=self.as_of)
        self.assertEqual(report['global']['contacted_objects'], 2)

    def test_observation_window_boundary_and_immature_split(self):
        report = self.report(observation_days=14)
        dact = self.group(report, 'dact')
        self.assertEqual(dact['mature_objects'], 0)
        self.assertEqual(dact['immature_objects'], 1)
        self.assertIsNone(dact['metrics']['human_reply_object_rate']['value'])
        self.assertEqual(report['immature']['objects'], 1)
        self.assertEqual(report['global']['mature_objects'], 3)

    def test_reply_after_deadline_is_not_counted(self):
        rows = self.rows + [reply(1, 20, 16, 'late', 'm1')]
        report = source_report(rows, self.prospects, start=self.start, end=self.end,
                               as_of=self.as_of, observation_days=14)
        self.assertEqual(self.group(report, 'apc')['human_replies'], 1)

    def test_zero_denominator_returns_no_rate_not_zero_percent(self):
        empty = [prospect(1, 'MP-1', [source('dact', 'DACT')], 1)]
        report = source_report([], empty, start=self.start, end=self.end, as_of=self.as_of)
        rate = report['sources'][0]['metrics']['human_reply_object_rate']
        self.assertEqual(rate['denominator'], 0)
        self.assertIsNone(rate['value'])

    def test_date_types_select_different_companies(self):
        by_import = self.report(date_type='imported', start=when(14, 0), end=when(16, 0))
        self.assertEqual(self.group(by_import, 'dact')['contacted_objects'], 1)
        self.assertEqual(self.group(by_import, 'apc')['contacted_objects'], 0)
        by_reply = self.report(date_type='reply', start=when(2, 0), end=when(3, 0))
        self.assertEqual(by_reply['date_type'], 'reply')
        self.assertTrue(any(item['human_replies'] == 1 for item in by_reply['sources']))

    def test_to_cc_and_self_are_excluded(self):
        row = sent(1, 30, 1, 'mx', ('client@example.test', 'own@example.test'))
        row['address_headers_v1'] = {'to': ['client@example.test', 'own@example.test', 'cc@example.test'],
                                     'cc': ['cc@example.test']}
        p = [prospect(1, 'MP-1', [source('apc', 'APC')])]
        report = source_report([row], p, start=self.start, end=self.end, as_of=self.as_of)
        self.assertEqual(report['sources'][0]['contacts'], 1)
        self.assertEqual(report['sources'][0]['unverified_address_roles'], 0)

    def test_auto_reply_bounce_and_delivery_are_separate(self):
        report = self.report()
        fda = self.group(report, 'fda')
        self.assertEqual(fda['auto_replies'], 1)
        self.assertEqual(fda['failure_notices'], 1)
        self.assertEqual(fda['confirmed_hard_bounce_contacts'], 1)
        self.assertEqual(fda['confirmed_delivered_messages'], 0)
        self.assertEqual(fda['delivery_unconfirmed_messages'], 3)

    def test_source_filter_restricts_groups_and_global(self):
        report = self.report(source_filter={'apc'})
        self.assertEqual([item['source_id'] for item in report['sources']], ['apc'])
        self.assertEqual(report['global']['contacted_objects'], 1)
        self.assertIsNone(report['unknown_source'])
        self.assertEqual(report['requested_sources_not_found'], [])

    def test_traceability_gaps_are_objects_not_confirmed_companies(self):
        self.prospects[1]['traceability_gap'] = True
        report = self.report()
        self.assertEqual(report['traceability_gaps']['objects'], 1)
        self.assertEqual(report['traceability_gaps']['prospect_codes'], ['MP-2'])
        self.assertNotIn('subject_pending', report)
        self.assertIn('不代表主体已确认', report['traceability_gaps']['note'])
        self.assertEqual(report['subject_identity']['dedup_key'], 'prospect_id')
        self.assertEqual(report['subject_identity']['state'], 'not_verified')
        self.assertIn('不是已确认的公司主体', report['subject_identity']['note'])

    def test_subject_identity_does_not_treat_contacts_as_confirmation(self):
        # A verified contact and a source record ID exist, yet no subject-level
        # confirmation is implied anywhere in the report.
        report = self.report()
        self.assertEqual(report['subject_identity']['state'], 'not_verified')
        self.assertIn('只是追溯依据', report['subject_identity']['note'])
        self.assertIn('不是已确认公司数', report['definitions']['objects'])

    def test_required_overlap_and_limits_are_always_reported(self):
        report = self.report()
        self.assertIn('不可直接相加', report['note'])
        self.assertEqual(report['valid_inquiries']['state'], 'not_evaluated')
        self.assertIn('human_reply_object_rate', report['global']['metrics'])

    def test_natural_language_parameters_feed_the_same_backend_report(self):
        start, end, _ = beijing_window('2026-11-01', '2026-11-20')
        report = source_report(self.rows, self.prospects, date_type='first_touch',
                               start=start, end=end, as_of=self.as_of,
                               source_filter={'apc'}, requested_metrics=['replies', 'reply_rate'])
        self.assertEqual(report['date_type'], 'first_touch')
        self.assertEqual(report['date_range']['start'], '2026-11-01T00:00:00+08:00')
        self.assertEqual(report['requested_metrics'], ['replies', 'reply_rate'])
        self.assertEqual(report['sources'][0]['source_id'], 'apc')
        self.assertEqual(report['sources'][0]['human_replies'], 1)


if __name__ == '__main__':
    unittest.main()
