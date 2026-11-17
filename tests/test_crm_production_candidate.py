"""Test the narrow candidate built from reported production source, not r12 drafts."""
import importlib.util,sys,unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
from app.access_control import Principal
ROOT=Path(__file__).resolve().parents[1]

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

class ProductionCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.operations=load('production_candidate_operations',ROOT/'outputs/crm-intake-blockers-20261103-candidate/app/crm/operations.py')
        with patch.dict(sys.modules,{'app.crm.operations':cls.operations}):
            cls.batch=load('production_candidate_batch',ROOT/'outputs/crm-intake-blockers-20261103-candidate/app/crm/batch.py')
    def test_candidate_preserves_production_confirmation_contract(self):
        import inspect
        self.assertEqual(list(inspect.signature(self.operations.IntakeService.confirm).parameters),['self','p','token','request_id'])
        self.assertNotIn('include_company_only',self.batch.BatchAction.model_fields)
    def test_owner_conflict_remains_actionable_in_batch(self):
        from app.leads.store import IntakeConflictError
        message=self.batch.preview_error(IntakeConflictError('history_owner_conflict','该邮箱已有其他人员的历史邮件，请CRM管理员处理。'))
        self.assertIn('历史邮件',message);self.assertIn('管理员',message)
    def test_validation_identifies_contact_field_and_never_exposes_input(self):
        try:self.operations.IntakePayload.model_validate({'customer':{'customer_name':'A'},'contact':{'email':'private@example.test'}})
        except ValueError as error:message=self.batch.preview_error(error)
        self.assertIn('contact.contact_name',message)
        self.assertNotIn('private@example.test',message)
    def test_permission_error_does_not_disclose_exception_body(self):
        from fastapi import HTTPException
        message=self.batch.preview_error(HTTPException(403,'secret SQL private mailbox'))
        self.assertNotIn('secret',message)
        self.assertIn('权限',message)
    def test_preview_history_note_is_display_only(self):
        p=Principal('a','a','A',frozenset({('crm','admin')}));db=MagicMock()
        def snapshot(cur,principal,payload,diagnostics=None):
            diagnostics['history_note']='该邮箱有尚未关联客户的历史邮件'
            return 'new-customer'
        with patch.object(self.operations,'snapshot',side_effect=snapshot):
            result=self.operations.IntakeService(db).preview(p,self.operations.IntakePayload(customer={'customer_name':'A'},contact={'contact_name':'Buyer'}))
        self.assertIn('history_note',result['preview'])
        cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        persisted=cur.execute.call_args.args[1][3].obj
        self.assertNotIn('history_note',persisted)
