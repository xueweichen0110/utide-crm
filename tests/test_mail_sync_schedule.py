import os
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from fastapi import HTTPException


class MailScheduleTests(unittest.TestCase):
    def module(self):
        from app.mail import workbench_sync
        return workbench_sync

    def test_seconds_setting_and_invalid_values(self):
        m = self.module()
        self.assertEqual(m.interval_seconds({}), 300)
        self.assertEqual(m.interval_seconds({'CRM_SYNC_INTERVAL_SECONDS': '60'}), 60)
        for value in ('', '0', '-1', '1.5', 'invalid'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                m.interval_seconds({'CRM_SYNC_INTERVAL_SECONDS': value})

    def test_discovery_uses_active_bound_authorized_users_without_allowlist(self):
        m = self.module()
        with patch.dict(os.environ, {'UTIDE_MAIL_CRM_USERS': 'nobody'}), \
             patch.object(m, 'active_actors', return_value=['a', 'b', 'c']), \
             patch.object(m, 'account_configs', return_value={'a': {}, 'b': {}}), \
             patch.object(m, 'require_sync_actor') as auth:
            def authorize(actor):
                if actor == 'b':
                    raise HTTPException(403, 'revoked')
                return MagicMock(), 'a@example.test'
            auth.side_effect = authorize
            self.assertEqual(m.eligible_actors(), ['a'])

    def test_disabled_does_not_open_database(self):
        m = self.module()
        with patch.dict(os.environ, {'UTIDE_MAIL_WORKBENCH_SYNC_ENABLED': '0'}), \
             patch.object(m, 'get_connection') as connect:
            self.assertEqual(m.run_once()['state'], 'disabled')
            connect.assert_not_called()

    def run_job(self, lock=True, failure=False):
        m = self.module()
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (lock,)
        service = MagicMock()
        if failure:
            service.link_sent_mail.side_effect = [ValueError('failure'), {'linked': 1}]
        with patch.dict(os.environ, {'UTIDE_MAIL_WORKBENCH_SYNC_ENABLED': '1'}), \
             patch.object(m, 'get_connection', return_value=conn), \
             patch.object(m, 'eligible_actors', return_value=['a', 'b']), \
             patch.object(m, 'require_sync_actor', return_value=(MagicMock(), 'box')), \
             patch.object(m, 'prospect_service', return_value=service), \
             patch.object(m, 'sync_mail', return_value={'state': 'completed'}) as sync:
            result = m.run_once()
        return result, conn, service, sync

    def test_overlap_performs_no_projection(self):
        result, conn, service, sync = self.run_job(lock=False)
        self.assertEqual(result['state'], 'busy')
        service.link_sent_mail.assert_not_called()
        sync.assert_not_called()
        conn.close.assert_called_once()

    def test_failure_isolated_and_lock_released(self):
        result, conn, service, sync = self.run_job(failure=True)
        self.assertEqual(result['state'], 'completed_with_errors')
        self.assertEqual(result['actors'][0]['state'], 'failed')
        self.assertEqual(result['actors'][1]['state'], 'completed')
        self.assertIn('pg_advisory_unlock', conn.execute.call_args.args[0])
        conn.close.assert_called_once()

    def test_revocation_before_execution_prevents_side_effect(self):
        m = self.module()
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (True,)
        with patch.dict(os.environ, {'UTIDE_MAIL_WORKBENCH_SYNC_ENABLED': '1'}), \
             patch.object(m, 'get_connection', return_value=conn), \
             patch.object(m, 'eligible_actors', return_value=['a']), \
             patch.object(m, 'require_sync_actor', side_effect=HTTPException(403)), \
             patch.object(m, 'prospect_service') as service:
            result = m.run_once()
        self.assertEqual(result['actors'][0]['state'], 'failed')
        service.assert_not_called()

    def test_mail_entry_checks_permissions_without_allowlist(self):
        from app.mail.crm_projection import sync_mail_crm
        with patch.dict(os.environ, {'UTIDE_MAIL_CRM_SYNC_ENABLED': '1', 'UTIDE_MAIL_CRM_USERS': ''}), \
             patch('app.mail.crm_projection.load_principal', side_effect=HTTPException(403)), \
             self.assertRaises(HTTPException):
            sync_mail_crm('a')

    def test_prospect_entry_rejects_before_external_client(self):
        from app.mail.prospects import ProspectService
        service = ProspectService()
        service.principal_loader = MagicMock(side_effect=HTTPException(403))
        with patch.dict(os.environ, {'UTIDE_MAIL_WORKBENCH_SYNC_ENABLED': '1', 'UTIDE_MAIL_CRM_USERS': ''}), \
             patch('app.mail.crm_projection.WeComMailSink') as sink, \
             self.assertRaises(HTTPException):
            service.sync_projection('a')
        sink.assert_not_called()


if __name__ == '__main__':
    unittest.main()
