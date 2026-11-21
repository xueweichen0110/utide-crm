import unittest
from scripts.inspect_one_mail_company_20261119 import (
    identity_sources, normalize_name, validate_company, validate_referrals,
)


class CompanyEvidenceTests(unittest.TestCase):
    def test_referral_rejects_quoted_history_and_invented_fields(self):
        quote = 'Please contact Alex at alex@example.test.'
        referral = {'name':'Alex','email':'alex@example.test','phone':'','title':'','quote':quote}
        self.assertEqual(validate_referrals([referral], {'body':quote}), [referral])
        with self.assertRaises(ValueError):
            validate_referrals([{**referral, 'title':'CEO'}], {'body':quote})
        sources = identity_sources({'subject':'Follow-up', 'body':'Thanks\n> '+quote})
        with self.assertRaises(ValueError):
            validate_referrals([referral], sources)

    def test_explicit_name_with_quote(self):
        result={'company_name':'Example Bio','quote':'Example Bio','source':'body','certainty':'explicit','reason':'external signature'}
        self.assertEqual(validate_company(result,{'body':'Signature: Example Bio'}),result)
    def test_domain_not_treated_as_confirmed_company(self):
        result={'company_name':'Example Bio','quote':'examplebio.com','source':'headers','certainty':'explicit','reason':'domain'}
        with self.assertRaises(ValueError):validate_company(result,{'headers':'examplebio.com'})
    def test_absent_quote_rejected(self):
        result={'company_name':'Example','quote':'invented','source':'body','certainty':'hypothesis','reason':'x'}
        with self.assertRaises(ValueError):validate_company(result,{'body':'original'})
    def test_unknown_must_remain_empty(self):
        result={'company_name':'','quote':'','source':'body','certainty':'unknown','reason':'not enough evidence'}
        self.assertEqual(validate_company(result,{'body':'Hi Richard'}),result)
    def test_name_normalization_does_not_drop_legal_suffix(self):
        self.assertNotEqual(normalize_name('Example'),normalize_name('Example LLC'))
