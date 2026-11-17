"""Unknown remote creation must not be replayed; no real database or HTTP."""
import unittest
from unittest.mock import MagicMock,patch
from app import sync_engine as sync

class SyncUncertainTests(unittest.TestCase):
    def run_sync(self,record):
        sync._sync_records(MagicMock(),'https://synthetic.invalid',[record],table_name='customers',code_field='db_customer_code',field_map={'customer_name':'field'},field_types={'customer_name':'text'})

    def test_unknown_add_is_not_replayed(self):
        row={'id':1,'customer_name':'Synthetic','sync_error':'ADD_RESULT_UNCONFIRMED: interrupted'}
        with patch.object(sync,'send_add_record') as send:
            self.run_sync(row)
            send.assert_not_called()

    def test_timeout_records_manual_review_marker(self):
        with patch.object(sync,'send_add_record',side_effect=TimeoutError('synthetic timeout')),patch.object(sync,'mark_failed') as failed:
            self.run_sync({'id':1,'customer_name':'Synthetic'})
            self.assertIn('ADD_RESULT_UNCONFIRMED',str(failed.call_args.args[-1]))
