import unittest
from unittest.mock import MagicMock, patch

from app.screening import followup


class FollowupTests(unittest.TestCase):
    def test_existing_contact_version_and_identity_survive_append(self):
        existing = {'name':'Alice','kind':'person','email':'alice@example.org',
                    'contact_id':'stable-row','verified':True}
        public, people = followup._merge_contacts([existing], [
            {'email':'alice@example.org','kind':'person','phone':'123'},
            {'email':'info@example.org','kind':'company_public'},
        ])
        self.assertEqual(len(people),1)
        self.assertEqual(people[0]['contact_id'],'stable-row')
        self.assertTrue(people[0]['verified'])
        self.assertEqual(people[0]['phone'],'123')
        self.assertEqual(public[0]['name'],'')

    def test_stale_preview_never_updates(self):
        cur=MagicMock()
        with patch.object(followup,'_lookup',return_value=({},{})), \
             patch.object(followup,'_snapshot',return_value='new'):
            with self.assertRaisesRegex(ValueError,'已变化'):
                followup.apply_plan(cur,MagicMock(),{'screening_id':'LS-1','before':'old'})
        cur.execute.assert_not_called()
