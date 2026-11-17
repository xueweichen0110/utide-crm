import unittest
from unittest.mock import MagicMock, patch
import os

from scripts.prepare_mail_model_switch import OLD, NEW, PATCHES, patch_source, runtime_patches


class ModelSwitchPreparationTests(unittest.TestCase):
    def test_only_verified_function_is_replaced(self):
        prefix = '# existing server source\nimport os\nMODEL_NAME="unchanged"\n'
        suffix = '\n# existing CRM code\ndef untouched():\n    return 42\n'
        self.assertEqual(patch_source(prefix + OLD + suffix), prefix + NEW + suffix)

    def test_unknown_function_is_rejected(self):
        with self.assertRaises(ValueError):
            patch_source('def get_client():\n    return "custom"\n')

    def test_changed_source_inventory_must_match(self):
        diff = '\n'.join('C ' + path for path in PATCHES)
        self.assertEqual(runtime_patches(diff), PATCHES)
        for extra in ('\nC /app/app/other.py', '\nD /app/app/api.py'):
            with self.assertRaises(ValueError):
                runtime_patches(diff + extra)

    def test_missing_runtime_patch_is_rejected(self):
        with self.assertRaises(ValueError):
            runtime_patches('C /app/app/api.py')

    def test_server_function_routes_like_local_factory(self):
        from lead_scoring.engine import get_client
        from types import ModuleType
        import sys
        for model, provider in [('kimi-k3', 'KIMI'), ('deepseek-chat', 'DEEPSEEK'), (' DeepSeek-reasoner ', 'DEEPSEEK')]:
            with self.subTest(model=model):
                sdk = ModuleType('openai')
                sdk.OpenAI = MagicMock()
                namespace = {'os': os, 'OpenAI': sdk.OpenAI}
                exec(NEW, namespace)
                env = {'LEAD_SCREENING_MODEL': model, provider+'_API_KEY': 'fake', provider+'_BASE_URL': 'https://test.invalid/v1'}
                with patch.dict(os.environ, env, clear=True), patch.dict(sys.modules, {'openai': sdk}):
                    get_client()
                    namespace['get_client']()
                self.assertEqual(sdk.OpenAI.call_args_list[0], sdk.OpenAI.call_args_list[1])
