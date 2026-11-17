import unittest
from app.access_control import Principal

class IdentityPolicyTests(unittest.TestCase):
    def test_candidate_summary_restricts_other_sales_details(self):
        from app.crm.identity_review import candidate_summary
        p=Principal('alice','alice','Alice',frozenset({('crm','write_own'),('crm','read_own')}))
        row={'kind':'customer','id':3,'name':'关联验收-A','owner':'bob','owner_name':'Bob','country_region':'US','emails':['private@example.test']}
        summary=candidate_summary(p,row,'opaque')
        self.assertEqual(summary['owner'],'Bob')
        self.assertNotIn('id',summary);self.assertNotIn('emails',summary)
        self.assertFalse(summary['can_view_details'])
        admin=Principal('admin','admin','Admin',frozenset({('crm','admin')}))
        self.assertEqual(candidate_summary(admin,row,'opaque')['id'],3)

    def test_all_candidates_must_have_explicit_decisions(self):
        from app.crm.identity_review import validate_decisions
        candidates={'a':{'kind':'customer','id':3,'name':'A'},'b':{'kind':'customer','id':9,'name':'B'}}
        with self.assertRaises(ValueError):validate_decisions('C',candidates,[{'candidate_ref':'a','outcome':'different','reason':'Different legal entity'}])
        with self.assertRaises(ValueError):validate_decisions('C',candidates,[{'candidate_ref':'z','outcome':'different','reason':'No'}])
        good=[{'candidate_ref':ref,'outcome':'different','reason':'已人工确认不同主体'} for ref in candidates]
        self.assertEqual(validate_decisions('C',candidates,good),good)
        with self.assertRaises(ValueError):validate_decisions('A',{'a':candidates['a']},[good[0]])

    def test_candidate_version_tracks_owner_and_identity_changes(self):
        from app.crm.identity_review import candidate_version
        row={'kind':'customer','id':3,'name':'A','owner':'alice','country_region':'US','emails':['a@example.test']}
        self.assertNotEqual(candidate_version(row),candidate_version({**row,'owner':'bob'}))
        self.assertNotEqual(candidate_version(row),candidate_version({**row,'name':'B'}))

class MemoryIdentityDatabase:
    """Driver test double only: real identity service, validation and receipt readers run."""
    def __init__(self):self.rows={};self.current=None;self.connection=self
    def __call__(self):return self
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def cursor(self,**kwargs):return self
    def execute(self,sql,params):
        from copy import deepcopy
        if sql.startswith('INSERT INTO crm_operation_previews'):
            token,actor,salesperson,payload,scope,expires=params
            self.rows[token]={'token_hash':token,'actor_userid':actor,'salesperson_userid':salesperson,'payload':deepcopy(payload.obj),'scope_hash':scope,'expires_at':expires,'result':None}
        elif sql.startswith('SELECT *,snapshot_hash AS scope_hash'):
            row=self.rows.get(params[0]);self.current=deepcopy(row) if row and row['actor_userid']==params[1] else None
        elif sql.startswith('UPDATE crm_operation_previews SET payload='):
            payload,scope,token=params
            self.rows[token].update(payload=deepcopy(payload.obj),scope_hash=scope)
        else:raise AssertionError('Unexpected SQL: '+sql)
    def fetchone(self):return self.current


class IdentityLifecycleTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import Mock,patch
        from app.crm.identity_review import IdentityReviewService
        self.p=Principal('admin','admin','Admin',frozenset({('crm','admin')}))
        self.db=MemoryIdentityDatabase();self.batches=Mock()
        self.payload={'customer':{'customer_name':'关联验收-C','status':'新线索'},'contact':{'contact_name':'关联联系人-C'}}
        self.batches.load.return_value={'state':'review','items':[{'row':3,'preview':self.payload,'result':{'status':'needs_review'}}]}
        self.candidates=[{'kind':'customer','id':3,'name':'关联验收-A','owner':'alice','owner_name':'Alice','country_region':'US','emails':['a@example.test']}]
        self.lookup=patch('app.crm.identity_review.lookup_candidates',side_effect=lambda cur,payload:list(self.candidates))
        self.lookup.start();self.addCleanup(self.lookup.stop)
        self.service=IdentityReviewService(self.db,batches=self.batches)

    def propose(self,outcome='different'):
        inspect=self.service.inspect(self.p,'00000000-0000-4000-8000-000000000001',3)
        token=inspect['review_token'];ref=inspect['candidates'][0]['candidate_ref']
        proposal=self.service.propose(self.p,token,[{'candidate_ref':ref,'outcome':outcome,'reason':'人工说明为不同测试主体'}])
        return token,proposal

    def test_inspect_propose_new_payload_and_internal_proof_read(self):
        from app.crm.operations import IntakePayload,identity_exclusions
        token,proposal=self.propose()
        self.assertEqual(proposal['items'][0]['contact']['contact_name'],'关联联系人-C')
        payload=IntakePayload.model_validate(proposal['items'][0]);diagnostics={}
        options=identity_exclusions(self.db,self.p,payload,diagnostics=diagnostics)
        self.assertEqual(options,{'excluded_customer_ids':[3]})
        self.assertIn('关联验收-A',diagnostics['identity_notes'][0])
        self.assertEqual(len(self.db.rows),1)
        self.assertTrue(all(row['result'] is None for row in self.db.rows.values()))

    def test_model_changes_to_payload_cannot_reuse_old_proof(self):
        from app.crm.operations import IntakePayload,identity_exclusions
        token,proposal=self.propose();item=proposal['items'][0]
        item['contact']={'contact_name':'Different contact'}
        with self.assertRaisesRegex(ValueError,'资料已变化'):identity_exclusions(self.db,self.p,IntakePayload.model_validate(item))

    def test_new_candidate_or_changed_owner_invalidates_proof(self):
        from app.crm.operations import IntakePayload,identity_exclusions
        token,proposal=self.propose();payload=IntakePayload.model_validate(proposal['items'][0])
        self.candidates[0]={**self.candidates[0],'owner':'bob'}
        with self.assertRaisesRegex(ValueError,'候选资料或负责人已变化'):identity_exclusions(self.db,self.p,payload)
        self.candidates[0]={**self.candidates[0],'owner':'alice'}
        self.candidates.append({**self.candidates[0],'id':9,'name':'关联验收-Z'})
        with self.assertRaisesRegex(ValueError,'新候选'):identity_exclusions(self.db,self.p,payload)

    def test_same_and_skip_never_produce_new_customer_items(self):
        for outcome in ('same','skip'):
            token,proposal=self.propose(outcome)
            self.assertEqual(proposal['items'],[])

    def test_other_actor_and_expired_receipts_are_rejected(self):
        from app.crm.identity_review import IdentityReviewService,token_digest
        from fastapi import HTTPException
        from datetime import datetime,timedelta,timezone
        token,proposal=self.propose()
        other=Principal('other','other','Other',frozenset({('crm','admin')}))
        with self.assertRaises(HTTPException):IdentityReviewService.load(self.db,other,token)
        self.db.rows[token_digest(token)]['expires_at']=datetime.now(timezone.utc)-timedelta(seconds=1)
        with self.assertRaisesRegex(ValueError,'已过期'):IdentityReviewService.load(self.db,self.p,token)

    def test_changed_plan_changes_bound_snapshot(self):
        from app.crm.operations import IntakePayload,identity_exclusions,identity_snapshot
        token,proposal=self.propose();payload=IntakePayload.model_validate(proposal['items'][0]);first={}
        identity_exclusions(self.db,self.p,payload,diagnostics=first)
        decision=proposal['decisions'][0]
        self.service.propose(self.p,token,[{k:v for k,v in {**decision,'reason':'更新后的依据'}.items() if k!='candidate'}])
        with self.assertRaisesRegex(ValueError,'核实建议已变化'):
            identity_exclusions(self.db,self.p,payload,diagnostics={})

    def test_same_batch_created_sibling_is_not_a_new_external_conflict(self):
        from app.crm.operations import IntakePayload,identity_exclusions
        token,proposal=self.propose();payload=IntakePayload.model_validate(proposal['items'][0])
        self.candidates.append({**self.candidates[0],'id':90,'name':'关联验收-E'})
        options=identity_exclusions(self.db,self.p,payload,[90])
        self.assertEqual(set(options['excluded_customer_ids']),{3,90})
