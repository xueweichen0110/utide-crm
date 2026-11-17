"""Execute only CRM endpoint definitions; no app startup, transport, or database."""
import ast,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from fastapi import HTTPException
from app.leads.store import IntakeConflictError

class CRMApiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=(Path(__file__).resolve().parents[1]/'app/api.py').read_text(encoding='utf-8')
        names={'preview_crm_batch','crm_batch_action','preview_crm_intake','confirm_crm_intake','review_crm_identity'}
        nodes=[node for node in ast.parse(source).body if isinstance(node,ast.FunctionDef) and node.name in names]
        for node in nodes:node.decorator_list=[]
        cls.namespace={'HTTPException':HTTPException,'Request':object,'get_connection':Mock()}
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),'crm-api-contract','exec'),cls.namespace)
    def request(self):return SimpleNamespace(state=SimpleNamespace(principal=object(),request_id='synthetic'))
    def test_single_preview_preserves_specific_safe_history_reason(self):
        with patch('app.crm.operations.IntakeService.preview',side_effect=IntakeConflictError('history_owner_conflict','该邮箱已有其他人员的历史邮件，请管理员处理')):
            with self.assertRaises(HTTPException) as caught:self.namespace['preview_crm_intake']({'customer':{'customer_name':'A'}},self.request())
        self.assertIn('历史邮件',caught.exception.detail)
    def test_single_field_error_does_not_fall_back_to_generic_message(self):
        with self.assertRaises(HTTPException) as caught:
            self.namespace['preview_crm_intake']({'customer':{'customer_name':'A'},'contact':{'email':'private@example.test'}},self.request())
        self.assertIn('缺少联系人姓名',caught.exception.detail);self.assertNotIn('private@example.test',caught.exception.detail)
    def test_single_confirm_accepts_only_boolean_server_scope(self):
        with self.assertRaises(HTTPException):self.namespace['confirm_crm_intake']({'confirmation_token':'ci.token','include_company_only':'yes'},self.request())
        with patch('app.crm.operations.IntakeService.confirm',return_value={'status':'pg_saved'}) as confirm:
            self.namespace['confirm_crm_intake']({'confirmation_token':'ci.token','include_company_only':True},self.request())
        self.assertEqual(confirm.call_args.kwargs,{'include_company_only':True})
    def test_batch_confirm_requires_original_fingerprint(self):
        with self.assertRaises(HTTPException) as caught:
            self.namespace['crm_batch_action']({'action':'confirm','batch_id':'11111111-1111-4111-8111-111111111111'},self.request())
        self.assertIn('范围',caught.exception.detail)

    def test_identity_inspect_keeps_uuid_validation_and_original_row(self):
        batch='00000000-0000-4000-8000-000000000001'
        with patch('app.crm.identity_review.IdentityReviewService.inspect',return_value={'candidates':[]}) as inspect:
            self.namespace['review_crm_identity']({'action':'inspect','batch_id':batch,'row':3},self.request())
        self.assertEqual(inspect.call_args.args[1:],(batch,3))
        with self.assertRaises(HTTPException):self.namespace['review_crm_identity']({'action':'inspect','batch_id':'***','row':3},self.request())

    def test_identity_proposal_cannot_mix_another_batch_or_omit_decisions(self):
        with patch('app.crm.identity_review.IdentityReviewService.propose') as propose:
            with self.assertRaises(HTTPException):
                self.namespace['review_crm_identity']({'action':'propose','review_token':'ir.token','batch_id':'00000000-0000-4000-8000-000000000001','decisions':[]},self.request())
            propose.assert_not_called()
