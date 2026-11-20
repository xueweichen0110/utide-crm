"""Compatibility intake failures stay traceable without exposing diagnostics."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from fastapi import HTTPException
from app.crm.intake import execute_intake


class IntakeFailureReportingTests(unittest.TestCase):
    def setUp(self):
        self.data = SimpleNamespace(activity=SimpleNamespace())
        self.principal = Mock(salesperson_id='sales-a', userid='actor-a', display_name='A')
        self.conn = MagicMock()
        self.conn.__enter__.return_value = self.conn
        self.connect = Mock(return_value=self.conn)

    def test_technical_failure_has_safe_actionable_request_reference(self):
        with patch('app.crm.intake.write_customer', side_effect=RuntimeError('SQL credential=private')):
            with self.assertRaises(HTTPException) as caught:
                execute_intake(self.data, self.principal, 'request-test-42', self.connect)
        self.assertEqual(caught.exception.status_code, 500)
        self.assertIn('request-test-42', caught.exception.detail)
        self.assertIn('请勿重复提交', caught.exception.detail)
        self.assertIn('录入结果', caught.exception.detail)
        self.assertNotIn('SQL', caught.exception.detail)
        self.assertNotIn('private', caught.exception.detail)
        self.conn.commit.assert_not_called()

    def test_diagnostic_log_links_request_without_raw_exception_text(self):
        with patch('app.crm.intake.write_customer', side_effect=RuntimeError('credential=private')):
            with self.assertLogs('app.crm.intake', level='ERROR') as logs:
                with self.assertRaises(HTTPException):
                    execute_intake(self.data, self.principal, 'request-test-42', self.connect)
        text='\n'.join(logs.output)
        self.assertIn('request-test-42', text)
        self.assertIn('RuntimeError', text)
        self.assertNotIn('private', text)

    def test_business_rejection_keeps_original_status_and_message(self):
        error=HTTPException(403, '无权录入此客户')
        with patch('app.crm.intake.write_customer', side_effect=error):
            with self.assertRaises(HTTPException) as caught:
                execute_intake(self.data, self.principal, 'request-test-42', self.connect)
        self.assertIs(caught.exception, error)
        self.conn.commit.assert_not_called()
