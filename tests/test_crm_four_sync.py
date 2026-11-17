"""Four-table runner stays read-only unless explicitly applied; synthetic services only."""
import unittest
from contextlib import ExitStack
from unittest.mock import MagicMock,patch
from scripts import run_crm_four_sync as runner

class FourSyncTests(unittest.TestCase):
    def test_missing_webhook_never_writes_or_calls_network(self):
        conn=MagicMock()
        with patch.dict('os.environ',{},clear=True),patch.object(runner,'get_connection',return_value=conn),patch.object(runner.engine,'_sync_records') as write:
            result=runner.run('utide_crm',apply=True)
        self.assertEqual(result['state'],'configuration_missing')
        write.assert_not_called();conn.__enter__.assert_not_called()

    def test_selection_is_bounded_and_shares_turns_between_owners(self):
        rows=[{'id':i,'salesperson_userid':'a'} for i in range(30)]+[{'id':99,'salesperson_userid':'b'}]
        selected=runner.select_records(rows,2)
        self.assertEqual([r['id'] for r in selected],[0,99])

    def test_foreign_database_is_rejected_before_sync(self):
        conn=MagicMock();cur=conn.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value=('utide_test',)
        with patch.dict('os.environ',{name:'https://example.invalid/secret' for name in runner.WEBHOOKS.values()},clear=True),patch.object(runner,'get_connection',return_value=conn),patch.object(runner.engine,'_sync_records') as write:
            with self.assertRaises(ValueError):runner.run('utide_crm',apply=True)
        write.assert_not_called()

    def test_probe_is_read_only_and_never_calls_sync(self):
        conn=MagicMock();cur=conn.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value=('utide_crm',)
        with ExitStack() as stack:
            stack.enter_context(patch.dict('os.environ',{name:'https://example.invalid/secret' for name in runner.WEBHOOKS.values()},clear=True))
            stack.enter_context(patch.object(runner,'get_connection',return_value=conn))
            write=stack.enter_context(patch.object(runner.engine,'_sync_records'))
            for table in runner.WEBHOOKS:
                stack.enter_context(patch.object(runner.engine,'get_pending_'+table,return_value=[]))
            self.assertEqual(runner.run('utide_crm')['state'],'ready')
        write.assert_not_called()
        self.assertEqual(cur.execute.call_args_list[0].args[0],'SET TRANSACTION READ ONLY')

    def test_apply_skips_uncertain_adds_and_reports_failed_rows(self):
        conn=MagicMock();cur=conn.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect=[('utide_crm',),(True,)]
        rows=[{'id':1,'sync_error':'ADD_RESULT_UNCONFIRMED: unknown'}, {'id':2}]
        with ExitStack() as stack:
            stack.enter_context(patch.dict('os.environ',{name:'https://example.invalid/secret' for name in runner.WEBHOOKS.values()},clear=True))
            stack.enter_context(patch.object(runner,'get_connection',return_value=conn))
            write=stack.enter_context(patch.object(runner.engine,'_sync_records'))
            for table in runner.WEBHOOKS:
                stack.enter_context(patch.object(runner.engine,'get_pending_'+table,return_value=rows if table=='customers' else []))
            result=runner.run('utide_crm',apply=True)
        self.assertEqual(result['state'],'attention_required')
        self.assertEqual(write.call_args.args[2],[{'id':2}])
        self.assertEqual(result['tables']['customers']['still_pending'],1)
        self.assertIn('pg_advisory_unlock',cur.execute.call_args.args[0])
