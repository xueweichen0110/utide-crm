"""单封草稿保存的真实入口旁路对照：只记录，不改变放行与副作用。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import test_mail_pilot as fixtures


class DraftShadowObservationTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PilotWorkflowTests('test_own_grants_preview_exact_content_and_confirm_after_restart')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.log = Path(self.temp.name) / 'observations.jsonl'

    def enable(self):
        env = patch.dict(os.environ, {'UTIDE_GUARD_SHADOW_LOG': str(self.log)})
        env.start()
        self.addCleanup(env.stop)

    def records(self):
        return [json.loads(line) for line in self.log.read_text(encoding='utf-8').splitlines() if line.strip()]

    def preview(self):
        return self.f.service.handle(self.f.a, self.f.request)['confirmation_token']

    def test_allowed_save_records_match_without_changing_result(self):
        self.enable()
        token = self.preview()
        result = self.f.service.confirm(self.f.a, token, identity_verified=True)
        self.assertEqual(result['state'], 'draft_created')
        self.assertEqual(len(self.f.box.appended), 1)
        rows = self.records()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['event'], 'guard_shadow_observation')
        self.assertEqual(row['action'], 'draft_create')
        self.assertEqual(row['original_result'], 'claimed')
        self.assertEqual(row['diff_type'], 'match')
        self.assertTrue(row['guard_allowed'])
        self.assertTrue(row['identity_verified'])
        self.assertNotIn(token, json.dumps(row))
        self.assertNotIn('client@example.test', json.dumps(row))

    def test_denied_save_records_match_and_still_appends_nothing(self):
        self.enable()
        token = self.preview()
        self.f.store.target['company_name'] = 'Synthetic Beta'
        with self.assertRaises(ValueError):
            self.f.service.confirm(self.f.a, token, identity_verified=True)
        self.assertEqual(self.f.box.appended, [])
        rows = self.records()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['original_reason'], 'target_changed')
        self.assertEqual(rows[0]['diff_type'], 'match')
        self.assertFalse(rows[0]['guard_allowed'])
        self.assertIn('target_changed', rows[0]['reason_codes'])

    def test_unverified_identity_is_a_recorded_gap_not_a_business_change(self):
        self.enable()
        token = self.preview()
        result = self.f.service.confirm(self.f.a, token)
        self.assertEqual(result['state'], 'draft_created')
        self.assertEqual(len(self.f.box.appended), 1)
        row = self.records()[0]
        self.assertFalse(row['identity_verified'])
        self.assertIn(row['diff_type'], ('gap_missing_fact', 'guard_denied_original_allowed'))
        self.assertIn('identity_unverified', row['reason_codes'])

    def test_shadow_write_failure_never_blocks_save(self):
        directory = Path(self.temp.name) / 'not-a-file'
        directory.mkdir()
        env = patch.dict(os.environ, {'UTIDE_GUARD_SHADOW_LOG': str(directory)})
        env.start()
        self.addCleanup(env.stop)
        token = self.preview()
        with self.assertLogs('utide.guard.shadow', level='WARNING'):
            result = self.f.service.confirm(self.f.a, token, identity_verified=True)
        self.assertEqual(result['state'], 'draft_created')
        self.assertEqual(len(self.f.box.appended), 1)

    def test_disabled_shadow_writes_nothing(self):
        token = self.preview()
        result = self.f.service.confirm(self.f.a, token, identity_verified=True)
        self.assertEqual(result['state'], 'draft_created')
        self.assertEqual(len(self.f.box.appended), 1)
        self.assertFalse(self.log.exists())

    def test_repeated_confirmation_records_state_rejection(self):
        self.enable()
        token = self.preview()
        self.f.service.confirm(self.f.a, token, identity_verified=True)
        self.f.service.confirm(self.f.a, token, identity_verified=True)
        self.assertEqual(len(self.f.box.appended), 1)
        rows = self.records()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]['original_reason'], 'state_not_pending')
        self.assertEqual(rows[1]['diff_type'], 'match')


if __name__ == '__main__':
    unittest.main()
