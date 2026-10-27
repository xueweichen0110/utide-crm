import json
import unittest
from unittest.mock import MagicMock
from scripts.diagnose_mail_acceptance import inspect_draft,digest


class AcceptanceDiagnosticTests(unittest.TestCase):
    def test_imap_diagnostics_never_modify_or_mark_seen(self):
        box=MagicMock();box.capabilities=(b'IMAP4rev1',)
        box.capability.return_value=('OK',[b'IMAP4rev1 UIDPLUS'])
        box.select.return_value=('OK',[b'1'])
        raw=b'Header: value\n\nBody\n'
        box.uid.side_effect=[('OK',[b'6 7']),('OK',[b'7']),('OK',[(b'7',raw.replace(b'\n',b'\r\n'))])]
        report=inspect_draft(box,'Drafts',{'id':'specified-id','state':'draft_created',
            'result':json.dumps({'raw_hash':digest(raw)})})
        self.assertFalse(report['cached_uidplus']);self.assertTrue(report['live_uidplus'])
        self.assertTrue(report['normalized_hash_matches'])
        box.select.assert_called_once_with('"Drafts"',readonly=True)
        self.assertEqual(report['matching_drafts_including_deleted'],2)
        self.assertEqual(report['matching_undeleted_drafts'],1)
        self.assertEqual([x.args[0] for x in box.uid.call_args_list],['SEARCH','SEARCH','FETCH'])
        self.assertEqual(box.uid.call_args_list[2].args[-1],'(BODY.PEEK[])')
        box.append.assert_not_called();box.store.assert_not_called();box.expunge.assert_not_called()
