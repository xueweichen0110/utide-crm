"""Response usage accounting without network, credentials or customer logs."""
import json
from types import SimpleNamespace, ModuleType
import unittest
from unittest.mock import MagicMock, patch

from app.agent.exhibitors import chat_json


class GenerationUsageTests(unittest.TestCase):
    def setUp(self):
        module = ModuleType('app.screening.lead_screening_runner')
        module.MODEL_NAME = 'requested-model'
        module.get_client = MagicMock()
        guard = patch.dict('sys.modules', {'app.screening.lead_screening_runner': module})
        guard.start()
        self.addCleanup(guard.stop)

    def response(self, usage=None, text='{"subject":"Hello","body":"Private body"}'):
        return SimpleNamespace(usage=usage, model='actual-model',
                               choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

    def test_usage_callback_runs_before_json_parse_failure(self):
        client = MagicMock()
        response = self.response({'prompt_tokens': 15}, 'invalid json')
        client.chat.completions.create.return_value = response
        callback = MagicMock()
        with patch('app.screening.lead_screening_runner.MODEL_NAME', 'requested-model'):
            with self.assertRaises(ValueError):
                chat_json(client, 'system', {}, on_response=callback)
        callback.assert_called_once_with(response)

    def generate(self, response=None, error=None):
        from app.mail.batch_generation import generate_suggestion
        client = MagicMock()
        client.with_options.return_value = client
        if error:
            client.chat.completions.create.side_effect = error
        else:
            client.chat.completions.create.return_value = response
        with patch('app.screening.lead_screening_runner.get_client', return_value=client), \
             patch('app.screening.lead_screening_runner.MODEL_NAME', 'requested-model'), \
             patch('app.mail.batch_generation.approved_facts', return_value=('Private facts', 'v1')), \
             self.assertLogs('utide.mail.generation', level='INFO') as logs:
            try:
                result = generate_suggestion({'company_name': 'Private company', 'email': 'private@test.invalid'},
                    usage_context={'actor_tag': 'hashed-actor', 'batch_id': 'batch-1', 'item_id': 2})
                caught = None
            except Exception as exc:
                result, caught = None, exc
        self.assertEqual(len(logs.records), 1)
        event = json.loads(logs.records[0].getMessage())
        for secret in ('Private facts', 'Private company', 'private@test.invalid', 'Private body'):
            self.assertNotIn(secret, logs.records[0].getMessage())
        return event, result, caught, client

    def test_sdk_usage_is_recorded_without_adding_cache_twice(self):
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=20, total_tokens=120,
            prompt_tokens_details=SimpleNamespace(cached_tokens=75),
            completion_tokens_details=SimpleNamespace(reasoning_tokens=10))
        event, result, error, client = self.generate(self.response(usage))
        self.assertIsNone(error)
        self.assertEqual(result['subject'], 'Hello')
        self.assertEqual(event['usage']['prompt_tokens'], 100)
        self.assertEqual(event['usage']['cached_tokens'], 75)
        self.assertEqual(event['usage']['reasoning_tokens'], 10)
        self.assertEqual(event['usage']['total_tokens'], 120)
        self.assertEqual(event['model'], 'actual-model')
        self.assertEqual(event['batch_id'], 'batch-1')
        self.assertEqual(event['item_id'], 2)
        client.chat.completions.create.assert_called_once()

    def test_missing_usage_is_unknown_not_zero(self):
        event, _, error, _ = self.generate(self.response())
        self.assertIsNone(error)
        self.assertEqual(event['usage'], {})
        self.assertFalse(event['usage_available'])

    def test_invalid_json_still_records_billed_response(self):
        event, _, error, _ = self.generate(self.response({'prompt_tokens': 100}, 'invalid json'))
        self.assertIsInstance(error, ValueError)
        self.assertEqual(event['usage']['prompt_tokens'], 100)
        self.assertEqual(event['outcome'], 'invalid_result')

    def test_timeout_logs_unknown_usage_without_exception_contents(self):
        event, _, error, _ = self.generate(error=TimeoutError('Private facts'))
        self.assertIsInstance(error, TimeoutError)
        self.assertEqual(event['outcome'], 'no_response')
        self.assertFalse(event['usage_available'])

    def test_provider_extra_fields_and_bad_counts_are_not_logged(self):
        event, _, _, _ = self.generate(self.response({'prompt_tokens': True, 'completion_tokens': -1,
            'total_tokens': 'Private facts', 'prompt_cache_hit_tokens': 30, 'secret': 'Private facts'}))
        self.assertEqual(event['usage'], {'prompt_cache_hit_tokens': 30})

    def test_logging_failure_cannot_fail_generation(self):
        from app.mail.batch_generation import generate_suggestion
        client = MagicMock()
        client.with_options.return_value = client
        client.chat.completions.create.return_value = self.response({'prompt_tokens': 5})
        with patch('app.screening.lead_screening_runner.get_client', return_value=client), \
             patch('app.mail.batch_generation.approved_facts', return_value=('facts', 'v1')), \
             patch('app.mail.batch_generation.LOGGER.info', side_effect=OSError('log unavailable')):
            self.assertEqual(generate_suggestion({})['subject'], 'Hello')

    def test_batch_injects_scope_outside_model_contact_data(self):
        from tests import test_mail_batch
        from app.mail import batch
        fixture=test_mail_batch.BatchTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        bid=fixture.service.upload(fixture.p,'sample.xlsx',fixture.preview)['batch_id']
        generator=MagicMock(return_value={'subject':'Hello','body':'Text','facts_version':'v1'})
        with patch.object(batch,'generate_suggestion',generator), \
             patch('app.mail.research.generation_evidence',return_value={}):
            fixture.service.generator=generator
            fixture.service.generate(fixture.p.userid,'a@example.test',bid,[1])
        args,kwargs=generator.call_args
        self.assertNotIn('actor_tag',args[0])
        self.assertNotIn('batch_id',args[0])
        self.assertEqual(kwargs['usage_context']['batch_id'],str(bid))
        self.assertEqual(kwargs['usage_context']['item_id'],1)
        self.assertNotEqual(kwargs['usage_context']['actor_tag'],fixture.p.userid)

    def test_summary_deduplicates_and_reports_missing_counter_coverage(self):
        from scripts.summarize_mail_generation_usage import summarize
        event={'event':'mail_generation_usage','attempt_id':'one','model':'m','batch_id':'b',
               'outcome':'success','usage':{'prompt_tokens':100,'cached_tokens':75}}
        lines=['docker prefix '+json.dumps(event),json.dumps(event),'not json',
               json.dumps({**event,'attempt_id':'two','outcome':'no_response','usage':{}}),
               json.dumps({**event,'attempt_id':'other','batch_id':'other'})]
        group=summarize(lines,'b')['groups'][0]
        self.assertEqual(group['attempts'],2)
        self.assertEqual(group['missing_usage_attempts'],1)
        self.assertEqual(group['usage']['prompt_tokens'],100)
        self.assertEqual(group['counter_samples']['prompt_tokens'],1)

    def test_old_chat_json_callers_still_work(self):
        client=MagicMock()
        client.chat.completions.create.return_value=self.response()
        self.assertEqual(chat_json(client,'system',{})['subject'],'Hello')

    def test_sales_instructions_are_not_repeated_in_backend_company_facts(self):
        from app.mail.batch_generation import approved_facts
        facts,_=approved_facts()
        self.assertIn('products.md',facts)
        self.assertNotIn('sales-workflow.md',facts)
        self.assertNotIn('mail_batch_action',facts)
