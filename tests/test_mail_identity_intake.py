import unittest
from unittest.mock import MagicMock, patch

from app.mail import identity_intake
from scripts import mail_followup_worker as worker


class IdentityWorkerTests(unittest.TestCase):
    def test_lead_projection_precedes_original_mail_projection(self):
        conn = MagicMock()
        conn.__enter__.return_value = conn
        conn.execute.return_value.fetchone.return_value = [True]
        actions = []
        with patch.dict('os.environ', {'UTIDE_MAIL_WEBHOOK_SYNC_ENABLED': '1'}, clear=True), \
                patch.object(worker, 'get_connection', return_value=conn), \
                patch.object(worker, 'actors', return_value=[('cxw', 'cxw@example.com')]), \
                patch.object(worker, 'authorized', return_value='cxw@example.com'), \
                patch('app.mail.lead_mail_state.reconcile', return_value={'lead_ids': []}), \
                patch('app.mappings.ai_leads.target'), \
                patch.object(identity_intake, 'reconcile_identity', return_value={610}) as intake, \
                patch.object(worker, 'project_leads', side_effect=lambda *a, **k: (
                    actions.append('lead'), {'state': 'completed', 'items': [{'state': 'completed'}]}
                )[1]) as leads, \
                patch.object(worker, 'project', side_effect=lambda **k: (
                    actions.append('mail'), {'state': 'completed'}
                )[1]) as mail:
            result = worker.run_once(True, actor='cxw', ids=[3802], identity=True)
        intake.assert_called_once_with('cxw', 'cxw@example.com', [3802])
        leads.assert_called_once_with('cxw', {610}, initial_ids={610})
        mail.assert_called_once_with(apply=True, actor='cxw', ids=[3802], linked_update_only=True)
        self.assertEqual(actions, ['lead', 'mail'])
        self.assertEqual(result['state'], 'completed')

    def test_referrals_keep_same_company_evidence(self):
        identity = {'contact': {'name': 'Pat'}, 'referrals': [
            {'email': 'kim@acme.example', 'name': 'Kim', 'quote': 'Contact Kim at kim@acme.example'},
            {'email': 'other@unaffiliated.example', 'name': 'Other', 'quote': 'Contact Other'},
        ]}
        kind, name, referrals = identity_intake.contact_details(identity, 'pat@acme.example', 3802)
        self.assertEqual((kind, name), ('person', 'Pat'))
        self.assertEqual([referral['email'] for referral in referrals], ['kim@acme.example'])

    def test_requires_one_explicit_mail(self):
        with self.assertRaises(ValueError):
            worker.run_once(True, actor='cxw', ids=[3802, 3803], identity=True)
    def test_verified_domain_uses_mail_header_without_model(self):
        conn = MagicMock()
        conn.__enter__.return_value = conn
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [{
            'id': 3802, 'recipient_emails': ['person@examplebio.com'],
            'message_id': 'mail-3802', 'raw_data': {'mail_identity': {'state': 'extracted'}},
        }]
        with patch.object(identity_intake, 'get_connection', return_value=conn), \
                patch.object(identity_intake, 'load_principal'), \
                patch.object(identity_intake, 'projection_gate', return_value=True), \
                patch.object(identity_intake, 'extract_company') as model, \
                patch.object(identity_intake, 'ScreeningIntakeService') as service:
            intake = service.return_value.auto_create_from_mail
            intake.return_value = {'state': 'created', 'lead_id': 610}
            self.assertEqual(identity_intake.reconcile_identity(
                'cxw', 'cxw@example.com', [3802],
            ), {610})
        model.assert_not_called()
        self.assertEqual(intake.call_args.kwargs['company_name'], 'Example Bio')
        self.assertEqual(intake.call_args.kwargs['contact_name'], '')
        self.assertTrue(intake.call_args.kwargs['use_verified_domain'])
