import json
import unittest
from unittest.mock import MagicMock
from scripts.diagnose_draft_identity import inspect,describe


class DraftIdentityTests(unittest.TestCase):
    def test_payload_comparison_identifies_transport_only_and_real_edits(self):
        raw=b'Received: transport\r\nSubject: Test\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nhello\r\n'
        payload={'subject':'Test','to':'','body':'hello'}
        report=describe(raw,b'',b'1','different',payload)
        self.assertFalse(report['raw_matches_saved'])
        self.assertTrue(report['saved_payload_comparison']['body_matches'])
        self.assertTrue(report['saved_payload_comparison']['subject_matches'])
        self.assertTrue(report['saved_payload_comparison']['to_matches'])
        changed=describe(raw.replace(b'hello',b'edited'),b'',b'1',None,payload)
        self.assertFalse(changed['saved_payload_comparison']['body_matches'])
        self.assertNotIn('hello',json.dumps(report))

    def test_metadata_changes_do_not_change_text_fingerprint(self):
        raw=b'X-Utide-Draft-ID: test\nContent-Type: text/plain; charset=utf-8\n\nhello\n'
        a=describe(raw,b'',b'1',None)
        b=describe(b'Received: transport\r\n'+raw.replace(b'\n',b'\r\n'),b'',b'2',None)
        self.assertEqual(a['text_fingerprint'],b['text_fingerprint'])
        self.assertNotIn('body',a)

    def test_multiple_matches_only_peek_and_do_not_write(self):
        box=MagicMock();box.select.return_value=('OK',[])
        raw=b'X-Utide-Draft-ID: test\n\nhello\n'
        box.uid.side_effect=[('OK',[b'4 5 6'])]+[('OK',[(b'1 (FLAGS (\\Draft) INTERNALDATE "24-Oct-2026 14:00:00 +0800")',raw)])]*3
        result=inspect(box,'Drafts',{'id':'test','result':json.dumps({})})
        self.assertEqual(result['undeleted_matches'],3)
        box.select.assert_called_once_with('"Drafts"',readonly=True)
        self.assertEqual([c.args[0] for c in box.uid.call_args_list],['SEARCH','FETCH','FETCH','FETCH'])
        for c in box.uid.call_args_list[1:]:self.assertIn('BODY.PEEK[]',c.args[2])
        box.append.assert_not_called();box.store.assert_not_called();box.expunge.assert_not_called()
