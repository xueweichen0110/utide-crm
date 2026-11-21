import unittest

from app.mail.threading import compute, digest, domains, normalize_subject, plan_thread_rows


class SubjectTests(unittest.TestCase):
    def test_repeated_prefixes(self):
        self.assertEqual(normalize_subject('Re: 回复：RE: Follow-up'), 'follow-up')

    def test_whitespace_and_case(self):
        self.assertEqual(normalize_subject('  Sublingual   Peptide  '), 'sublingual peptide')

    def test_plain_subject_unchanged(self):
        self.assertEqual(normalize_subject('Great Meeting You at SSG'), 'great meeting you at ssg')


class DomainTests(unittest.TestCase):
    def test_extract(self):
        self.assertEqual(domains(['Richard.Fielder@JRFTechnology.com', 'x@other.com']),
                         {'jrftechnology.com', 'other.com'})

    def test_skip_invalid(self):
        self.assertEqual(domains(['', None, 'no-at-sign']), set())


class ComputeTests(unittest.TestCase):
    def test_pair_inherits_even_if_reply_comes_first_in_the_batch(self):
        plans = plan_thread_rows([
            {'id': 920, 'message_id': 'm920', 'refs': ['older', 'm919']},
            {'id': 919, 'message_id': 'm919', 'refs': []},
        ])
        self.assertEqual(plans[919][0], plans[920][0])
        self.assertEqual(plans[920][1], 'inherited')

    def test_conflicting_saved_threads_and_cycles_are_not_overwritten(self):
        self.assertEqual(plan_thread_rows([
            {'id': 920, 'message_id': 'm920', 'refs': ['older', 'm919']},
        ], {'older': 'th-one', 'm919': 'th-two'})[920], (None, 'conflict'))
        plans = plan_thread_rows([
            {'id': 919, 'message_id': 'm919', 'refs': ['m920']},
            {'id': 920, 'message_id': 'm920', 'refs': ['m919']},
        ])
        self.assertTrue(all(value == (None, 'conflict') for value in plans.values()))
    def test_inherits_known_reference(self):
        value, basis = compute('m3', ['m1', 'm2'], 'Re: Topic', ['x@a.com'],
                               known={'m2': 'th-known'})
        self.assertEqual((value, basis), ('th-known', 'inherited'))

    def test_oldest_reference_is_root(self):
        value, basis = compute('m3', ['m1', 'm2'], 'Re: Topic', ['x@a.com'])
        self.assertEqual(value, digest('root:m1'))
        self.assertEqual(basis, 'references_root')

    def test_subject_domain_fallback(self):
        value, basis = compute('m1', [], '回复：Follow-up', ['richard@jrftechnology.com'])
        self.assertEqual(value, digest('subject:follow-up|jrftechnology.com'))
        self.assertEqual(basis, 'subject_domain')

    def test_multiple_domains_do_not_group(self):
        value, basis = compute('m1', [], 'Follow-up', ['x@a.com', 'y@b.com'])
        self.assertEqual(value, digest('message:m1'))
        self.assertEqual(basis, 'self')

    def test_no_domain_uses_own_message(self):
        value, basis = compute('m1', [], 'Follow-up', [])
        self.assertEqual((value, basis), (digest('message:m1'), 'self'))

    def test_missing_identity(self):
        self.assertEqual(compute('', [], '', []), (None, 'missing_identity'))

    def test_idempotent(self):
        first = compute('m1', ['r1'], 'Re: X', ['x@a.com'])
        second = compute('m1', ['r1'], 'Re: X', ['x@a.com'])
        self.assertEqual(first, second)


if __name__ == '__main__':
    unittest.main()
