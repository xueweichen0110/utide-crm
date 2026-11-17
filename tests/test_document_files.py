import io
import json
import hashlib
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from tests.test_mail_batch_xlsx import workbook
from app.document_files import FileService,processing_lock
from app.document_parsers import project_docling


def parsed(path,kind,mode):
    return {'engine':'test-parser','blocks':[{'id':'b1','location':{'page':1},
        'text':'Company: Olympia Pharmacy; Contact: Jane Smith; Amount: 120 USD'}], 'warnings':[]}


class FileTests(unittest.TestCase):
    def test_active_kernel_lock_blocks_concurrent_parse(self):
        result=self.upload()
        directory=self.service.directory(self.p.userid,result['file_id'])
        with processing_lock(directory/'processing.lock') as acquired:
            self.assertTrue(acquired)
            with patch.object(self.service,'parser') as parser:
                self.service.parse(self.p.userid,result['file_id'],'auto')
                parser.assert_not_called()
        self.service.parse(self.p.userid,result['file_id'],'auto')
        self.assertEqual(self.service.metadata(self.p.userid,result['file_id'])['state'],'ready')

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.p=SimpleNamespace(userid='actor-a')
        self.service=FileService(root=Path(self.folder.name),parser=parsed,submit=lambda work:work(),
            principal_loader=lambda actor:SimpleNamespace(userid=actor))

    def upload(self):return self.service.upload(self.p,'contacts.xlsx',workbook([['Any header'],['Olympia']]))

    def test_upload_is_generic_without_mailbox_and_read_is_cached(self):
        result=self.upload();self.assertNotIn('batch_id',result)
        file_id=result['file_id']
        with patch.object(self.service,'parser',side_effect=parsed) as parser:
            one=self.service.handle(self.p,{'action':'read','file_id':file_id})
            two=self.service.handle(self.p,{'action':'read','file_id':file_id})
            self.assertEqual(parser.call_count,1)
        self.assertEqual(one['blocks'],two['blocks']);self.assertEqual(one['state'],'ready')

    def test_identical_content_reuses_one_file_record(self):
        content=workbook([['Any header'],['Olympia']])
        first=self.service.upload(self.p,'beijing-list.xlsx',content)
        second=self.service.upload(self.p,'beijing-list-copy.xlsx',content)
        self.assertEqual(second['file_id'],first['file_id'])
        self.assertTrue(second['reused'])
        self.assertIn('未创建重复副本',second['message'])
        directories=[p for p in (self.service.root/hashlib.sha256(b'actor-a').hexdigest()[:32]).iterdir() if p.is_dir()]
        self.assertEqual(len(directories),1)
        self.assertEqual(self.service.read_source(self.p.userid,first['file_id'])[1],content)

    def test_same_bytes_from_another_actor_stays_separate(self):
        content=workbook([['Any header'],['Olympia']])
        other=SimpleNamespace(userid='actor-b')
        first=self.service.upload(self.p,'list.xlsx',content)
        second=self.service.upload(other,'list.xlsx',content)
        self.assertNotEqual(second['file_id'],first['file_id'])
        self.assertFalse(second.get('reused'))

    def test_wrong_user_and_path_injection_are_rejected(self):
        result=self.upload()
        with self.assertRaises(Exception):self.service.handle(SimpleNamespace(userid='b'),{'action':'read','file_id':result['file_id']})
        for value in ('../private','C:/secret','https://example.com/a.pdf'):
            with self.assertRaises(ValueError):self.service.handle(self.p,{'action':'read','file_id':value})

    def test_expired_file_is_not_returned(self):
        result=self.upload()
        path=self.service.directory('actor-a',result['file_id'])/'metadata.json'
        meta=json.loads(path.read_text());meta['expires_at']=0;path.write_text(json.dumps(meta))
        with self.assertRaises(Exception):self.service.handle(self.p,{'action':'inspect','file_id':result['file_id']})

    def test_spoofed_extensions_and_large_files_fail_before_parser(self):
        with patch.object(self.service,'parser') as parser:
            for filename,content in [('a.pdf',b'not pdf'),('a.docx',workbook([['x']])),('a.xlsx',b'x'* (8*1024*1024+1))]:
                with self.assertRaises(ValueError):self.service.upload(self.p,filename,content)
            parser.assert_not_called()

    def test_verify_only_accepts_fields_present_in_the_cited_block(self):
        file_id=self.upload()['file_id'];self.service.handle(self.p,{'action':'read','file_id':file_id})
        result=self.service.handle(self.p,{'action':'verify','file_id':file_id,'fields':[
            {'name':'company','value':'Olympia Pharmacy','block_id':'b1','quote':'Company: Olympia Pharmacy'},
            {'name':'email','value':'invented@example.com','block_id':'b1','quote':'Company: Olympia Pharmacy'}]})
        self.assertEqual([field['supported'] for field in result['fields']],[True,False])
        self.assertFalse(result['business_write_performed'])

    def test_failure_is_safe_and_repeated_read_does_not_rerun(self):
        result=self.upload()
        with patch.object(self.service,'parser',side_effect=RuntimeError('SECRET')) as parser:
            one=self.service.handle(self.p,{'action':'read','file_id':result['file_id']})
            two=self.service.handle(self.p,{'action':'read','file_id':result['file_id']})
            self.assertEqual(parser.call_count,1)
        self.assertEqual(one['state'],'failed');self.assertNotIn('SECRET',str(two))

    def test_docling_preserves_body_order_and_table_coordinates(self):
        document={'body':{'children':[{'$ref':'#/texts/0'},{'$ref':'#/tables/0'}]},
            'texts':[{'self_ref':'#/texts/0','text':'Company: Olympia','prov':[{'page_no':2}]}],
            'tables':[{'self_ref':'#/tables/0','data':{'table_cells':[
                {'text':'Jane Smith','start_row_offset_idx':1,'start_col_offset_idx':0}]},'prov':[{'page_no':3}]}]}
        result=project_docling(document)
        self.assertEqual(result['blocks'][0]['location']['page'],2)
        self.assertEqual(result['blocks'][1]['location']['row'],2)
        self.assertIn('Jane Smith',result['blocks'][1]['text'])

    def test_wide_sheet_rows_stay_one_block_with_their_headers(self):
        # A 27-column customer sheet used to become 27 blocks per row, so a 10-block page could not
        # describe even one record. Rows are now grouped and carry their column names.
        header=[{'text':name,'start_row_offset_idx':0,'start_col_offset_idx':index}
            for index,name in enumerate(['客户ID','公司名称','国家/地区','官网'])]
        row=[{'text':value,'start_row_offset_idx':1,'start_col_offset_idx':index}
            for index,value in enumerate(['C-1','Olympia Pharmacy','US','https://example.com'])]
        blank=[{'text':'','start_row_offset_idx':2,'start_col_offset_idx':index} for index in range(4)]
        document={'body':{'children':[{'$ref':'#/tables/0'}]},
            'tables':[{'self_ref':'#/tables/0','data':{'table_cells':header+row+blank},'prov':[{'page_no':2}]}]}
        result=project_docling(document)
        self.assertEqual([block['id'] for block in result['blocks']],
            ['#/tables/0/header','#/tables/0/row/2'])
        self.assertIn('2=公司名称',result['blocks'][0]['text'])
        self.assertIn('公司名称=Olympia Pharmacy',result['blocks'][1]['text'])
        self.assertIn('官网=https://example.com',result['blocks'][1]['text'])
        self.assertEqual(result['blocks'][1]['location']['row'],2)
