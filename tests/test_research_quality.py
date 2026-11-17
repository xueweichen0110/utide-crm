import tempfile
import unittest
from pathlib import Path

from app.company_research import CompanyTarget, targets_key
from app.research_quality import research_stage,review_research,review_documents


URL='https://olympia.example/team'
TEXT='Olympia Pharmacy manufactures medicines. Jane Smith is Director of Procurement. jane@olympia.example'

def assessment(**changes):
    value=dict(identity={'status':'matched','official_website':'https://olympia.example',
        'source':URL,'quote':'Olympia Pharmacy manufactures medicines.'},
        facts=[{'text':'Manufactures medicines','source':URL,'quote':'Olympia Pharmacy manufactures medicines.'}],
        people=[{'name':'Jane Smith','role':'Director of Procurement','relevance':'decision_maker',
            'reason':'负责采购','source':URL,'quote':'Jane Smith is Director of Procurement.',
            'contacts':[{'kind':'email','value':'jane@olympia.example','source':URL,
                'quote':'Jane Smith is Director of Procurement. jane@olympia.example'}]}],
        next_queries=[],next_urls=[],missing=[])
    value.update(changes)
    return value


class QualityResearchTests(unittest.TestCase):
    def test_all_search_documents_and_late_personnel_text_can_be_paged_without_network(self):
        with tempfile.TemporaryDirectory() as folder:
            checkpoint=Path(folder)/'state.json';target={'company_name':'Olympia Pharmacy'}
            docs=[{'url':URL+str(i),'text':'x'*8000+TEXT,'title':'Olympia','links':[]} for i in range(8)]
            first=research_stage(target,checkpoint=checkpoint,tool=lambda *a,**k:{'success':True,'documents':docs})
            self.assertEqual(first['evidence']['review_packet']['next_document_offset'],4)
            self.assertIn('Jane Smith',first['evidence']['review_packet']['documents'][0]['text'])
            second=review_documents(target,checkpoint=checkpoint,document_offset=4)
            self.assertIsNone(second['evidence']['review_packet']['next_document_offset'])
            self.assertEqual([doc['url'] for doc in first['evidence']['review_packet']['documents']+second['evidence']['review_packet']['documents']], [doc['url'] for doc in docs])
    def tool(self,operation,**kwargs):
        return {'success':True,'documents':[{'url':kwargs.get('url',URL),'text':TEXT,
            'title':'Olympia Pharmacy','links':[{'url':'https://olympia.example/person/jane','text':'Jane'}]}]}

    def test_context_is_validated_normalized_and_part_of_target_key(self):
        a=CompanyTarget(company_name='Olympia',business_purpose=' 原料销售 ',target_roles=['采购','采购'],country=' US ').model_dump()
        self.assertEqual(a['business_purpose'],'原料销售')
        self.assertEqual(a['target_roles'],['采购'])
        self.assertNotEqual(targets_key(a),targets_key(dict(a,business_purpose='购买产品')))
        with self.assertRaises(ValueError):CompanyTarget(company_name='A',target_roles=['x'*121])

    def test_single_and_batch_share_stages_without_any_backend_model_configuration(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{},clear=True):
            checkpoint=Path(folder)/'state.json';target={'company_name':'Olympia Pharmacy'}
            one=research_stage(target,checkpoint=checkpoint,tool=self.tool)
            self.assertTrue(one['awaiting_review'])
            self.assertEqual(one['evidence']['review_packet']['round'],1)
            two=review_research(target,checkpoint=checkpoint,round_number=1,assessment=assessment())
            self.assertTrue(two['success']);self.assertFalse(two['awaiting_review'])
            self.assertEqual(two['evidence']['verified']['emails'],['jane@olympia.example'])
            self.assertEqual(two,review_research(target,checkpoint=checkpoint,round_number=1,assessment=assessment()))
            self.assertEqual(two,research_stage(target,checkpoint=checkpoint,tool=lambda *a,**k:self.fail('replayed')))

    def test_invented_person_and_unassociated_sales_email_are_rejected(self):
        for mutation in ('person','email'):
            with tempfile.TemporaryDirectory() as folder:
                checkpoint=Path(folder)/'state.json';target={'company_name':'Olympia Pharmacy','business_purpose':'销售多肽原料'}
                research_stage(target,checkpoint=checkpoint,tool=self.tool)
                value=assessment()
                if mutation=='person':
                    value['people'][0].update(name='Imaginary Person',quote='Imaginary Person is Director of Procurement.')
                else:
                    value['people'][0]['contacts']=[{'kind':'email','value':'sales@olympia.example','source':URL,'quote':TEXT}]
                result=review_research(target,checkpoint=checkpoint,round_number=1,assessment=value)
                self.assertEqual(result['evidence']['verified']['emails'],[])
                if mutation=='person':self.assertEqual(result['evidence']['people'],[])

    def test_namesake_website_conflict_and_ambiguous_identity_hide_people(self):
        for website,status in [('https://other-olympia.example','matched'),('','ambiguous')]:
            with tempfile.TemporaryDirectory() as folder:
                checkpoint=Path(folder)/'state.json';target={'company_name':'Olympia Pharmacy','website':website}
                research_stage(target,checkpoint=checkpoint,tool=lambda *a,**k:self.tool('search'))
                value=assessment();value['identity']['status']=status
                result=review_research(target,checkpoint=checkpoint,round_number=1,assessment=value)
                self.assertFalse(result['success']);self.assertEqual(result['evidence']['people'],[])
                self.assertIn('company_identity',result['evidence']['missing'])

    def test_targeted_next_round_rejects_invented_paths_and_stale_reviews(self):
        with tempfile.TemporaryDirectory() as folder:
            checkpoint=Path(folder)/'state.json';target={'company_name':'Olympia Pharmacy'}
            research_stage(target,checkpoint=checkpoint,tool=self.tool)
            value=assessment(people=[],next_queries=['procurement director'],
                next_urls=['http://localhost/secret','https://olympia.example/person/jane'])
            result=review_research(target,checkpoint=checkpoint,round_number=1,assessment=value)
            self.assertTrue(result['queued'])
            seen=[]
            def tool(op,**kwargs):
                seen.append((op,kwargs));return self.tool(op,**kwargs)
            stage=research_stage(target,checkpoint=checkpoint,tool=tool)
            self.assertEqual(stage['rounds'],2)
            self.assertTrue(any(params.get('url')=='https://olympia.example/person/jane' for op,params in seen))
            self.assertFalse(any(params.get('url')=='http://localhost/secret' for op,params in seen))
            with self.assertRaises(ValueError):
                review_research(target,checkpoint=checkpoint,round_number=1,assessment=assessment())

    def test_person_without_email_is_a_valid_result(self):
        with tempfile.TemporaryDirectory() as folder:
            checkpoint=Path(folder)/'state.json';target={'company_name':'Olympia Pharmacy'}
            research_stage(target,checkpoint=checkpoint,tool=self.tool)
            value=assessment();value['people'][0]['contacts']=[]
            result=review_research(target,checkpoint=checkpoint,round_number=1,assessment=value)
            self.assertTrue(result['success']);self.assertEqual(result['stop_reason'],'target_people_found')
            self.assertIn('direct_contact',result['evidence']['missing'])

    def test_max_three_stages_and_no_repeated_collection_while_waiting_for_openclaw(self):
        with tempfile.TemporaryDirectory() as folder:
            checkpoint=Path(folder)/'state.json';target={'company_name':'Olympia Pharmacy'}
            for round_number in (1,2,3):
                result=research_stage(target,checkpoint=checkpoint,tool=self.tool)
                self.assertEqual(result['rounds'],round_number)
                self.assertEqual(result,research_stage(target,checkpoint=checkpoint,tool=lambda *a,**k:self.fail('replayed')))
                result=review_research(target,checkpoint=checkpoint,round_number=round_number,
                    assessment=assessment(people=[],next_queries=[f'procurement {round_number}']))
            self.assertEqual(result['stop_reason'],'round_limit')
            self.assertNotIn('review_packet',result['evidence'])
