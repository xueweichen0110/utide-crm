import unittest
from app.screening.intake import check_mail_evidence, normalize_record, partition_contacts


class IntakeRules(unittest.TestCase):
    def test_public_on_company_person_separate(self):
        public, people = partition_contacts([
            {'email':'Info@Example.com','kind':'company_public'},
            {'name':'Alice','email':'Alice@Example.com','kind':'person'}])
        self.assertEqual(public[0]['email'],'info@example.com')
        self.assertEqual(public[0]['name'],'')
        self.assertEqual(people[0]['name'],'Alice')

    def test_single_person_kept_off_company_main_record(self):
        row=normalize_record({'company_name':'JRF Technology','contacts':[
            {'name':'Richard','email':'richard.fielder@jrftechnology.com','kind':'person'}]})
        self.assertIsNone(row['primary_contact'])
        self.assertEqual(row['contacts'][0]['name'],'Richard')
        self.assertEqual(len(row['contacts']),1)

    def test_multiple_public_emails_require_selection(self):
        with self.assertRaisesRegex(ValueError,'多个公共邮箱'):
            normalize_record({'company_name':'Example','contacts':[
                {'kind':'company_public','email':'a@example.com'},
                {'kind':'company_public','email':'b@example.com'}]})

    def test_multiple_contacts_with_primary(self):
        row=normalize_record({'company_name':'Example','contacts':[
            {'name':'Alice','email':'a@example.com','primary':True},
            {'name':'Bob','email':'b@example.com'}]})
        self.assertIsNone(row['primary_contact'])
        self.assertEqual(len({c['contact_id'] for c in row['contacts']}),2)
        self.assertEqual(len(row['contacts']),2)

    def test_unknown_classification_asks(self):
        with self.assertRaisesRegex(ValueError,'公共邮箱还是个人'):
            partition_contacts([{'email':'hello@example.com'}])

    def test_conflicting_kind_rejected(self):
        with self.assertRaises(ValueError):
            partition_contacts([{'email':'a@example.com','kind':'company_public'},
                                {'email':'a@example.com','name':'Alice'}])

    def test_public_cannot_have_person_name(self):
        with self.assertRaises(ValueError):
            partition_contacts([{'name':'Alice','email':'a@example.com','kind':'company_public'}])

    def test_no_email_person_retained(self):
        self.assertEqual(partition_contacts([{'name':'Alice','phone':'123'}])[1][0]['phone'],'123')

    def test_preserves_original(self):
        row=normalize_record({'company_name':'Example','score_snapshot':{'rating':'S'},
                             'attributes':[{'column':'unknown','value':'原值'}]})
        self.assertEqual(row['original']['attributes'][0]['value'],'原值')
        self.assertNotIn('ai_lead_tier',row)

    def test_duplicate_same_contact_once(self):
        contact={'name':'Alice','email':'a@example.com'}
        row=normalize_record({'company_name':'Example','contacts':[contact,contact]})
        self.assertEqual(len(row['contacts']),1)


if __name__=='__main__': unittest.main()


class MailEvidenceTests(unittest.TestCase):
    QUOTE = ('We are very interested in exploring a partnership with JRF Technology '
             'on the development of sublingual peptide formulations')

    def mail(self, **changes):
        base = {'mailbox': 'utide@utidebio.com', 'sender_email': 'utide@utidebio.com',
                'direction': 'outbound',
                'recipient_emails': ['coreyqi0622@gmail.com',
                                     'richard.fielder@jrftechnology.com'],
                'subject': '回复：Great Meeting You at SSG',
                'body_text': self.QUOTE}
        base.update(changes)
        return base

    def test_explicit_company_and_external_address_pass(self):
        external = check_mail_evidence(
            self.mail(), 'JRF Technology', self.QUOTE,
            'richard.fielder@jrftechnology.com', ['coreyqi0622@gmail.com'])
        self.assertEqual(external, ['richard.fielder@jrftechnology.com'])

    def test_own_address_is_not_external(self):
        with self.assertRaises(ValueError):
            check_mail_evidence(self.mail(), 'JRF Technology', self.QUOTE,
                                'coreyqi0622@gmail.com', ['coreyqi0622@gmail.com'])

    def test_quote_must_be_verbatim(self):
        with self.assertRaises(ValueError):
            check_mail_evidence(self.mail(), 'JRF Technology', 'JRF wants to buy',
                                'richard.fielder@jrftechnology.com')

    def test_company_must_appear_in_text(self):
        with self.assertRaises(ValueError):
            check_mail_evidence(self.mail(), 'Other Peptide Ltd', self.QUOTE,
                                'richard.fielder@jrftechnology.com')

    def test_inbound_uses_sender(self):
        external = check_mail_evidence(
            self.mail(direction='inbound', sender_email='r@jrftechnology.com',
                      recipient_emails=[], body_text=self.QUOTE),
            'JRF Technology', self.QUOTE, 'r@jrftechnology.com')
        self.assertEqual(external, ['r@jrftechnology.com'])

    def test_inbound_own_mailbox_is_not_external_evidence(self):
        with self.assertRaisesRegex(ValueError, '外部地址'):
            check_mail_evidence(self.mail(direction='inbound'),
                                'JRF Technology', self.QUOTE, 'utide@utidebio.com')

    def test_inbound_excluded_sender_is_not_external_evidence(self):
        with self.assertRaisesRegex(ValueError, '外部地址'):
            check_mail_evidence(
                self.mail(direction='inbound', sender_email='Internal@Example.com'),
                'JRF Technology', self.QUOTE, 'internal@example.com',
                [' INTERNAL@example.com '])
