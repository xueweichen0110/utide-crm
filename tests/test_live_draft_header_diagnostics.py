import json
import unittest
from unittest.mock import MagicMock

from app.mail.pilot import build_message
from scripts.diagnose_live_draft_headers import inspect_recent


class LiveDraftHeaderDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.row={'id':'original','mailbox':'private@example.test','payload':{
            'subject':'Meeting','to':'','body':'PRIVATE BODY'}}
        self.message=build_message(self.row['mailbox'],self.row['id'],self.row['payload'])

    def inspect(self, messages, ids=b'7 8'):
        box=MagicMock();box.select.return_value=('OK',[])
        box.uid.side_effect=[('OK',[ids])]+[('OK',[(b'metadata',m)]) for m in messages]
        result=inspect_recent(box,'Drafts',self.row)
        box.select.assert_called_once_with('"Drafts"',readonly=True)
        for command in box.uid.call_args_list:
            self.assertIn(command.args[0],('SEARCH','FETCH'))
            if command.args[0]=='FETCH':self.assertIn('BODY.PEEK[HEADER]',command.args[2])
        self.assertNotIn('PRIVATE BODY',json.dumps(result))
        self.assertNotIn('private@example.test',json.dumps(result))
        return result

    def test_missing_custom_header_and_preserved_message_id_are_distinguished(self):
        original=self.message.as_bytes().split(b'\n\n')[0]+b'\n\n'
        del self.message['X-Utide-Draft-ID']
        rewritten=self.message.as_bytes().split(b'\n\n')[0]+b'\n\n'
        result=self.inspect([original,rewritten])
        self.assertTrue(result['messages'][0]['draft_id_matches'])
        self.assertFalse(result['messages'][1]['draft_id_matches'])
        self.assertTrue(result['messages'][1]['message_id_matches'])

    def test_html_rewrite_and_missing_both_identifiers_are_visible(self):
        del self.message['X-Utide-Draft-ID'];self.message.replace_header('Message-ID','<new@test>')
        self.message.set_type('text/html')
        result=self.inspect([self.message.as_bytes().split(b'\n\n')[0]+b'\n\n'],b'8')
        item=result['messages'][0]
        self.assertEqual(item['content_type'],'text/html')
        self.assertTrue(item['subject_matches'])
        self.assertFalse(item['message_id_matches'])
        self.assertFalse(item['draft_id_matches'])

    def test_empty_mailbox_is_not_a_proof_of_deletion(self):
        result=self.inspect([],b'')
        self.assertEqual(result['undeleted_drafts'],0)
        self.assertEqual(result['messages'],[])

    def test_header_only_multipart_does_not_create_missing_boundary_defects(self):
        self.message.add_alternative('<p>PRIVATE BODY</p>',subtype='html')
        headers=self.message.as_bytes().split(b'\n\n')[0]+b'\n\n'
        result=self.inspect([headers],b'13')
        self.assertEqual(result['messages'][0]['header_defects'],0)

    def test_display_name_and_empty_to_are_compared_as_addresses(self):
        self.message.replace_header('From','Nep <private@example.test>')
        self.message['To']=''
        headers=self.message.as_bytes().split(b'\n\n')[0]+b'\n\n'
        item=self.inspect([headers],b'13')['messages'][0]
        self.assertFalse(item['from_matches'])
        self.assertFalse(item['to_matches'])
        self.assertTrue(item['from_addresses_match'])
        self.assertTrue(item['to_addresses_match'])

    def test_full_candidate_compares_signature_without_exporting_body(self):
        from scripts.diagnose_live_draft_headers import compare_candidate_content
        self.message.set_content('PRIVATE BODY\n\nNep\nUtideBio.com')
        self.message.add_alternative('<p>PRIVATE BODY</p><p>Nep<br>UtideBio.com</p>',subtype='html')
        result=compare_candidate_content(self.message.as_bytes(),self.row)
        self.assertEqual(result['mime_defects'],[])
        self.assertEqual(result['mime_types'],['multipart/alternative','text/plain','text/html'])
        self.assertTrue(result['original_nonblank_lines_are_prefix'])
        self.assertEqual(result['additional_nonblank_lines'],2)
        self.assertEqual(result['attachment_parts'],0)
        self.assertNotIn('PRIVATE BODY',json.dumps(result))
        self.assertNotIn('UtideBio.com',json.dumps(result))

    def test_changed_body_is_not_treated_as_signature_only(self):
        from scripts.diagnose_live_draft_headers import compare_candidate_content
        self.message.set_content('DIFFERENT BODY\nNep')
        result=compare_candidate_content(self.message.as_bytes(),self.row)
        self.assertFalse(result['original_nonblank_lines_are_prefix'])

    def test_candidate_full_fetch_is_explicit_bounded_and_read_only(self):
        box=MagicMock();box.select.return_value=('OK',[])
        raw=self.message.as_bytes()
        box.uid.side_effect=[('OK',[b'13']),('OK',[(b'metadata',raw.split(b'\n\n')[0]+b'\n\n')]),
                             ('OK',[(b'metadata',raw)])]
        result=inspect_recent(box,'Drafts',self.row,candidate_uid=13)
        self.assertIn('candidate_content',result)
        self.assertIn('BODY.PEEK[]<0.200001>',box.uid.call_args_list[-1].args[2])
        box.select.assert_called_once_with('"Drafts"',readonly=True)
