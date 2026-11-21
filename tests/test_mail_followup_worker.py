import os
import unittest
from unittest.mock import patch
from unittest.mock import MagicMock
from scripts import mail_followup_worker as worker


class WorkerTests(unittest.TestCase):
    def test_legacy_analysis_flag_does_not_authorize_scheduled_advice(self):
        conn=MagicMock()
        conn.__enter__.return_value=conn
        conn.execute.return_value.fetchone.return_value=[True]
        with patch.dict(os.environ, {'UTIDE_MAIL_WEBHOOK_SYNC_ENABLED':'1',
                                    'UTIDE_MAIL_REPLY_ANALYSIS_ENABLED':'1'},clear=True), \
                patch.object(worker,'get_connection',return_value=conn), \
                patch.object(worker,'actors',return_value=[('sales','sales@example.com')]), \
                patch.object(worker,'authorized',return_value='sales@example.com'), \
                patch.object(worker,'project',return_value={'state':'completed'}), \
                patch('app.mail.lead_mail_state.reconcile',return_value={'state':'completed','lead_ids':[609]}), \
                patch.object(worker,'project_leads',return_value={'state':'completed'}) as leads, \
                patch('scripts.reply_analysis_worker.run',side_effect=AssertionError('must not generate advice')) as analyze:
            result=worker.run_once(True)
        analyze.assert_not_called()
        leads.assert_called_once_with('sales',[609])
        self.assertEqual(result['actors'][0]['analysis']['state'],'manual_trigger_required')

    def test_disabled_has_no_side_effect(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(worker, 'get_connection', side_effect=AssertionError):
            self.assertEqual(worker.run_once(True), {'state': 'disabled'})

    def test_check_does_not_analyze_or_link(self):
        with patch.dict(os.environ, {'UTIDE_MAIL_WEBHOOK_SYNC_ENABLED': '1'}), \
                patch.object(worker, 'get_connection', side_effect=AssertionError), \
                patch.object(worker, 'project', return_value={'state': 'completed'}) as projection:
            self.assertEqual(worker.run_once(), {'state': 'completed'})
            projection.assert_called_once_with(apply=False)

    def test_lead_projection_deduplicates_and_updates_only_existing_rows(self):
        with patch.dict(os.environ, {'UTIDE_LEADS_WEBHOOK_URL':'configured',
                                    'UTIDE_LEADS_SHEET_ID':'configured'}, clear=True), \
                patch('app.screening.ai_lead_sync.run_one', return_value={'state':'unchanged'}) as sync:
            result = worker.project_leads('sales', [609, 609])
        sync.assert_called_once_with('sales',609,apply=True,existing_only=True)
        self.assertEqual(result, {'state':'completed','items':[{'lead_id':609,'state':'unchanged'}]})

    def test_bounded_check_previews_both_sheets_without_writes(self):
        conn = MagicMock()
        conn.__enter__.return_value = conn
        conn.execute.side_effect = [None, [(609,)]]
        with patch.dict(os.environ, {'UTIDE_MAIL_WEBHOOK_SYNC_ENABLED': '1'}), \
                patch.object(worker, 'authorized', return_value='sales@example.com'), \
                patch.object(worker, 'get_connection', return_value=conn), \
                patch.object(worker, 'project', return_value={'state':'completed'}) as mail, \
                patch.object(worker, 'project_leads', return_value={'state':'completed'}) as leads:
            result = worker.run_once(actor='sales', ids=[919, 920])
        mail.assert_called_once_with(apply=False, actor='sales', ids=[919, 920])
        leads.assert_called_once_with('sales', [609], apply=False)
        self.assertEqual(result['lead_projection']['state'], 'completed')
