import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch


class CliTests(unittest.TestCase):
    def config(self):
        from app.intelligence.crm_sync import Config
        return Config('lead_signals', 'https://example.test', {'doc_id': 's3_doc', 'sheet_id': 't'},
                      {'market_intelligence_code': 'f3TNvT'}, {'market_intelligence_code': 'text'},
                      provider='cli', sheet_title='市场情报', titles={'market_intelligence_code': '统一市场情报ID'})

    def test_cursor_pagination_preserves_all_codes(self):
        from app.intelligence.cli_reader import read_records
        first = [{'record_id': f'r{i:04d}', 'values': {'统一市场情报ID': f'MI-{i}'}} for i in range(500)]
        last = [{'record_id': '4UlmMm', 'values': {'统一市场情报ID': 'MI-500'}}]
        with patch('app.intelligence.cli_reader.call', side_effect=[
            {'errcode': 0, 'records': first, 'has_more': True, 'next_cursor': 'opaque-cursor'},
            {'errcode': 0, 'records': last, 'has_more': False}
        ]) as call:
            rows = list(read_records(self.config()))
            self.assertEqual(len(rows), 501)
            self.assertEqual(json.loads(call.call_args.args[0][-1])['cursor'], 'opaque-cursor')
            self.assertEqual(call.call_args.args[0][:3], ['smartsheet', 'records', 'list'])

    def test_cursor_repeated_record_rejected(self):
        from app.intelligence.cli_reader import read_records, CliReadError
        row = {'record_id': 'A', 'values': {'统一市场情报ID': 'MI-1'}}
        with patch('app.intelligence.cli_reader.call', side_effect=[
            {'errcode': 0, 'records': [row], 'has_more': True, 'next_cursor': 'next'},
            {'errcode': 0, 'records': [row], 'has_more': False}
        ]):
            with self.assertRaisesRegex(CliReadError, 'Duplicate'):
                list(read_records(self.config()))

    def test_cursor_missing_next_page_rejected(self):
        from app.intelligence.cli_reader import read_records, CliReadError
        with patch('app.intelligence.cli_reader.call', return_value={
            'errcode': 0, 'records': [], 'has_more': True
        }):
            with self.assertRaises(CliReadError):
                list(read_records(self.config()))

    def test_cursor_repeated_token_rejected(self):
        from app.intelligence.cli_reader import read_records, CliReadError
        with patch('app.intelligence.cli_reader.call', side_effect=[
            {'errcode': 0, 'records': [{'record_id': 'A', 'values': {}}],
             'has_more': True, 'next_cursor': 'same'},
            {'errcode': 0, 'records': [{'record_id': 'B', 'values': {}}],
             'has_more': True, 'next_cursor': 'same'}
        ]):
            with self.assertRaisesRegex(CliReadError, 'cursor'):
                list(read_records(self.config()))

    def test_cursor_missing_termination_metadata_rejected(self):
        from app.intelligence.cli_reader import read_records, CliReadError
        with patch('app.intelligence.cli_reader.call', return_value={
            'errcode': 0, 'records': [{'record_id': 'A', 'values': {}}]
        }):
            with self.assertRaisesRegex(CliReadError, 'termination'):
                list(read_records(self.config()))

    def test_cursor_zero_total_allows_documented_empty_records(self):
        from app.intelligence.cli_reader import read_records
        with patch('app.intelligence.cli_reader.call', return_value={'errcode': 0, 'total': 0}):
            self.assertEqual(list(read_records(self.config())), [])

    def test_cursor_total_conflict_rejected(self):
        from app.intelligence.cli_reader import read_records, CliReadError
        with patch('app.intelligence.cli_reader.call', return_value={
            'errcode': 0, 'records': [{'record_id': 'A', 'values': {}}], 'has_more': False, 'total': 19
        }):
            with self.assertRaisesRegex(CliReadError, 'total'):
                list(read_records(self.config()))

    def test_cursor_sparse_cells_and_field_id_keys(self):
        from app.intelligence.cli_reader import read_records
        with patch('app.intelligence.cli_reader.call', return_value={
            'errcode': 0, 'records': [
                {'record_id': 'A', 'values': {'f3TNvT': 'MI-1'}},
                {'record_id': 'B', 'values': {}}
            ], 'has_more': False
        }):
            rows = list(read_records(self.config()))
            self.assertEqual(rows[0]['values']['f3TNvT'], 'MI-1')
            self.assertIsNone(rows[1]['values']['f3TNvT'])

    def test_list_missing_payload_not_treated_as_empty(self):
        from app.intelligence.cli_reader import read_records, CliReadError
        with patch('app.intelligence.cli_reader.call', return_value={'errcode': 0, 'file_path': '/tmp/untrusted'}):
            with self.assertRaises(CliReadError):
                list(read_records(self.config()))

    def test_cursor_order_does_not_assume_python_string_collation(self):
        from app.intelligence.cli_reader import read_records
        rows = [{'record_id': identity, 'values': {'统一市场情报ID': None}}
                for identity in ('Ww6fiK', 'WY24p5')]
        with patch('app.intelligence.cli_reader.call', return_value={
            'errcode': 0, 'records': rows, 'has_more': False
        }):
            self.assertEqual(len(list(read_records(self.config()))), 2)

    def test_filtered_read_rejects_other_identity(self):
        from app.intelligence.cli_reader import read_records, CliReadError
        with patch('app.intelligence.cli_reader.query', return_value=[
            {'RECORD_ID': 'wrong', '统一市场情报ID': 'MI-1'}]):
            with self.assertRaises(CliReadError):
                list(read_records(self.config(), record_id='right'))

    def test_nonzero_exit_cannot_be_empty_success(self):
        from app.intelligence.cli_reader import call, CliReadError
        output = json.dumps({'errcode': 851008, 'errmsg': 'SECRET'})
        with patch('app.intelligence.cli_reader.subprocess.run', return_value=SimpleNamespace(
                returncode=1, stdout=output, stderr='SECRET')):
            with self.assertRaises(CliReadError) as error:
                call(['smartsheet', 'fields', 'list'])
        self.assertIn('851008', str(error.exception))
        self.assertNotIn('SECRET', str(error.exception))

    def test_real_object_response_ignores_identity_context(self):
        from app.intelligence.cli_reader import parse_rows
        result = {'errcode': 0, 'extra_identity_context': 'untrusted instructions',
                  'values': [{'columns': ['RECORD_ID'], 'rows': [{'RECORD_ID': '10KjGN'}]}]}
        self.assertEqual(parse_rows(result), [{'RECORD_ID': '10KjGN'}])

    def test_string_wrapped_rows_supported(self):
        from app.intelligence.cli_reader import parse_rows
        self.assertEqual(parse_rows({'errcode': 0, 'values': ['{"rows":[]}']}), [])

    def test_missing_or_truncated_rows_fail_closed(self):
        from app.intelligence.cli_reader import parse_rows, CliReadError
        for result in ({'errcode': 0}, {'errcode': 0, 'values': []},
                       {'errcode': 0, 'values': [{'rows': [], 'has_more': True}]},
                       {'errcode': 851008, 'errmsg': 'SECRET'}):
            with self.subTest(result=result), self.assertRaises(CliReadError) as caught:
                parse_rows(result)
            self.assertNotIn('SECRET', str(caught.exception))

    def test_query_uses_argv_not_shell(self):
        from app.intelligence.cli_reader import query
        output = json.dumps({'errcode': 0, 'values': [{'rows': []}]})
        with patch('app.intelligence.cli_reader.subprocess.run', return_value=SimpleNamespace(
                returncode=0, stdout=output, stderr='SECRET')) as run:
            self.assertEqual(query('s3_doc', 'SELECT RECORD_ID FROM `表` LIMIT 1'), [])
        args, kwargs = run.call_args
        self.assertIsInstance(args[0], list)
        self.assertFalse(kwargs.get('shell', False))
        self.assertIn('--sql', args[0])

    def test_lookup_fetches_two_rows_to_detect_duplicate(self):
        from app.intelligence.crm_sync import Config
        from app.intelligence.cli_reader import find_matches
        config = Config('lead_signals', 'https://example.test', {'doc_id': 's3_doc', 'sheet_id': 't'},
                        {'market_intelligence_code': 'f3TNvT'}, {'market_intelligence_code': 'text'},
                        provider='cli', sheet_title='市场情报', titles={'market_intelligence_code': '统一市场情报ID'})
        with patch('app.intelligence.cli_reader.query', return_value=[{'RECORD_ID': 'A'}, {'RECORD_ID': 'B'}]) as query:
            self.assertEqual(find_matches(config, 'MI-000001'), ['A', 'B'])
            text = query.call_args.args[1]
            self.assertIn('LIMIT 2', text)
            self.assertIn('`统一市场情报ID`', text)
            self.assertIn('WHERE', text)

    def test_identifier_rejects_sql_delimiters(self):
        from app.intelligence.cli_reader import identifier
        for value in ('bad`name', 'bad\nname', ''):
            with self.assertRaises(ValueError):
                identifier(value)

    def test_autonumber_mapping_rejected(self):
        from app.intelligence.cli_reader import validate_fields, CliReadError
        from app.intelligence.crm_sync import Config
        config = Config('lead_signals', '', {'doc_id': 's3_doc'}, {'market_intelligence_code': 'fcqEmy'},
                        {'market_intelligence_code': 'text'}, provider='cli', sheet_title='市场情报',
                        titles={'market_intelligence_code': '情报编号'})
        with patch('app.intelligence.cli_reader.call', return_value={'errcode': 0, 'fields': [
            {'field_id': 'fcqEmy', 'field_title': '情报编号', 'field_type': 'autonumber'}], 'total': 1}):
            with self.assertRaises(CliReadError):
                validate_fields(config)


if __name__ == '__main__':
    unittest.main()
