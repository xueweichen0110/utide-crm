import unittest
from unittest.mock import MagicMock, patch

from app.screening.ai_lead_sync import (
    build_rows, contact_rows, decide, row_key)
from app.screening import ai_lead_sync as sync


LEAD = {'screening_id': 'LS-AI-7', 'company_name': 'JRF Technology',
        'source': '历史邮件回填；PG邮件897；Message-ID <x@y>',
        'ai_screening_status': 'pending', 'contact_name': 'Richard',
        'contact_email': 'richard.fielder@jrftechnology.com',
        'contact_phone': '', 'next_action': None}


class JournalDecisionTests(unittest.TestCase):
    def test_background_existing_only_does_not_create_first_remote_row(self):
        trace = {'import_row_id': 3, 'actor_userid': 'sales', 'payload': {}}
        with patch.object(sync, 'get_connection', return_value=MagicMock()), \
                patch.object(sync, 'mapping_target', return_value={'fingerprint': 'target', 'webhook': 'test'}), \
                patch.object(sync, 'load_trace', return_value=(LEAD, trace)), \
                patch.object(sync, 'send_add_record') as add, \
                patch.object(sync, 'save_journal') as save:
            result = sync.run_one('sales', 7, apply=True, existing_only=True)
        self.assertEqual(result['state'], 'awaiting_initial_sync')
        add.assert_not_called()
        save.assert_not_called()

    def test_adding_contact_preserves_existing_remote_row(self):
        contacts = [{'contact_id': 'one', 'name': 'Richard', 'email': 'one@example.com'},
                    {'contact_id': 'two', 'name': 'Alice', 'email': 'two@example.com'}]
        payload = {'contacts': contacts}
        first = build_rows(LEAD, payload)['contact-id:one']
        payload['sync_targets'] = {'target': {'rows': {'contact-id:one': {
            'state': 'submitted_unverified', 'record_id': 'original',
            'payload_hash': sync.digest(first)}}}}
        trace = {'import_row_id': 3, 'actor_userid': 'sales', 'payload': payload}
        with patch.object(sync, 'get_connection', return_value=MagicMock()), \
                patch.object(sync, 'mapping_target', return_value={'fingerprint': 'target', 'webhook': 'test'}), \
                patch.object(sync, 'load_trace', return_value=(LEAD, trace)), \
                patch.object(sync, 'encode_cells', side_effect=lambda value: value), \
                patch.object(sync, 'save_journal') as save, \
                patch.object(sync, 'send_add_record', return_value='new') as add, \
                patch.object(sync, 'send_update_record') as update:
            result = sync.run_one('sales', 7, apply=True)
        add.assert_called_once()
        update.assert_not_called()
        self.assertEqual(result['state'], 'completed')
        self.assertEqual([r['state'] for r in result['rows']], ['unchanged', 'submitted_unverified'])
        self.assertEqual(save.call_args.args[3]['contact-id:one']['record_id'], 'original')

    def test_first_create(self):
        self.assertEqual(decide(None, 'h'), 'create')

    def test_same_payload_unchanged(self):
        self.assertEqual(decide({'state': 'submitted_unverified', 'record_id': 'r',
                                 'payload_hash': 'h'}, 'h'), 'unchanged')

    def test_changed_payload_updates_original(self):
        self.assertEqual(decide({'state': 'submitted_unverified', 'record_id': 'r',
                                 'payload_hash': 'old'}, 'h'), 'update')

    def test_uncertain_never_retries(self):
        for state in ('attempt_started', 'outcome_unknown'):
            self.assertEqual(decide({'state': state, 'record_id': 'r',
                                     'payload_hash': 'h'}, 'h'), 'blocked_uncertain')


class ContactRowsTests(unittest.TestCase):
    def test_payload_contacts(self):
        contacts = contact_rows(LEAD, {'contacts': [
            {'name': 'Richard', 'email': 'richard.fielder@jrftechnology.com'},
            {'name': 'Alice', 'email': 'alice@jrftechnology.com'}]})
        self.assertEqual([item['name'] for item in contacts], ['Richard', 'Alice'])

    def test_primary_comes_first(self):
        contacts = contact_rows(LEAD, {
            'contacts': [{'name': 'Alice', 'email': 'alice@jrftechnology.com'},
                         {'name': 'Richard', 'email': 'richard.fielder@jrftechnology.com'}],
            'primary_contact': {'email': 'richard.fielder@jrftechnology.com'}})
        self.assertEqual(contacts[0]['name'], 'Richard')

    def test_fallback_to_main_columns(self):
        contacts = contact_rows(LEAD, {})
        self.assertEqual(contacts[0]['email'], 'richard.fielder@jrftechnology.com')

    def test_duplicate_email_once(self):
        contacts = contact_rows(LEAD, {'contacts': [
            {'name': 'Richard', 'email': 'Richard.Fielder@JRFTechnology.com'},
            {'name': 'Richard', 'email': 'richard.fielder@jrftechnology.com'}]})
        self.assertEqual(len(contacts), 1)


class RowTests(unittest.TestCase):
    def test_saved_mapped_business_fields_are_projected(self):
        lead = {**LEAD, 'company_website': 'https://example.test',
                'company_address': 'Saved address', 'outreach_status': 'contacted'}
        values = next(iter(build_rows(lead).values()))
        self.assertEqual(values['company_website'], lead['company_website'])
        self.assertEqual(values['company_address'], lead['company_address'])
        self.assertEqual(values['outreach_status'], 'contacted')

    def test_contact_email_correction_preserves_sync_key(self):
        contact = {'contact_id': 'person-1', 'name': 'Richard', 'email': 'old@example.com'}
        before = build_rows(LEAD, {'contacts': [contact]})
        after = build_rows(LEAD, {'contacts': [{**contact, 'email': 'new@example.com'}]})
        self.assertEqual(list(before), list(after))
        self.assertEqual(after['contact-id:person-1']['contact_email'], 'new@example.com')

    def test_one_contact_one_row(self):
        rows = build_rows(LEAD, {})
        self.assertEqual(len(rows), 1)
        key, values = next(iter(rows.items()))
        self.assertEqual(key, 'contact:richard.fielder@jrftechnology.com')
        self.assertEqual(values['contact_name'], 'Richard')

    def test_multiple_contacts_multiple_rows(self):
        rows = build_rows(LEAD, {'contacts': [
            {'name': 'Richard', 'email': 'richard.fielder@jrftechnology.com'},
            {'name': 'Alice', 'email': 'alice@jrftechnology.com'}]})
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(v['screening_id'] == 'LS-AI-7' for v in rows.values()))
        self.assertNotEqual(*[v['contact_email'] for v in rows.values()])

    def test_no_contact_company_row(self):
        lead = {**LEAD, 'contact_name': '', 'contact_email': ''}
        rows = build_rows(lead, {})
        self.assertEqual(list(rows), ['company'])

    def test_row_key(self):
        self.assertEqual(row_key({'contact_email': 'A@B.com'}), 'contact:a@b.com')
        self.assertEqual(row_key({'contact_name': 'Alice', 'contact_phone': '1'}),
                         'contact:Alice|1')
        self.assertEqual(row_key({}), 'company')


if __name__ == '__main__':
    unittest.main()
