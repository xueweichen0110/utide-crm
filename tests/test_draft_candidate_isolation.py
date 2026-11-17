import unittest
from app.mail.pilot import exact_draft_candidates,DraftConflict

class CandidateIsolationTests(unittest.TestCase):
    def test_large_unrelated_attachment_candidate_does_not_block_plain_draft(self):
        wanted=b'X-Utide-Draft-ID: wanted\r\nSubject: Test\r\n\r\nHello'
        unrelated=b'X-Utide-Draft-ID: other\r\n\r\n'+b'x'*400000
        class Box:
            def uid(self,command,*args):
                if command=='SEARCH':return 'OK',[b'1 2']
                return 'OK',[(b'literal',unrelated if args[0]==b'1' else wanted)]
        self.assertEqual(exact_draft_candidates(Box(),{'id':'wanted','payload':{}}),(b'2',wanted))

    def test_oversize_matching_plain_draft_still_stops(self):
        class Box:
            def uid(self,command,*args):
                if command=='SEARCH':return 'OK',[b'1']
                return 'OK',[(b'literal',b'X-Utide-Draft-ID: wanted\r\n\r\n'+b'x'*400000)]
        with self.assertRaises(DraftConflict):exact_draft_candidates(Box(),{'id':'wanted','payload':{}})
