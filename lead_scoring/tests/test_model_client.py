"""Provider selection uses fake credentials and never contacts model services."""
import os
import sys
import unittest
from types import ModuleType
from unittest.mock import MagicMock, patch

from lead_scoring.engine import get_client


class ModelClientTests(unittest.TestCase):
    def client(self, model, **overrides):
        values = {
            'LEAD_SCREENING_MODEL': model,
            'KIMI_API_KEY': 'kimi-test-key',
            'KIMI_BASE_URL': 'https://kimi.test.invalid/v1',
            'DEEPSEEK_API_KEY': 'deepseek-test-key',
            'DEEPSEEK_BASE_URL': 'https://deepseek.test.invalid/v1',
        }
        values.update(overrides)
        environment = patch.dict(os.environ, values)
        environment.start()
        self.addCleanup(environment.stop)
        sdk = ModuleType('openai')
        factory = sdk.OpenAI = MagicMock()
        constructor = patch.dict(sys.modules, {'openai': sdk})
        constructor.start()
        self.addCleanup(constructor.stop)
        return factory

    def test_kimi_does_not_require_deepseek_configuration(self):
        factory = self.client('kimi-k3', DEEPSEEK_API_KEY='', DEEPSEEK_BASE_URL='')
        self.assertIs(get_client(), factory.return_value)
        factory.assert_called_once_with(api_key='kimi-test-key', base_url='https://kimi.test.invalid/v1')

    def test_deepseek_does_not_require_kimi_configuration(self):
        factory = self.client('deepseek-chat', KIMI_API_KEY='', KIMI_BASE_URL='')
        get_client()
        factory.assert_called_once_with(api_key='deepseek-test-key', base_url='https://deepseek.test.invalid/v1')

    def test_reasoner_prefix_is_case_insensitive_and_trimmed(self):
        factory = self.client(' DeepSeek-reasoner ')
        get_client()
        factory.assert_called_once_with(api_key='deepseek-test-key', base_url='https://deepseek.test.invalid/v1')

    def test_other_model_names_keep_kimi_configuration(self):
        factory = self.client('moonshot-test')
        get_client()
        factory.assert_called_once_with(api_key='kimi-test-key', base_url='https://kimi.test.invalid/v1')

    def test_missing_selected_configuration_never_uses_other_provider(self):
        for model, key in (
            ('deepseek-chat', 'DEEPSEEK_API_KEY'),
            ('deepseek-chat', 'DEEPSEEK_BASE_URL'),
            ('kimi-k3', 'KIMI_API_KEY'),
            ('kimi-k3', 'KIMI_BASE_URL'),
        ):
            with self.subTest(model=model, key=key):
                factory = self.client(model, **{key: ''})
                with self.assertRaisesRegex(RuntimeError, key):
                    get_client()
                factory.assert_not_called()

    def test_missing_model_is_reported_before_client_creation(self):
        factory = self.client('')
        with self.assertRaisesRegex(RuntimeError, 'LEAD_SCREENING_MODEL'):
            get_client()
        factory.assert_not_called()
